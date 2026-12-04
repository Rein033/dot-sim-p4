"""Modules on the Dot's top header, as devices on esp-emu's co-simulation bus.

A module here is the 14 header GPIOs: one device claims all 14 to drive and to watch. It hears every level the
firmware puts on them and drives the ones the module (or a person) holds. A pin the firmware makes an output wins
over what the device drives, so a module's pull-ups are a drive the app can override, as on the board.

Maker is a breadboard with no chip of its own: the sockets show what the app writes, and a person sets what it reads.

Robotics is what the Robotics SDK (kode-robotics-sdk) finds and drives: the pull-ups it looks for (I2C on GPIO8 and
GPIO9, nFAULT on GPIO12), the AT8833 H-bridge read from its four inputs (motor A on GPIO20/21, B on GPIO13/14,
nSLEEP on GPIO19), the servo's pulse on GPIO11 and the four sensor pins, GPIO15 to GPIO18, which a person sets. The
motors' PWM is 20 kHz, so the levels are not shown one by one: they are summed per window of the Dot's time into a
duty, -100 to 100 %, as the motor would feel it.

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
MODULES = ("maker", "robotics")

# Robotics, upright (the chip on the screen side), from docs.kode.diy/modules/robotics.
R_SCL, R_SDA, R_NFAULT, R_SERVO, R_NSLEEP = 8, 9, 12, 11, 19
R_MOTORS = {"a": (20, 21), "b": (13, 14)}          # IN1, IN2
R_PULLUPS = (R_SCL, R_SDA, R_NFAULT)               # R401, R402, R501: what robotics_begin() looks for
R_SENSORS = (15, 16, 17, 18)
SERVO_MIN_US, SERVO_MAX_US = 500, 2500             # 0 and 180 degrees, the SDK's default
WINDOW_NS = 100_000_000                            # a duty is summed over 100 ms of the Dot's time
STEP_SETTLE_NS = 100_000                           # a stepper phase held this long is a step, not PWM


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


def _bridge(in1, in2):
    """An AT8833 bridge's state from its inputs: 1 forward, -1 reverse, 0 coast (both low) or brake (both high)."""
    return 1 if in1 and not in2 else -1 if in2 and not in1 else 0


# A bipolar stepper's half-step phases, as (coil A, coil B) in order round the circle.
_PHASES = {(1, 0): 0, (1, 1): 1, (0, 1): 2, (-1, 1): 3, (-1, 0): 4, (-1, -1): 5, (0, -1): 6, (1, -1): 7}


