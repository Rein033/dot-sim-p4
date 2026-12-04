#!/usr/bin/env python3
"""Kode - Emu: boot a Kode Dot in your browser, on a real ESP32-P4 emulation.

Each Dot is a `kode-emu run` (Kode's open-source emulator: Espressif's esp-emu emulates the
ESP32-P4 and the C5, running the official kodeOS image unchanged), on a port of its own on
127.0.0.1, inside bubblewrap when it is installed. This server serves the page, proxies
/s/<id>/ (page, API, WebSocket) to that Dot, and installs apps from apps.kode.diy on it.

Settings come from the environment (install.sh writes them to /etc/dot-sim.env):
  DOTSIM_HOST / DOTSIM_PORT    where the page listens (127.0.0.1:8010)
  DOTSIM_ROOT                  the install folder (/opt/dot-sim): kode-emu/, tools/, fw/, run/
  DOTSIM_MAX                   Dots at once (1: everyone who opens the page gets the same Dot)
  DOTSIM_IDLE_S                a Dot turns off this long after its last page closed (1800)
  DOTSIM_MAX_LIFE_S            and after this long at the latest (0: no limit)
  DOTSIM_SANDBOX               auto | on | off: run each Dot in bubblewrap
  DOTSIM_WIFI                  on | off: emulate the C5 too (Wi-Fi + Bluetooth); off is a bit faster
"""

import asyncio
import json
import os
import re
import secrets
import shutil
import signal
import time
from pathlib import Path

import aiohttp
from aiohttp import web

import modules
import scenarios

ROOT = Path(os.environ.get("DOTSIM_ROOT", "/opt/dot-sim"))
STATIC = Path(os.environ.get("DOTSIM_WEB", Path(__file__).resolve().parent.parent / "web"))
RUN = ROOT / "run"
FIRMWARE = Path(os.environ.get("DOTSIM_FIRMWARE", ROOT / "fw" / "kodeos-merged.bin"))
try:
    KODEOS_VERSION = (ROOT / "fw" / "VERSION").read_text().strip()
except OSError:
    KODEOS_VERSION = "?"
KS = os.environ.get("DOTSIM_KODE_EMU", str(ROOT / "kode-emu" / "target" / "release" / "kode-emu"))
TOOLS = os.environ.get("DOTSIM_TOOLS", str(ROOT / "tools"))
ESP_EMU = os.environ.get("DOTSIM_ESP_EMU", f"{TOOLS}/esp-emu-1.3.0/esp-emu")
C5_DIR = os.environ.get("DOTSIM_C5", f"{TOOLS}/kode_c5-v0.1.4")
WIFI = os.environ.get("DOTSIM_WIFI", "on") != "off"
SANDBOX = os.environ.get("DOTSIM_SANDBOX", "auto")
HOST = os.environ.get("DOTSIM_HOST", "127.0.0.1")

PORT = int(os.environ.get("DOTSIM_PORT", "8010"))
MAX_SESSIONS = int(os.environ.get("DOTSIM_MAX", "1"))
PORT_BASE = 9100
IDLE_S = int(os.environ.get("DOTSIM_IDLE_S", "1800"))
MAX_LIFE_S = int(os.environ.get("DOTSIM_MAX_LIFE_S", "0"))  # 0: no limit
BOOT_TIMEOUT_S = 90
MAX_UPLOAD = 16 * 1024 * 1024

sessions = {}  # id -> Session


class Session:
    def __init__(self, sid, port, ip):
        self.id = sid
        self.port = port
        self.ip = ip
        self.dir = RUN / sid
        self.proc = None
        self.started = time.monotonic()
        self.ready = False
        self.pages = 0
        self.left_at = time.monotonic()  # no page yet: counts as idle from the start
        self.ended = False
        self.installing = None  # name of the app kodeOS is taking in from the mailbox, or None
        self.install_task = None
        self.runs = {}  # id -> scenarios.Run
        self.mods = modules.ModuleLink(self.dir / "flash.bin")

    def info(self):
        up = int(time.monotonic() - self.started)
        left = max(0, MAX_LIFE_S - up) if MAX_LIFE_S else None
        return {"id": self.id, "ready": self.ready, "left_s": left, "up_s": up, "ended": self.ended,
                "installing": self.installing}


