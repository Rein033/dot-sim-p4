#!/usr/bin/env bash
# Kode - Emu installer: a Kode Dot in your browser, on a real ESP32-P4 emulation.
#
# Linux: Debian 12/13, Ubuntu 22.04+, Fedora 40+ or Arch (a VM, a Proxmox LXC container, WSL2 or bare metal),
# as root. macOS: install-mac.sh. Windows: install-windows.ps1.
#
#   curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | sudo bash
#
# or from a clone:  sudo ./install.sh
#
# Then open http://localhost:8010/
#
# Options:
#   --listen ADDR   where the page listens (default 127.0.0.1; 0.0.0.0 to open it from other machines)
#   --port N        the page's port (default 8010)
#   --no-service    install only, start nothing (for Docker; run server/dotsim.py yourself)
#
# Run it again to update: finished steps are skipped, the app files are refreshed.
set -euo pipefail

REPO="${DOTSIM_REPO:-https://github.com/Rein033/dot-sim-p4.git}"
ROOT="${DOTSIM_ROOT:-/opt/dot-sim}"
KODE_EMU_TAG="v0.4.0"
ESP_EMU_VERSION="1.3.0"
KODEOS_VERSION="${DOTSIM_KODEOS:-latest}"   # or a version such as 0.1.5
C5_VERSION="v0.1.4"   # kodeOS 0.1.6 and its SDK want kode_c5 0.1.4 or later; 0.1.5 runs with it too
C5_URL="${DOTSIM_C5_URL:-https://github.com/Rein033/dot-sim-p4/releases/download/c5-${C5_VERSION}/kode_c5-${C5_VERSION}.tar.gz}"
C5_SHA256="68d95f51b45ea69286965cdb664b11fad790ef21376237b3b42759f70a8db8db"
ESP_EMU_INSTALLER="https://raw.githubusercontent.com/espressif/esp-emulator/main/install.sh"

LISTEN="127.0.0.1"
PORT="8010"
SERVICE=1
while [ $# -gt 0 ]; do
  case "$1" in
    --listen) LISTEN="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --no-service) SERVICE=0; shift ;;
    -h|--help) sed -n '2,20p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

step() { printf '\n\033[1;34m==>\033[0m \033[1m%s\033[0m\n' "$*"; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(id -u)" -eq 0 ] || die "run as root (sudo ./install.sh)"
[ "$(uname -s)" = "Linux" ] || die "this is the Linux installer: on a Mac use install-mac.sh, on Windows install-windows.ps1"
case "$(uname -m)" in x86_64|amd64|aarch64|arm64) ;; *) die "esp-emu runs on x86_64 and aarch64 only, not $(uname -m)" ;; esac

step "Packages"
if [ "${DOTSIM_SKIP_PACKAGES:-0}" = 1 ]; then
  echo "skipped (DOTSIM_SKIP_PACKAGES=1)"
elif command -v apt-get >/dev/null; then
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq --no-install-recommends \
    ca-certificates curl git unzip build-essential pkg-config \
    python3 python3-aiohttp bubblewrap util-linux procps mtools >/dev/null
elif command -v dnf >/dev/null; then
  dnf install -y -q ca-certificates curl git unzip gcc gcc-c++ make pkgconf-pkg-config \
    python3 python3-aiohttp bubblewrap util-linux procps-ng mtools shadow-utils >/dev/null
elif command -v pacman >/dev/null; then
  pacman -Syu --noconfirm --needed --quiet ca-certificates curl git unzip base-devel \
    python python-aiohttp bubblewrap util-linux procps-ng mtools >/dev/null
else
  die "no apt-get, dnf or pacman here: install git, curl, unzip, a C compiler, python3 with aiohttp, mtools and bubblewrap, then run this again with DOTSIM_SKIP_PACKAGES=1"
fi

id dotsim >/dev/null 2>&1 || useradd --system --home-dir "$ROOT" --shell /usr/sbin/nologin dotsim
mkdir -p "$ROOT"/{tools,fw,run,src}

# The source of this installer: the folder it runs from, or a fresh clone.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -n "$HERE" ] && [ -f "$HERE/server/dotsim.py" ]; then
  SRC="$HERE"
