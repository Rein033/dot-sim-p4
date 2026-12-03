# Kode - Emu installer for Windows 10 (2004 or later) and 11: a Kode Dot in your browser.
#
# esp-emu, the ESP32-P4 emulator, has no Windows build, so Kode - Emu runs in WSL 2 (Debian), set up by this
# script. In PowerShell:
#
#   powershell -ExecutionPolicy Bypass -c "irm https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install-windows.ps1 | iex"
#
# The first time, Windows installs WSL and asks to restart, and Debian asks for a user name and a password:
# run the same command again after each, and it carries on. At the end it opens http://localhost:8010/ and
# adds "Kode - Emu" to the Start menu, which starts it again after a restart.

$ErrorActionPreference = "Stop"
$Distro = "Debian"
$Installer = "https://raw.githubusercontent.com/Rein033/dot-sim-p4/main/install.sh"
$Url = "http://localhost:8010/"

function Say($t) { Write-Host "`n==> $t" -ForegroundColor Cyan }
function Done($t) { Write-Host "`n$t" -ForegroundColor Yellow; exit 0 }

if (-not [Environment]::Is64BitOperatingSystem) { throw "Kode - Emu needs 64-bit Windows." }

Say "WSL 2"
$wslOk = $false
try { wsl.exe --status *> $null; $wslOk = ($LASTEXITCODE -eq 0) } catch { $wslOk = $false }
if (-not $wslOk) {
    Write-Host "Installing WSL: Windows asks for administrator rights."
    Start-Process wsl.exe -ArgumentList "--install", "--no-distribution" -Verb RunAs -Wait
    Done "Restart Windows, then run this command again."
}

Say "Debian"
$distros = (wsl.exe -l -q) -replace "`0", "" | ForEach-Object { $_.Trim() } | Where-Object { $_ -ne "" }
if (-not ($distros -contains $Distro)) {
    Write-Host "Installing Debian. When it asks, choose a user name and a password for Linux, then type 'exit'."
    wsl.exe --install -d $Distro
    Done "Debian is set up. Run this command again to continue."
}

Say "systemd in Debian (so Kode - Emu runs as a service)"
$conf = wsl.exe -d $Distro -u root -- cat /etc/wsl.conf 2>$null
if (-not ($conf -match "systemd\s*=\s*true")) {
    wsl.exe -d $Distro -u root -- sh -c "printf '[boot]\nsystemd=true\n' >> /etc/wsl.conf"
    wsl.exe --terminate $Distro | Out-Null
    Start-Sleep -Seconds 3
}

Say "Kode - Emu inside Debian (a few minutes the first time)"
wsl.exe -d $Distro -u root -- sh -c "apt-get update -qq && apt-get install -y -qq curl >/dev/null && curl -fsSL $Installer | bash"
if ($LASTEXITCODE -ne 0) { throw "The Linux installer stopped: read its messages above." }

Say "Start menu"
# A small launcher: wakes Debian, starts the service and keeps WSL running while Windows is on, then opens the page.
$home2 = Join-Path $env:LOCALAPPDATA "Kode-Emu"
New-Item -ItemType Directory -Force -Path $home2 | Out-Null
$launcher = Join-Path $home2 "start.ps1"
@"
`$running = Get-CimInstance Win32_Process -Filter "Name = 'wsl.exe'" | Where-Object { `$_.CommandLine -match 'kode-emu-keepalive' }
if (-not `$running) {
    Start-Process wsl.exe -ArgumentList '-d $Distro -u root -- sh -c "systemctl start dot-sim; exec sleep infinity # kode-emu-keepalive"' -WindowStyle Hidden
}
for (`$i = 0; `$i -lt 30; `$i++) {
    try { Invoke-WebRequest -UseBasicParsing -TimeoutSec 2 '$Url' | Out-Null; break } catch { Start-Sleep -Seconds 1 }
}
Start-Process '$Url'
"@ | Set-Content -Encoding UTF8 $launcher

$lnk = Join-Path ([Environment]::GetFolderPath("Programs")) "Kode - Emu.lnk"
$sh = New-Object -ComObject WScript.Shell
$s = $sh.CreateShortcut($lnk)
$s.TargetPath = "powershell.exe"
$s.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$launcher`""
$s.Description = "Kode - Emu: a Kode Dot in your browser"
$s.Save()

& powershell.exe -NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File $launcher
Write-Host "`nKode - Emu is running: $Url" -ForegroundColor Green
Write-Host "After a restart, open 'Kode - Emu' from the Start menu."
