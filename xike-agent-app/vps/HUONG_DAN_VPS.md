# Kết nối app XIKE với MT5 trên VPS

```
App (điện thoại) ──https + token──▶ Cloudflare Tunnel ──▶ server.py (VPS Windows) ──▶ MT5
```
App không nối thẳng vào MT5 được. `server.py` chạy trên VPS, cạnh MT5, làm cầu nối.

## 1. Chuẩn bị VPS
- VPS **Windows** (gói Python MetaTrader5 chỉ chạy trên Windows), RAM 2 GB trở lên.
- Cài MT5 của broker, mở lên một lần.
- Bật **Algo Trading** (nút trên thanh công cụ MT5). Tắt thì vẫn xem được tài khoản nhưng không đặt lệnh được.
- Cài Python 3.11+ từ python.org, tích **Add Python to PATH**.

## 2. Chạy cầu nối
1. Chép thư mục `vps` này lên VPS (ví dụ `C:\xike\vps`).
2. Mở Command Prompt trong thư mục đó:
   ```
   pip install -r requirements.txt
   ```
3. Tạo token: một chuỗi ngẫu nhiên dài ≥ 24 ký tự, ví dụ chạy
   `python -c "import secrets; print(secrets.token_urlsafe(32))"`.
4. Mở `chay.bat` bằng Notepad, thay `DOI-CHUOI-NAY-...` bằng token. Sửa `XIKE_SYMBOLS` nếu broker đặt tên khác (vd `XAUUSDm`), `XIKE_MAX_LOT=0` là không giới hạn lot (VPS vẫn chặn theo % rủi ro ở 🛡️ Bảo vệ tài khoản); muốn chặn cứng thì đặt số, vd `0.5`.
5. Bấm đúp `chay.bat`. Thấy dòng `XIKE MT5 Bridge chạy ở http://127.0.0.1:8787` là được.

Muốn tự chạy khi VPS khởi động lại: đặt lối tắt của MT5 và `chay.bat` vào thư mục `shell:startup`, và bật tự đăng nhập Windows.

## 3. Mở địa chỉ https (Cloudflare Tunnel, miễn phí)
Cần một tên miền đã thêm vào Cloudflare.
1. Cloudflare → Zero Trust → Networks → Tunnels → **Create a tunnel** → Cloudflared → đặt tên.
2. Chọn Windows, chạy lệnh cài nó đưa (chạy CMD bằng quyền Administrator).
3. Tab **Public Hostname**: subdomain `mt5`, domain của bạn, Service `HTTP` → `localhost:8787`.
4. Địa chỉ VPS của bạn là `https://mt5.ten-mien-cua-ban.com`.

Không cần mở cổng trên tường lửa Windows. `server.py` chỉ nghe ở `127.0.0.1`, ngoài Internet chỉ vào được qua tunnel.

## 4. Kết nối trong app
Tab **Biểu đồ → Cài đặt**:
1. **Địa chỉ VPS**: `https://mt5.ten-mien-cua-ban.com`; **Token**: chuỗi ở bước 2 → **Lưu và kết nối**.
   Dòng "Trạng thái MT5" hiện `MT5 chạy, chưa đăng nhập` là cầu nối đã thông.
2. **Đăng nhập MT5**: số tài khoản, mật khẩu, server (tên đúng như trong MT5, ví dụ `Exness-MT5Real8`) → **Đăng nhập MT5**.
3. Thấy `Đã đăng nhập TK ... · số dư ...` là xong. Khối tài khoản, lệnh mở, lịch sử tự cập nhật mỗi 20 giây.

App chỉ nhớ số tài khoản và server, **không lưu mật khẩu**; mật khẩu gửi một lần qua https tới VPS. MT5 trên VPS tự nhớ đăng nhập nếu bạn tích "Lưu mật khẩu" trong MT5.
Dùng **mật khẩu chỉ xem (investor)** nếu chỉ muốn xem; muốn đặt lệnh thì cần mật khẩu giao dịch (master).

## Dùng với Exness
- Tải MT5 từ trang cá nhân Exness (Personal Area), cài lên VPS, đăng nhập một lần và bật Algo Trading.
- **Server**: tên ghi trong email mở tài khoản hoặc trong Personal Area → tài khoản → Thông tin tài khoản, dạng `Exness-MT5Real...` (thật) hoặc `Exness-MT5Trial...` (demo). Phải gõ đúng y hệt.
- **Mật khẩu**: mật khẩu giao dịch của tài khoản MT5 (không phải mật khẩu đăng nhập web Exness). Đổi/đặt lại được trong Personal Area.
- **Tên mã vàng** theo loại tài khoản:
  - Standard: `XAUUSDm` · Standard Cent: `XAUUSDc`
  - Pro, Raw Spread, Zero: `XAUUSD`
  
  Xem đúng tên trong Market Watch của MT5, rồi điền vào `XIKE_SYMBOLS` trong `chay.bat` **và** ô Mã trong khung Đặt lệnh của app.
- Lot tối thiểu 0.01 (tài khoản Cent tính theo cent: 0.01 lot cent nhỏ hơn 100 lần).

## Cách 2: Exness Trader API (không cần MT5)
Cầu nối gọi thẳng API của Exness, VPS Linux hay Windows đều chạy được, không cần mở MT5.

1. Vào **Personal Area → Key Management** (exness-api.com) → tạo khoá:
   - Chọn đúng **một tài khoản**; quyền **Trading – Full** nếu muốn đặt lệnh, **Read-only** nếu chỉ xem.
   - Bật **giới hạn IP** và điền IP của VPS.
   - Lưu lại **API key** (`exnsk-...`) và tải **khoá riêng** (private key). Khoá riêng chỉ hiện một lần.
2. Lấy **Gateway URL** ở trang tài liệu Exness API (ô DNS / Gateway).
3. Chép file khoá riêng lên VPS (ví dụ `~/.xike/exness_private.pem`, `chmod 600`).
   **Không** dán khoá vào app, chat hay gửi cho ai.
4. Cài thư viện: `pip install -r requirements.txt` (cần `cryptography`).
5. Sửa và chạy `chay_exness.sh` (Linux) hoặc `chay_exness.bat` (Windows):
   `XIKE_MODE=exness`, `EXN_API_KEY`, `EXN_ACCOUNT_ID`, `EXN_GATEWAY`, `EXN_PRIVATE_KEY_FILE`, `XIKE_SYMBOLS=XAUUSDm`.
   Khi chạy thấy dòng `Exness API: đã kết nối tài khoản ...` là được.
6. Mở https bằng Cloudflare Tunnel như mục 3, rồi trong app: **Cài đặt → Tài khoản** điền địa chỉ + token → **Lưu và kết nối**.
   Chế độ này **không cần** nhập mật khẩu MT5.
