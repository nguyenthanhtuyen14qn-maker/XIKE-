# Tao duong ham Cloudflare CO DINH: https://mt5.<ten-mien>  ->  XIKE Bridge (localhost:8787)
# Can: ten mien da them vao Cloudflare (goi Free, trang thai Active). Khong can the, khong can Zero Trust.
# Chay trong PowerShell (Admin) tren VPS:
#   iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/tunnel_co_dinh.ps1 | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$dir = 'C:\xike'
$cf = "$dir\cloudflared.exe"
$name = 'xike'
New-Item -ItemType Directory -Force $dir | Out-Null

if (-not (Test-Path $cf)) {
  Write-Host 'Dang tai cloudflared...' -ForegroundColor Cyan
  Invoke-WebRequest https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-windows-amd64.exe -OutFile $cf -UseBasicParsing
}

$domain = (Read-Host 'Ten mien cua ban (vd xikegold.com)').Trim().ToLower() -replace '^https?://', '' -replace '/.*$', '' -replace '^www\.', ''
if ($domain -notmatch '^[a-z0-9-]+(\.[a-z0-9-]+)+$') { throw "Ten mien khong hop le: $domain" }
$hostName = "mt5.$domain"
$cfgDir = "$env:USERPROFILE\.cloudflared"

# 1) Dang nhap Cloudflare: trinh duyet tren VPS mo ra, dang nhap Cloudflare, bam vao ten mien roi bam Authorize
if (-not (Test-Path "$cfgDir\cert.pem")) {
  Write-Host '[1/5] Trinh duyet se mo trang Cloudflare: dang nhap, bam vao ten mien cua ban, bam Authorize.' -ForegroundColor Cyan
  Write-Host '      Neu trinh duyet khong tu mo: chep dia chi https://dash.cloudflare.com/argotunnel?... hien ben duoi vao Chrome tren VPS.' -ForegroundColor Yellow
  & $cf tunnel login
}
if (-not (Test-Path "$cfgDir\cert.pem")) { throw 'Chua dang nhap Cloudflare (thieu cert.pem). Chay lai lenh nay.' }
Write-Host '[1/5] Da dang nhap Cloudflare.' -ForegroundColor Green

# 2) Tao duong ham ten "xike" (co roi thi dung lai)
$list = & $cf tunnel list --output json | ConvertFrom-Json
$t = $list | Where-Object { $_.name -eq $name } | Select-Object -First 1
if (-not $t) {
  & $cf tunnel create $name | Out-Host
  $t = (& $cf tunnel list --output json | ConvertFrom-Json) | Where-Object { $_.name -eq $name } | Select-Object -First 1
}
if (-not $t) { throw 'Khong tao duoc duong ham.' }
$id = $t.id
$cred = "$cfgDir\$id.json"
if (-not (Test-Path $cred)) { throw "Thieu file khoa $cred (duong ham '$name' da tao o may khac). Vao Cloudflare xoa duong ham '$name' roi chay lai." }
Write-Host "[2/5] Duong ham $name ($id)" -ForegroundColor Green

# 3) Tro ten mien mt5.<ten-mien> vao duong ham
& $cf tunnel route dns --overwrite-dns $name $hostName | Out-Host
Write-Host "[3/5] Da tro $hostName vao duong ham" -ForegroundColor Green

# 4) File cau hinh cho dich vu Windows
$svcDir = "$dir\tunnel"
New-Item -ItemType Directory -Force $svcDir | Out-Null
Copy-Item $cred "$svcDir\$id.json" -Force
$yml = "tunnel: $id`r`ncredentials-file: $svcDir\$id.json`r`ningress:`r`n  - hostname: $hostName`r`n    service: http://localhost:8787`r`n  - service: http_status:404`r`n"
Set-Content "$svcDir\config.yml" $yml -Encoding Ascii
Write-Host "[4/5] Cau hinh: $svcDir\config.yml" -ForegroundColor Green

# 5) Tat duong ham tam (trycloudflare), cai dich vu tu chay khi VPS bat (khong can dang nhap Windows)
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force
if (Get-Service cloudflared -ErrorAction SilentlyContinue) { & $cf service uninstall | Out-Null; Start-Sleep 3 }
& $cf service install | Out-Null
Set-ItemProperty 'HKLM:\SYSTEM\CurrentControlSet\Services\Cloudflared' -Name ImagePath -Value ('"' + $cf + '" --config "' + "$svcDir\config.yml" + '" tunnel run')
Restart-Service cloudflared
Start-Sleep 8
Write-Host '[5/5] Dich vu cloudflared dang chay' -ForegroundColor Green

$url = "https://$hostName"
Set-Content "$dir\DIA_CHI_VPS.txt" $url -Encoding Ascii

# Gui dia chi co dinh ve app qua ntfy (ky bang token): app dang mo the Canh bao se tu doi dia chi
try {
  $tok = (Get-Content "$dir\TOKEN.txt" -Raw).Trim()
  $cfg = Get-Content "$dir\vps\canh_bao.json" -Raw | ConvertFrom-Json
  $hm = New-Object System.Security.Cryptography.HMACSHA256 (, [Text.Encoding]::UTF8.GetBytes($tok))
  $sig = -join ($hm.ComputeHash([Text.Encoding]::UTF8.GetBytes($url)) | ForEach-Object { $_.ToString('x2') })
  $msg = @{ topic = $cfg.topic; title = 'XIKE: dia chi VPS moi'; message = "$url`nxike-sig:$sig"; priority = 4; tags = @('link') } | ConvertTo-Json -Compress
  Invoke-RestMethod -Method Post -Uri ($cfg.server.TrimEnd('/') + '/') -Body ([Text.Encoding]::UTF8.GetBytes($msg)) -ContentType 'application/json' | Out-Null
} catch { }

# Kiem tra: tra loi 401 (Sai token) nghia la da thong toi XIKE Bridge
$okMsg = ''
for ($i = 0; $i -lt 6 -and -not $okMsg; $i++) {
  try { Invoke-WebRequest "$url/health" -UseBasicParsing -TimeoutSec 15 | Out-Null; $okMsg = 'thong' }
  catch {
    $code = 0
    if ($_.Exception.Response) { $code = [int]$_.Exception.Response.StatusCode }
    if ($code -eq 401) { $okMsg = 'thong' } else { Start-Sleep 10 }
  }
}
Write-Host ''
if ($okMsg) {
  Write-Host "XONG. Dia chi VPS co dinh: $url" -ForegroundColor Green
  Write-Host 'Nhap dia chi nay vao app (Cai dat > Tai khoan MT5 qua VPS) mot lan. VPS khoi dong lai van giu dia chi nay.' -ForegroundColor Green
} else {
  Write-Host "Da cai xong nhung chua goi duoc $url/health. Doi 5-10 phut (DNS moi) roi mo dia chi do tren dien thoai." -ForegroundColor Yellow
  Write-Host 'Kiem tra XIKE Bridge dang chay. Nhat ky dich vu: Event Viewer > Windows Logs > Application (nguon cloudflared).' -ForegroundColor Yellow
}
