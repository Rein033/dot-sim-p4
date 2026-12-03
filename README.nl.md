# Kode - Emu

**Een Kode Dot in je browser, op een echte ESP32-P4-emulatie.** Draai hem op je eigen Linux-machine, VM of
container en open `http://localhost:8010/`.

[English](README.md)

![Kode - Emu: links de Dot met kodeOS, rechts apps van apps.kode.diy](docs/screenshot.png)

Dit is geen nagemaakte webpagina. De Dot is [kode-emu](https://github.com/kodediy/kode-emu), Kode's eigen
open-source emulator: Espressif's esp-emu voert de ESP32-P4 en de C5-radio **instructie voor instructie** uit, met de
**officiële kodeOS-image, ongewijzigd**. Hij start, crasht en gedraagt zich dus als de echte: Kody, de instellingen,
wifi, Bluetooth en de apps.

Kode - Emu voegt eromheen toe:

- één commando dat alles installeert op Debian of Ubuntu, met een dienst die bij het opstarten meestart;
- een pagina met de Dot, knoppen **Boot** en **Turn off**, en de **app-catalogus van apps.kode.diy**: zoeken en met
  één klik een app op de Dot zetten;
- je eigen `kode-sdk`-app: *⚙ Settings* → *Install app (.bin)* op de Dot.

> Een communityproject, gebouwd op Kode's eigen [kode-emu](https://github.com/kodediy/kode-emu). De naam Kode - Emu
> wordt gebruikt met toestemming van Kode.

## Wat je nodig hebt

| | |
| --- | --- |
| Systeem | Linux op **x86_64** of **aarch64**: Debian 12/13 of Ubuntu 22.04+ |
| CPU | 2 cores of meer. Een draaiende Dot houdt ongeveer één core bezig |
| Geheugen | 1 GB is genoeg; een draaiende Dot gebruikt ongeveer 200 MB |
| Schijf | 4 GB vrij (Kode - Emu zelf is ongeveer 1,1 GB) |
| Internet | Tijdens het installeren, en voor de app-catalogus |
| Tijd | Een paar minuten voor de eerste installatie |

De Dot draait op ongeveer **de halve snelheid** van een echte: elke instructie wordt geëmuleerd.

## Installeren

Op een Debian- of Ubuntu-machine, als gebruiker met `sudo`:

```bash
sudo apt-get install -y curl
curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | sudo bash
```

Of vanuit een kloon:

```bash
git clone https://github.com/Rein033/dot-sim-p4.git
cd dot-sim-p4
sudo ./install.sh
```

Daarna: open **http://localhost:8010/** en druk op **Boot the Dot**.

De pagina luistert alleen op `localhost`. Wil je hem vanaf een andere computer openen (bijvoorbeeld de computer
waarop je VM draait), installeer dan met `--listen 0.0.0.0`:

```bash
sudo ./install.sh --listen 0.0.0.0
```

Er is geen login: iedereen die de poort bereikt, krijgt je Dot. Houd hem op je eigen netwerk.

## Nog geen Linux-machine?

### Een virtuele machine (Windows, macOS of Linux)

1. Download Debian: [netinst](https://www.debian.org/distrib/netinst), **amd64** voor een pc of Intel-Mac,
   **arm64** voor een Mac met Apple-chip (M1 en nieuwer).
2. Maak een VM met **2 CPU's, 2 GB geheugen en 20 GB schijf**: [VirtualBox](https://www.virtualbox.org/) op Windows
   en Linux, [UTM](https://mac.getutm.app/) op macOS (*Virtualize* → *Linux*).
3. Installeer Debian met de standaardkeuzes. Bij *Software selection*: geen desktop, wel **SSH server**.
4. Log in, word root met `su -` en installeer:
   ```bash
   apt-get install -y curl
   curl -fsSL https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh | bash -s -- --listen 0.0.0.0
   ```
5. Open het adres dat hij toont (`http://<IP van de VM>:8010/`) in de browser op je eigen computer.
   Bij VirtualBox met *NAT*: voeg een port forward toe (*Settings* → *Network* → *Advanced* → *Port Forwarding*:
   host 8010 → gast 8010) en open http://localhost:8010/.

### Windows: WSL2

In PowerShell als administrator: `wsl --install -d Debian`. Open daarna **Debian** uit het Startmenu, maak een
gebruiker en installeer zoals hierboven. http://localhost:8010/ werkt dan in je Windows-browser.

### Proxmox: een LXC-container

Zie de commando's in de [Engelse README](README.md#proxmox-an-lxc-container). Belangrijk: `--features nesting=1`.

### Docker

```bash
git clone https://github.com/Rein033/dot-sim-p4.git
cd dot-sim-p4
docker compose up -d --build
```

## Gebruiken

- **Boot the Dot** start hem, **Turn off** zet hem uit. Hij gaat ook uit 30 minuten nadat de laatste pagina dicht is.
- Toetsenbord: pijltjes voor de d-pad, `T` voor de blauwe knop, `B` voor de rode.
- **Apps**: zoek in de catalogus en druk op **Install**. De Dot herstart en de app staat onder *Apps*.
- Wifi en Bluetooth werken, op een geëmuleerd netwerk **zonder internet**. Zet de tijd onder *Settings*.
- Er wordt niets bewaard: elke boot begint met een verse kodeOS.

Instellingen staan in `/etc/dot-sim.env` (zie de [tabel](README.md#settings)); daarna
`sudo systemctl restart dot-sim`. Bijwerken (haalt ook een nieuwere kodeOS op als Kode die uitbrengt): `git pull && sudo ./install.sh`. Verwijderen: `sudo ./uninstall.sh`.

## Licenties

Kode - Emu zelf is **GPL-3.0**. kode-emu en kodeOS (GPL-3.0), esp-emu en kode_slave_c5 (Apache-2.0) en Kody
(CC BY-SA 4.0) zijn van hun makers; zie [Credits](README.md#credits-and-licenses).