7. Muốn biểu đồ XIKE dùng đúng giá tài khoản: **Cài đặt → Nguồn dữ liệu → Exness / MT5 (qua VPS)** → Tải nến.

| App báo | Cách sửa |
|---|---|
| Exness từ chối chữ ký / khoá | Sai API key, sai file khoá riêng, hoặc IP VPS chưa nằm trong giới hạn IP |
| Khoá chỉ đọc | Tạo khoá quyền Trading – Full để đặt lệnh |
| Mã ... không được phép | Thêm mã vào `XIKE_SYMBOLS` |

## Địa chỉ cố định miễn phí, không cần tên miền (Tailscale Funnel)
Trên VPS (PowerShell Admin):
```
iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/tailscale_co_dinh.ps1 | iex
```
- Cài Tailscale (dịch vụ Windows, tự chạy khi VPS bật).
- Mở địa chỉ `https://login.tailscale.com/...` mà script in ra bằng Chrome trên VPS, đăng nhập bằng Google, bấm Connect.
- Lần đầu có thể hiện thêm địa chỉ để bật Funnel: mở, bấm **Enable**.
- Xong có địa chỉ cố định dạng `https://ten-may.tenmang.ts.net`. Nhập vào app một lần.

## Địa chỉ cố định (không cần thẻ quốc tế)
1. Mua tên miền ở nhà cung cấp Việt Nam (Mắt Bão, PA Việt Nam, iNET, Tenten...), trả bằng chuyển khoản hoặc ví điện tử.
2. Tạo tài khoản dash.cloudflare.com (miễn phí) → **Add a domain** → gõ tên miền → gói **Free**.
   Cloudflare đưa 2 nameserver: vào trang quản lý tên miền ở nơi mua, thay nameserver bằng 2 cái đó. Chờ tới khi Cloudflare báo **Active**.
3. Trên VPS (PowerShell Admin):
```
iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/tunnel_co_dinh.ps1 | iex
```
   Nhập tên miền. Trình duyệt trên VPS mở trang Cloudflare: đăng nhập, bấm vào tên miền, bấm **Authorize**.
   Script tạo đường hầm `xike`, trỏ `mt5.<tên-miền>` vào cầu nối, cài cloudflared thành dịch vụ Windows (tự chạy khi VPS bật).
4. Trong app nhập `https://mt5.<tên-miền>` một lần.

## Tự chạy lại khi VPS khởi động lại
Chạy một lần trong PowerShell (Admin) trên VPS:
```
iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/tu_khoi_dong.ps1 | iex
```
- Hỏi **mật khẩu Windows** (mật khẩu Remote Desktop) để bật tự đăng nhập. Mật khẩu được Sysinternals Autologon lưu mã hoá, không để chữ rõ.
- Tạo lối tắt trong Startup: mỗi lần Windows đăng nhập sẽ chạy `khoi_dong.ps1`. Script này mở MT5, chạy XIKE Bridge, mở đường hầm Cloudflare, rồi **gửi địa chỉ https mới về app qua kênh cảnh báo ntfy**.
- Địa chỉ gửi đi có chữ ký HMAC bằng token. App tự kiểm tra chữ ký và tự đổi sang địa chỉ mới, không phải dán lại bằng tay. App phải mở thẻ **Cảnh báo** ít nhất một lần để biết tên kênh.
- Nhật ký khởi động: `C:\xike\khoi_dong.log`. Địa chỉ hiện tại: `C:\xike\DIA_CHI_VPS.txt`.

## Cảnh báo về điện thoại (ntfy)
Cầu nối (chế độ MT5) tự theo dõi trên VPS, kể cả khi app XIKE đang tắt:
- giá chạm mức đã đặt;
- tín hiệu EMA 34/80, TRIX 25/15, Stoch RSI PRO khi nến đóng (chọn khung trong app);
- lệnh mở, lệnh đóng (chạm SL, chạm TP, đóng tay) kèm lãi/lỗ.
- tin kinh tế mạnh sắp ra (Non-Farm, CPI, FOMC...): báo trước 15/30/60 phút và nhắc lại trước 5 phút.
  Lịch lấy từ ForexFactory (`https://nfs.faireconomy.media/ff_calendar_thisweek.json`), tải lại mỗi giờ, lưu ở `canh_bao_tin.json`.

Cài app **ntfy** (CH Play), bấm **+**, nhập đúng **tên kênh** hiện trong app XIKE → ⚙️ Cài đặt → 🔔 Cảnh báo, rồi bấm **Gửi thử**.
Tên kênh lưu trong `C:\xike\vps\canh_bao.json`. Ai biết tên kênh thì đọc được thông báo, nên giữ kín như mật khẩu.

### 📧 Gửi thêm qua Gmail
VPS gửi thêm một thư cho mỗi thông báo, tới Gmail của bạn (hoặc tối đa 3 địa chỉ khác). Chỉnh trong ⚙️ Cài đặt → 🔔 Cảnh báo → 📧 **Gửi thêm qua Gmail**.

1. Tạo **mật khẩu ứng dụng** Gmail (16 chữ cái, không phải mật khẩu đăng nhập Gmail): vào myaccount.google.com → **Bảo mật** → bật **Xác minh 2 bước** → mở **myaccount.google.com/apppasswords** → đặt tên XIKE → **Tạo** → chép 16 chữ hiện ra (dạng `abcd efgh ijkl mnop`).
2. Trong app: nhập Gmail gửi thư, dán mật khẩu ứng dụng, bấm **✉️ Gửi thư thử**. Không thấy thư trong Hộp thư đến thì xem Spam / Quảng cáo.
3. Tick **Gửi thông báo qua Gmail**. Chọn gửi **tất cả** hoặc **chỉ tin quan trọng**: giá chạm mức đặt, tin mạnh, sự cố VPS / MT5, cuối tuần, chạm SL, dời SL, sắp chạm TP, có thể quay đầu, Kết quả đổi chiều, AI có điểm vào. Mở lệnh, chạm TP, đóng tay thì chỉ báo trên điện thoại.

Mật khẩu ứng dụng chỉ lưu trên VPS (`C:\xike\vps\email_khoa.json`), app không đọc lại được. Đừng gửi mật khẩu này cho ai. Muốn thu hồi: xoá mật khẩu ứng dụng XIKE trong tài khoản Google.

VPS gửi qua `smtp.gmail.com` cổng 465. Nếu báo "VPS không kết nối được smtp.gmail.com", nhà cung cấp VPS đang chặn gửi thư: hỏi họ mở cổng 465.