else
  step "Fetching Kode - Emu"
  if [ -d "$ROOT/src/dot-sim/.git" ]; then git -C "$ROOT/src/dot-sim" pull -q --ff-only
  else git clone -q --depth 1 "$REPO" "$ROOT/src/dot-sim"; fi
  SRC="$ROOT/src/dot-sim"
fi

step "Rust (to build kode-emu)"
export RUSTUP_HOME="$ROOT/rustup" CARGO_HOME="$ROOT/cargo"
if [ ! -x "$CARGO_HOME/bin/cargo" ]; then
  curl -fsSL https://sh.rustup.rs | sh -s -- -y -q --profile minimal --default-toolchain stable --no-modify-path >/dev/null
fi
export PATH="$CARGO_HOME/bin:$PATH"

step "kode-emu $KODE_EMU_TAG (Kode's emulator, GPL-3.0)"
if [ ! -d "$ROOT/kode-emu/.git" ]; then
  git clone -q --branch "$KODE_EMU_TAG" --depth 1 https://github.com/kodediy/kode-emu.git "$ROOT/kode-emu"
fi
# The page's fixes (patches/kode-emu-web.patch), on a clean web/ so an update applies the newest set.
git -C "$ROOT/kode-emu" checkout -q -- web
git -C "$ROOT/kode-emu" apply "$SRC/patches/kode-emu-web.patch"
if [ ! -x "$ROOT/kode-emu/target/release/kode-emu" ]; then
  echo "building (a few minutes the first time) ..."
  (cd "$ROOT/kode-emu" && cargo build --release -q)
fi

step "esp-emu $ESP_EMU_VERSION (Espressif's ESP32 emulator)"
if [ ! -x "$ROOT/tools/esp-emu-$ESP_EMU_VERSION/esp-emu" ]; then
  mkdir -p "$ROOT/tools/esp-emu-$ESP_EMU_VERSION"
  curl -fsSL "$ESP_EMU_INSTALLER" | sh -s -- --version "$ESP_EMU_VERSION" --bin-dir "$ROOT/tools/esp-emu-$ESP_EMU_VERSION" >/dev/null
fi
"$ROOT/tools/esp-emu-$ESP_EMU_VERSION/esp-emu" --version 2>/dev/null | tail -1

step "The C5's firmware (kode_slave_c5 $C5_VERSION, Apache-2.0)"
C5="$ROOT/tools/kode_c5-$C5_VERSION"
if [ ! -f "$C5/merged-binary.bin" ] || [ ! -f "$C5/kode_c5.elf" ]; then
  mkdir -p "$C5"
  curl -fsSL "$C5_URL" -o "$ROOT/src/c5.tar.gz"
  echo "$C5_SHA256  $ROOT/src/c5.tar.gz" | sha256sum -c --quiet - || die "the C5 firmware's checksum does not match"
  tar xzf "$ROOT/src/c5.tar.gz" -C "$C5" --strip-components=1
  rm -f "$ROOT/src/c5.tar.gz"
fi

if [ "$KODEOS_VERSION" = "latest" ]; then
  KODEOS_VERSION="$(curl -fsSL https://api.github.com/repos/kodediy/KodeOS/releases/latest \
    | python3 -c 'import json,sys; print(json.load(sys.stdin)["tag_name"].lstrip("v"))')" \
    || die "could not ask GitHub for kodeOS's latest release"
fi
step "kodeOS $KODEOS_VERSION (the official release, GPL-3.0)"
FW="$ROOT/fw/kodeos-$KODEOS_VERSION.bin"
if [ ! -f "$FW" ]; then
  T="$(mktemp -d)"
  base="https://github.com/kodediy/KodeOS/releases/download/v$KODEOS_VERSION"
  curl -fsSL "$base/kodeos-factory-v$KODEOS_VERSION.zip" -o "$T/f.zip"
  curl -fsSL "$base/SHA256SUMS.txt" -o "$T/SHA256SUMS.txt"
  want="$(grep " kodeos-factory-v$KODEOS_VERSION.zip" "$T/SHA256SUMS.txt" | cut -d' ' -f1)"
  [ -n "$want" ] || die "kodeOS $KODEOS_VERSION has no checksum for its factory zip"
  echo "$want  $T/f.zip" | sha256sum -c --quiet - || die "kodeOS's checksum does not match"
  unzip -q "$T/f.zip" -d "$T"
  # One 32 MB flash image, laid out as the release's own flash.sh writes it onto an erased chip.
  python3 -I "$SRC/tools/merge_kodeos.py" "$T/kodeos-factory-v$KODEOS_VERSION" "$FW.new"
  mv "$FW.new" "$FW"
  rm -rf "$T"
