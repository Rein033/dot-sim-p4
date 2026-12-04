# Kode - Emu

**Een Kode Dot in je browser, op een echte ESP32-P4-emulatie.** Installeer hem op Linux, macOS of Windows
en open `http://localhost:8010/`.

[English](README.md)

![Kode - Emu: links de Dot met kodeOS, rechts apps van apps.kode.diy](docs/screenshot.png)

Dit is geen nagemaakte webpagina. De Dot is [kode-emu](https://github.com/kodediy/kode-emu), Kode's eigen
open-source emulator: Espressif's esp-emu voert de ESP32-P4 en de C5-radio **instructie voor instructie** uit, met de
**officiële kodeOS-image, ongewijzigd**. Hij start, crasht en gedraagt zich dus als de echte: Kody, de instellingen,
wifi, Bluetooth en de apps.

Kode - Emu voegt eromheen toe:

- één commando dat alles installeert op **Linux, macOS of Windows**, met een dienst die vanzelf start;
- een pagina met de Dot, knoppen **Boot** en **Turn off**, en de **app-catalogus van apps.kode.diy**: zoeken en met
  één klik een app op de Dot zetten;
- **test-scenario's**: stappen (knoppen, tikken, console, batterij, beweging, SD, apps) die op de Dot worden
  afgespeeld, met een oordeel per stap en screenshots; zie [Test scenarios](README.md#test-scenarios);
- de **Maker-module** op de header: zie welke GPIO's je app hoog of laag zet, en zet zelf de pinnen die hij leest;
- de **Robotics-module**: apps op de Robotics SDK vinden hem zoals op het bord; zie motor A en B (-100 tot 100 %),
  de servo-hoek, de stappen van een stappenmotor, zet de sensorpinnen en laat de H-brug in storing vallen;
  zie [Modules](README.md#modules);
- je eigen `kode-sdk`-app: *⚙ Settings* → *Install app (.bin)* op de Dot.

> Een communityproject, gebouwd op Kode's eigen [kode-emu](https://github.com/kodediy/kode-emu).

## Wat je nodig hebt

| | |
| --- | --- |
| Linux | Debian 12/13, Ubuntu 22.04+, Fedora 40+ of Arch, op **x86_64** of **arm64** |
| macOS | Een Mac met **Apple-chip** (M1 of nieuwer), macOS 13 of nieuwer |
| Windows | Windows 10 (2004 of nieuwer) of 11, 64-bit; draait in WSL 2, dat het script voor je regelt |
| CPU | 2 cores of meer. Een draaiende Dot houdt ongeveer één core bezig |
| Geheugen | 1 GB vrij; een draaiende Dot gebruikt ongeveer 200 MB |
| Schijf | 4 GB vrij (Kode - Emu zelf is ongeveer 1,1 GB) |
| Internet | Tijdens het installeren, en voor de app-catalogus |

esp-emu, de emulator eronder, bestaat alleen voor Linux en Macs met Apple-chip. Daarom loopt Windows via WSL 2 en
heeft een Intel-Mac [Docker](#docker) of een VM nodig. De Dot draait op ongeveer **de halve snelheid** van een echte.

## Installeren

Elk script regelt alles (pakketten, Rust, kode-emu, esp-emu, de C5-firmware en de nieuwste kodeOS), start Kode - Emu
als dienst die na een herstart terugkomt, en opent **http://localhost:8010/**. Druk op **Boot the Dot**.

### Linux

```bash
curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | sudo bash
```

### macOS (Apple-chip)

In Terminal, als jezelf (geen `sudo`):

```bash
curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install-mac.sh | bash
```

Installeert Homebrew als je dat nog niet hebt (vraagt je Mac-wachtwoord), zet alles in `~/.kode-emu-web` en start bij
het inloggen. Verwijderen: `install-mac.sh --uninstall`.

### Windows

In PowerShell (niet als administrator):

```powershell
powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install-windows.ps1 | iex"
```

De eerste keer installeert Windows WSL en vraagt om een herstart, en Debian vraagt om een Linux-gebruikersnaam en
-wachtwoord: draai na elke stap hetzelfde commando opnieuw. Aan het eind opent de pagina en staat **Kode - Emu** in het
Startmenu; na een herstart start je hem daar.

### Vanaf een andere computer

De pagina luistert alleen op `localhost`. Installeer met `--listen 0.0.0.0` om hem vanaf een andere computer te
openen. Er is geen login: iedereen die de poort bereikt, krijgt je Dot. Houd hem op je eigen netwerk.

### Docker

Op Linux, of met Docker Desktop op Windows of een Mac (ook Intel):

```bash
git clone https://github.com/Rein033/dot-sim-p4.git
cd dot-sim-p4
docker compose up -d --build
```

Een VM (VirtualBox, UTM) of een Proxmox-LXC: zie de [Engelse README](README.md#other-ways-to-run-it).

## Gebruiken

- **Boot the Dot** start hem, **Turn off** zet hem uit. Hij gaat ook uit 30 minuten nadat de laatste pagina dicht is.
- Toetsenbord: pijltjes voor de d-pad, `T` voor de blauwe knop, `B` voor de rode.
- **Apps**: zoek in de catalogus en druk op **Install**. De Dot herstart en de app staat onder *Apps*.
- Wifi en Bluetooth werken, op een geëmuleerd netwerk **zonder internet**. Zet de tijd onder *Settings*.
- Er wordt niets bewaard: elke boot begint met een verse kodeOS.

Instellingen: zie de [tabel](README.md#settings). Bijwerken: draai hetzelfde installcommando opnieuw (haalt ook een
nieuwere kodeOS op als Kode die uitbrengt). Verwijderen: zie [Update and remove](README.md#update-and-remove).

## Licenties

Kode - Emu zelf is **GPL-3.0**. kode-emu en kodeOS (GPL-3.0), esp-emu en kode_slave_c5 (Apache-2.0) en Kody
(CC BY-SA 4.0) zijn van hun makers; zie [Credits](README.md#credits-and-licenses).