**Tin nhắn SMS vào số điện thoại:** chưa làm, vì gửi SMS phải thuê dịch vụ trả phí (tính tiền mỗi tin). Thông báo ntfy / thông báo trong app XIKE đã hiện ngay trên điện thoại, kể cả khi app tắt.

## Lệnh đang chạy: sắp chạm TP, có thể quay đầu, tự dời SL
VPS theo dõi mọi lệnh đang mở (kể cả lệnh đặt tay trên MT5), chạy cả khi tắt app:
- 🎯 **Sắp chạm TP**: giá đi được 80% quãng từ giá vào tới TP (chọn 70/80/90% trong ⚙️ Cài đặt → 🔔 Cảnh báo → Lệnh đang chạy).
- ⚠️ **Có thể quay đầu**: chấm điểm trên nến vừa đóng (mặc định M15). Các dấu hiệu ngược lệnh gồm:
  - giá đóng qua EMA 34, MACD qua signal, TRIX qua đường tín hiệu (mỗi dấu hiệu 1 điểm);
  - Stoch RSI quay đầu từ vùng quá mua hoặc quá bán, nến nhấn chìm, nến rút râu tại đỉnh hoặc đáy, phá đáy/đỉnh 10 nến (mỗi dấu hiệu 1 điểm);
  - EMA 34 qua EMA 80 (2 điểm).

  Từ 3 điểm (giá đã đóng qua EMA 34) thì báo mức **chú ý**, từ 5 điểm thì báo mức **mạnh**. Mỗi lần vượt ngưỡng báo một lần, không báo lặp mỗi nến.
- 🤖 Bấm **🤖 AI** dưới lệnh để AI phân tích riêng lệnh đó: giữ, dời SL hoà vốn, chốt một phần hay đóng. Bật **AI tự phân tích** thì khi có cảnh báo quay đầu và app đang mở ở Biểu đồ hoặc Chat, AI tự phân tích một lần.
- 🛡️ **Tự dời SL** (mặc định tắt, bật trong 💰 Đặt lệnh → 🛡️ Tự dời SL). VPS sửa SL thật trên tài khoản:
  - bước 1: giá đi **1/2** quãng tới TP thì SL dời về còn **1/2** khoảng SL ban đầu;
  - bước 2: giá đi **2/3** quãng tới TP thì SL lên **khoá lãi 1/3** quãng TP.

  Các mức % chỉnh được. SL chỉ được dời về phía an toàn, không bao giờ nới ra xa. SL ban đầu của từng lệnh lưu ở `tu_doi_sl.json`, nên VPS khởi động lại cũng không dời nhầm. MT5 từ chối (thị trường đóng, tắt Algo Trading) thì app báo một lần và VPS tự thử lại sau mỗi 30 giây.

## 🛡️ Bảo vệ tài khoản: VPS từ chối lệnh vượt luật
Chỉnh trong app: 💼 Vị thế → 🛡️ **Bảo vệ tài khoản** (hoặc dòng 🛡️ trong khung Đặt lệnh). Mặc định đang bật với các mức sau:
- **Lỗ tối đa trong ngày 10%** số dư đầu ngày. Tính cả phần có thể mất:
  - lệnh đã đóng hôm nay;
  - lệnh đang mở và lệnh chờ, nếu chạm SL;
  - lệnh mới, nếu chạm SL.

  Vì vậy dù mọi lệnh cùng chạm SL, tổng lỗ cũng không vượt 10%. Lệnh làm vượt mức bị từ chối, kèm lot tối đa còn vào được.
- **Rủi ro mỗi lệnh tối đa 5%** số dư (lệnh nếu chạm SL).
- **Thua 3 lệnh liên tiếp** trong ngày thì nghỉ hết ngày. Lệnh lỗ rất nhỏ (dưới 0.1% số dư) coi như hoà vốn, không tính.

Cách VPS áp dụng luật:
- **Ngày giao dịch** tính từ 5h sáng tới 5h sáng hôm sau (giờ VN). Lỗ đã đóng chạm mức ngày (10%), hoặc thua đủ số lệnh liên tiếp, thì VPS không nhận lệnh mới tới 5h sáng hôm sau và báo về điện thoại. Lỗ đã đóng quá 70% mức ngày thì VPS báo trước một lần.
- **Nới SL ra xa** cũng bị kiểm tra như lệnh mới. Kéo SL về phía an toàn, đóng lệnh, đóng một phần thì luôn được.
- **Đổi luật:** siết luật có hiệu lực ngay. Nới luật (tắt, tăng %, tăng số lệnh) chỉ có hiệu lực ngay khi hôm nay chưa thua lệnh nào và không có lệnh đang lỗ. Nếu không, phải chờ tới 5h sáng hôm sau. Đặt lại như cũ để huỷ việc nới. Đặt 0 để tắt từng mức.

Luật lưu ở `bao_ve.json`. VPS chỉ chặn được lệnh gửi qua VPS (từ app, từ nút điền lệnh của AI). Lệnh đặt tay trong app MT5 thì không chặn được, nhưng vẫn được tính vào lỗ trong ngày.

## 🤖 AI trên VPS: tự chụp biểu đồ và phân tích, báo về điện thoại
VPS tự làm, kể cả khi tắt app. Mỗi khi một nến của khung đã chọn (mặc định M15) đóng mà:
- **MACD** (12, 26, 9) vừa cắt lên / xuống đường tín hiệu, hoặc
- **TRIX** (25, 15) vừa cắt lên / xuống đường tín hiệu, hoặc
- **Stoch RSI** đổi trạng thái: vượt lên 80, từ trên 80 xuống dưới 80, xuống dưới 20, từ dưới 20 lên qua 50 (tuỳ chọn, mặc định tắt: tích ô "Stoch RSI đổi trạng thái" trong app), hoặc
- **Lực mua / bán theo cột MACD** đổi trạng thái: cột thấp (nông) dần đủ 3 nến liền, tức lực đang yếu đi, coi chừng MACD cắt ngược; hoặc cột mạnh lên trở lại sau ít nhất 2 nến yếu dần (tuỳ chọn, mặc định tắt: tích ô "Lực MACD đổi trạng thái"),

thì VPS làm các bước dưới. Chạm EMA 34/80 và tín hiệu EMA không làm AI phân tích. Lý do gửi AI ghi rõ chỉ báo còn lại đang ở phía nào (cùng chiều hay chưa), % sức mạnh xu hướng theo cột MACD và trạng thái Stoch RSI, giống Kết quả XIKE.