fi
ln -sfn "kodeos-$KODEOS_VERSION.bin" "$ROOT/fw/kodeos-merged.bin"
echo "$KODEOS_VERSION" > "$ROOT/fw/VERSION"

step "Kode - Emu"
rm -rf "$ROOT/app.new"; mkdir -p "$ROOT/app.new"
cp -r "$SRC/server" "$SRC/web" "$ROOT/app.new/"
rm -rf "$ROOT/app"; mv "$ROOT/app.new" "$ROOT/app"
if [ ! -f /etc/dot-sim.env ]; then
  cat > /etc/dot-sim.env <<EOF
# Kode - Emu settings (see the top of $ROOT/app/server/dotsim.py). Restart after a change:
#   systemctl restart dot-sim
DOTSIM_HOST=$LISTEN
DOTSIM_PORT=$PORT
DOTSIM_ROOT=$ROOT
DOTSIM_MAX=1
DOTSIM_IDLE_S=1800
DOTSIM_MAX_LIFE_S=0
DOTSIM_SANDBOX=auto
DOTSIM_WIFI=on
DOTSIM_C5=$C5
EOF
else
  sed -i -E "s|^DOTSIM_HOST=.*|DOTSIM_HOST=$LISTEN|; s|^DOTSIM_PORT=.*|DOTSIM_PORT=$PORT|" /etc/dot-sim.env
  if grep -q '^DOTSIM_C5=' /etc/dot-sim.env; then sed -i -E "s|^DOTSIM_C5=.*|DOTSIM_C5=$C5|" /etc/dot-sim.env
  else echo "DOTSIM_C5=$C5" >> /etc/dot-sim.env; fi
fi
chown -R dotsim:dotsim "$ROOT/run"

if [ "$SERVICE" -eq 0 ]; then
  echo; echo "Installed. Start it with:  sudo -u dotsim env \$(cat /etc/dot-sim.env | grep -v '^#' | xargs) python3 $ROOT/app/server/dotsim.py"
  exit 0
fi

if [ -d /run/systemd/system ]; then
  cat > /etc/systemd/system/dot-sim.service <<EOF
[Unit]
Description=Kode - Emu: a Kode Dot in your browser (kode-emu)
After=network-online.target
Wants=network-online.target

[Service]
User=dotsim
EnvironmentFile=/etc/dot-sim.env
Environment=PYTHONUNBUFFERED=1
ExecStart=/usr/bin/python3 $ROOT/app/server/dotsim.py
Restart=on-failure
KillMode=mixed

[Install]
WantedBy=multi-user.target
EOF
  systemctl daemon-reload
  systemctl enable -q dot-sim
  systemctl restart dot-sim
  sleep 2
  systemctl is-active -q dot-sim || { journalctl -u dot-sim -n 30 --no-pager; die "dot-sim did not start"; }
else
  echo "No systemd here: starting it in the background (log in $ROOT/run/dotsim.log)."
  pkill -u dotsim -f app/server/dotsim.py 2>/dev/null || true
  su -s /bin/sh dotsim -c "env \$(grep -v '^#' /etc/dot-sim.env | xargs) PYTHONUNBUFFERED=1 nohup python3 $ROOT/app/server/dotsim.py >> $ROOT/run/dotsim.log 2>&1 &"
  sleep 2
fi

host="localhost"; [ "$LISTEN" = "127.0.0.1" ] || host="$(ip -4 -o route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p')"
printf '\n\033[1;32mKode - Emu is running:\033[0m  http://%s:%s/\n' "$host" "$PORT"
[ "$LISTEN" = "127.0.0.1" ] && echo "(only from this machine; reinstall with --listen 0.0.0.0 to open it from your network)"
