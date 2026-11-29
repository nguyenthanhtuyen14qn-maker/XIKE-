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

# Chay mot lenh tailscale, gap dia chi https://login.tailscale.com/... thi tu mo bang Chrome tren VPS, cho lenh xong
function Open-Url($u) {
  $chrome = @('C:\Program Files\Google\Chrome\Application\chrome.exe', 'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe') | Where-Object { Test-Path $_ } | Select-Object -First 1
  if ($chrome) { Start-Process $chrome $u } else { Start-Process $u }
}
function Run-Ts([string[]]$tsArgs, [int]$waitSec) {
  $out = "$dir\ts_out.txt"; $err = "$dir\ts_err.txt"
  Remove-Item $out, $err -ErrorAction SilentlyContinue
  $p = Start-Process $ts -ArgumentList $tsArgs -RedirectStandardOutput $out -RedirectStandardError $err -NoNewWindow -PassThru
  $seen = @{}
  $t0 = Get-Date
  while (-not $p.HasExited -and ((Get-Date) - $t0).TotalSeconds -lt $waitSec) {
    Start-Sleep 2
    $txt = ((Get-Content $out, $err -ErrorAction SilentlyContinue) -join "`n")
    foreach ($m in [regex]::Matches($txt, 'https://login\.tailscale\.com/[^\s"]+')) {
      if (-not $seen[$m.Value]) {
        $seen[$m.Value] = 1
        Write-Host ('      Mo Chrome: ' + $m.Value) -ForegroundColor Yellow
        Open-Url $m.Value
      }
    }
  }
  if (-not $p.HasExited) { Stop-Process -Id $p.Id -Force -ErrorAction SilentlyContinue }
  return ((Get-Content $out, $err -ErrorAction SilentlyContinue) -join "`n")
}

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
  Write-Host '[2/4] Chrome tren VPS se mo trang Tailscale: dang nhap bang Google (hoac Microsoft/GitHub), bam Connect. Cho toi 10 phut.' -ForegroundColor Yellow
  Run-Ts @('up', '--unattended') 600 | Out-Null
}
$state = (& $ts status --json | ConvertFrom-Json).BackendState
if ($state -ne 'Running') { throw 'Tailscale chua dang nhap. Chay lai lenh nay.' }
Write-Host '[2/4] Da dang nhap Tailscale.' -ForegroundColor Green

# 3) Mo Funnel cho cong 8787 (chay nen, tu bat lai khi VPS khoi dong).
#    Lan dau Tailscale co the in ra dia chi de BAT Funnel/HTTPS cho mang: mo bang Chrome tren VPS, bam Enable, roi cho lenh chay tiep.
Write-Host '[3/4] Bat Funnel cho XIKE Bridge (cong 8787)...' -ForegroundColor Cyan
Write-Host '      Lan dau Chrome se mo trang bat Funnel: bam Enable (hoac Enable HTTPS / Enable Funnel). Cho toi 10 phut.' -ForegroundColor Yellow
Run-Ts @('funnel', '--bg', '8787') 600 | Out-Host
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