class RoboticsMeter:
    """The Robotics module's outputs, read from the pin levels as the firmware puts them."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.lv = {}                       # gpio -> level
        self.t_last = None                 # Dot time of the last edge or flush, ns
        self.acc = {m: [0, 0, 0, 0] for m in R_MOTORS}   # ns forward, reverse, brake, coast
        self.win_start = None
        self.duty = {m: 0.0 for m in R_MOTORS}
        self.brake = {m: 0.0 for m in R_MOTORS}
        self.edges = 0
        self.servo_rise = None
        self.servo_us = None
        self.servo_t = None                # Dot time of the last pulse
        self.phase = None                  # (index, since ns): the stepper's present phase
        self.settled = None                # the last phase held STEP_SETTLE_NS
        self.steps = 0
        self.step_times = []               # Dot times of recent steps, for a rate

    def _accumulate(self, t):
        if self.t_last is None:
            self.t_last = self.win_start = t
            return
        dt = t - self.t_last
        if dt <= 0:
            return
        awake = self.lv.get(R_NSLEEP, False)
        for m, (a, b) in R_MOTORS.items():
            in1, in2 = self.lv.get(a, False), self.lv.get(b, False)
            acc = self.acc[m]
            if not awake:
                acc[3] += dt
            elif in1 and not in2:
                acc[0] += dt
            elif in2 and not in1:
                acc[1] += dt
            elif in1 and in2:
                acc[2] += dt
            else:
                acc[3] += dt
        self.t_last = t

    def _stepper(self, t):
        if not self.lv.get(R_NSLEEP, False):
            self.phase = None
            return
        a = _bridge(self.lv.get(20, False), self.lv.get(21, False))
        b = _bridge(self.lv.get(13, False), self.lv.get(14, False))
        idx = _PHASES.get((a, b))
        if self.phase and self.phase[0] == idx:
            return
        if self.phase and self.phase[0] is not None and t - self.phase[1] >= STEP_SETTLE_NS:
            held = self.phase[0]
            if self.settled is not None and held != self.settled:
                # The SDK's forward runs the phases this way round (checked against its stepper example).
                d = (self.settled - held) % 8
                if d in (1, 2):
                    self.steps += d
                elif d in (6, 7):
                    self.steps -= 8 - d
                self.step_times.append(self.phase[1])
                if len(self.step_times) > 64:
                    del self.step_times[:-64]
            self.settled = held
        self.phase = (idx, t)

    def level(self, pin, level, t):
        """One edge. Returns True when the module's picture changed enough to show at once."""
        self._accumulate(t)
        self.lv[pin] = level
        if pin == R_SERVO:
            if level:
                self.servo_rise = t
            elif self.servo_rise is not None:
                us = (t - self.servo_rise) / 1000
                if 250 <= us <= 3000:
                    self.servo_us, self.servo_t = us, t
                self.servo_rise = None
            return False
        if pin in (20, 21, 13, 14, R_NSLEEP):
            self.edges += 1
            self._stepper(t)
            return False
        return True

    def flush(self, t):
        """Close the window at the Dot's time t: the motors' duty over it."""
        self._accumulate(t)
        if self.win_start is None or t - self.win_start < WINDOW_NS:
            return False
        total = t - self.win_start
        for m, acc in self.acc.items():
            self.duty[m] = round(100 * (acc[0] - acc[1]) / total, 1)
            self.brake[m] = round(100 * acc[2] / total, 1)
            self.acc[m] = [0, 0, 0, 0]
        self.win_start = t
        self.edges = 0
        return True

    def state(self, t):
        servo = None
        if self.servo_us is not None and self.servo_t is not None and t - self.servo_t < 200_000_000:
            deg = (self.servo_us - SERVO_MIN_US) * 180 / (SERVO_MAX_US - SERVO_MIN_US)
            servo = {"us": round(self.servo_us), "deg": round(max(0.0, min(180.0, deg)), 1)}
        recent = [x for x in self.step_times if t - x < 1_000_000_000]
        rate = 0.0
        if len(recent) >= 2 and recent[-1] > recent[0]:
            rate = (len(recent) - 1) / ((recent[-1] - recent[0]) / 1e9)
        return {"awake": bool(self.lv.get(R_NSLEEP, False)),
                "motors": {m: {"duty": self.duty[m], "brake": self.brake[m]} for m in R_MOTORS},
                "servo": servo,
                "stepper": {"steps": self.steps, "rate": round(rate, 1)},
                "fault": not self.lv.get(R_NFAULT, True)}