Các bước:
1. Mở trang biểu đồ XIKE bằng Chrome chạy ngầm (`xike_chart.html`), chụp ảnh và lấy số liệu chỉ báo, lệnh đang mở.
2. Lấy **Bảng tín hiệu các chỉ báo** giống trong app: Kết quả XIKE, từng chỉ báo, lý do đứng ngoài, lưu ý, khung lớn (VPS tải nến khung lớn từ MT5), lịch tin mạnh, gợi ý SL/TP, Gann Fan, chấm điểm. AI phải bám theo Kết quả của bảng: bảng ĐỨNG NGOÀI thì không vào lệnh.
3. Gửi cho Gemini cùng **bộ quy tắc giao dịch XIKE có sẵn** (file `C:\xike\vps\quy_tac_xike.md`: Kết quả, lực MACD, đảo chiều sớm, khung lớn, giảm lot, SL/TP; sửa bằng Notepad là lần phân tích sau dùng ngay, chạy lại cai_dat.ps1 sẽ ghi đè bằng bản mới) và **quy tắc của bạn** (tab 📚 Quy tắc, bấm "📤 Gửi quy tắc" để đưa lên VPS).
4. Báo về điện thoại qua kênh cảnh báo: hướng BUY/SELL/ĐỨNG NGOÀI, entry, SL, TP và lý do.
5. Lưu kết quả. Mở app, kết quả hiện trong tab 💬 **Phân tích**, ảnh đã vẽ entry/SL/TP. Bấm **📋 Điền vào Đặt lệnh** để điền sẵn hướng, giá, SL, TP; bạn kiểm tra lot rồi bấm BUY/SELL hai lần để chốt.

Cài đặt trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → **🤖 AI trên VPS**:
- dán khoá Gemini (lấy ở aistudio.google.com → Get API key), chọn khung, tick **MACD cắt** và / hoặc **TRIX cắt**, bấm **Lưu**;
- bấm **▶️ Phân tích ngay** để thử.

Giới hạn để đỡ tốn lượt gọi AI: mỗi nến đóng xét một lần, tối đa 20 lần mỗi ngày (chỉnh được). MACD cắt khá thường xuyên: khung M5 có thể hơn 20 lần một ngày, khung M15 khoảng 10 lần, M30 khoảng 5 lần, H1 khoảng 3 lần.

Khoá Gemini lưu trong `C:\xike\vps\ai_khoa.json`, không bao giờ gửi ngược về app. Kết quả và ảnh nằm trong `ai_phan_tich.json` và thư mục `ai_anh` (giữ 60 lần gần nhất).

Chrome trên VPS dùng để chụp biểu đồ. VPS chưa có Chrome thì `cai_dat.ps1` tự tải Chromium (khoảng 150 MB).
Lỗi `Page.goto: Timeout 45000ms exceeded` (Chrome mở trang biểu đồ quá lâu, hay gặp khi VPS đang bận): từ bản này VPS không chờ tải trọn trang mà chỉ chờ khung biểu đồ sẵn sàng, mở không được thì tự đóng Chrome và thử lại thêm một lần. Vẫn lỗi thường xuyên thì khởi động lại VPS hoặc tắt bớt chương trình đang chạy trên VPS.
Gemini quá tải (`HTTP 503 ... high demand`, `429`) hoặc chờ quá lâu (`timed out`): không phải lỗi của bạn. VPS chờ mỗi lần gọi tối đa 3 phút; quá tải hoặc hết giờ thì đợi 15 giây, gọi lại model chính thêm một lần rồi mới sang model dự phòng. Vẫn không được thì 2 phút sau tự phân tích lại đúng nến đó một lần (nếu chưa có nến mới đóng), không bỏ mất tín hiệu; chỉ khi lần thử lại cũng lỗi mới gửi thông báo "AI trên VPS chưa chạy được". Hay gặp thì chọn model dự phòng khác dòng với model chính ở mục Model AI trên VPS.

Lỗi `HTTP 429` có hai loại, VPS tự phân biệt:
- **Quá giới hạn mỗi phút** (nhiều lượt gọi cùng lúc, hay gặp lúc nến H1 / H4 đóng): VPS chờ đúng số giây Gemini yêu cầu rồi gọi lại. Bot đang xét lệnh MẠNH mà AI chưa trả lời thì hỏi lại sau 2 phút, rồi sau 5 phút nữa (cùng nến đó).
- **Hết lượt miễn phí trong ngày**: VPS ghi "hết lượt miễn phí hôm nay" và không gọi model đó nữa tới khoảng 15:00 giờ VN (Google mở lượt mới). Gặp thường xuyên thì chọn model dự phòng khác (vd bản flash-lite, nhiều lượt hơn), giảm số lần phân tích của AI trên VPS, hoặc bật trả phí cho khoá Gemini.

## 🩺 Báo sự cố VPS / MT5
Hai lớp theo dõi, đều báo qua kênh cảnh báo ntfy:

**Cầu nối tự kiểm tra (mỗi 15 giây):**
- MT5 không trả lời: cầu nối tự kết nối lại mỗi phút.
- MT5 mất kết nối sàn, mất đăng nhập, hoặc tắt Algo Trading.
- Giá đứng yên quá 5 phút trong giờ thị trường mở. Thường do MT5 treo hoặc sàn ngắt.

Sự cố kéo dài 90 giây mới báo, để mạng chập chờn vài giây không gây báo nhầm. Chưa khắc phục thì nhắc lại sau mỗi 2 giờ. Khắc phục xong thì báo "✅ Hết sự cố". Xem sự cố hiện tại trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → 🩺 Sự cố VPS / MT5.

**Canh gác (`canh_gac.py`):** Windows chạy file này mỗi 5 phút qua tác vụ **XIKE canh gac**, do `cai_dat.ps1` tạo.
- Cầu nối tắt hoặc treo (không trả lời 2 lần, cách nhau 45 giây): tự tắt hẳn rồi mở lại `chay.bat`, sau đó báo về điện thoại. Mở lại tối đa 3 lần mỗi giờ. Quá 3 lần thì báo một lần để bạn vào VPS xem lỗi.
- MT5 (terminal64.exe) tắt 2 lần kiểm tra liền nhau: tự mở lại MT5.
- VPS vừa khởi động lại (Windows Update, nhà cung cấp bảo trì): báo một lần.

Nhật ký canh gác: `C:\xike\canh_gac.log`. Chạy thử (chỉ kiểm tra, không mở lại gì): `python C:\xike\vps\canh_gac.py --thu`.

**Giới hạn:** VPS tắt hẳn hoặc mất mạng thì không có gì gửi báo được. Khi đó app báo "Không kết nối được VPS" lúc bạn mở app. SL/TP đã đặt vẫn nằm trên sàn.

