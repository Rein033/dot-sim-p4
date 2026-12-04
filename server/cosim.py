"""A device on esp-emu's co-simulation bus (--cosim-tcp), in Python.

The same messages kode-emu's cosim crate speaks (esp-emulator's proto/esp_cosim.proto, hand encoded): register a
device with its GPIO claims, drive the pins it claimed, and hear the levels of the pins it watches. That is all a
module on the Kode Dot's header needs that has no chip of its own.

Frames are `[len: u32 LE][frame]` both ways; from the emulator a frame is `[topic_len: u16 LE][topic][message]`.
"""

import asyncio
import struct


def _varint(v):
    out = bytearray()
    while True:
        b = v & 0x7F
        v >>= 7
        if v:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def _vf(field, v):
    return _varint(field << 3) + _varint(v)


def _ld(field, inner):
    return _varint(field << 3 | 2) + _varint(len(inner)) + inner


def _fields(buf):
    out, i = [], 0
    def rv():
        nonlocal i
        v, shift = 0, 0
        while True:
            b = buf[i]
            i += 1
            v |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                return v
    while i < len(buf):
        tag = rv()
        num, wire = tag >> 3, tag & 7
        if wire == 0:
            out.append((num, rv(), b""))
        elif wire == 1:
            out.append((num, 0, buf[i:i + 8])); i += 8
        elif wire == 2:
            n = rv()
            out.append((num, 0, buf[i:i + n])); i += n
        elif wire == 5:
            out.append((num, 0, buf[i:i + 4])); i += 4
        else:
            raise ValueError("wire type")
    return out


def register(name, drive_mask, watch_mask):
    g = _vf(1, drive_mask) + (_vf(2, watch_mask) if watch_mask else b"")
    reg = _vf(1, 1) + _ld(2, name.encode()) + _ld(3, _ld(1, g))
    return _ld(4, reg)


def gpio_drive(pin, level, at_ns=0):
    return _vf(1, at_ns) + _ld(6, _vf(1, pin) + _vf(2, 1 if level else 0))


def decode(msg):
    """(kind, data) for what a module cares about: ("level", (pin, level, t_ns)), ("registered", (ok, chip,
    reason)), ("reset", pin_levels), ("clock", t_ns); None for the rest."""
    t_ns, out = 0, None
    for num, v, b in _fields(msg):
        if num == 1:
            t_ns = v
        elif num == 2:
            out = ("clock", None)
        elif num == 3:
            pin, level = 0, False
            for n, vv, _ in _fields(b):
                if n == 1:
                    pin = vv
                elif n == 2:
                    level = vv != 0
            out = ("level", (pin, level))
        elif num == 5:
            ok, chip, reason = False, "", ""
            for n, vv, bb in _fields(b):
                if n == 2:
                    chip = bb.decode(errors="replace")
                elif n == 5:
                    ok = vv != 0
                elif n == 6:
                    reason = bb.decode(errors="replace")
            out = ("registered", (ok, chip, reason))
        elif num == 9:
            out = ("reset", next((vv for n, vv, _ in _fields(b) if n == 1), 0))
    if out and out[0] == "level":
        return ("level", (*out[1], t_ns))
    if out and out[0] == "clock":
        return ("clock", t_ns)
    return out


def _fast_level(msg):
    """A GPIO level message, the one that comes by the ten thousand under PWM, read without the general decoder:
    field 1 the time, field 3 {1 pin, 2 level}. None when the message is anything else."""
    if not msg or msg[0] != 0x08:
        return None
    t, shift, i = 0, 0, 1
    while True:
        b = msg[i]
        i += 1
        t |= (b & 0x7F) << shift
        shift += 7
        if not b & 0x80:
            break
    if i >= len(msg) or msg[i] != 0x1A:
        return None
    n = msg[i + 1]
    inner = msg[i + 2:i + 2 + n]
    if i + 2 + n != len(msg) or n > 6:
        return None
    pin, level, j = 0, False, 0
    while j < len(inner):
        tag = inner[j]
        v, shift, j = 0, 0, j + 1
        while True:
            b = inner[j]
            j += 1
            v |= (b & 0x7F) << shift
            shift += 7
            if not b & 0x80:
                break
        if tag == 0x08:
            pin = v
        elif tag == 0x10:
            level = v != 0
        else:
            return None
    return ("level", (pin, level, t))


class Device:
    """One connection: one device, as the emulator counts them."""

    def __init__(self, reader, writer):
        self.r, self.w = reader, writer
        self.t_ns = 0

    @classmethod
    async def connect(cls, port, host="127.0.0.1"):
        r, w = await asyncio.open_connection(host, port)
        return cls(r, w)

    async def send(self, msg):
        self.w.write(struct.pack("<I", len(msg)) + msg)
        await self.w.drain()

    async def register(self, name, drive_mask, watch_mask, timeout=10):
        await self.send(register(name, drive_mask, watch_mask))
        async def wait():
            while True:
                m = await self.next()
                if m is None:
                    raise ConnectionError("esp-emu left before answering")
                if m[0] == "registered":
                    return m[1]
        ok, chip, reason = await asyncio.wait_for(wait(), timeout)
        if not ok:
            raise ConnectionError(f"esp-emu refused the module: {reason}")
        return chip

    async def drive(self, pin, level):
        await self.send(gpio_drive(pin, level, self.t_ns))

    async def next(self):
        """The next message worth knowing, or None once esp-emu has gone."""
        while True:
            try:
                head = await self.r.readexactly(4)
                f = await self.r.readexactly(struct.unpack("<I", head)[0])
            except (asyncio.IncompleteReadError, ConnectionError):
                return None
            tl = struct.unpack_from("<H", f)[0]
            try:
                body = f[2 + tl:]
                m = _fast_level(body) or decode(body)
            except (ValueError, IndexError):
                continue
            if m is None:
                continue
            if m[0] == "clock":
                self.t_ns = m[1]
                continue
            if m[0] == "level":
                self.t_ns = m[1][2]
            if m[0] == "reset":
                self.t_ns = 0   # the chip starts its clock again
            return m

    def close(self):
        self.w.close()
