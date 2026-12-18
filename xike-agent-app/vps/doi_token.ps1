# Doi token cau noi XIKE sang chuoi DE GO TAY (chu thuong + so, chia nhom 5 ky tu, bo chu de nham l/1, o/0, i),
# ghi vao chay.bat + TOKEN.txt roi mo lai XIKE Bridge. Dung khi khong dan duoc token tu VPS sang dien thoai.
# Chay trong PowerShell (Admin) tren VPS:
#   iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/doi_token.ps1 | iex
$ErrorActionPreference = 'Stop'
$dir = if ($env:XIKE_DIR) { $env:XIKE_DIR } else { 'C:\xike' }
$vps = Join-Path $dir 'vps'
$bat = Join-Path $vps 'chay.bat'
if (-not (Test-Path $bat)) { throw 'Chua cai cau noi XIKE (khong thay C:\xike\vps\chay.bat). Chay cai_dat.ps1 truoc.' }

# 30 ky tu ngau nhien tu 31 ky tu de doc (khoang 148 bit), lay mau khong lech (bo byte >= 248 = 31 * 8)
$abc = 'abcdefghjkmnpqrstuvwxyz23456789'
$rng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
$buf = New-Object byte[] 64
$chars = New-Object System.Collections.Generic.List[char]
while ($chars.Count -lt 30) {
  $rng.GetBytes($buf)
  foreach ($x in $buf) { if ($x -lt 248 -and $chars.Count -lt 30) { $chars.Add($abc[$x % 31]) } }
}
$groups = for ($i = 0; $i -lt 6; $i++) { -join $chars.GetRange($i * 5, 5) }
$tok = $groups -join '-'

$b = Get-Content $bat -Raw
if ($b -notmatch '(?m)^set XIKE_TOKEN=') { throw 'chay.bat khong co dong set XIKE_TOKEN=. Chay lai cai_dat.ps1.' }
$b = $b -replace '(?m)^set XIKE_TOKEN=[^\r\n]*', "set XIKE_TOKEN=$tok"
Set-Content $bat $b -Encoding Ascii -NoNewline
Set-Content (Join-Path $dir 'TOKEN.txt') $tok -Encoding Ascii

if (-not $env:XIKE_NO_RESTART) {
  Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Where-Object { $_.CommandLine -match 'server\.py' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Get-CimInstance Win32_Process -Filter "Name='cmd.exe'" | Where-Object { $_.CommandLine -match 'chay\.bat' } |
    ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
  Start-Sleep -Seconds 2
  Start-Process $bat -WorkingDirectory $vps
  Write-Host 'Da mo lai XIKE Bridge voi token moi (cua so XIKE Bridge vua hien ra).' -ForegroundColor Green
}

Write-Host ''
Write-Host 'TOKEN MOI (KHONG chup man hinh, KHONG gui cho ai). Go vao app: Cai dat > Tai khoan > o Token, gom ca dau gach ngang:' -ForegroundColor Yellow
Write-Host ''
Write-Host ('      ' + $tok) -ForegroundColor White
Write-Host ''
Write-Host ('      Doc tung nhom: ' + (($groups | ForEach-Object { ($_.ToCharArray() -join ' ') }) -join '  -  ')) -ForegroundColor Gray
Write-Host ''
Write-Host 'Chi co chu thuong a-z (khong co l, o, i) va so 2-9 (khong co 0, 1). Go xong bam Luu va ket noi.' -ForegroundColor Cyan
