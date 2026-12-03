# Kode - Emu

**A Kode Dot in your browser, on a real ESP32-P4 emulation.** Run it on your own Linux machine, VM or container
and open `http://localhost:8010/`.

[Nederlands](README.nl.md)

![Kode - Emu: the Dot running kodeOS on the left, apps from apps.kode.diy on the right](docs/screenshot.png)

This is not a web mock-up. The Dot is [kode-emu](https://github.com/kodediy/kode-emu), Kode's own open-source
emulator, where Espressif's esp-emu runs the ESP32-P4 and the C5 radio **instruction by instruction**. On it runs the
**official kodeOS image, unchanged**. So it boots, crashes and behaves like the real thing: Kody, the settings,
Wi-Fi, Bluetooth and the apps.

Kode - Emu adds the part around it:

- one command to install everything on Debian or Ubuntu, with a service that starts on boot;
- a page with the Dot, a **Boot** and **Turn off** button, and the **app catalogue of apps.kode.diy**: search it and
  install an app on the Dot in one click;
- your own `kode-sdk` app: *⚙ Settings* → *Install app (.bin)* on the Dot.

> A community project, built on Kode's own [kode-emu](https://github.com/kodediy/kode-emu). The name Kode - Emu is used
> with Kode's permission. See [Credits](#credits-and-licenses).

## What you need

| | |
| --- | --- |
| System | Linux on **x86_64** or **aarch64** (esp-emu has no other builds): Debian 12/13 or Ubuntu 22.04+ |
| CPU | 2 cores or more. One running Dot keeps about one core busy |
| Memory | 1 GB is enough; a running Dot takes about 200 MB |
| Disk | 4 GB free (Kode - Emu itself is about 1.1 GB, most of it the Rust toolchain that builds kode-emu) |
| Internet | During the install, and for the app catalogue |
| Time | A few minutes for the first install (about 1 minute on 4 fast cores) |

The emulated Dot runs at about **half the speed** of a real one: every instruction is emulated.

## Install

On a Debian or Ubuntu machine (a VM, a container or bare metal), as a user with `sudo`:

```bash
sudo apt-get install -y curl
curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | sudo bash
```

Or from a clone:

```bash
git clone https://github.com/Rein033/dot-sim-p4.git
cd dot-sim-p4
sudo ./install.sh
```

When it is done it prints the address. Open **http://localhost:8010/** in a browser on that machine and press
**Boot the Dot**. It is up in a few seconds; kodeOS needs about 20 more to show Kody.

The page only listens on `localhost`. To open it from another computer (for example the one your VM runs on),
install with `--listen 0.0.0.0`:

```bash
sudo ./install.sh --listen 0.0.0.0
```

There is no login: anyone who reaches the port gets your Dot. Keep it on your own network.

## No Linux machine yet?

Pick one of these. Each ends with the [install](#install) above.

### A virtual machine (Windows, macOS or Linux)

1. Download Debian:
   - Intel or AMD PC, or Intel Mac: [debian-12 netinst amd64](https://www.debian.org/distrib/netinst)
   - Apple Silicon Mac (M1 and later): the **arm64** netinst from the same page
2. Make a VM with **2 CPUs, 2 GB memory and a 20 GB disk**:
   - Windows or Linux: [VirtualBox](https://www.virtualbox.org/) → *New* → pick the ISO
   - macOS: [UTM](https://mac.getutm.app/) → *Create a New Virtual Machine* → *Virtualize* → *Linux* → pick the ISO
3. Install Debian with the defaults. At *Software selection* leave the desktop off and tick **SSH server**.
4. Log in, become root with `su -`, and run the install with `--listen 0.0.0.0`:
   ```bash
   apt-get install -y curl
   curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | bash -s -- --listen 0.0.0.0
   ```
5. Open the address it prints (`http://<the VM's IP>:8010/`) in the browser on your own computer.
   - VirtualBox with the default *NAT* network: add a port forward instead (VM *Settings* → *Network* → *Advanced* →
     *Port Forwarding*: host port 8010 → guest port 8010) and open http://localhost:8010/.
   - Or set the network to *Bridged Adapter* and use the VM's IP (`ip -4 addr`).

### Windows: WSL2

In PowerShell as administrator:

```powershell
wsl --install -d Debian
```

Restart if it asks, open **Debian** from the Start menu, make a user, and run the [install](#install). WSL2 forwards
`localhost`, so http://localhost:8010/ works in your Windows browser. Without systemd in WSL the installer starts
Kode - Emu in the background; run the installer again after a reboot of WSL to start it again.

### Proxmox: an LXC container

On the Proxmox host (change the ID, storage and bridge to yours):

```bash
pveam update && pveam download local debian-12-standard_12.12-1_amd64.tar.zst
pct create 150 local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst \
  --hostname dot-sim --cores 2 --memory 2048 --rootfs local-lvm:12 \
  --net0 name=eth0,bridge=vmbr0,ip=dhcp --unprivileged 1 --features nesting=1
pct start 150
pct exec 150 -- bash -c "apt-get update && apt-get install -y curl && \
  curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | bash -s -- --listen 0.0.0.0"
```

`nesting=1` lets each Dot run in its own sandbox (bubblewrap). Then open `http://<the container's IP>:8010/`.

### Docker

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

## Settings

`/etc/dot-sim.env`, then `sudo systemctl restart dot-sim`:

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

```bash
cd dot-sim-p4 && git pull && sudo ./install.sh     # update; also fetches a newer kodeOS when Kode releases one
sudo ./uninstall.sh                                 # remove the service, /opt/dot-sim and the dotsim user
```

The log: `journalctl -u dot-sim -f`. A Dot's own log, while it runs: `/opt/dot-sim/run/<id>/run.log`.

## How it works

```
browser ──► dotsim.py (:8010) ──► kode-emu run (127.0.0.1:91xx, in bubblewrap)
             │  the page            ├── esp-emu: ESP32-P4 running the latest kodeOS
             │  /s/<id>/ proxy      └── esp-emu: ESP32-C5 running kode_slave_c5 (Wi-Fi, Bluetooth)
             └─ apps.kode.diy ──► the .bin ──► kode-emu's mailbox ──► kodeOS adopts the app
```

`install.sh` puts everything in `/opt/dot-sim`:

| | Where it comes from |
| --- | --- |
| `kode-emu/` | [kodediy/kode-emu](https://github.com/kodediy/kode-emu) v0.4.0, built with Rust, plus [two small fixes to its page](patches/kode-emu-web.patch): *Install app* uses the mailbox instead of the console (which loses long lines in the emulator), and the console keeps its height in the *Settings* panel |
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
  (see [A virtual machine](#a-virtual-machine-windows-macos-or-linux)).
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

"Kode", "Kode Dot", "kodeOS" and "Kody" are trademarks of Kode. The name Kode - Emu is used with Kode's permission;
see Kode's [trademark policy](https://github.com/kodediy/.github/blob/main/TRADEMARKS.md).
