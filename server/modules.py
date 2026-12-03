"""Modules on the Dot's top header, as devices on esp-emu's co-simulation bus.

Maker is a breadboard with the header's 14 GPIOs on sockets and no chip of its own, so the module is the 14 pins:
it hears every level the firmware puts on them and drives the ones a person sets (a button, a switch, a sensor's
line). One device claims all 14 to drive and to watch; a pin it never drives is left to the firmware, which can still
drive it as an output.

esp-emu takes a device's claims at the chip's next reset, so a module plugged in while the Dot runs works from the
next app start (an app is a firmware of its own: starting one resets the chip) or the next power cycle.

The link follows its Dot: when esp-emu restarts (a power cycle, the SD card changing) it finds the new one and
registers again.
"""

import asyncio
import os
import time
from pathlib import Path

import cosim

# The header's GPIOs, by kode_pin_*()'s number since kode-sdk v0.1.6 (the GPIO's own, printed on the case).
MAKER_GPIOS = (8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20, 21)
MASK = sum(1 << g for g in MAKER_GPIOS)


def find_cosim_port(flash: Path):
    """The --cosim-tcp port of the ESP32-P4's esp-emu that runs this flash image, or None."""
    want = str(flash).encode()
    if not os.path.isdir("/proc"):  # macOS: no /proc, ask ps
        import subprocess
        out = subprocess.run(["ps", "-axww", "-o", "args="], capture_output=True).stdout
        for line in out.splitlines():
            args = line.split()
            if b"esp32p4" in args and want in args and b"--cosim-tcp" in args:
                try:
                    return int(args[args.index(b"--cosim-tcp") + 1].rsplit(b":", 1)[1])
                except (ValueError, IndexError):
                    return None
        return None
    for pid in os.listdir("/proc"):
        if not pid.isdigit():
            continue
        try:
            args = Path(f"/proc/{pid}/cmdline").read_bytes().split(b"\0")
        except OSError:
            continue
        if b"esp32p4" in args and want in args and b"--cosim-tcp" in args:
            try:
                return int(args[args.index(b"--cosim-tcp") + 1].rsplit(b":", 1)[1])
            except (ValueError, IndexError):
                return None
    return None


class ModuleLink:
    def __init__(self, flash: Path):
        self.flash = flash
        self.module = None            # "maker" or None
        self.attached = False         # registered on the running esp-emu
        self.pending_reset = False    # registered since the chip's last reset: claims not live yet
        self.levels = {}              # gpio -> level the firmware or we put on it
        self.driven = {}              # gpio -> level we hold it at
        self.dev = None
        self.task = None
        self.listeners = set()        # asyncio.Queue per page
        self.changed = time.time()

    # ---- to the pages ----

    def state(self):
        return {"module": self.module, "attached": self.attached, "pending_reset": self.pending_reset,
                "pins": {str(g): self.levels.get(g) for g in MAKER_GPIOS},
                "driven": {str(g): v for g, v in self.driven.items()},
                "t_ms": round(self.dev.t_ns / 1e6) if self.dev else None}

    def _notify(self):
        self.changed = time.time()
        for q in list(self.listeners):
            if q.qsize() < 50:
                q.put_nowait(True)

    # ---- control ----

    def plug(self, module):
        if module not in (None, "maker"):
            raise ValueError("only the Maker module is emulated")
        if module == self.module:
            return
        self.module = module
        self.driven.clear()
        self.levels.clear()
        if self.task:
            self.task.cancel()
            self.task = None
        if self.dev:
            self.dev.close()
            self.dev = None
        self.attached = False
        if module:
            self.task = asyncio.create_task(self._run())
        self._notify()

    async def drive(self, gpio, level):
        if gpio not in MAKER_GPIOS:
            raise ValueError("a header GPIO is 8 to 21")
        if level is None:
            # Let go: there is no "release" on the bus, so the pin goes back to low, as with nothing wired.
            self.driven.pop(gpio, None)
            level = False
        else:
            self.driven[gpio] = bool(level)
        self.levels[gpio] = bool(level)
        if self.dev:
            await self.dev.drive(gpio, bool(level))
        self._notify()

    async def wait_level(self, gpio, level, timeout_s):
        end = time.monotonic() + timeout_s
        while time.monotonic() < end:
            if self.levels.get(gpio) == level:
                return True
            await asyncio.sleep(0.05)
        return False

    def close(self):
        self.plug(None)

    # ---- the link ----

    async def _prime(self):
        """esp-emu lets a device drive a pin later only if it drove it before the chip's reset: so every pin is
        driven now, at what we hold or low (a free socket with nothing wired), and the firmware's own output still
        wins when the app makes the pin an output."""
        for g in MAKER_GPIOS:
            v = self.driven.get(g, False)
            await self.dev.drive(g, v)
            self.levels[g] = v   # what the socket shows until the app drives the pin itself
        self._notify()

    async def _run(self):
        while True:
            port = find_cosim_port(self.flash)
            if not port:
                await asyncio.sleep(1)
                continue
            try:
                self.dev = await cosim.Device.connect(port)
                await self.dev.register("kode-emu-maker", MASK, MASK)
                self.attached, self.pending_reset = True, True
                await self._prime()
                self._notify()
                while True:
                    m = await self.dev.next()
                    if m is None:
                        break
                    kind, data = m
                    if kind == "level":
                        pin, level, _ = data
                        if pin in MAKER_GPIOS and self.levels.get(pin) != level:
                            self.levels[pin] = level
                            self._notify()
                    elif kind == "reset":
                        # The chip starts again: our claims are live from here, and what we hold is held again.
                        self.pending_reset = False
                        await self._prime()
                        self._notify()
            except (OSError, ConnectionError, asyncio.TimeoutError):
                pass
            finally:
                if self.dev:
                    self.dev.close()
                    self.dev = None
                if self.attached:
                    self.attached = False
                    self._notify()
            await asyncio.sleep(1)
