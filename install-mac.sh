#!/usr/bin/env bash
# Kode - Emu installer for macOS: a Kode Dot in your browser, on a real ESP32-P4 emulation.
#
# On a Mac with Apple silicon (M1 or later), in Terminal, as yourself (no sudo):
#
#   curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install-mac.sh | bash
#
# or from a clone:  ./install-mac.sh
#
# It installs into ~/.kode-emu-web, starts with your login (a launchd agent) and opens http://localhost:8010/
#
# Options:
#   --listen ADDR   where the page listens (default 127.0.0.1; 0.0.0.0 to open it from other machines)
#   --port N        the page's port (default 8010)
#   --uninstall     stop it and remove ~/.kode-emu-web and the agent
#
# Run it again to update: finished steps are skipped, a newer kodeOS is fetched when Kode releases one.
set -euo pipefail

REPO="${DOTSIM_REPO:-https://github.com/Rein033/dot-sim-p4.git}"
ROOT="${DOTSIM_ROOT:-$HOME/.kode-emu-web}"
KODE_EMU_TAG="v0.4.0"
ESP_EMU_VERSION="1.3.0"
KODEOS_VERSION="${DOTSIM_KODEOS:-latest}"
C5_VERSION="v0.1.4"
C5_URL="${DOTSIM_C5_URL:-https://github.com/Rein033/dot-sim-p4/releases/download/c5-${C5_VERSION}/kode_c5-${C5_VERSION}.tar.gz}"
C5_SHA256="68d95f51b45ea69286965cdb664b11fad790ef21376237b3b42759f70a8db8db"
ESP_EMU_INSTALLER="https://raw.githubusercontent.com/espressif/esp-emulator/main/install.sh"
LABEL="com.github.rein033.kode-emu"
PLIST="$HOME/Library/LaunchAgents/$LABEL.plist"

LISTEN="127.0.0.1"
PORT="8010"
UNINSTALL=0
while [ $# -gt 0 ]; do
  case "$1" in
    --listen) LISTEN="$2"; shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --uninstall) UNINSTALL=1; shift ;;
    -h|--help) sed -n '2,18p' "$0"; exit 0 ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

step() { printf '\n\033[1;34m==>\033[0m \033[1m%s\033[0m\n' "$*"; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || die "this is the macOS installer: on Linux use install.sh, on Windows install-windows.ps1"
[ "$(id -u)" -ne 0 ] || die "run it as yourself, not with sudo"

if [ "$UNINSTALL" = 1 ]; then
  launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
  rm -f "$PLIST"
  rm -rf "$ROOT"
  echo "Kode - Emu removed (Homebrew and its packages stay)."
  exit 0
fi

[ "$(uname -m)" = "arm64" ] || die "esp-emu runs on Apple silicon Macs only (M1 or later). On an Intel Mac use Docker Desktop (see the README)."

step "Homebrew and packages"
if ! command -v brew >/dev/null && [ ! -x /opt/homebrew/bin/brew ]; then
  echo "Installing Homebrew (it asks for your Mac password) ..."
  /bin/bash -c "$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)" </dev/tty
fi
eval "$(/opt/homebrew/bin/brew shellenv)"
brew install --quiet git python@3.12 mtools >/dev/null
PY="$(brew --prefix python@3.12)/bin/python3.12"

mkdir -p "$ROOT"/{tools,fw,run,src}

# The source of this installer: the folder it runs from, or a fresh clone.
HERE="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")" 2>/dev/null && pwd || true)"
if [ -n "$HERE" ] && [ -f "$HERE/server/dotsim.py" ]; then
  SRC="$HERE"
else
  step "Fetching Kode - Emu"
  if [ -d "$ROOT/src/kode-emu-web/.git" ]; then git -C "$ROOT/src/kode-emu-web" pull -q --ff-only
  else git clone -q --depth 1 "$REPO" "$ROOT/src/kode-emu-web"; fi
  SRC="$ROOT/src/kode-emu-web"
fi