def client_ip(request):
    return request.headers.get("Cf-Connecting-Ip") or request.headers.get("X-Forwarded-For", "").split(",")[0].strip() or request.remote


def free_port():
    used = {s.port for s in sessions.values()}
    for p in range(PORT_BASE, PORT_BASE + 100):
        if p not in used:
            return p
    raise RuntimeError("no port")


_sandbox_ok = None


def sandbox_ok():
    """bubblewrap when it is there and works (it does not in every container)."""
    global _sandbox_ok
    if _sandbox_ok is None:
        if SANDBOX == "off":
            _sandbox_ok = False
        else:
            import subprocess
            works = bool(shutil.which("bwrap")) and subprocess.run(
                ["bwrap", "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-pid", "true"],
                capture_output=True).returncode == 0
            if SANDBOX == "on" and not works:
                raise SystemExit("DOTSIM_SANDBOX=on, but bwrap is missing or does not work here")
            _sandbox_ok = works
        print(f"sandbox: {'bubblewrap' if _sandbox_ok else 'off'}", flush=True)
    return _sandbox_ok


async def spawn(s: Session):
    s.dir.mkdir(parents=True)
    (s.dir / "cache").mkdir()
    shutil.copyfile(FIRMWARE, s.dir / "flash.bin")
    env = {
        # kode-emu calls mformat (mtools) to make the card: on macOS that is in Homebrew's folder.
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": str(s.dir),
        "KODE_EMU_CACHE": str(s.dir / "cache"),
        "KODE_EMU_TOOLS": TOOLS,
        "KODE_EMU_ESP_EMU": ESP_EMU,
        "KODE_EMU_C5": C5_DIR,
        "RUST_LOG": "warn",
    }
    sandbox = [
        "bwrap", "--ro-bind", "/", "/",
        "--tmpfs", "/home", "--tmpfs", "/root", "--tmpfs", "/var", "--tmpfs", "/tmp",
        "--bind", str(s.dir), str(s.dir),
        "--dev", "/dev", "--proc", "/proc",
        "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--unshare-cgroup",
        "--die-with-parent", "--new-session", "--chdir", str(s.dir),
    ] if sandbox_ok() else []
    limits = ["prlimit", "--nofile=1024", "--fsize=1200000000", "--"] if shutil.which("prlimit") else []  # not on macOS
    cmd = sandbox + limits + [
        "nice", "-n", "5",
        # With the C5 (Wi-Fi + Bluetooth) esp-emu 1.3.0 runs at ~0.46x real time, without it ~0.48x.
        # --no-internet: the Dot's network has no way out but DNS.
        KS, "run", "--no-open", "--port", str(s.port), "--no-internet",
        *([] if WIFI else ["--no-wifi"]),
        "--firmware", str(s.dir / "flash.bin"), "--sd", str(s.dir / "card.img"),
    ]
    log = open(s.dir / "run.log", "wb")
    s.proc = await asyncio.create_subprocess_exec(
        *cmd, env=env, stdin=asyncio.subprocess.DEVNULL, stdout=log, stderr=log, start_new_session=True)
    log.close()
    asyncio.create_task(wait_ready(s))


async def wait_ready(s: Session):
    deadline = time.monotonic() + BOOT_TIMEOUT_S
    async with aiohttp.ClientSession() as http:
        while time.monotonic() < deadline and not s.ended:
            if s.proc.returncode is not None:
                break
            try:
                async with http.get(f"http://127.0.0.1:{s.port}/", timeout=aiohttp.ClientTimeout(total=2)) as r:
                    if r.status == 200:
                        s.ready = True
                        return
            except (aiohttp.ClientError, asyncio.TimeoutError):
                pass
            await asyncio.sleep(1)
    await end(s, "did not start")


