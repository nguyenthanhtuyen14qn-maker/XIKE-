# Cai cau noi XIKE tren VPS Windows. Chay trong PowerShell (Admin):
#   iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/cai_dat.ps1 | iex
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Net.ServicePointManager]::SecurityProtocol = 'Tls12'
$dir = 'C:\xike'
$vps = "$dir\vps"
$py = 'C:\Program Files\Python311\python.exe'
$zip = 'https://github.com/nguyenthanhtuyen14qn-maker/XIKE-/archive/refs/heads/claude/new-session-seevus.zip'
New-Item -ItemType Directory -Force $dir, $vps | Out-Null
Set-Location $dir

if (-not (Test-Path $py)) {
  Write-Host '[1/4] Dang tai va cai Python 3.11 (1-3 phut)...' -ForegroundColor Cyan
  Invoke-WebRequest https://www.python.org/ftp/python/3.11.9/python-3.11.9-amd64.exe -OutFile "$dir\py.exe" -UseBasicParsing
  Start-Process "$dir\py.exe" -ArgumentList '/quiet InstallAllUsers=1 PrependPath=1' -Wait
  if (-not (Test-Path $py)) { throw 'Cai Python khong thanh cong. Chup man hinh gui lai.' }
} else { Write-Host '[1/4] Da co Python.' -ForegroundColor Green }

# Giu lai token va ma vang cu (neu da cai truoc do)
$oldTok = ''; $oldSym = ''
if (Test-Path "$vps\chay.bat") {
  $old = Get-Content "$vps\chay.bat" -Raw
  if ($old -match '(?m)^set XIKE_TOKEN=(.+)$' -and $Matches[1] -notmatch 'DOI-CHUOI') { $oldTok = $Matches[1].Trim() }
  if ($old -match '(?m)^set XIKE_SYMBOLS=(.+)$') { $oldSym = $Matches[1].Trim() }
}
# Lan cap nhat truoc bi loi giua chung thi chay.bat da bi chep de bang ban mau: lay lai token tu TOKEN.txt, ma vang tu MA_VANG.txt
if (-not $oldTok -and (Test-Path "$dir\TOKEN.txt")) {
  $t = (Get-Content "$dir\TOKEN.txt" -Raw).Trim()
  if ($t.Length -ge 24 -and $t -notmatch 'DOI-CHUOI') {
    $oldTok = $t
    if (Test-Path "$dir\MA_VANG.txt") { $s = (Get-Content "$dir\MA_VANG.txt" -Raw).Trim(); if ($s) { $oldSym = $s } }
  }
}

