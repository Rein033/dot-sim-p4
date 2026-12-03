#!/usr/bin/env bash
# Removes Kode - Emu: the service, /opt/dot-sim, /etc/dot-sim.env and the dotsim user.
# The packages install.sh added through apt stay.
set -euo pipefail
[ "$(id -u)" -eq 0 ] || { echo "run as root (sudo ./uninstall.sh)" >&2; exit 1; }
ROOT="${DOTSIM_ROOT:-/opt/dot-sim}"
if [ -d /run/systemd/system ] && [ -f /etc/systemd/system/dot-sim.service ]; then
  systemctl disable --now -q dot-sim || true
  rm -f /etc/systemd/system/dot-sim.service
  systemctl daemon-reload
fi
pkill -u dotsim 2>/dev/null || true
rm -rf "$ROOT" /etc/dot-sim.env
id dotsim >/dev/null 2>&1 && userdel dotsim
echo "Kode - Emu removed."
