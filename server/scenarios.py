"""Test scenarios: a list of steps played on a running Dot, with a verdict per step.

The format is kode-emu's own `kode-emu review` scenario, so one file works in both, plus steps for what the page
can do to a Dot (battery, motion, the SD card, installing from apps.kode.diy):

    {"name": "Low battery", "forbid": ["regex", ...],
     "steps": [{"battery": 4, "usb": false}, {"expect_console": "cell is critical", "timeout_s": 20},
               {"screenshot": "critical"}, ...]}

Steps:
  {"wait": s}                              let s seconds pass on the Dot's own clock
  {"button": "top", "hold_ms": 150}        top, bottom, up, down, left, right; "buttons": [...] for several at once
  {"tap": [x, y], "hold_ms": 80}           on the 410x502 screen
  {"swipe": [x0, y0, x1, y1], "ms": 300}
  {"console": "boot_info"}                 a line to kodeOS's console
  {"expect_console": "regex", "timeout_s": 30}   a console line since the step before matches
  {"expect_screen_change": true, "timeout_s": 5}   the screen changed since the step before
  {"screenshot": "name"}
  {"battery": 0-100, "usb": true|false}
  {"pose": {"pitch": 0, "roll": 0, "heading": 0, "magnet": null}}   degrees; magnet in mm, null = none
  {"shake": true}
  {"sd": true|false}                       the card in or out (kode-emu restarts the Dot to change it)
  {"reset": true}                          the board's reset (as BOT+LEFT): the P4 only. In kode-emu 0.4.0 the C5
                                           does not come back from it, so Wi-Fi and Bluetooth stay down
  {"power_cycle": true}                    off and on again, both chips: a cold boot
  {"install": "slug or app id"}            an app from apps.kode.diy, through the mailbox
  {"module": "maker"}                      plug a module in, "maker" or "robotics" (null pulls it out); its pins are
                                           live from the next chip reset, so install or start the app after it
  {"set_pin": 8, "level": true}            drive a header GPIO (8 to 21; on Robotics the sensors, 15 to 18);
                                           "level": null lets it go
  {"expect_pin": 12, "level": true, "timeout_s": 5}   a header GPIO reaches that level
  {"expect_motor": "a", "duty": 60, "tolerance": 5, "timeout_s": 5}   Robotics: motor A or B at that duty, -100 to 100
  {"expect_servo": 90, "tolerance": 3, "timeout_s": 5}  Robotics: the servo's pulse at that angle, 0 to 180
  {"expect_steps": 50, "timeout_s": 10}    Robotics: the stepper moves at least that many half steps (-50: backwards)
  {"fault": true}                          Robotics: the H-bridge trips (nFAULT low for 300 ms), as when it overheats

Times are the Dot's own (the emulator runs at about half speed), read from kode-emu's /api/stats.
Every run also fails on a crash in the console (a panic, an abort, a failed assert, a watchdog).
"""

import asyncio
import json
import math
import re
import secrets
import struct
import time
import zlib
from pathlib import Path

import aiohttp

W, H = 410, 502
BTN = {"top": 1, "bottom": 2, "bot": 2, "left": 4, "right": 8, "up": 16, "down": 32}
T_FB_RECT, T_TOUCH, T_BUTTONS, T_BATTERY, T_MOTION = 0x10, 0x80, 0x81, 0x83, 0x8D
CRASH = re.compile(r"Guru Meditation|abort\(\) was called|assert failed|panic'ed|Backtrace:|task_wdt: Task watchdog got triggered")
ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\r")
MAX_STEPS = 200
MAX_RUN_S = 15 * 60
NAME_OK = re.compile(r"^[A-Za-z0-9_.-]{1,60}$")


def frame(t, p=b""):
    return b"KD" + bytes([t]) + struct.pack("<I", len(p)) + p


