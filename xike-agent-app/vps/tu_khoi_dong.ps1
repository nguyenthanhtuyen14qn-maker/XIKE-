# Bat tu chay XIKE khi VPS khoi dong lai. Chay trong PowerShell (Admin):
#   iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/tu_khoi_dong.ps1 | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$dir = 'C:\xike'
if (-not (Test-Path "$dir\vps\khoi_dong.ps1")) { throw 'Chua co C:\xike\vps\khoi_dong.ps1. Chay lai cai_dat.ps1 truoc.' }

# 1) Tu dang nhap Windows (Sysinternals Autologon: mat khau luu ma hoa, khong de chu ro trong Registry)
Write-Host '[1/2] Tu dang nhap Windows khi VPS khoi dong lai' -ForegroundColor Cyan
Invoke-WebRequest https://live.sysinternals.com/Autologon64.exe -OutFile "$dir\Autologon64.exe" -UseBasicParsing
$sec = Read-Host ('Mat khau Windows cua ' + $env:USERNAME + ' (mat khau Remote Desktop)') -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($sec))
& "$dir\Autologon64.exe" -accepteula $env:USERNAME $env:USERDOMAIN $plain | Out-Null
$plain = $null
Write-Host '      Da bat tu dang nhap.' -ForegroundColor Green

# 2) Loi tat trong Startup: chay khoi_dong.ps1 moi lan dang nhap
Write-Host '[2/2] Tao loi tat tu chay MT5, XIKE Bridge, duong ham' -ForegroundColor Cyan
$startup = [Environment]::GetFolderPath('CommonStartup')
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$startup\XIKE khoi dong.lnk")
$lnk.TargetPath = "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe"
$lnk.Arguments = '-ExecutionPolicy Bypass -WindowStyle Minimized -File C:\xike\vps\khoi_dong.ps1'
$lnk.WorkingDirectory = "$dir\vps"
$lnk.Save()
Write-Host ''
Write-Host 'XONG. Lan sau VPS khoi dong lai se tu mo MT5, XIKE Bridge va duong ham,' -ForegroundColor Green
Write-Host 'roi gui dia chi https moi ve app XIKE (qua kenh canh bao ntfy). Nhat ky: C:\xike\khoi_dong.log' -ForegroundColor Green
Write-Host 'Muon thu ngay: dong cua so cloudflared dang chay, roi chay: powershell -ExecutionPolicy Bypass -File C:\xike\vps\khoi_dong.ps1' -ForegroundColor Yellow
