# Kode - Emu

**A Kode Dot in your browser, on a real ESP32-P4 emulation.** Install it on Linux, macOS or Windows
and open `http://localhost:8010/`.

[Nederlands](README.nl.md)

![Kode - Emu: the Dot running kodeOS on the left, apps from apps.kode.diy on the right](docs/screenshot.png)

This is not a web mock-up. The Dot is [kode-emu](https://github.com/kodediy/kode-emu), Kode's own open-source
emulator, where Espressif's esp-emu runs the ESP32-P4 and the C5 radio **instruction by instruction**. On it runs the
**official kodeOS image, unchanged**. So it boots, crashes and behaves like the real thing: Kody, the settings,
Wi-Fi, Bluetooth and the apps.

Kode - Emu adds the part around it:

- one command to install everything on **Linux, macOS or Windows**, with a service that starts by itself;
- a page with the Dot, a **Boot** and **Turn off** button, and the **app catalogue of apps.kode.diy**: search it and
  install an app on the Dot in one click;
- **test scenarios**: steps played on the Dot with a verdict per step and screenshots;
- the **Maker** and **Robotics modules** on the header: see the levels your app puts on its GPIOs and set the ones it
  reads, or watch the motors, the servo and a stepper that the Robotics SDK drives;
- your own `kode-sdk` app: *⚙ Settings* → *Install app (.bin)* on the Dot.

> A community project, built on Kode's own [kode-emu](https://github.com/kodediy/kode-emu).

## What you need

| | |
| --- | --- |
| Linux | Debian 12/13, Ubuntu 22.04+, Fedora 40+ or Arch, on **x86_64** or **arm64** |
| macOS | A Mac with **Apple silicon** (M1 or later), macOS 13 or later |
| Windows | Windows 10 (2004 or later) or 11, 64-bit; it runs in WSL 2, set up for you |
| CPU | 2 cores or more. One running Dot keeps about one core busy |
| Memory | 1 GB free; a running Dot takes about 200 MB |
| Disk | 4 GB free (Kode - Emu itself is about 1.1 GB, most of it the Rust toolchain that builds kode-emu) |
| Internet | During the install, and for the app catalogue |
| Time | A few minutes for the first install |

esp-emu, the ESP32 emulator underneath, is published for Linux (x86_64, arm64) and Apple-silicon Macs only. That is
why Windows goes through WSL 2, and why an Intel Mac needs [Docker](#docker) or a [VM](#a-virtual-machine).

The emulated Dot runs at about **half the speed** of a real one: every instruction is emulated.

## Install

Each installer does everything: the packages, Rust, kode-emu, esp-emu, the C5's firmware and the latest kodeOS. It
starts Kode - Emu as a service that comes back after a restart, and opens **http://localhost:8010/**. Press
**Boot the Dot**: it is up in a few seconds, and kodeOS needs about 20 more to show Kody.

### Linux

```bash
curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | sudo bash
```

No `curl` yet? `sudo apt-get install -y curl` (Debian, Ubuntu) or `sudo dnf install -y curl` (Fedora) first.

### macOS (Apple silicon)

In Terminal, as yourself (no `sudo`):

```bash
curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install-mac.sh | bash
```

It installs Homebrew if you do not have it (that asks for your Mac's password), puts everything in
`~/.kode-emu-web` and starts with your login. Remove it with `install-mac.sh --uninstall`.

### Windows

In PowerShell (not as administrator):

```powershell
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install-windows.ps1 | iex"
```

The first time, Windows installs WSL and asks to restart, and Debian asks for a Linux user name and password: run the
same command again after each, and it carries on. At the end it opens the page and adds **Kode - Emu** to the Start
menu; after a restart, open it from there.

### From a clone

```bash
git clone https://github.com/Rein033/dot-sim-p4.git
cd dot-sim-p4
sudo ./install.sh        # Linux;  ./install-mac.sh on a Mac
```

### Open it from another computer

The page only listens on `localhost`. To open it from another computer, install with `--listen 0.0.0.0`
(`sudo ./install.sh --listen 0.0.0.0`, or `./install-mac.sh --listen 0.0.0.0`). There is no login: anyone who reaches
the port gets your Dot, so keep it on your own network.

## Other ways to run it

### A virtual machine

For an Intel Mac, or to keep it apart from your own system:

1. Download Debian: the [netinst](https://www.debian.org/distrib/netinst) image, **amd64** for a PC or an Intel Mac,
   **arm64** for an Apple-silicon Mac.
2. Make a VM with **2 CPUs, 2 GB memory and a 20 GB disk**:
   - Windows or Linux: [VirtualBox](https://www.virtualbox.org/) → *New* → pick the ISO
   - macOS: [UTM](https://mac.getutm.app/) → *Create a New Virtual Machine* → *Virtualize* → *Linux* → pick the ISO
3. Install Debian with the defaults. At *Software selection* leave the desktop off and tick **SSH server**.
4. Log in, become root with `su -`, and install with `--listen 0.0.0.0`:
   ```bash
   apt-get install -y curl
   curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | bash -s -- --listen 0.0.0.0
   ```
5. Open the address it prints (`http://<the VM's IP>:8010/`) in the browser on your own computer.
   - VirtualBox with the default *NAT* network: add a port forward instead (VM *Settings* → *Network* → *Advanced* →
     *Port Forwarding*: host port 8010 → guest port 8010) and open http://localhost:8010/.
   - Or set the network to *Bridged Adapter* and use the VM's IP (`ip -4 addr`).

### Proxmox: an LXC container

On the Proxmox host (change the ID, storage and bridge to yours):

```bash
pveam update && pveam download local debian-12-standard_12.12-1_amd64.tar.zst
pct create 150 local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst \
  --hostname kode-emu --cores 2 --memory 2048 --rootfs local-lvm:12 \
  --net0 name=eth0,bridge=vmbr0,ip=dhcp --unprivileged 1 --features nesting=1
pct start 150
pct exec 150 -- bash -c "apt-get update && apt-get install -y curl && \
  curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | bash -s -- --listen 0.0.0.0"
```

`nesting=1` lets each Dot run in its own sandbox (bubblewrap). Then open `http://<the container's IP>:8010/`.

### Docker

On Linux, or with Docker Desktop on Windows or a Mac (Intel Macs included):

```bash
git clone https://github.com/Rein033/dot-sim-p4.git
cd dot-sim-p4
docker compose up -d --build
```

The first build takes a while (it compiles kode-emu). Then open http://localhost:8010/. Inside Docker the container
is the sandbox, so bubblewrap is off.

## Using it

- **Boot the Dot** starts it; **Turn off** stops it. It also turns off 30 minutes after the last page closed.
- Touch the screen and press the buttons on the Dot, or use the keyboard: the arrow keys for the d-pad, `T` for the
  blue button (top) and `B` for the red one (back).
- **Apps**: search the catalogue of apps.kode.diy and press **Install**. The Dot resets and the app is under *Apps*.
  One install at a time: the buttons wait until kodeOS has taken the app in. Apps marked *Firmware* would replace
  kodeOS and cannot be installed here.
- **Your own app**: build it with the [kode-app-template](https://github.com/kodediy/kode-app-template), then on the
  Dot open *⚙ Settings* → *Install app (.bin)* and pick `build/<name>.bin`.
- *⚙ Settings* also has the battery, USB, the microSD card, motion and kodeOS's console.
- The Dot has Wi-Fi and Bluetooth, on an emulated network **without internet**. Set the time under *Settings*.
- Nothing is kept: every boot starts from a fresh kodeOS.

There is one Dot: open the page on another device and you see the same Dot.

## Test scenarios

The **Scenarios** tab plays a list of steps on the running Dot and checks each one, with screenshots. It comes with
seven scenarios (boot check, every button, low battery, motion, the console, installing an app, the SD card) and takes
your own as JSON. The format is that of `kode-emu review`, so a scenario works in both, with a few more steps for what
the page can do to a Dot:

```json
{
  "name": "My app starts",
  "forbid": ["E \\(\\d+\\) myapp"],
  "steps": [
    {"install": "level"},
    {"expect_console": "adopted from the mailbox", "timeout_s": 60},
    {"button": "top", "hold_ms": 120},
    {"expect_screen_change": true, "timeout_s": 4},
    {"tap": [205, 250]},
    {"wait": 2},
    {"screenshot": "after-tap"}
  ]
}
```

| Step | What it does |
| --- | --- |
| `{"button": "top", "hold_ms": 150}` | `top`, `bottom`, `up`, `down`, `left`, `right`; `"buttons": [...]` presses several at once |
| `{"tap": [x, y]}`, `{"swipe": [x0, y0, x1, y1], "ms": 300}` | On the 410×502 screen |
| `{"console": "boot_info"}` | A line to kodeOS's console |
| `{"expect_console": "regex", "timeout_s": 30}` | A console line since the last action matches |
| `{"expect_screen_change": true, "timeout_s": 5}` | The screen changed since the last action |
| `{"screenshot": "name"}` | Saved with the run, shown in the tab |
| `{"wait": 2}` | Seconds on the Dot's own clock |
| `{"battery": 4, "usb": false}` | The cell's charge and the cable |
| `{"pose": {"pitch": 45, "roll": 0, "heading": 90, "magnet": 20}}`, `{"shake": true}` | The IMU and the compass |
| `{"sd": false}` | The microSD out or in (kode-emu restarts the Dot to change it) |
| `{"power_cycle": true}` | Off and on: both chips, a cold boot |
| `{"reset": true}` | The board's reset (BOT+LEFT): the P4 only |
| `{"install": "level"}` | An app from apps.kode.diy, by slug or id |

A run fails at the first step that fails, on a crash in the console (a panic, an abort, a failed assert, a watchdog),
or on a line that matches one of `forbid`. Times are the Dot's own, which runs at about half speed, so a scenario
means the same on a fast and a slow machine.

Known in kode-emu 0.4.0: after `reset` (or the page's Reset, or BOT+LEFT) the C5 does not come back, so Wi-Fi and
Bluetooth stay down until a `power_cycle`.

The same through the API, for scripts: `GET /p4/api/scenarios` lists the presets, `POST /p4/api/scenario/<dot>`
with the JSON starts a run, `GET /p4/api/scenario/<dot>/<run>` answers its steps and verdict, and
`GET /p4/api/scenario/<dot>/<run>/shot/<name>.png` a screenshot. `<dot>` is what `POST /p4/api/start` answers.

## Modules

The **Modules** tab plugs a module into the Dot's top header. Two are emulated, one at a time: Maker and Robotics.

### Maker

The header's 14 GPIOs on sockets, with no chip of its own.

- Each socket's light shows the level the app puts on its GPIO: `kode_pin_write(12, true)` lights IO12.
- Tap a socket to hold its GPIO high or low (and once more to let it go), as a button or a switch wired to it would:
  `kode_pin_read(8)` reads what you set on IO8.
- In kode-sdk v0.1.6 a pin is named by its GPIO, 8 to 21, as printed on the case (the docs of v0.1.5 still count
  1 to 14).

### Robotics

What [the Robotics SDK](https://docs.kode.diy/modules/robotics) finds and drives, upright (the chip on the screen
side), so an app built on it runs unchanged: `robotics_begin()` logs `Robotics on J3, upright`.

- **Found as on the board**: the module's pull-ups on GPIO8, GPIO9 (I2C) and GPIO12 (nFAULT), the bridge's inputs low.
- **Motors A and B**: read from the AT8833's inputs (A on GPIO20/21, B on GPIO13/14, nSLEEP on GPIO19). The 20 kHz
  PWM is summed every 100 ms of the Dot's time into a duty, -100 to 100 %, slow and fast decay alike.
- **Servo**: its pulse on GPIO11, as an angle (500 to 2500 µs is 0 to 180°).
- **Stepper**: the half steps on both bridges, counted with their direction, and the steps a second. An app starts
  one with `robotics_stepper_begin()` first.
- **Sensors**: GPIO15 to GPIO18, held high or low by a tap, as on Maker.
- **Trip a fault**: nFAULT low for 300 ms, as when the AT8833 overheats; the SDK latches it (`fault: hot`) until
  `robotics_fault_clear()`.
- Not emulated: devices on the I2C port, analog levels on the sensor pins, the module turned round.

Tested with the SDK's own examples (`console_actions`, `stepper`) and the catalogue's
[Motors](https://apps.kode.diy/app/7f62f1c8-d0c3-47ff-86db-dc395dddf3ec) app, which finds the module.

### In scenarios

```text
{"module": "maker"}                                  plug in "maker" or "robotics"; null pulls it out
{"set_pin": 8, "level": true}                        hold a pin (Robotics: 15 to 18); null lets it go
{"expect_pin": 12, "level": true, "timeout_s": 3}
{"expect_motor": "a", "duty": 60, "tolerance": 5}    Robotics: motor A or B at that duty
{"expect_servo": 90, "tolerance": 3}                 Robotics: the servo at that angle
{"expect_steps": 50, "timeout_s": 10}                Robotics: at least 50 half steps (-50: backwards)
{"fault": true}                                      Robotics: the bridge trips
```

esp-emu takes a device's pins at the chip's reset, so a module plugged in while the Dot runs is live from the next
app start (an app is a firmware of its own, so starting one resets the chip) or the next power cycle. Plug the module
in before you install or start the app. An app comes up a few seconds after that first reset, so wait for one of its
own lines (`expect_console`) before you type at its console.

How: Kode - Emu registers as one more device on esp-emu's co-simulation bus (`--cosim-tcp`, the bus kode-emu's own
board of chips is on), claims GPIO 8 to 21 to watch and to drive, and holds every pin at what the module puts there
(low, or Robotics' pull-ups) until you or the app say otherwise ([server/cosim.py](server/cosim.py),
[server/modules.py](server/modules.py)). Mesh, Camera and F*CK are not emulated yet: they need models of their chips.

## Settings

Linux and Windows (inside Debian): `/etc/dot-sim.env`, then `sudo systemctl restart dot-sim`.
macOS: `~/.kode-emu-web/kode-emu.env`, then `launchctl kickstart -k gui/$(id -u)/com.github.rein033.kode-emu`.

| Setting | Default | |
| --- | --- | --- |
| `DOTSIM_HOST` | `127.0.0.1` | `0.0.0.0` to open the page to your network |
| `DOTSIM_PORT` | `8010` | |
| `DOTSIM_MAX` | `1` | Dots at once. With 1 everyone gets the same Dot; more is one Dot per visitor |
| `DOTSIM_IDLE_S` | `1800` | A Dot turns off this many seconds after its last page closed |
| `DOTSIM_MAX_LIFE_S` | `0` | And after this many seconds at the latest (0: never) |
| `DOTSIM_WIFI` | `on` | `off` leaves the C5 out: no Wi-Fi or Bluetooth, a little faster |
| `DOTSIM_SANDBOX` | `auto` | Each Dot in bubblewrap when it works (`on`, `off`) |

## Update and remove

To update, run the same install command again: finished steps are skipped, the page is refreshed and a newer kodeOS
is fetched when Kode releases one.

| | Remove | Log |
| --- | --- | --- |
| Linux | `sudo ./uninstall.sh` (from a clone) | `journalctl -u dot-sim -f` |
| macOS | `./install-mac.sh --uninstall` | `~/.kode-emu-web/run/kode-emu.log` |
| Windows | `wsl --unregister Debian` removes Debian with everything in it; delete *Kode - Emu* from the Start menu | `wsl -d Debian -u root -- journalctl -u dot-sim -f` |

A Dot's own log, while it runs: `run/<id>/run.log` in the install folder.

## How it works

```
browser ──► dotsim.py (:8010) ──► kode-emu run (127.0.0.1:91xx, in bubblewrap)
             │  the page            ├── esp-emu: ESP32-P4 running the latest kodeOS
             │  /s/<id>/ proxy      └── esp-emu: ESP32-C5 running kode_slave_c5 (Wi-Fi, Bluetooth)
             └─ apps.kode.diy ──► the .bin ──► kode-emu's mailbox ──► kodeOS adopts the app
```

The installers put everything in one folder (`/opt/dot-sim` on Linux, `~/.kode-emu-web` on a Mac):

| | Where it comes from |
| --- | --- |
| `kode-emu/` | [kodediy/kode-emu](https://github.com/kodediy/kode-emu) v0.4.0, built with Rust, plus [small fixes to its page](patches/kode-emu-web.patch): *Install app* uses the mailbox instead of the console (which loses long lines in the emulator), the console keeps its height in the *Settings* panel, and the Dot stays scaled to the window on narrow screens |
| `tools/esp-emu-1.3.0/` | Espressif's [esp-emulator](https://github.com/espressif/esp-emulator) installer |
| `tools/kode_c5-v0.1.4/` | The C5's firmware, [kodediy/kode_slave_c5](https://github.com/kodediy/kode_slave_c5) v0.1.4, prebuilt in this repository's [release](https://github.com/Rein033/dot-sim-p4/releases/tag/c5-v0.1.4) so you need no ESP-IDF |
| `fw/kodeos-<version>.bin` | The latest official [kodeOS release](https://github.com/kodediy/KodeOS/releases) (checksum checked), laid out as one 32 MB flash the way its own `flash.sh` writes it. Pin one with `sudo DOTSIM_KODEOS=0.1.5 ./install.sh` |
| `app/` | This repository's `server/` and `web/` |

## Troubleshooting

- **The page loads but the Dot never boots**: `journalctl -u dot-sim -n 50` shows the last lines of the Dot's log
  when it stops.
- **`bwrap: ... Operation not permitted`** in a container: turn on nesting (Proxmox `--features nesting=1`), or set
  `DOTSIM_SANDBOX=off`.
- **Cannot reach it from another computer**: install with `--listen 0.0.0.0`, and check the VM's network
  (see [A virtual machine](#a-virtual-machine)).
- **Arch in an unprivileged LXC container: `Landlock is not supported`**: pacman's own sandbox; add `DisableSandbox`
  under `[options]` in `/etc/pacman.conf`.
- **Windows: the page does not open after a restart**: start *Kode - Emu* from the Start menu; it wakes WSL.
- **Mac: `esp-emu runs on Apple silicon Macs only`**: on an Intel Mac use [Docker](#docker) or a [VM](#a-virtual-machine).
- **The app catalogue says it cannot reach apps.kode.diy**: the machine needs internet (HTTPS to `api.kode.diy` and
  `cdn.kode.diy`).

## Credits and licenses

Kode - Emu's own code (`server/`, `web/`, the scripts) is **GPL-3.0** ([LICENSE](LICENSE)). What it uses:

- **kode-emu** and **kodeOS** by Kode, GPL-3.0. Downloaded from their repositories at install time.
- **esp-emu** by Espressif, Apache-2.0. Downloaded with Espressif's installer.
- **kode_slave_c5** by Kode, Apache-2.0. Prebuilt binary in this repository's release, with its LICENSE and NOTICE.
- **Kody**, Kode's character: the animations in `web/kody/` come from kodeOS and are used under
  **CC BY-SA 4.0**. Kody is © Kode.
- The app catalogue comes from the public API of [apps.kode.diy](https://apps.kode.diy); each app belongs to its
  author.
- Lottie (lottie-web, MIT) and the Outfit font (OFL) are loaded from cdnjs and Google Fonts.

"Kode", "Kode Dot", "kodeOS" and "Kody" are trademarks of Kode.
See Kode's [trademark policy](https://github.com/kodediy/.github/blob/main/TRADEMARKS.md).