def png(rgb565: bytes) -> bytes:
    """The screen's RGB565 (little endian) as a PNG."""
    rows = bytearray()
    for y in range(H):
        rows.append(0)
        row = rgb565[y * W * 2:(y + 1) * W * 2]
        for i in range(0, len(row), 2):
            v = row[i] | row[i + 1] << 8
            rows += bytes(((v >> 11) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31))
    def chunk(k, d):
        c = struct.pack(">I", len(d)) + k + d
        return c + struct.pack(">I", zlib.crc32(k + d) & 0xFFFFFFFF)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", W, H, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(rows), 6)) + chunk(b"IEND", b""))


# ---- Motion: what the IMU and the compass would measure (as kode-emu's page works it out) ----

EARTH_H, EARTH_V = 250, 380


def _body(w, pitch, roll, heading):
    d = math.pi / 180
    cp, sp = math.cos(heading * d), math.sin(heading * d)
    ct, st = math.cos(pitch * d), math.sin(pitch * d)
    cr, sr = math.cos(roll * d), math.sin(roll * d)
    def mul(a, b):
        return [[sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)]
    R = mul(mul([[cp, sp, 0], [-sp, cp, 0], [0, 0, 1]], [[1, 0, 0], [0, ct, -st], [0, st, ct]]),
            [[cr, 0, sr], [0, 1, 0], [-sr, 0, cr]])
    return [R[0][j] * w[0] + R[1][j] * w[1] + R[2][j] * w[2] for j in range(3)]


def motion(pose, t_ms=0.0):
    acc = _body([0, 0, 1000], pose["pitch"], pose["roll"], pose["heading"])
    mag = _body([0, EARTH_H, -EARTH_V], pose["pitch"], pose["roll"], pose["heading"])
    gyro = [0.0, 0.0, 0.0]
    if pose.get("magnet"):
        mag[2] -= 60000 * (10 / max(1, pose["magnet"])) ** 3
    if t_ms > 0:
        k = max(0.0, 1 - t_ms / 1200) ** 0.5
        w = 2 * math.pi * 6 * t_ms / 1000
        for i in range(3):
            acc[i] += 2000 * k * math.sin(w + i * 2.1)
            gyro[i] = 400000 * k * math.cos(w * 1.3 + i * 1.7)
    vals = [round(v) for v in acc + gyro + mag] + [250]
    return struct.pack("<10i", *[max(-2147483647, min(2147483647, v)) for v in vals])


class StepError(Exception):
    pass


