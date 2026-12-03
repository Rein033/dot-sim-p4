#!/usr/bin/env python3
"""Lay a kodeOS factory release out as one 32 MB flash image for kode-emu.

    merge_kodeos.py <unzipped kodeos-factory-vX folder> <out.bin>

The offsets come from the release's own flash.sh (its `write-flash --erase-all` list), so the image is what that
script writes onto an erased chip; everything else is 0xFF.
"""
import re
import sys

d, out = sys.argv[1], sys.argv[2]
sh = open(f"{d}/flash.sh").read()
block = sh[sh.rindex("--erase-all"):]
block = block[:block.index("\nfi")] if "\nfi" in block else block
parts = re.findall(r"(0x[0-9A-Fa-f]+)\s+([\w.-]+\.bin)", block)
if not any(n == "kodeos.bin" for _, n in parts):
    sys.exit("flash.sh does not list kodeos.bin: the release's layout changed")
img = bytearray(b"\xff" * 0x2000000)
for off, name in parts:
    b = open(f"{d}/{name}", "rb").read()
    img[int(off, 16):int(off, 16) + len(b)] = b
    print(f"  {off:>10}  {name}")
open(out, "wb").write(img)