step "Python (aiohttp, in its own folder)"
[ -x "$ROOT/venv/bin/python" ] || "$PY" -m venv "$ROOT/venv"
"$ROOT/venv/bin/pip" install -q --upgrade aiohttp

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
  echo "$C5_SHA256  $ROOT/src/c5.tar.gz" | shasum -a 256 -c --status - || die "the C5 firmware's checksum does not match"
  tar xzf "$ROOT/src/c5.tar.gz" -C "$C5" --strip-components=1
  rm -f "$ROOT/src/c5.tar.gz"
fi

if [ "$KODEOS_VERSION" = "latest" ]; then
  KODEOS_VERSION="$(curl -fsSL https://api.github.com/repos/kodediy/KodeOS/releases/latest \
    | "$PY" -c 'import json,sys; print(json.load(sys.stdin)["tag_name"].lstrip("v"))')" \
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
  echo "$want  $T/f.zip" | shasum -a 256 -c --status - || die "kodeOS's checksum does not match"
  unzip -q "$T/f.zip" -d "$T"
  "$PY" -I "$SRC/tools/merge_kodeos.py" "$T/kodeos-factory-v$KODEOS_VERSION" "$FW.new"
  mv "$FW.new" "$FW"
  rm -rf "$T"
fi
ln -sfn "kodeos-$KODEOS_VERSION.bin" "$ROOT/fw/kodeos-merged.bin"
echo "$KODEOS_VERSION" > "$ROOT/fw/VERSION"

step "Kode - Emu"
rm -rf "$ROOT/app.new"; mkdir -p "$ROOT/app.new"
cp -R "$SRC/server" "$SRC/web" "$ROOT/app.new/"
rm -rf "$ROOT/app"; mv "$ROOT/app.new" "$ROOT/app"
ENVF="$ROOT/kode-emu.env"
if [ ! -f "$ENVF" ]; then
  cat > "$ENVF" <<EOF
# Kode - Emu settings (see the top of $ROOT/app/server/dotsim.py). After a change:
#   launchctl kickstart -k gui/\$(id -u)/$LABEL
DOTSIM_HOST=$LISTEN
DOTSIM_PORT=$PORT
DOTSIM_ROOT=$ROOT
DOTSIM_MAX=1
DOTSIM_IDLE_S=1800
DOTSIM_MAX_LIFE_S=0
DOTSIM_SANDBOX=off
DOTSIM_WIFI=on
DOTSIM_C5=$C5
EOF
else
  sed -i '' -E "s|^DOTSIM_HOST=.*|DOTSIM_HOST=$LISTEN|; s|^DOTSIM_PORT=.*|DOTSIM_PORT=$PORT|; s|^DOTSIM_C5=.*|DOTSIM_C5=$C5|" "$ENVF"
fi

mkdir -p "$(dirname "$PLIST")"
cat > "$PLIST" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>$LABEL</string>
  <key>ProgramArguments</key>
  <array>
    <string>/bin/sh</string><string>-c</string>
    <string>set -a; . "$ENVF"; exec "$ROOT/venv/bin/python" "$ROOT/app/server/dotsim.py"</string>
  </array>
  <key>EnvironmentVariables</key>
  <dict>
    <key>PATH</key><string>/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin</string>
    <key>PYTHONUNBUFFERED</key><string>1</string>
  </dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$ROOT/run/kode-emu.log</string>
  <key>StandardErrorPath</key><string>$ROOT/run/kode-emu.log</string>
</dict>
</plist>
EOF
launchctl bootout "gui/$(id -u)/$LABEL" 2>/dev/null || true
launchctl bootstrap "gui/$(id -u)" "$PLIST"

URL="http://localhost:$PORT/"
for _ in $(seq 1 20); do curl -fs -o /dev/null "$URL" && break; sleep 1; done
curl -fs -o /dev/null "$URL" || { tail -20 "$ROOT/run/kode-emu.log"; die "Kode - Emu did not start"; }
printf '\n\033[1;32mKode - Emu is running:\033[0m  %s\n' "$URL"
echo "It starts by itself when you log in. Log: $ROOT/run/kode-emu.log"
open "$URL" 2>/dev/null || true