class Run:
    def __init__(self, sid, port, folder: Path, scenario: dict, installer=None, mods=None):
        self.id = secrets.token_urlsafe(6)
        self.sid, self.port, self.dir = sid, port, folder / self.id
        self.scenario = scenario
        self.installer = installer        # async (app) -> dict, the server's own apps.kode.diy install
        self.mods = mods                  # modules.ModuleLink of this Dot
        self.name = str(scenario.get("name") or "Scenario")[:80]
        self.status = "running"
        self.steps = []                   # {"n", "step", "ok", "detail", "t_s", "shot"}
        self.lines = []                   # (wall time, text)
        self.fb = bytearray(W * H * 2)
        self.started = time.time()
        self.ended = None
        self.task = None
        self.ws = None
        self.mask = 0
        self.pose = {"pitch": 0, "roll": 0, "heading": 0, "magnet": None}
        self.forbid = [re.compile(p) for p in scenario.get("forbid", [])]

    def info(self):
        return {"id": self.id, "name": self.name, "status": self.status, "steps": self.steps,
                "total": len(self.scenario.get("steps", [])), "seconds": round((self.ended or time.time()) - self.started, 1),
                "console_tail": [l for _, l in self.lines[-40:]] if self.status in ("failed", "error") else []}

    # ---- the wire ----

    async def _reader(self):
        async for m in self.ws:
            if m.type == aiohttp.WSMsgType.TEXT:
                try:
                    j = json.loads(m.data)
                except ValueError:
                    continue
                if "console" in j:
                    for line in ANSI.sub("", j["console"]).split("\n"):
                        line = line.removeprefix("kode> ").strip()
                        if line:
                            self.lines.append((time.time(), line))
                    if len(self.lines) > 5000:
                        del self.lines[:1000]
            elif m.type == aiohttp.WSMsgType.BINARY:
                d, i = m.data, 0
                while i + 7 <= len(d):
                    t, n = d[i + 2], struct.unpack_from("<I", d, i + 3)[0]
                    if t == T_FB_RECT and n >= 8:
                        x, y, w, h = struct.unpack_from("<HHHH", d, i + 7)
                        px = d[i + 15:i + 7 + n]
                        for r in range(h):
                            if y + r >= H:
                                break
                            o = ((y + r) * W + x) * 2
                            self.fb[o:o + w * 2] = px[r * w * 2:(r + 1) * w * 2]
                    i += 7 + n
            else:
                break

    async def _sim_ms(self, http):
        """The Dot's time, counted on across resets: an app starting (a firmware of its own) or a reset sets
        kode-emu's clock back to 0, and a wait must not take that for time going backwards."""
        async with http.get(f"http://127.0.0.1:{self.port}/api/stats", timeout=aiohttp.ClientTimeout(total=5)) as r:
            now = (await r.json())["sim_ms"]
        self._clock += now - self._last if now >= self._last else now
        self._last = now
        return self._clock

    async def _dot_wait(self, http, ms):
        """ms on the Dot's own clock; the wall time is about twice that."""
        start = await self._sim_ms(http)
        deadline = time.monotonic() + ms / 1000 * 6 + 10
        while time.monotonic() < deadline:
            await asyncio.sleep(0.05 if ms < 2000 else 0.25)
            try:
                if await self._sim_ms(http) - start >= ms:
                    return
            except (aiohttp.ClientError, asyncio.TimeoutError, KeyError):
                pass  # a restart in between: keep waiting on the wall clock
        raise StepError(f"the Dot's clock did not move {ms} ms on")

    async def _buttons(self, mask):
        self.mask = mask
        await self.ws.send_bytes(frame(T_BUTTONS, bytes([mask])))

    async def _touch(self, down, x, y):
        await self.ws.send_bytes(frame(T_TOUCH, struct.pack("<BHH", 1 if down else 0, x, y)))

    def _since(self, mark):
        return [l for t, l in self.lines if t >= mark]

    # ---- the steps ----

    async def _step(self, http, s, mark):
        if not isinstance(s, dict):
            raise StepError("a step is an object")
        if "wait" in s:
            await self._dot_wait(http, float(s["wait"]) * 1000)
            return f"{s['wait']} s"
        if "button" in s or "buttons" in s:
            names = [s["button"]] if "button" in s else list(s["buttons"])
            if any(n not in BTN for n in names):
                raise StepError(f"buttons are {', '.join(k for k in BTN if k != 'bot')}")
            bits = 0
            for n in names:
                bits |= BTN[n]
            await self._buttons(self.mask | bits)
            await self._dot_wait(http, max(60, int(s.get("hold_ms", 150))))
            await self._buttons(self.mask & ~bits)
            return "+".join(names)
        if "tap" in s:
            x, y = (int(v) for v in s["tap"])
            if not (0 <= x < W and 0 <= y < H):
                raise StepError("a tap is inside 410x502")
            await self._touch(True, x, y)
            await self._dot_wait(http, max(60, int(s.get("hold_ms", 80))))
            await self._touch(False, x, y)
            return f"({x}, {y})"
        if "swipe" in s:
            x0, y0, x1, y1 = (int(v) for v in s["swipe"])
            n = 8
            for i in range(n + 1):
                await self._touch(True, round(x0 + (x1 - x0) * i / n), round(y0 + (y1 - y0) * i / n))
                await self._dot_wait(http, max(10, int(s.get("ms", 300)) / n))
            await self._touch(False, x1, y1)
            return f"({x0}, {y0}) to ({x1}, {y1})"
        if "console" in s:
            line = str(s["console"])[:400]
            await self.ws.send_str(json.dumps({"console_in": line}))
            return line
        if "expect_console" in s:
            rx = re.compile(s["expect_console"])
            limit_ms = float(s.get("timeout_s", 30)) * 1000
            start = await self._sim_ms(http)
            wall_end = time.monotonic() + limit_ms / 1000 * 6 + 20
            while time.monotonic() < wall_end:
                hit = next((l for l in self._since(mark) if rx.search(l)), None)
                if hit:
                    return hit[:200]
                await asyncio.sleep(0.2)
                try:
                    if await self._sim_ms(http) - start > limit_ms:
                        break
                except (aiohttp.ClientError, asyncio.TimeoutError, KeyError):
                    pass
            raise StepError(f"no console line matched /{s['expect_console']}/ in {s.get('timeout_s', 30)} s")
        if "expect_screen_change" in s:
            limit_ms = float(s.get("timeout_s", 5)) * 1000
            start = await self._sim_ms(http)
            while True:
                diff = sum(1 for i in range(0, len(self.fb), 64) if self.fb[i] != self._mark_fb[i])
                if diff > 20:
                    return f"{diff * 64 * 100 // len(self.fb)} % of the screen"
                await asyncio.sleep(0.2)
                if await self._sim_ms(http) - start > limit_ms:
                    raise StepError(f"the screen did not change in {s.get('timeout_s', 5)} s")
        if "screenshot" in s:
            name = str(s["screenshot"])
            if not NAME_OK.match(name):
                raise StepError("a screenshot's name is letters, digits, - _ and . (up to 60)")
            await asyncio.sleep(0.4)  # the last band of the frame
            self.dir.mkdir(parents=True, exist_ok=True)
            (self.dir / f"{name}.png").write_bytes(png(bytes(self.fb)))
            return name
        if "battery" in s:
            pct = max(0, min(100, int(s["battery"])))
            usb = bool(s.get("usb", True))
            await self.ws.send_bytes(frame(T_BATTERY, bytes([pct, 1 if usb else 0])))
            return f"{pct} %, {'on' if usb else 'off'} the cable"
        if "pose" in s:
            p = s["pose"]
            self.pose = {"pitch": float(p.get("pitch", 0)), "roll": float(p.get("roll", 0)),
                         "heading": float(p.get("heading", 0)) % 360, "magnet": p.get("magnet")}
            await self.ws.send_bytes(frame(T_MOTION, motion(self.pose)))
            return json.dumps(self.pose)
        if "shake" in s:
            t0 = time.monotonic()
            while (t := (time.monotonic() - t0) * 1000) < 1200:
                await self.ws.send_bytes(frame(T_MOTION, motion(self.pose, max(1, t))))
                await asyncio.sleep(0.033)
            await self.ws.send_bytes(frame(T_MOTION, motion(self.pose)))
            return "1.2 s"
        if "sd" in s:
            await self.ws.send_str(json.dumps({"sd": bool(s["sd"])}))
            await self._back_up(http)
            return "in" if s["sd"] else "out"
        if "power_cycle" in s:
            # kode-emu restarts the whole board (P4 and C5) when the card changes: out and back in.
            await self.ws.send_str(json.dumps({"sd": False}))
            await self._back_up(http)
            await self.ws.send_str(json.dumps({"sd": True}))
            await self._back_up(http)
            return "a cold boot"
        if "reset" in s:
            await self.ws.send_str(json.dumps({"power": "reset"}))
            await self._back_up(http)
            return "kodeOS boots again"
        if "install" in s:
            if not self.installer:
                raise StepError("installing is not available here")
            res = await self.installer(str(s["install"]))
            if not res.get("ok"):
                raise StepError(res.get("error") or "the install failed")
            return f"{res.get('name')} {res.get('version') or ''}".strip()
        if "module" in s:
            if not self.mods:
                raise StepError("modules are not available here")
            try:
                self.mods.plug(s["module"])
            except ValueError as e:
                raise StepError(str(e))
            for _ in range(40):
                if self.mods.attached or not s["module"]:
                    return f"{s['module'] or 'no module'}"
                await asyncio.sleep(0.25)
            raise StepError("the module did not attach to the emulator")
        if any(k in s for k in ("expect_motor", "expect_servo", "expect_steps", "fault")):
            if not self.mods or self.mods.module != "robotics":
                raise StepError("plug the Robotics module in first: {\"module\": \"robotics\"}")
            if "fault" in s:
                try:
                    await self.mods.fault()
                except ValueError as e:
                    raise StepError(str(e))
                return "nFAULT low for 300 ms"
            r = self.mods.robot
            tol = float(s.get("tolerance", 5 if "expect_motor" in s else 3))
            limit_ms = float(s.get("timeout_s", 5 if "expect_steps" not in s else 10)) * 1000
            start = await self._sim_ms(http)
            steps0 = r.steps
            last = None
            while True:
                st = r.state(self.mods.dev.t_ns if self.mods.dev else 0)
                if "expect_motor" in s:
                    m = str(s["expect_motor"]).lower()
                    if m not in ("a", "b"):
                        raise StepError("expect_motor is \"a\" or \"b\"")
                    last = st["motors"][m]["duty"]
                    if abs(last - float(s.get("duty", 0))) <= tol:
                        return f"motor {m.upper()} at {last:g} %"
                elif "expect_servo" in s:
                    last = st["servo"]["deg"] if st["servo"] else None
                    if last is not None and abs(last - float(s["expect_servo"])) <= tol:
                        return f"servo at {last:g} degrees ({st['servo']['us']} us)"
                else:
                    want = int(s["expect_steps"])
                    last = r.steps - steps0
                    if (want >= 0 and last >= want) or (want < 0 and last <= want):
                        return f"stepper moved {last} half steps"
                await asyncio.sleep(0.1)
                if await self._sim_ms(http) - start > limit_ms:
                    what = ("motor " + str(s["expect_motor"]).upper()) if "expect_motor" in s else \
                        "the servo" if "expect_servo" in s else "the stepper"
                    raise StepError(f"{what} did not get there in {limit_ms / 1000:g} s (last: {last})")
        if "set_pin" in s:
            if not self.mods or not self.mods.module:
                raise StepError("plug a module in first: {\"module\": \"maker\"}")
            try:
                await self.mods.drive(int(s["set_pin"]), s.get("level", True))
            except ValueError as e:
                raise StepError(str(e))
            return f"GPIO{s['set_pin']} {'released' if s.get('level', True) is None else 'high' if s.get('level', True) else 'low'}"
        if "expect_pin" in s:
            if not self.mods or not self.mods.module:
                raise StepError("plug a module in first: {\"module\": \"maker\"}")
            g, want = int(s["expect_pin"]), bool(s.get("level", True))
            limit_ms = float(s.get("timeout_s", 5)) * 1000
            start = await self._sim_ms(http)
            while True:
                if self.mods.levels.get(g) == want:
                    return f"GPIO{g} {'high' if want else 'low'}"
                await asyncio.sleep(0.05)
                if await self._sim_ms(http) - start > limit_ms:
                    raise StepError(f"GPIO{g} did not go {'high' if want else 'low'} in {s.get('timeout_s', 5)} s")
        raise StepError(f"unknown step: {', '.join(s)}")

    async def _back_up(self, http):
        """After a restart: wait for kodeOS's first frame again."""
        mark = time.time()
        end = time.monotonic() + 120
        while time.monotonic() < end:
            if any("kgui first frame" in l for l in self._since(mark)):
                return
            await asyncio.sleep(0.3)
        raise StepError("kodeOS did not come back within 2 minutes")

    async def play(self):
        steps = self.scenario.get("steps", [])
        try:
            async with aiohttp.ClientSession() as http:
                self.ws = await http.ws_connect(f"http://127.0.0.1:{self.port}/ws", max_msg_size=0,
                                                headers={"Origin": f"http://127.0.0.1:{self.port}"})
                reader = asyncio.create_task(self._reader())
                await asyncio.sleep(0.5)  # the full frame a new viewer gets
                ok = True
                try:
                    for n, s in enumerate(steps, 1):
                        if time.time() - self.started > MAX_RUN_S:
                            raise StepError(f"the run is over {MAX_RUN_S // 60} minutes")
                        is_expect = isinstance(s, dict) and "expect_console" in s
                        if not is_expect:
                            self._mark = time.time()   # an expectation looks from the last action on
                            self._mark_fb = bytes(self.fb)
                        rec = {"n": n, "step": s, "ok": None, "detail": ""}
                        self.steps.append(rec)
                        try:
                            rec["detail"] = await self._step(http, s, self._mark)
                            rec["ok"] = True
                            if isinstance(s, dict) and "screenshot" in s:
                                rec["shot"] = f"{s['screenshot']}.png"
                        except StepError as e:
                            rec["ok"], rec["detail"] = False, str(e)
                            ok = False
                        except (aiohttp.ClientError, asyncio.TimeoutError, ConnectionError) as e:
                            rec["ok"], rec["detail"] = False, f"the Dot did not answer ({e.__class__.__name__})"
                            ok = False
                        rec["t_s"] = round(time.time() - self.started, 1)
                        bad = self._check_console()
                        if bad:
                            self.steps.append({"n": n, "step": {"check": "console"}, "ok": False, "detail": bad,
                                               "t_s": rec["t_s"]})
                            ok = False
                        if not ok:
                            break
                finally:
                    # leave nothing pressed
                    if self.mask:
                        await self._buttons(0)
                    reader.cancel()
                    await self.ws.close()
                self.status = "passed" if ok else "failed"
        except asyncio.CancelledError:
            self.status = "stopped"
            raise
        except Exception as e:  # noqa: BLE001 - a run never takes the server down
            self.status = "error"
            self.steps.append({"n": len(self.steps) + 1, "step": {}, "ok": False, "detail": f"{e.__class__.__name__}: {e}"})
        finally:
            self.ended = time.time()

    _mark = 0.0
    _mark_fb = b""
    _clock = 0
    _last = 0
    _checked = 0

    def _check_console(self):
        new = self.lines[self._checked:]
        self._checked = len(self.lines)
        for _, l in new:
            if CRASH.search(l):
                return f"crash: {l[:200]}"
            for rx in self.forbid:
                if rx.search(l):
                    return f"forbidden line /{rx.pattern}/: {l[:200]}"
        return None


def validate(scenario) -> str | None:
    if not isinstance(scenario, dict) or not isinstance(scenario.get("steps"), list):
        return "a scenario is an object with a list of steps"
    if not scenario["steps"]:
        return "the scenario has no steps"
    if len(scenario["steps"]) > MAX_STEPS:
        return f"at most {MAX_STEPS} steps"
    for p in scenario.get("forbid", []):
        try:
            re.compile(p)
        except (re.error, TypeError):
            return f"forbid: not a regular expression: {p!r}"
    for s in scenario["steps"]:
        if isinstance(s, dict) and "expect_console" in s:
            try:
                re.compile(s["expect_console"])
            except (re.error, TypeError):
                return f"expect_console: not a regular expression: {s['expect_console']!r}"
    return None


def presets(folder: Path):
    out = []
    for f in sorted(folder.glob("*.json")):
        try:
            j = json.loads(f.read_text())
            out.append({"id": f.stem, "name": j.get("name", f.stem), "description": j.get("description", ""), "scenario": j})
        except (OSError, ValueError):
            pass
    return out