## 🤖 Bot giao dịch XIKE: tự vào lệnh và tự thoát lệnh
Bật trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → **🤖 Bot giao dịch XIKE** → tích **Bật bot** → bấm **💾 Lưu** hai lần (và quét vân tay nếu bật khoá app). Bot đặt lệnh **thật** trên tài khoản MT5 đang đăng nhập ở VPS, kể cả khi tắt app. Nên chạy trên tài khoản demo vài tuần trước.

Mỗi khi nến của khung đã chọn (mặc định M30) đóng:
1. Tính **Kết quả XIKE** giống hệt bảng Chỉ báo XIKE trong app (cả đảo chiều sớm). Sắp có tin mạnh thì đứng ngoài.
2. **Thoát lệnh** (tuỳ chọn, mặc định bật): bot đang giữ lệnh mà Kết quả đổi sang hướng ngược lại thì đóng lệnh.
3. **Vào lệnh**: Kết quả vừa đổi sang **MUA MẠNH / BÁN MẠNH** (tuỳ chọn; bỏ tích thì vào khi vừa đổi sang MUA / BÁN), rồi nhờ **AI trên VPS** xét theo 35 quy tắc XIKE (tuỳ chọn, cần khoá Gemini). AI cũng ra BUY / SELL cùng hướng mới vào.
   - SL / TP **cố định**: mặc định SL cách giá vào 20 giá, TP cách 20 giá (đổi được trong app), hoặc chọn **theo quy tắc J** của bảng (Gann Fan hoặc ATR: SL 1,5 ATR, TP 1,5 lần quãng SL).
   - Khung bot **cùng hướng với cả 2 khung lớn** (M30 cùng H1 và H4, thẻ Kết quả ghi "thuận cả 2 khung lớn"): **TP 50 giá** (đổi được, 0 = tắt).
   - Lệnh của bot **lời từ 20 giá** thì bot dời SL về đúng giá vào (hoà vốn) và báo về điện thoại (đổi được, 0 = tắt).
   - Mặc định bot **vào sớm** khi Kết quả vừa đổi sang MUA / BÁN (bỏ chọn "Chỉ vào khi MUA MẠNH / BÁN MẠNH"). Ba bộ lọc tuỳ chọn: khung lớn, EMA 34/80, MACD yếu. So sánh từng cách trên dữ liệu thật ở Bảng tín hiệu → Kiểm tra trên dữ liệu cũ → khối 🤖 Quy tắc bot trước khi bật.
   - Lot theo **% rủi ro** (mặc định 1% số dư nếu chạm SL), không vượt mức rủi ro của 🛡️ Bảo vệ tài khoản. Lot nhỏ nhất vẫn quá rủi ro thì bỏ qua.
   - Lệnh qua đủ luật Bảo vệ tài khoản như lệnh bấm tay (lỗ ngày, thua liên tiếp, rủi ro mỗi lệnh).
4. **AI theo dõi lệnh** (mặc định bật, mỗi 5 phút, chỉnh được 1 / 2 / 10 phút): bot đang giữ lệnh thì AI đọc số liệu nến đang chạy và các nến vừa đóng (Kết quả XIKE, lực cột MACD, Stoch RSI, TRIX, EMA 34 / 80 và giá có vừa chạm EMA không) cùng bộ quy tắc XIKE, trả **GIỮ** hoặc **ĐÓNG**. Chưa tới TP mà AI thấy tín hiệu đảo chiều thì bot đóng lệnh và báo về điện thoại. Mỗi lần tốn 1 lượt Gemini (chỉ gửi chữ, không chụp ảnh); hết lượt / Gemini quá tải thì phút đó bỏ qua, lệnh vẫn có SL / TP.
5. Giới hạn: mỗi lúc 1 lệnh, tối đa N lệnh mỗi ngày (giờ VN, mặc định 3), không vào lệnh khi còn dưới 60 phút là nghỉ cuối tuần.

Lệnh của bot có magic 14015 và ghi chú `XIKE bot` (lệnh bấm tay không bị bot đụng tới). Vào lệnh, thoát lệnh, bỏ qua (AI không đồng ý, đủ lệnh trong ngày...) đều báo về điện thoại và ghi trong nhật ký ở ô Bot. Nút **🛑 Tắt và đóng lệnh của bot** (bấm hai lần): tắt bot và đóng mọi lệnh bot đang giữ. Cài đặt lưu ở `C:\xike\vps\bot_xike.json`; sao lưu / khôi phục sang VPS mới giữ cài đặt nhưng để bot **tắt**.

## 🤖 Bot nến 5 phút: mục riêng, chạy độc lập với 🤖 Bot XIKE
Mở trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → nút **🤖 Bot 5 phút** (hoặc chạm dòng 🤖 Bot 5 phút ở màn Hệ thống). Đây là bot **riêng**: cài đặt, nhật ký, thống kê và magic đều tách khỏi 🤖 Bot XIKE (M30). **Mặc định TẮT** và **không dùng AI**, chỉ theo luật dưới đây.

Mỗi nến M5 (mở ở phút chia hết cho 5, giờ server MT5) được dựng từ 5 cây M1:
1. Khi cây M1 thứ **k** đóng (mặc định k = 2; ô "Vào lệnh" chọn "Cây nào đủ" thì cây M1 nào trong 4 cây đầu đủ điều kiện trước, mỗi nến chỉ vào 1 lệnh): **hướng nến = giá đóng cây M1 đó trừ giá mở nến M5**. Cao hơn là MUA, thấp hơn là BÁN. "Biên độ tối thiểu" (mặc định 0) là mức chênh phải đạt mới tính có hướng.
2. Lọc volume (tuỳ chọn, mặc định "Không lọc"): volume cây M1 đó phải cao hơn trung bình N cây M1 trước ("Trên TB N cây"), hoặc cao hơn cây liền trước ("Trên cây trước").
3. Có hướng thì vào lệnh cùng hướng, SL / TP cố định (mặc định SL 3 giá = 300 pip, TP 1 giá = 100 pip; 1 giá = 100 pip, 1 pip = 0,01). Lot theo **% rủi ro** (mặc định 1% số dư nếu chạm SL), không vượt mức rủi ro của 🛡️ Bảo vệ tài khoản; lot nhỏ nhất vẫn quá rủi ro thì bỏ qua và ghi lý do trong nhật ký. Lệnh qua đủ luật Bảo vệ tài khoản như lệnh bấm tay.
4. Chưa chạm SL / TP thì **đóng lệnh cuối nến M5** (mặc định 5 giây trước khi nến kết thúc, tắt được).
5. Giới hạn: mỗi lúc 1 lệnh; tối đa 10 lệnh thật mỗi ngày (giờ VN, đổi được); bỏ qua khi spread lớn hơn mức đặt (mặc định 0,6 giá, 0 = tắt); đứng ngoài khi thị trường vàng nghỉ hoặc còn dưới 2,5 phút là nghỉ, và khi có tin mạnh (tuỳ chọn, mặc định bật, cùng quy tắc 🤖 Bot XIKE). Giá không cập nhật quá 2 phút thì bot đứng yên. Bật bot giữa nến thì chờ nến kế (cây M1 đã đóng quá 20 giây thì bỏ lượt đó).

