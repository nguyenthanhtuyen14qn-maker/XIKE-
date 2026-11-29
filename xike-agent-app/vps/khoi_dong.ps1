# Chay khi Windows dang nhap (loi tat trong thu muc Startup, tao boi tu_khoi_dong.ps1):
# 1) mo MT5  2) chay cau noi XIKE  3) mo duong ham Cloudflare  4) gui dia chi https moi ve dien thoai qua ntfy
# Dia chi duoc ky HMAC-SHA256 bang token XIKE: app chi nhan dia chi co chu ky dung.
$ErrorActionPreference = 'Continue'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$dir = 'C:\xike'
$log = "$dir\khoi_dong.log"
function Note($t) { $line = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $t; Write-Host $line; Add-Content $log $line }
Note 'Bat dau khoi dong XIKE'

# 1) MT5
$mt5 = Get-ChildItem 'C:\Program Files\*\terminal64.exe' -ErrorAction SilentlyContinue | Select-Object -First 1
if ($mt5 -and -not (Get-Process terminal64 -ErrorAction SilentlyContinue)) {
  Start-Process $mt5.FullName
  Note ('Mo MT5: ' + $mt5.FullName)
  Start-Sleep 30
}

# 2) Cau noi XIKE
if (-not (Get-Process python -ErrorAction SilentlyContinue)) {
  Start-Process "$dir\vps\chay.bat" -WorkingDirectory "$dir\vps"
  Note 'Chay XIKE Bridge'
  Start-Sleep 10
}

# 3a) Da cai duong ham co dinh (dich vu Windows "cloudflared", dia chi https://mt5.ten-mien...): chi can bat dich vu.
#     Khong mo duong ham tam trycloudflare, khong gui dia chi moi (dia chi khong doi).
# Da co dia chi co dinh qua Tailscale Funnel (tailscale_co_dinh.ps1): Tailscale tu chay, khong can duong ham tam
if (Test-Path "$dir\DIA_CHI_CO_DINH.txt") {
  Note ('Dia chi co dinh (Tailscale): ' + (Get-Content "$dir\DIA_CHI_CO_DINH.txt" -Raw).Trim())
  exit 0
}
$svc = Get-Service cloudflared -ErrorAction SilentlyContinue
if ($svc) {
  if ($svc.Status -ne 'Running') { Start-Service cloudflared }
  Note 'Duong ham co dinh: dich vu cloudflared dang chay'
  exit 0
}

# 3b) Chua co duong ham co dinh: mo duong ham tam (dia chi trycloudflare doi moi lan chay)
if (-not (Test-Path "$dir\cloudflared.exe")) {
  Invoke-WebRequest https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe -OutFile "$dir\cloudflared.exe" -UseBasicParsing
}
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
Remove-Item "$dir\tunnel.log" -ErrorAction SilentlyContinue
Start-Process "$dir\cloudflared.exe" -ArgumentList @('tunnel', '--url', 'http://localhost:8787', '--logfile', "$dir\tunnel.log") -WindowStyle Minimized
$url = ''
for ($i = 0; $i -lt 90 -and -not $url; $i++) {
  Start-Sleep 2
  if (Test-Path "$dir\tunnel.log") {
    $m = Select-String -Path "$dir\tunnel.log" -Pattern 'https://[a-z0-9-]+\.trycloudflare\.com' | Select-Object -First 1
    if ($m) { $url = $m.Matches[0].Value }
  }
}
if (-not $url) { Note 'LOI: khong lay duoc dia chi duong ham'; exit 1 }
Set-Content "$dir\DIA_CHI_VPS.txt" $url -Encoding Ascii
Note ('Dia chi VPS: ' + $url)

# 4) Gui dia chi moi qua ntfy, ky bang token
try {
  $tok = (Get-Content "$dir\TOKEN.txt" -Raw).Trim()
  $cfg = Get-Content "$dir\vps\canh_bao.json" -Raw | ConvertFrom-Json
  $hm = New-Object System.Security.Cryptography.HMACSHA256 (, [Text.Encoding]::UTF8.GetBytes($tok))
  $sig = -join ($hm.ComputeHash([Text.Encoding]::UTF8.GetBytes($url)) | ForEach-Object { $_.ToString('x2') })
  $msg = @{ topic = $cfg.topic; title = 'XIKE: dia chi VPS moi'; message = "$url`nxike-sig:$sig"; priority = 4; tags = @('link') } | ConvertTo-Json -Compress
  Invoke-RestMethod -Method Post -Uri ($cfg.server.TrimEnd('/') + '/') -Body ([Text.Encoding]::UTF8.GetBytes($msg)) -ContentType 'application/json' | Out-Null
  Note 'Da gui dia chi moi ve dien thoai (ntfy)'
} catch { Note ('LOI gui ntfy: ' + $_.Exception.Message) }
