# Dia chi VPS CO DINH MIEN PHI, KHONG CAN TEN MIEN, KHONG CAN THE: Tailscale Funnel
#   https://<ten-may>.<ten-mang>.ts.net  ->  XIKE Bridge (localhost:8787)
# Chay trong PowerShell (Admin) tren VPS:
#   iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/tailscale_co_dinh.ps1 | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$dir = 'C:\xike'
$ts = 'C:\Program Files\Tailscale\tailscale.exe'
New-Item -ItemType Directory -Force $dir | Out-Null

# 1) Cai Tailscale (chay nhu dich vu Windows, tu bat khi VPS khoi dong)
if (-not (Test-Path $ts)) {
  Write-Host '[1/4] Dang tai va cai Tailscale...' -ForegroundColor Cyan
  Invoke-WebRequest https://pkgs.tailscale.com/stable/tailscale-setup-latest-amd64.msi -OutFile "$dir\tailscale.msi" -UseBasicParsing
  Start-Process msiexec.exe -ArgumentList '/i', "$dir\tailscale.msi", '/quiet', '/norestart' -Wait
  Start-Sleep 5
  if (-not (Test-Path $ts)) { throw 'Cai Tailscale khong thanh cong. Tai tay o tailscale.com/download (Windows) roi chay lai lenh nay.' }
}
Write-Host '[1/4] Da co Tailscale.' -ForegroundColor Green

# 2) Dang nhap: lenh in ra dia chi https://login.tailscale.com/a/... -> mo bang Chrome tren VPS, dang nhap bang Google
$state = ''
try { $state = (& $ts status --json | ConvertFrom-Json).BackendState } catch { $state = '' }
if ($state -ne 'Running') {
  Write-Host '[2/4] Mo dia chi https://login.tailscale.com/... hien ben duoi bang Chrome tren VPS, dang nhap (Google/Microsoft/GitHub), bam Connect.' -ForegroundColor Yellow
  & $ts up --unattended
}
$state = (& $ts status --json | ConvertFrom-Json).BackendState
if ($state -ne 'Running') { throw 'Tailscale chua dang nhap. Chay lai lenh nay.' }
Write-Host '[2/4] Da dang nhap Tailscale.' -ForegroundColor Green

# 3) Mo Funnel cho cong 8787 (chay nen, tu bat lai khi VPS khoi dong).
#    Lan dau Tailscale co the in ra dia chi de BAT Funnel/HTTPS cho mang: mo bang Chrome tren VPS, bam Enable, roi cho lenh chay tiep.
Write-Host '[3/4] Bat Funnel cho XIKE Bridge (cong 8787)...' -ForegroundColor Cyan
Write-Host '      Neu hien dia chi https://login.tailscale.com/f/funnel?... : mo bang Chrome tren VPS, bam Enable.' -ForegroundColor Yellow
& $ts funnel --bg 8787 | Out-Host
$st = (& $ts funnel status) -join "`n"
$m = [regex]::Match($st, 'https://[a-z0-9.-]+\.ts\.net')
if (-not $m.Success) { throw "Chua bat duoc Funnel. Ket qua: $st" }
$url = $m.Value.TrimEnd('/')
Write-Host "[3/4] Funnel: $url" -ForegroundColor Green

# Dia chi co dinh: khoi_dong.ps1 se khong mo duong ham tam trycloudflare nua
Set-Content "$dir\DIA_CHI_CO_DINH.txt" $url -Encoding Ascii
Set-Content "$dir\DIA_CHI_VPS.txt" $url -Encoding Ascii
Get-Process cloudflared -ErrorAction SilentlyContinue | Stop-Process -Force

# Gui dia chi moi ve app qua ntfy (ky bang token): app tu doi dia chi
try {
  $tok = (Get-Content "$dir\TOKEN.txt" -Raw).Trim()
  $cfg = Get-Content "$dir\vps\canh_bao.json" -Raw | ConvertFrom-Json
  $hm = New-Object System.Security.Cryptography.HMACSHA256 (, [Text.Encoding]::UTF8.GetBytes($tok))
  $sig = -join ($hm.ComputeHash([Text.Encoding]::UTF8.GetBytes($url)) | ForEach-Object { $_.ToString('x2') })
  $msg = @{ topic = $cfg.topic; title = 'XIKE: dia chi VPS moi'; message = "$url`nxike-sig:$sig"; priority = 4; tags = @('link') } | ConvertTo-Json -Compress
  Invoke-RestMethod -Method Post -Uri ($cfg.server.TrimEnd('/') + '/') -Body ([Text.Encoding]::UTF8.GetBytes($msg)) -ContentType 'application/json' | Out-Null
} catch { }

# 4) Kiem tra: tra loi 401 (Sai token) nghia la da thong toi XIKE Bridge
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
} else {
  Write-Host "Da bat Funnel nhung chua goi duoc $url/health. Doi vai phut roi mo dia chi do tren dien thoai (thay chu Sai token la thong)." -ForegroundColor Yellow
}
Write-Host 'Nhap dia chi nay vao app (Cai dat > Tai khoan MT5 qua VPS) mot lan. VPS khoi dong lai van giu dia chi nay.' -ForegroundColor Green