**Ba chế độ:** Tắt · 🧪 **Giả lập** · 🤖 **Bật thật**. Giả lập chạy đúng luật trên giá thật nhưng chỉ ghi kết quả giả định (không đặt lệnh, không báo về điện thoại), hiện ở ô "Giả lập hôm nay / tổng"; nên chạy giả lập vài ngày rồi mới bật thật. Bật thật: bấm **💾 Lưu** hai lần trong 8 giây (và quét vân tay nếu bật khoá app).

📊 **Kiểm tra nhanh** chạy luật đang nhập trên khoảng 14.000 cây M1 gần nhất của MT5 (tối đa ~10 ngày giao dịch), **không lưu cài đặt và không đặt lệnh**. Kết quả (số lệnh, tỉ lệ thắng, hướng nến M5 đúng bao nhiêu %, tổng số giá, spread đã tính) hiện ngay dưới dòng trạng thái. Một cây M1 chạm cả SL lẫn TP thì tính là chạm SL trước (thận trọng). Hướng nến M5 đoán đúng nhiều **chưa** có nghĩa là có lãi: spread và các lệnh đóng cuối nến ăn vào kết quả, nên xem tổng số giá. Với TP 1 giá / SL 3 giá, nếu lệnh nào cũng chạm TP hoặc SL thì phải thắng ít nhất 3 trên 4 lệnh mới hoà vốn (chưa tính spread). Luật này **chưa được chứng minh là có lãi**, hãy chạy Giả lập và Kiểm tra nhanh trước.

Lệnh thật của bot có magic **14016** và ghi chú `XIKE bot M5` (🤖 Bot XIKE dùng 14015; lệnh bấm tay và hai bot không đụng tới lệnh của nhau). Lệnh của bot M5 tự quản nên 🔔 Cảnh báo **không** dời SL, không báo "sắp chạm TP" và không báo đảo chiều cho lệnh này. Vào lệnh, thoát lệnh (chạm TP / SL hoặc hết nến) và lỗi đặt lệnh đều báo về điện thoại; ảnh biểu đồ lệnh vẽ ở khung M1, chú thích có "🤖 Bot M5"; báo cáo định kỳ có thêm dòng 🤖 Bot nến 5 phút. Nút **🛑 Tắt và đóng lệnh của bot** (bấm hai lần) tắt bot và chỉ đóng lệnh magic 14016. Cài đặt lưu ở `C:\xike\vps\bot_m5.json`; sao lưu / khôi phục sang VPS mới giữ cài đặt nhưng để bot **tắt**.

**Cập nhật lên bản có bot này:** chạy lại `cai_dat.ps1` trên VPS (chép luôn file `bot_m5.py`), rồi trong app ⚙️ Cài đặt → Cập nhật.

## 🧭 Báo khi Kết quả XIKE đổi sang MUA / BÁN
**Cách tính Kết quả** (bảng Chỉ báo XIKE trong app và VPS tính giống hệt nhau, trên nến đã đóng):
- **Xu hướng chính** theo **MACD**: MACD trên đường tín hiệu là tăng (nghiêng MUA), dưới là giảm (nghiêng BÁN).
- **TRIX** chỉ để xác nhận: cùng chiều MACD là tín hiệu mạnh hơn; ngược chiều thì Kết quả vẫn theo MACD, chỉ ghi lưu ý "tín hiệu yếu hơn, nên đánh lot nhỏ".
- **Stoch RSI** (K) theo luật của bạn:
  - Vượt lên **80**: **lực mua mạnh**.
  - Đang ở trên cao (từ 80, thường sát 100) mà xuống dưới **80**: **đang bán**. Giữ "đang bán" tới khi K lại vượt 80 hoặc xuống dưới 20.
  - Xuống dưới **20**: **lực bán mạnh**.
  - Đang dưới 20 mà lên qua **50**: **đang mua**. Lên khỏi 20 mà chưa qua 50 thì **chưa phải đang mua**. Giữ "đang mua" tới khi K xuống dưới 20 hoặc vượt 80.
- Ghép với MACD:
  - Stoch RSI cùng chiều MACD: Kết quả theo MACD. Ở vùng 80 (MACD tăng) hoặc vùng 20 (MACD giảm) là **MUA MẠNH / BÁN MẠNH**.
  - Ngược chiều MACD (ví dụ MACD tăng mà Stoch RSI đang bán, bán mạnh hoặc chưa qua 50): **ĐỨNG NGOÀI**.
  - **Đảo chiều sớm**: ngược chiều MACD nhưng lực MACD phía đó đang yếu đi (cột MACD vừa đóng nông / thấp hơn cột trước): lực bán MACD yếu đi + Stoch RSI đang mua / mua mạnh là **MUA**; lực mua MACD yếu đi + Stoch RSI đang bán / bán mạnh là **BÁN** ("chưa qua 50" không tính). Vào ngược MACD nên lot nhỏ, SL chặt; thẻ Kết quả và thông báo ghi "Đảo chiều sớm".
- Thẻ Kết quả có ô **Stoch RSI · mua / bán** giống ô MACD: thang 0–100 (vạch 20 / 50 / 80), đường K 40 nến gần nhất, trạng thái và từ mấy nến trước.
- Phần 🧪 Kiểm tra trên dữ liệu cũ có dòng "Bản trước: không đảo chiều sớm" để so quy tắc đảo chiều sớm với cách cũ, dòng "Bản trước" (chỉ xét vùng 80 / 20) và "Cách cũ hơn" (K từ 80 thì chặn Mua) để so lời / lỗ trên giá thật.