async def end(s: Session, why: str):
    if s.ended:
        return
    s.ended = True
    sessions.pop(s.id, None)
    for run in s.runs.values():
        if run.task and not run.task.done():
            run.task.cancel()
    s.mods.close()
    if s.proc and s.proc.returncode is None:
        try:
            os.killpg(s.proc.pid, signal.SIGTERM)
            try:
                await asyncio.wait_for(s.proc.wait(), 5)
            except asyncio.TimeoutError:
                os.killpg(s.proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    print(f"session {s.id[:6]} ended: {why} ({int(time.monotonic() - s.started)} s)", flush=True)
    if why.startswith(("exited", "did not start", "spawn failed")):
        try:  # say why, before the folder goes
            tail = (s.dir / "run.log").read_bytes()[-1500:].decode(errors="replace").strip().splitlines()[-8:]
            print("  last lines of its log:\n    " + "\n    ".join(tail), flush=True)
        except OSError:
            pass
    shutil.rmtree(s.dir, ignore_errors=True)


async def reaper(app):
    async def loop():
        while True:
            await asyncio.sleep(5)
            now = time.monotonic()
            for s in list(sessions.values()):
                if s.proc and s.proc.returncode is not None:
                    await end(s, f"exited {s.proc.returncode}")
                elif MAX_LIFE_S and now - s.started > MAX_LIFE_S:
                    await end(s, "time up")
                elif s.ready and s.pages == 0 and now - s.left_at > IDLE_S:
                    await end(s, "idle")
    task = asyncio.create_task(loop())
    yield
    task.cancel()
    for s in list(sessions.values()):
        await end(s, "server stops")


# ---------- API ----------

async def index(request):
    return web.FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


async def api_status(request):
    return web.json_response({"busy": len(sessions), "max": MAX_SESSIONS, "kodeos": KODEOS_VERSION,
                              "idle_s": IDLE_S, "max_life_s": MAX_LIFE_S})


async def api_start(request):
    ip = client_ip(request)
    for s in sessions.values():
        if s.ip == ip or MAX_SESSIONS == 1:
            return web.json_response(s.info())  # one per visitor: hand back the one they have
    if len(sessions) >= MAX_SESSIONS:
        return web.json_response({"full": True, "busy": len(sessions), "max": MAX_SESSIONS}, status=503)
    s = Session(secrets.token_urlsafe(16), free_port(), ip)
    sessions[s.id] = s
    try:
        await spawn(s)
    except Exception as e:  # noqa: BLE001
        await end(s, f"spawn failed: {e}")
        return web.json_response({"error": "could not start"}, status=500)
    print(f"session {s.id[:6]} started on {s.port}", flush=True)
    return web.json_response(s.info())


async def api_session(request):
    s = sessions.get(request.match_info["id"])
    if not s:
        return web.json_response({"ended": True}, status=404)
    return web.json_response(s.info())


async def api_stop(request):
    s = sessions.get(request.match_info["id"])
    if s:
        await end(s, "stopped by visitor")
    return web.json_response({"ok": True})


# ---------- One install at a time ----------
# Each mailbox install resets the Dot; a second one before kodeOS has adopted the first cuts it
# off. So a session takes one install at a time and stays busy until run.log says the app was
# adopted (or INSTALL_WAIT_S passes).

INSTALL_WAIT_S = 240
ADOPTED = re.compile(rb"kaos\.appmgr .*adopted from the mailbox|kaos\.appmgr .*(refus|reject|fail|bad|invalid)")


def install_busy(s):
    if s.installing:
        return web.json_response({"ok": False, "busy": True,
                                  "error": f"wait: kodeOS is still taking in {s.installing}"}, status=409)
    return None


def install_started(s, name):
    log = s.dir / "run.log"
    try:
        start = log.stat().st_size
    except OSError:
        start = 0
    s.installing = name or "an app"

    async def watch():
        deadline = time.monotonic() + INSTALL_WAIT_S
        try:
            while time.monotonic() < deadline and not s.ended:
                await asyncio.sleep(1)
                try:
                    with open(log, "rb") as f:
                        f.seek(start)
                        tail = f.read()
                except OSError:
                    continue
                m = ADOPTED.search(tail)
                if m:
                    print(f"session {s.id[:6]}: {s.installing}: {m.group(0).decode(errors='replace')}", flush=True)
                    return
            if not s.ended:
                print(f"session {s.id[:6]}: {s.installing}: no word after {INSTALL_WAIT_S} s", flush=True)
        finally:
            s.installing = None
    s.install_task = asyncio.create_task(watch())


# ---------- App catalogue (apps.kode.diy) ----------
# The public marketplace API needs no key. The broker fetches the list and the .bin itself
# (kodep4's firewall lets it reach api.kode.diy and cdn.kode.diy over HTTPS, nothing else)
# and puts the app on the Dot through kode-emu's mailbox, as "Install app (.bin)" does.

STORE_API = "https://api.kode.diy"
STORE_CDN_HOST = "cdn.kode.diy"
STORE_CATEGORIES = {"game", "tool", "communication", "wireless", "creative", "maker", "ai"}
store_cache = {}  # query -> (time, json)


def _store_app(a):
    return {k: a.get(k) for k in ("id", "name", "version", "category", "coverImageUrl", "size",
                                  "installKind", "slug", "githubUrl")} | {
        "description": (a.get("description") or "")[:600]}


async def api_store(request):
    q = {"limit": "24"}
    search = request.query.get("search", "").strip()[:80]
    if search:
        q["search"] = search
    cat = request.query.get("category", "")
    if cat in STORE_CATEGORIES:
        q["category"] = cat
    for k in ("cursor", "cursorId"):
        v = request.query.get(k, "")[:64]
        if v:
            q[k] = v
    key = json.dumps(q, sort_keys=True)
    hit = store_cache.get(key)
    if hit and time.monotonic() - hit[0] < 60:
        return web.json_response(hit[1])
    try:
        async with aiohttp.ClientSession() as http:
            async with http.get(f"{STORE_API}/apps", params=q, timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    return web.json_response({"error": f"apps.kode.diy answered {r.status}"}, status=502)
                d = await r.json()
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        return web.json_response({"error": f"apps.kode.diy unreachable: {e.__class__.__name__}"}, status=502)
    out = {"apps": [_store_app(a) for a in d.get("apps", [])],
           "nextCursor": d.get("nextCursor"), "nextCursorId": d.get("nextCursorId"),
           "hasMore": bool(d.get("hasMore"))}
    if len(store_cache) > 200:
        store_cache.clear()
    store_cache[key] = (time.monotonic(), out)
    return web.json_response(out)


UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


async def install_app(s, ref):
    """An app from apps.kode.diy (its id, or its slug) onto the Dot through the mailbox: (http status, answer)."""
    try:
        async with aiohttp.ClientSession() as http:
            if not UUID.fullmatch(ref):
                if not re.fullmatch(r"[A-Za-z0-9_.-]{1,80}", ref):
                    return 400, {"ok": False, "error": "an app is its id or its slug"}
                async with http.get(f"{STORE_API}/apps", params={"search": ref, "limit": "24"},
                                    timeout=aiohttp.ClientTimeout(total=15)) as r:
                    found = [x for x in (await r.json()).get("apps", [])
                             if ref.lower() in ((x.get("slug") or "").lower(), (x.get("name") or "").lower())]
                if not found:
                    return 404, {"ok": False, "error": f"no app '{ref}' on apps.kode.diy"}
                ref = found[0]["id"]
            async with http.get(f"{STORE_API}/apps/{ref}", timeout=aiohttp.ClientTimeout(total=15)) as r:
                if r.status != 200:
                    return 502, {"ok": False, "error": f"apps.kode.diy answered {r.status}"}
                a = await r.json()
            a = a.get("app", a)
            if a.get("installKind") != "kodeos-app":
                return 400, {"ok": False, "error": "this one is a full firmware, not a kodeOS app"}
            url = a.get("url") or ""
            if not url.startswith(f"https://{STORE_CDN_HOST}/"):
                return 502, {"ok": False, "error": "unexpected download address"}
            async with http.get(url, timeout=aiohttp.ClientTimeout(total=120)) as r:
                if r.status != 200:
                    return 502, {"ok": False, "error": f"download answered {r.status}"}
                data = bytearray()
                async for chunk in r.content.iter_chunked(65536):
                    data += chunk
                    if len(data) > MAX_UPLOAD:
                        return 413, {"ok": False, "error": "too big"}
            async with http.post(f"http://127.0.0.1:{s.port}/api/mailbox", data=bytes(data),
                                 headers={"Content-Type": "application/octet-stream"},
                                 timeout=aiohttp.ClientTimeout(total=120)) as r:
                res = await r.json(content_type=None)
    except (aiohttp.ClientError, asyncio.TimeoutError, ValueError) as e:
        return 502, {"ok": False, "error": f"{e.__class__.__name__}"}
    print(f"session {s.id[:6]}: store install {a.get('slug') or ref} ({len(data)} B): {res}", flush=True)
    if res.get("ok") and not s.installing:
        install_started(s, a.get("name"))
    return 200, {**res, "name": a.get("name"), "version": a.get("version")}


async def api_store_install(request):
    s = sessions.get(request.match_info["id"])
    if not s or not s.ready:
        return web.json_response({"ok": False, "error": "this Dot is gone"}, status=404)
    if (busy := install_busy(s)) is not None:
        return busy
    app_id = request.match_info["app"]
    if not UUID.fullmatch(app_id):
        return web.json_response({"ok": False, "error": "bad app id"}, status=400)
    status, body = await install_app(s, app_id)
    return web.json_response(body, status=status)


# ---------- Test scenarios ----------
# A scenario plays steps on the Dot over kode-emu's own WebSocket, as a page does (server/scenarios.py).

SCENARIOS = STATIC / "scenarios"
MAX_SCENARIO = 64 * 1024


async def api_scenarios(request):
    return web.json_response({"presets": scenarios.presets(SCENARIOS)})


async def api_scenario_start(request):
    s = sessions.get(request.match_info["id"])
    if not s or not s.ready:
        return web.json_response({"error": "this Dot is gone"}, status=404)
    if any(r.status == "running" for r in s.runs.values()):
        return web.json_response({"error": "a scenario is running on this Dot already"}, status=409)
    body = await request.read()
    if len(body) > MAX_SCENARIO:
        return web.json_response({"error": "the scenario is over 64 KB"}, status=413)
    try:
        sc = json.loads(body)
    except ValueError as e:
        return web.json_response({"error": f"not JSON: {e}"}, status=400)
    if (why := scenarios.validate(sc)) is not None:
        return web.json_response({"error": why}, status=400)

    async def installer(app):
        for _ in range(240):  # one install at a time: wait for the one before
            if not s.installing:
                break
            await asyncio.sleep(1)
        _, res = await install_app(s, app)
        return res

    run = scenarios.Run(s.id, s.port, s.dir / "scenarios", sc, installer, s.mods)
    s.runs[run.id] = run
    while len(s.runs) > 10:
        s.runs.pop(next(iter(s.runs)))
    run.task = asyncio.create_task(run.play())
    print(f"session {s.id[:6]}: scenario '{run.name}' ({len(sc['steps'])} steps)", flush=True)
    return web.json_response(run.info())


def _run_of(request):
    s = sessions.get(request.match_info["id"])
    return s, (s.runs.get(request.match_info["run"]) if s else None)


async def api_scenario(request):
    s, run = _run_of(request)
    if not run:
        return web.json_response({"error": "no such run"}, status=404)
    return web.json_response(run.info())


async def api_scenario_shot(request):
    s, run = _run_of(request)
    name = request.match_info["name"]
    if not run or not scenarios.NAME_OK.match(name.removesuffix(".png")):
        return web.Response(status=404)
    f = run.dir / name
    if not f.is_file():
        return web.Response(status=404)
    return web.FileResponse(f, headers={"Cache-Control": "no-store"})


async def api_scenario_stop(request):
    s, run = _run_of(request)
    if run and run.task and not run.task.done():
        run.task.cancel()
    return web.json_response({"ok": True})


# ---------- Modules on the header ----------

async def api_modules_ws(request):
    """The module on this Dot's header, live: its pins' levels out, plugging and driving in."""
    s = sessions.get(request.match_info["id"])
    ws = web.WebSocketResponse(heartbeat=30)
    await ws.prepare(request)
    if not s:
        await ws.close()
        return ws
    q = asyncio.Queue()
    s.mods.listeners.add(q)

    async def push():
        while True:
            await ws.send_json(s.mods.state())
            await q.get()
            await asyncio.sleep(0.05)  # gather a burst of edges into one message
            while not q.empty():
                q.get_nowait()
    pusher = asyncio.create_task(push())
    try:
        async for m in ws:
            if m.type != aiohttp.WSMsgType.TEXT:
                break
            try:
                j = json.loads(m.data)
                if "plug" in j:
                    s.mods.plug(j["plug"])
                if "pin" in j:
                    await s.mods.drive(int(j["pin"]), j.get("level"))
                if j.get("fault"):
                    asyncio.create_task(s.mods.fault())
            except (ValueError, TypeError) as e:
                await ws.send_json({"error": str(e)})
    finally:
        pusher.cancel()
        s.mods.listeners.discard(q)
    return ws


# ---------- Proxy to a session ----------

async def proxy(request):
    s = sessions.get(request.match_info["id"])
    if not s or not s.ready:
        return web.Response(status=404, text="This Dot is gone. Start a new one.")
    tail = request.match_info["tail"]
    if tail == "ws":
        return await proxy_ws(request, s)
    is_install = request.method == "POST" and tail in ("api/mailbox", "api/install")
    if is_install and (busy := install_busy(s)) is not None:
        return busy
    url = f"http://127.0.0.1:{s.port}/{tail}"
    if request.query_string:
        url += "?" + request.query_string
    headers = {k: v for k, v in request.headers.items() if k.lower() in ("content-type", "accept")}
    body = await request.read() if request.method == "POST" else None
    if body is not None and len(body) > MAX_UPLOAD:
        return web.Response(status=413, text="too big")
    async with aiohttp.ClientSession() as http:
        async with http.request(request.method, url, data=body, headers=headers,
                                timeout=aiohttp.ClientTimeout(total=120)) as r:
            data = await r.read()
            if is_install and r.status == 200 and b'"ok":true' in data.replace(b" ", b""):
                install_started(s, "your app")
            out = {k: v for k, v in r.headers.items() if k.lower() in ("content-type", "cache-control")}
            return web.Response(status=r.status, body=data, headers=out)


async def proxy_ws(request, s: Session):
    ws = web.WebSocketResponse(max_msg_size=8 * 1024 * 1024)
    await ws.prepare(request)
    s.pages += 1
    try:
        async with aiohttp.ClientSession() as http:
            async with http.ws_connect(f"http://127.0.0.1:{s.port}/ws", max_msg_size=0,
                                       headers={"Origin": f"http://127.0.0.1:{s.port}"}) as up:
                async def down():
                    async for m in up:
                        if m.type == aiohttp.WSMsgType.BINARY:
                            await ws.send_bytes(m.data)
                        elif m.type == aiohttp.WSMsgType.TEXT:
                            await ws.send_str(m.data)
                        else:
                            break
                t = asyncio.create_task(down())
                async for m in ws:
                    if m.type == aiohttp.WSMsgType.BINARY:
                        await up.send_bytes(m.data)
                    elif m.type == aiohttp.WSMsgType.TEXT:
                        await up.send_str(m.data)
                    else:
                        break
                t.cancel()
    except (aiohttp.ClientError, ConnectionResetError):
        pass
    finally:
        s.pages -= 1
        s.left_at = time.monotonic()
    return ws


def main():
    RUN.mkdir(parents=True, exist_ok=True)
    for d in RUN.iterdir():  # sessions from a previous run
        shutil.rmtree(d, ignore_errors=True)
    app = web.Application(client_max_size=MAX_UPLOAD + 1024)
    app.cleanup_ctx.append(reaper)
    app.router.add_get("/", index)
    app.router.add_get("/p4/api/status", api_status)
    app.router.add_post("/p4/api/start", api_start)
    app.router.add_get("/p4/api/session/{id}", api_session)
    app.router.add_post("/p4/api/stop/{id}", api_stop)
    app.router.add_get("/p4/api/store", api_store)
    app.router.add_post("/p4/api/store/install/{id}/{app}", api_store_install)
    app.router.add_get("/p4/api/scenarios", api_scenarios)
    app.router.add_get("/p4/api/modules/{id}/ws", api_modules_ws)
    app.router.add_post("/p4/api/scenario/{id}", api_scenario_start)
    app.router.add_get("/p4/api/scenario/{id}/{run}", api_scenario)
    app.router.add_get("/p4/api/scenario/{id}/{run}/shot/{name}", api_scenario_shot)
    app.router.add_post("/p4/api/scenario/{id}/{run}/stop", api_scenario_stop)
    app.router.add_static("/p4/static/", STATIC)
    app.router.add_route("*", "/s/{id}/{tail:.*}", proxy)
    sandbox_ok()
    print(f"Kode - Emu on http://{'localhost' if HOST in ('127.0.0.1', '0.0.0.0') else HOST}:{PORT}/", flush=True)
    web.run_app(app, host=HOST, port=PORT, access_log=None, print=None)


if __name__ == "__main__":
    main()