Write-Host '[2/4] Dang tai cau noi XIKE...' -ForegroundColor Cyan
Invoke-WebRequest $zip -OutFile "$dir\xike.zip" -UseBasicParsing
Expand-Archive "$dir\xike.zip" $dir -Force
Copy-Item "$dir\XIKE--claude-new-session-seevus\xike-agent-app\vps\*" $vps -Recurse -Force
# Trang bieu do XIKE cho AI tren VPS (Chrome chay ngam mo trang nay de chup bieu do)
Copy-Item "$dir\XIKE--claude-new-session-seevus\xike-agent-app\web\ai_1.html" "$vps\xike_chart.html" -Force
# Ghi lai ngay token + ma vang cu vao chay.bat vua chep: buoc sau co loi thi cau noi van giu token cu
if ($oldTok) {
  $b = Get-Content "$vps\chay.bat" -Raw
  $b = $b -replace '(?m)^set XIKE_TOKEN=.*$', "set XIKE_TOKEN=$oldTok"
  if ($oldSym) { $b = $b -replace '(?m)^set XIKE_SYMBOLS=.*$', "set XIKE_SYMBOLS=$oldSym" }
  $b = $b -replace '(?m)^python server\.py', "`"$py`" server.py"
  Set-Content "$vps\chay.bat" $b -Encoding Ascii
}

Write-Host '[3/4] Dang cai thu vien Python...' -ForegroundColor Cyan
& $py -m pip install -q --disable-pip-version-check -r "$vps\requirements.txt"
if ($LASTEXITCODE -ne 0) { throw 'pip install loi. Chup man hinh gui lai.' }
# AI tren VPS chup bieu do bang Chrome chay ngam: co Chrome thi dung luon, chua co thi tai Chromium (~150 MB)
$chrome = @('C:\Program Files\Google\Chrome\Application\chrome.exe', 'C:\Program Files (x86)\Google\Chrome\Application\chrome.exe') | Where-Object { Test-Path $_ } | Select-Object -First 1
if (-not $chrome) {
  Write-Host '      Chua co Chrome: dang tai Chromium cho AI tren VPS...' -ForegroundColor Cyan
  & $py -m playwright install chromium
}

$tok = if ($oldTok) { $oldTok } else { (& $py -c "import secrets; print(secrets.token_urlsafe(32))").Trim() }
$sym = Read-Host ("Ten ma vang trong MT5 (Enter = " + $(if ($oldSym) { $oldSym } else { 'XAUUSDm' }) + ")")
if (-not $sym) { $sym = if ($oldSym) { $oldSym } else { 'XAUUSDm' } }
$bat = Get-Content "$vps\chay.bat" -Raw
$bat = $bat -replace '(?m)^set XIKE_TOKEN=.*$', "set XIKE_TOKEN=$tok"
$bat = $bat -replace '(?m)^set XIKE_SYMBOLS=.*$', "set XIKE_SYMBOLS=$sym"
$bat = $bat -replace '(?m)^python server\.py', "`"$py`" server.py"
Set-Content "$vps\chay.bat" $bat -Encoding Ascii
Set-Content "$dir\TOKEN.txt" $tok -Encoding Ascii
Set-Content "$dir\MA_VANG.txt" $sym -Encoding Ascii

# Loi tat tren man hinh Desktop
$ws = New-Object -ComObject WScript.Shell
$lnk = $ws.CreateShortcut("$([Environment]::GetFolderPath('Desktop'))\XIKE Bridge.lnk")
$lnk.TargetPath = "$vps\chay.bat"; $lnk.WorkingDirectory = $vps; $lnk.Save()

# Canh gac: Windows chay canh_gac.py moi 5 phut (chay an): cau noi treo/tat thi tu mo lai, MT5 tat thi mo lai,
# VPS vua khoi dong lai thi bao ve dien thoai qua kenh canh bao ntfy
try {
  $pyw = Join-Path (Split-Path $py) 'pythonw.exe'
  $act = New-ScheduledTaskAction -Execute $pyw -Argument "`"$vps\canh_gac.py`"" -WorkingDirectory $vps
  $set = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Minutes 10)
  $pri = New-ScheduledTaskPrincipal -UserId "$env:USERDOMAIN\$env:USERNAME" -LogonType Interactive -RunLevel Highest
  try {
    $trg = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5)
    Register-ScheduledTask -TaskName 'XIKE canh gac' -Action $act -Trigger $trg -Settings $set -Principal $pri -Force | Out-Null
  } catch {
    $trg = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(5) -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
    Register-ScheduledTask -TaskName 'XIKE canh gac' -Action $act -Trigger $trg -Settings $set -Principal $pri -Force | Out-Null
  }
  Write-Host '      Da bat canh gac: cau noi treo/tat se tu mo lai va bao ve dien thoai.' -ForegroundColor Green
} catch { Write-Host ('      Khong tao duoc tac vu canh gac: ' + $_.Exception.Message) -ForegroundColor Yellow }

if (-not (Test-Path 'C:\Program Files\MetaTrader 5\terminal64.exe')) {
  Write-Host '[4/4] Dang tai MT5, cua so cai dat se hien ra: bam Next den Finish.' -ForegroundColor Cyan
  Invoke-WebRequest https://download.mql5.com/cdn/web/metaquotes.software.corp/mt5/mt5setup.exe -OutFile "$dir\mt5setup.exe" -UseBasicParsing
  Start-Process "$dir\mt5setup.exe"
} else { Write-Host '[4/4] Da co MT5.' -ForegroundColor Green }

# Lich kinh te MT5: chep dich vu XikeLich vao MT5 va bien dich (so lieu tin ra nhanh hon TradingView, thuong vai giay)
try {
  $mq = "$vps\mt5\XikeLich.mq5"
  $ok = 0
  foreach ($d in @(Get-ChildItem "$env:APPDATA\MetaQuotes\Terminal" -Directory -ErrorAction SilentlyContinue)) {
    $org = Join-Path $d.FullName 'origin.txt'
    if (-not (Test-Path $org) -or -not (Test-Path (Join-Path $d.FullName 'MQL5'))) { continue }
    $inst = ((Get-Content $org -Raw) -replace "`0", '').Trim()
    $me = Join-Path $inst 'metaeditor64.exe'
    if (-not (Test-Path $me)) { continue }
    $sv = Join-Path $d.FullName 'MQL5\Services'
    New-Item -ItemType Directory -Force $sv | Out-Null
    Copy-Item $mq $sv -Force
    Remove-Item "$sv\XikeLich.ex5" -Force -ErrorAction SilentlyContinue
    Start-Process $me -ArgumentList "/compile:`"$sv\XikeLich.mq5`"", "/log:`"$sv\XikeLich.log`"" -Wait -WindowStyle Hidden
    if (Test-Path "$sv\XikeLich.ex5") { $ok++; Write-Host "      Da cai dich vu lich kinh te XikeLich cho MT5: $inst" -ForegroundColor Green }
    else { Write-Host "      Bien dich XikeLich loi ($inst). Xem $sv\XikeLich.log" -ForegroundColor Yellow }
  }
  if ($ok) {
    Write-Host '      Lan dau: trong MT5 bam Ctrl+N > Dich vu (Services) > chuot phai XikeLich > Add Service (Them dich vu) > OK.' -ForegroundColor Cyan
    Write-Host '      Da bat roi thi khi cap nhat: chuot phai dich vu XikeLich dang chay > Stop roi Start de chay ban moi.' -ForegroundColor Cyan
  } else { Write-Host '      Chua cai duoc XikeLich: mo MT5 dang nhap mot lan roi chay lai lenh cai dat.' -ForegroundColor Yellow }
} catch { Write-Host ('      Khong cai duoc XikeLich: ' + $_.Exception.Message) -ForegroundColor Yellow }

Write-Host ''
Write-Host 'XONG. Token da luu o C:\xike\TOKEN.txt (nhap vao app, KHONG gui cho ai).' -ForegroundColor Green
Write-Host "Ma vang: $sym. Tren Desktop co loi tat 'XIKE Bridge': bam dup de chay cau noi." -ForegroundColor Green

# Cap nhat (da cai truoc do): tu tat cau noi cu va mo lai de chay code moi, khoi phai go lenh them
if ($oldTok) {
  Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'server\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" | Where-Object { $_.CommandLine -match 'chay\.bat' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Start-Sleep -Seconds 2
  Start-Process "$vps\chay.bat" -WorkingDirectory $vps
  Write-Host 'Da mo lai XIKE Bridge ban moi (cua so XIKE Bridge vua hien ra).' -ForegroundColor Green
}
$ErrorActionPreference = 'Continue'