**% sức mạnh xu hướng theo cột MACD** (cột Hist = MACD − đường tín hiệu):
- Lấy độ cao cột MACD của nến vừa đóng, so với **200 cột gần nhất** (không kể màu xanh hay đỏ). Cột này cao hơn bao nhiêu % số cột đó thì xu hướng mạnh bấy nhiêu %. Ví dụ "Tăng 85%": cột xanh hiện tại cao hơn 85% số cột trong 200 nến.
- Từ **70%** là **mạnh**, 40–69% là **vừa**, dưới **40%** là **yếu**. Vừa cắt thì cột còn thấp nên % thấp, cột lớn dần thì % tăng.
- Kèm **cột cao dần N nến liền** (xu hướng đang mạnh lên) hoặc **cột thấp dần** (đang yếu đi, thấp dần từ 3 nến thì coi chừng MACD cắt ngược).
- Hiện ở: thẻ Kết quả (thanh đo Yếu / Vừa / Mạnh và 40 cột MACD gần nhất), chú thích ô MACD trên biểu đồ (theo nến đang chạm), số liệu gửi AI, tin báo của VPS.
- % chỉ để tham khảo, **không đổi** Kết quả MUA / BÁN / ĐỨNG NGOÀI. Dưới 40% thì Kết quả ghi lưu ý "xu hướng yếu, nên đánh lot nhỏ".

EMA 34/80 và khung lớn không tính vào Kết quả. Phần 🧪 Kiểm tra trên dữ liệu cũ có các dòng so sánh: chỉ vào khi MUA MẠNH / BÁN MẠNH, bản trước (Stoch RSI chỉ xét vùng 80 / 20), cách cũ hơn (Stoch RSI từ 80 chặn Mua, tới 20 chặn Bán), chờ cột MACD mạnh từ 70%, bỏ Stoch RSI (chỉ MACD), cần TRIX cùng chiều MACD, cách cũ.

**Báo về điện thoại:** mặc định tắt. Bật trong ⚙️ Cài đặt → 🔔 Cảnh báo → 🧭 **Kết quả XIKE đổi chiều**. Chọn được:
- khung nến (M5 tới H4);
- có tính tin mạnh không.

Mỗi khi nến của khung đã chọn đóng mà Kết quả vừa đổi sang MUA hoặc BÁN, VPS báo kèm:
- **Khung lớn**: Kết quả của 2 khung lớn hơn (vd M30 thì H1, H4), ✓ cùng hướng, ✗ ngược hướng, và tóm tắt thuận / ngược khung lớn (thẻ Kết quả trong app và widget cũng hiện);
- MACD ở phía nào và **% sức mạnh xu hướng** theo cột MACD, cột cao dần hay thấp dần; TRIX cùng chiều hay chưa;
- Stoch RSI K bao nhiêu và đang ở trạng thái nào (mua mạnh, đang mua, đang bán, bán mạnh);
- SL / TP gợi ý: SL 1.5 ATR, TP gấp 1.5 lần quãng SL;
- tỉ lệ thắng theo thống kê trên khoảng 1000 nến gần nhất.

Nếu bật tuỳ chọn tin mạnh thì không báo từ 30 phút trước tới 15 phút sau tin mạnh (Kết quả là ĐỨNG NGOÀI). Không còn luật giờ cấm 18h–22h. Mỗi đợt MACD cùng một phía báo tối đa **hai lần**: một lần khi Kết quả đổi sang MUA / BÁN, một lần khi Stoch RSI vừa vượt 80 / xuống 20 cùng chiều thành **MUA MẠNH / BÁN MẠNH** (nếu hai việc xảy ra cùng nến thì chỉ một tin "Kết quả đổi sang MUA MẠNH"). K ra vào vùng nhiều lần trong cùng đợt thì không báo lại. Đợt mới bắt đầu lúc Stoch RSI đang ngược chiều thì báo khi Stoch RSI quay sang cùng chiều. Kết quả đổi về ĐỨNG NGOÀI thì không báo. Chỉ là gợi ý: tự kiểm tra trước khi vào lệnh.

## ⏰ Cuối tuần: nhắc hoặc tự đóng lệnh
Vàng nghỉ từ khoảng **5h sáng thứ Bảy** tới **6h sáng thứ Hai** (giờ VN; mùa hè ở Mỹ sớm hơn 1 giờ). Chỉnh trong ⚙️ Cài đặt → 🔔 Cảnh báo → ⏰ **cuối tuần**:
- **Chỉ nhắc** (mặc định): còn lệnh mở thì báo trước 60 phút và 15 phút, kèm danh sách lệnh, lãi/lỗ, SL/TP.
- **Nhắc + tự đóng**: thêm việc VPS tự đóng mọi lệnh đang mở trước giờ nghỉ 5, 10, 15 hoặc 30 phút. Mỗi lệnh thử tối đa 3 lần. Đóng xong báo kết quả, đóng không được thì báo để bạn tự đóng.
  - Tuỳ chọn huỷ luôn lệnh chờ.

Chưa tính ngày lễ (Giáng sinh, Năm mới...): những ngày đó sàn có thể đóng sớm hơn.

## 📸 Ảnh biểu đồ lúc vào lệnh và lúc đóng lệnh
Mặc định bật. Chỉnh khung nến trong ⚙️ Cài đặt → 🔔 Cảnh báo → 📸 **Ảnh lệnh**. Áp dụng cho mọi lệnh, kể cả lệnh đặt tay trên MT5:
- Lệnh mở: VPS chụp biểu đồ XIKE có giá vào, SL, TP.
- Lệnh đóng: VPS chụp thêm một ảnh có điểm ra và lãi/lỗ. Lệnh giữ lâu thì VPS tự lên khung lớn hơn để thấy cả điểm vào lẫn điểm ra.

Xem ảnh ở đâu:
- 💼 Vị thế → Lịch sử → chạm vào lệnh: hiện hai ảnh "Lúc vào lệnh" và "Lúc đóng lệnh".
- Nhật Ký → **⬇️ Nhập lệnh từ MT5**: ngày nào chưa có ảnh thì tự gắn một ảnh ghép các lệnh trong ngày (tối đa 3 lệnh).
  - Trong hộp ghi ngày còn có nút **📈 Từ VPS** để lấy lại ảnh.

Ảnh lưu trong `C:\xike\vps\anh_lenh`, giữ 45 ngày.

## 📊 Báo cáo tuần
Mặc định VPS gửi lúc **9:00 sáng Chủ nhật** (giờ VN) về điện thoại qua kênh cảnh báo, và qua Gmail nếu đã bật Gmail. Chỉnh ngày (thứ Bảy / Chủ nhật), giờ, bật/tắt trong ⚙️ Cài đặt → 🔔 Cảnh báo → 📊 **Báo cáo tuần**. Có nút **Gửi báo cáo ngay** và **Xem bản gần nhất**.