class ModuleLink:
    def __init__(self, flash: Path):
        self.flash = flash
        self.module = None            # "maker", "robotics" or None
        self.attached = False         # registered on the running esp-emu
        self.pending_reset = False    # registered since the chip's last reset: claims not live yet
        self.levels = {}              # gpio -> level the firmware or we put on it
        self.driven = {}              # gpio -> level a person (or a scenario) holds it at
        self.robot = RoboticsMeter()
        self.dev = None
        self.task = None
        self.ticker = None
        self.listeners = set()        # asyncio.Queue per page
        self.changed = time.time()

    # ---- to the pages ----

    def state(self):
        t = self.dev.t_ns if self.dev else 0
        out = {"module": self.module, "attached": self.attached, "pending_reset": self.pending_reset,
               "pins": {str(g): self.levels.get(g) for g in MAKER_GPIOS},
               "driven": {str(g): v for g, v in self.driven.items()},
               "t_ms": round(t / 1e6) if self.dev else None}
        if self.module == "robotics":
            out["robotics"] = self.robot.state(t)
        return out

    def _notify(self):
        self.changed = time.time()
        for q in list(self.listeners):
            if q.qsize() < 50:
                q.put_nowait(True)

    # ---- control ----

    def plug(self, module):
        if module not in (None,) + MODULES:
            raise ValueError(f"the emulated modules are {', '.join(MODULES)}")
        if module == self.module:
            return
        self.module = module
        self.driven.clear()
        self.levels.clear()
        self.robot.reset()
        for t in (self.task, self.ticker):
            if t:
                t.cancel()
        self.task = self.ticker = None
        if self.dev:
            self.dev.close()
            self.dev = None
        self.attached = False
        if module:
            self.task = asyncio.create_task(self._run())
            self.ticker = asyncio.create_task(self._tick())
        self._notify()

    def _settable(self, gpio):
        if self.module == "robotics":
            return gpio in R_SENSORS
        return gpio in MAKER_GPIOS

    def _rest(self, g):
        """What the module puts on a pin nobody holds: Robotics' pull-ups, else nothing (low)."""
        return self.module == "robotics" and g in R_PULLUPS

    async def drive(self, gpio, level):
        if not self._settable(gpio):
            raise ValueError("on Robotics a person sets the sensor pins, GPIO15 to GPIO18"
                             if self.module == "robotics" else "a header GPIO is 8 to 21")
        if level is None:
            # Let go: there is no "release" on the bus, so the pin goes back to what the module puts on it.
            self.driven.pop(gpio, None)
            level = self._rest(gpio)
        else:
            self.driven[gpio] = bool(level)
        self.levels[gpio] = bool(level)
        if self.dev:
            await self.dev.drive(gpio, bool(level))
        self._notify()

    async def fault(self, ms=300):
        """The AT8833 trips (an overtemperature): nFAULT held low for a while, then up again."""
        if self.module != "robotics":
            raise ValueError("a fault is the Robotics module's")
        if not self.dev:
            raise ValueError("the module is not on the emulator yet")
        await self.dev.drive(R_NFAULT, False)
        self.robot.lv[R_NFAULT] = False
        self._notify()
        await asyncio.sleep(ms / 1000)
        if self.dev:
            await self.dev.drive(R_NFAULT, True)
        self.robot.lv[R_NFAULT] = True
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
        driven now, at what is held or what the module puts there, and the firmware's own output still wins when
        the app makes the pin an output."""
        self.robot.reset()
        for g in MAKER_GPIOS:
            v = self.driven.get(g, self._rest(g))
            await self.dev.drive(g, v)
            self.levels[g] = v   # what the socket shows until the app drives the pin itself
            self.robot.lv[g] = v
        self._notify()

    async def _tick(self):
        """The motors' duty, window by window, while PWM edges arrive too fast to show one by one."""
        while True:
            await asyncio.sleep(0.15)
            if self.module == "robotics" and self.dev and self.robot.flush(self.dev.t_ns):
                self._notify()

    async def _run(self):
        robotics = self.module == "robotics"
        while True:
            port = find_cosim_port(self.flash)
            if not port:
                await asyncio.sleep(1)
                continue
            try:
                self.dev = await cosim.Device.connect(port)
                await self.dev.register(f"kode-emu-{self.module}", MASK, MASK)
                self.attached, self.pending_reset = True, True
                await self._prime()
                while True:
                    m = await self.dev.next()
                    if m is None:
                        break
                    kind, data = m
                    if kind == "level":
                        pin, level, t = data
                        if pin not in MAKER_GPIOS:
                            continue
                        if robotics:
                            loud = self.robot.level(pin, level, t)
                            self.levels[pin] = level
                            if loud:
                                self._notify()
                        elif self.levels.get(pin) != level:
                            self.levels[pin] = level
                            self._notify()
                    elif kind == "reset":
                        # The chip starts again: our claims are live from here, and what we hold is held again.
                        self.pending_reset = False
                        await self._prime()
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