Báo cáo lấy từ lịch sử lệnh thật trên MT5 (tuần tính từ 0:00 thứ Hai giờ VN), không cần mở app:
- Lãi/lỗ tuần (và % tài khoản), so với tuần trước, số dư.
- Số lệnh, tỉ lệ thắng, lãi/lỗ trung bình, hệ số lợi nhuận, Mua/Bán riêng, sụt giảm lớn nhất.
- Lệnh tốt nhất và tệ nhất.
- Theo giờ vào lệnh (phiên Á, Âu, Mỹ, đêm khuya): phiên nào hay thua nhất, ngày tệ nhất.
- Lệnh vào cùng chiều / ngược chiều / lúc đứng ngoài **Kết quả XIKE** (khung của mục 🧭).
- **Lỗi hay mắc**: vào lệnh không có SL, vào lại trong 15 phút sau lệnh thua, tăng lot sau lệnh thua, giữ lệnh thua lâu hơn lệnh thắng (gồng lỗ), lãi trung bình nhỏ hơn lỗ trung bình, ngày vào từ 10 lệnh, vào ngược Kết quả XIKE mà lỗ, thua liên tiếp, bị sàn cắt lệnh. Kèm 3 việc nên làm tuần tới.

VPS tắt đúng giờ gửi thì gửi bù khi chạy lại (trong tuần đó).

## 📱 Widget màn hình chính
Widget kiểu Viễn tưởng (giống màn hình Hệ thống: góc khung xanh neon, logo lục giác, chữ phát sáng): giá vàng MT5, giá tăng/giảm so với đầu ngày, Kết quả XIKE trên nến vừa đóng kèm thanh sức mạnh xu hướng 10 vạch, số lệnh mở và tổng lãi/lỗ. Cập nhật **mỗi giây** khi màn hình sáng, màn hình tắt thì ngừng để đỡ tốn pin. Chạm vào widget là mở app. Widget chỉ để xem, không đặt lệnh.

Cài một lần (cần APK mới):
1. Tải APK mới nhất GitHub tự build: https://github.com/nguyenthanhtuyen14qn-maker/XIKE-/releases/download/aixike-apk/AIXIKE.apk → cài đè (xem `aixike-android/README.md`). Hoặc build trong Code On the Go với code trong thư mục `aixike-android`.
2. Mở app XIKE một lần (để app gửi địa chỉ VPS và token cho widget).
3. Nhấn giữ chỗ trống trên màn hình chính → **Tiện ích** (Widgets) → **AI XIKE** → kéo widget ra.

Trong app: ⚙️ Cài đặt → 🏦 Tài khoản → 📱 **Widget màn hình chính** cho biết widget đã chạy chưa, và có ô **Ẩn số tiền lãi/lỗ**. Nên để AI XIKE ở chế độ pin **Không hạn chế** để Android không tắt phần chạy ngầm. Khi VPS đổi địa chỉ, widget tự nhận địa chỉ mới nếu đang bật 📲 thông báo trong app (tin địa chỉ mới có chữ ký bằng token).

## 💾 Đổi sang VPS mới: khôi phục cài đặt

App tự sao lưu cài đặt trên VPS mỗi ngày (khi kết nối VPS) và cất trong điện thoại, đã mã hoá: kênh thông báo, cảnh báo giá, Gmail (cả mật khẩu ứng dụng), khoá Gemini, AI trên VPS, Bảo vệ tài khoản, Tự dời SL, Ảnh lệnh. App không hiện khoá và mật khẩu ra. Xem ở **Cài đặt → 🏦 Tài khoản → 💾 Sao lưu cài đặt VPS** (có nút **Sao lưu ngay**).

Khi đổi VPS:
1. Trên VPS mới: cài như lần đầu (chạy lệnh cài một dòng, mở địa chỉ https).
2. Trong app: nhập địa chỉ và token của VPS mới → **Lưu và kết nối**.
3. App thấy VPS mới chưa có cài đặt sẽ hỏi **♻️ Khôi phục cài đặt từ VPS cũ?** → bấm **Khôi phục** → quét vân tay.
4. Nếu MT5 trên VPS mới chưa đăng nhập, Bảo vệ tài khoản sẽ tự khôi phục sau khi đăng nhập MT5 xong.

Bảo vệ tài khoản khôi phục theo đúng luật thường: nới luật khi hôm nay đã thua thì vẫn chờ tới ngày giao dịch sau. Quy tắc cho AI trên VPS lấy từ tab 📚 Quy tắc của app.

## ☁️ Đổi điện thoại: sao lưu toàn bộ lên Supabase

Trong app: **Cài đặt → 🏦 Tài khoản → ☁️ Sao lưu lên Supabase** → đặt **mật khẩu sao lưu** (ít nhất 8 ký tự, ghi ra giấy) → **Bật và sao lưu**. Từ đó mỗi ngày app tự gửi lên Supabase của bạn: Nhật Ký (cả ảnh), lịch sử chat AI, cài đặt app, địa chỉ + token VPS, cài đặt VPS (cả khoá Gemini, mật khẩu Gmail).

- Mọi thứ được khoá bằng mật khẩu sao lưu ngay trên điện thoại rồi mới gửi đi; Supabase chỉ giữ bản đã khoá (bảng `xike_sao_luu`, không đọc thẳng được). **Quên mật khẩu sao lưu thì không khôi phục được.**
- Điện thoại mới: cài app → 🔑 nhập địa chỉ và khoá Supabase như lần đầu → vào thẻ ☁️ nhập mật khẩu sao lưu → **♻️ Khôi phục** → đóng hẳn app rồi mở lại. Khoá Gemini / Claude của app thì nhập lại.
- Nếu Nhật Ký trên máy bỗng ít hơn nhiều so với bản trên Supabase (vd vừa cài lại app), app không tự ghi đè mà báo để bạn chọn.

## Lỗi thường gặp
| App báo | Cách sửa |
|---|---|
| Không kết nối được VPS | Sai địa chỉ, tunnel chưa chạy, hoặc `chay.bat` đã tắt |
| Sai token | Token trong app khác token trong `chay.bat` |
| MT5 chưa sẵn sàng (Không mở được MT5) | Mở MT5 trên VPS, hoặc điền `MT5_PATH` trong `chay.bat` |
| Đăng nhập thất bại | Sai số tài khoản / mật khẩu / tên server |
| Sai quá nhiều lần | Đợi 10 phút (chặn đoán mật khẩu) |
| MT5 đang tắt Algo Trading | Bấm nút Algo Trading trong MT5 trên VPS |
| Mã ... không được phép | Thêm mã vào `XIKE_SYMBOLS` |

## An toàn
- Ai có địa chỉ + token là xem và đặt lệnh được: không chia sẻ, đổi token nếu lộ.
- VPS chặn thêm: chỉ mã trong `XIKE_SYMBOLS`, lot ≤ `XIKE_MAX_LOT` (nếu đặt > 0), rủi ro theo 🛡️ Bảo vệ tài khoản, bắt buộc SL đúng phía giá, chặn gửi trùng.
- Thử bằng tài khoản **demo** trước.
