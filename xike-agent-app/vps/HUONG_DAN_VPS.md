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
- số liệu thực tế khi tin ra (ví dụ "CPI lõi: thực tế 0.4%, dự báo 0.3%, cao hơn dự báo → thường làm USD mạnh lên, vàng dễ giảm").
  Lịch ForexFactory miễn phí không có số thực tế, nên VPS hỏi **cả 2 nguồn cùng lúc, bên nào có số trước thì lấy bên đó**:
  1. **Lịch kinh tế có sẵn trong MT5** (nhanh nhất, thường vài giây sau giờ ra tin): dịch vụ MT5 **XikeLich**
     (`mt5\XikeLich.mq5`) đọc lịch mỗi giây và ghi `%APPDATA%\MetaQuotes\Terminal\Common\Files\xike_lich.json`.
     Lúc tin sắp / vừa ra, cầu nối đọc file này mỗi giây. Lệnh cài đặt tự chép và biên dịch XikeLich vào MT5;
     **lần đầu bạn bật một lần**: MT5 → **Ctrl+N** (Bộ điều hướng) → **Dịch vụ (Services)** → chuột phải **XikeLich**
     → **Add Service (Thêm dịch vụ)** → OK. Từ đó MT5 mở lên là XikeLich tự chạy. Cập nhật bản mới: chuột phải dịch vụ đang chạy → Stop rồi Start.
  2. **Lịch TradingView** (`https://economic-calendar.tradingview.com/events`): hỏi song song (luồng riêng, không làm chậm
     việc đọc lịch MT5). Tin bạn theo dõi: từ giây thứ 5 sau giờ ra tin, 10 giây / lần trong 3 phút đầu, rồi thưa dần.
     Tin khác: sau 20 giây (2,5 phút nếu XikeLich đang chạy).
  Tab 📰 Tin tức ghi nguồn và số giây từ giờ ra tin tới lúc có số ("lịch MT5, có số sau 4 giây").
  Tắt báo được ở tab 📰 Tin tức → "Báo số liệu thực tế ngay khi tin ra". Đổi nguồn dự phòng bằng biến môi trường `XIKE_ACTUAL_URL`,
  chỉ đường dẫn file lịch MT5 khác bằng `XIKE_MT5_CAL`.
  Gợi ý vàng chỉ là phản ứng thường gặp (tin USD), không phải chắc chắn: vài phút đầu giá hay giật cả hai chiều.

Mỗi thông báo giao dịch (Kết quả đổi MUA / BÁN, tín hiệu chỉ báo, chạm giá, mở / đóng lệnh, sắp chạm TP, lệnh có thể quay đầu)
gửi kèm **📋 Bảng tín hiệu** của nến vừa đóng, giống bảng hiện khi chạm vào nến trong app: Kết quả, MACD (cột %, lực mua / bán),
Stoch RSI (trạng thái, K), rồi TRIX, EMA 34/80, BOLL và mẫu nến (tham khảo). Khung theo khung Kết quả (mặc định M30), riêng thông báo
tín hiệu / quay đầu theo khung của thông báo đó. Giờ nến ghi theo giờ VN.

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
- 🤖 Bấm **🤖 AI** dưới lệnh để AI phân tích riêng lệnh đó: giữ, dời SL hoà vốn, chốt một phần hay đóng. Bật **AI tự phân tích** thì khi có cảnh báo quay đầu và app đang mở ở Biểu đồ, AI tự phân tích một lần. App không tự chuyển màn: xong thì hiện thanh báo nhỏ và chấm ở nút AI, bấm **Xem** mới mở.
- 🛡️ **Tự dời SL** (mặc định tắt, bật trong 💰 Đặt lệnh → 🛡️ Tự dời SL). VPS sửa SL thật trên tài khoản:
  - bước 1: giá đi **1/2** quãng tới TP thì SL dời về còn **1/2** khoảng SL ban đầu;
  - bước 2: giá đi **2/3** quãng tới TP thì SL lên **khoá lãi 1/3** quãng TP.

  Các mức % chỉnh được. SL chỉ được dời về phía an toàn, không bao giờ nới ra xa. SL ban đầu của từng lệnh lưu ở `tu_doi_sl.json`, nên VPS khởi động lại cũng không dời nhầm. MT5 từ chối (thị trường đóng, tắt Algo Trading) thì app báo một lần và VPS tự thử lại sau mỗi 30 giây.

## 🛡️ Bảo vệ tài khoản: VPS từ chối lệnh vượt luật
Chỉnh trong app: 💼 Vị thế → 🛡️ **Bảo vệ tài khoản** (hoặc dòng 🛡️ trong khung Đặt lệnh). Mặc định đang bật với các mức sau (luật của bạn: SL mỗi lệnh 20 giá, mỗi lệnh 10% tài khoản, 1 ngày tối đa 5 lệnh, lỗ ngày chạm 10% thì nghỉ; bản mới tự chuyển sang các mức này một lần):
- **Lỗ tối đa trong ngày 10%** số dư đầu ngày. Tính cả phần có thể mất:
  - lệnh đã đóng hôm nay;
  - lệnh đang mở và lệnh chờ, nếu chạm SL;
  - lệnh mới, nếu chạm SL.

  Vì vậy dù mọi lệnh cùng chạm SL, tổng lỗ cũng không vượt 10%. Lệnh làm vượt mức bị từ chối, kèm lot tối đa còn vào được.
- **Rủi ro mỗi lệnh tối đa 10%** số dư (lệnh nếu chạm SL).
- **Tối đa 5 lệnh một ngày**: tính lệnh đã vào hôm nay cộng lệnh chờ đang đặt. Đủ 5 thì VPS không nhận lệnh mới tới 5h sáng hôm sau (huỷ bớt lệnh chờ thì đặt được).
- **🧭 Không vào lệnh ngược xu hướng RSI M30** (Stoch RSI, tính trên nến M30 đã đóng):
  - Đang mua / Mua mạnh: không nhận lệnh BÁN.
  - Đang bán / Bán mạnh: không nhận lệnh MUA. Từ dưới 20 đi lên mà chưa qua 50 thì vẫn chưa cho MUA.
  - Tính cả lệnh chờ Limit / Stop: ngược chiều thì không đặt được; đang chờ mà RSI đổi sang ngược chiều thì VPS huỷ và báo về điện thoại.
  - Lệnh đang mở giữ nguyên, VPS không tự đóng.
- **Thua 3 lệnh liên tiếp** trong ngày thì nghỉ hết ngày. Lệnh lỗ rất nhỏ (dưới 0.1% số dư) coi như hoà vốn, không tính.

Cách VPS áp dụng luật:
- **Ngày giao dịch** tính từ 5h sáng tới 5h sáng hôm sau (giờ VN). Lỗ đã đóng chạm mức ngày (10%), hoặc thua đủ số lệnh liên tiếp, thì VPS không nhận lệnh mới tới 5h sáng hôm sau và báo về điện thoại. Lỗ đã đóng quá 70% mức ngày thì VPS báo trước một lần.
- **Nới SL ra xa** cũng bị kiểm tra như lệnh mới. Kéo SL về phía an toàn, đóng lệnh, đóng một phần thì luôn được.
- **Sửa luật phải chờ đủ 30 ngày.** Bật, tắt, tăng hay giảm mức nào cũng vậy. Luật mới có hiệu lực từ 5h sáng của ngày giao dịch đầu tiên sau khi đủ 30 ngày; trong lúc chờ VPS vẫn theo luật cũ. Thẻ 🛡️ ghi luật nào đã hẹn đổi, từ ngày nào, và có nút **Huỷ hẹn** (huỷ thì được ngay). Hẹn lại mức khác thì tính 30 ngày từ đầu. Luật mới có hiệu lực thì VPS báo về điện thoại. Đặt 0 để tắt từng mức.
- **Số ngày chờ chỉ tăng, không giảm.** VPS nhớ số ngày lớn nhất từng dùng, bản cập nhật ghi số nhỏ hơn thì không có tác dụng. Tăng số ngày thì các luật đang hẹn đổi cũng phải chờ theo số mới.
- Riêng **VPS mới cài** thì lần đặt luật đầu tiên có hiệu lực ngay, sau đó mới phải chờ 30 ngày.

**Khung Đặt lệnh trong app:** SL mặc định cách giá vào **20 giá (200 pip)**, TP cách **20 giá**, cả hai chạy theo giá cho tới lúc gửi. Số lô tự tính để chạm SL mất không quá ô Rủi ro (mặc định 10% số dư) và không quá mức 🛡️ còn cho phép; gõ hoặc bấm −/+ ở ô lô là tự chọn lô. Nút **🛡️ SL 20 giá** trả về mặc định. Ví dụ số dư 224 USD: 10% = 22.4 USD, lô 0.01 với SL 20 giá mất khoảng 20 USD.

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
3. Gửi cho Gemini cùng **bộ quy tắc giao dịch XIKE có sẵn** (file `C:\xike\vps\quy_tac_xike.md`: Kết quả MACD, Stoch RSI cùng chiều, xu hướng EMA 34/80, lực MACD, khung lớn, giảm lot, SL/TP; sửa bằng Notepad là lần phân tích sau dùng ngay, chạy lại cai_dat.ps1 sẽ ghi đè bằng bản mới) và **quy tắc của bạn** (tab 📚 Quy tắc, bấm "📤 Gửi quy tắc" để đưa lên VPS).
4. Báo về điện thoại qua kênh cảnh báo: hướng BUY/SELL/ĐỨNG NGOÀI, entry, SL, TP và lý do. SL và TP luôn cách entry 20 giá (luật đặt lệnh); AI trả mức khác thì VPS sửa lại và ghi dòng 📏 cuối bài.
5. Lưu kết quả. Mở app, kết quả hiện trong tab 💬 **Phân tích**, ảnh đã vẽ entry/SL/TP. Bấm **📋 Điền vào Đặt lệnh** để điền sẵn hướng, giá, SL, TP; bạn kiểm tra lot rồi bấm BUY/SELL hai lần để chốt.

Cài đặt trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → **🤖 AI trên VPS**:
- dán khoá Gemini (lấy ở aistudio.google.com → Get API key), chọn khung, tick **MACD cắt** và / hoặc **TRIX cắt**, bấm **Lưu**;
- bấm **▶️ Phân tích ngay** để thử.

Giới hạn để đỡ tốn lượt gọi AI: mỗi nến đóng xét một lần, tối đa 20 lần mỗi ngày (chỉnh được). MACD cắt khá thường xuyên: khung M5 có thể hơn 20 lần một ngày, khung M15 khoảng 10 lần, M30 khoảng 5 lần, H1 khoảng 3 lần.

Khoá Gemini lưu trong `C:\xike\vps\ai_khoa.json`, không bao giờ gửi ngược về app. Kết quả và ảnh nằm trong `ai_phan_tich.json` và thư mục `ai_anh` (giữ 60 lần gần nhất).

Chrome trên VPS dùng để chụp biểu đồ. VPS chưa có Chrome thì `cai_dat.ps1` tự tải Chromium (khoảng 150 MB).
Lỗi `Page.goto: Timeout 45000ms exceeded` (Chrome mở trang biểu đồ quá lâu, hay gặp khi VPS đang bận): từ bản này VPS không chờ tải trọn trang mà chỉ chờ khung biểu đồ sẵn sàng, mở không được thì tự đóng Chrome và thử lại thêm một lần. Vẫn lỗi thường xuyên thì khởi động lại VPS hoặc tắt bớt chương trình đang chạy trên VPS.
Gemini quá tải (`HTTP 503 ... high demand`, `429`) hoặc chờ quá lâu (`timed out`): không phải lỗi của bạn. VPS chờ mỗi lần gọi tối đa 3 phút; quá tải hoặc hết giờ thì đợi 15 giây, gọi lại model chính thêm một lần rồi mới sang model dự phòng. Vẫn không được thì 2 phút sau tự phân tích lại đúng nến đó một lần (nếu chưa có nến mới đóng), không bỏ mất tín hiệu; chỉ khi lần thử lại cũng lỗi mới gửi thông báo "AI trên VPS chưa chạy được". Hay gặp thì chọn model dự phòng khác dòng với model chính ở mục Model AI trên VPS.

**🧠 Agent** khi Gemini quá tải: thử lại sau 4 giây, vẫn lỗi thì tự sang model dự phòng; mọi model đều quá tải thì nghỉ 12 giây rồi thử thêm một vòng, vẫn không được mới báo lỗi. Đang hỏi dở mà quá tải thì hỏi lại từ đầu bằng model dự phòng (trừ khi đã soạn đề xuất lệnh hoặc đã ghi nhớ). Nhiều khoá Gemini không giúp được lỗi này, vì cả hệ thống của Google đang nghẽn.

Lỗi `HTTP 429` có hai loại, VPS tự phân biệt:
- **Quá giới hạn mỗi phút** (nhiều lượt gọi cùng lúc, hay gặp lúc nến H1 / H4 đóng): VPS chờ đúng số giây Gemini yêu cầu rồi gọi lại.
- **Hết lượt miễn phí trong ngày**: VPS ghi "hết lượt miễn phí hôm nay" và không gọi model đó nữa tới khoảng 15:00 giờ VN (Google mở lượt mới). Gặp thường xuyên thì chọn model dự phòng khác (vd bản flash-lite, nhiều lượt hơn), giảm số lần phân tích của AI trên VPS, hoặc bật trả phí cho khoá Gemini.

## 🔑 Đổi token sang chuỗi dễ gõ tay
Không dán được token từ VPS sang điện thoại (app báo "Sai token")? Chạy trong PowerShell (Admin) trên VPS:
`iwr -useb https://raw.githubusercontent.com/nguyenthanhtuyen14qn-maker/XIKE-/claude/new-session-seevus/xike-agent-app/vps/doi_token.ps1 | iex`
Script tạo token mới chỉ có chữ thường và số (bỏ l, o, i, 0, 1), chia 6 nhóm 5 ký tự, ghi vào chay.bat + TOKEN.txt và mở lại
XIKE Bridge. Gõ token đó (cả dấu gạch ngang) vào app: Cài đặt → Tài khoản → ô Token → Lưu và kết nối. Không chụp màn hình token.

## 🗣️ Hỏi AI bằng giọng nói (tab AI)

Cần bản app Android mới (APK) một lần; phần nghe và đọc do điện thoại làm, không tốn thêm tiền AI.

- Bấm **nút micro tròn màu xanh** trong ô nhập (💬 Chat AI hoặc 🧠 Agent VPS), nói câu hỏi: chữ hiện dần, nói xong app tự gửi và **đọc to câu trả lời**. Lần đầu điện thoại hỏi quyền micro: bấm Cho phép.
- **🔊 Đọc** dưới mỗi câu trả lời để nghe lại; **⏹ Dừng** để ngừng.
- **🔁 Liên tục**: đọc xong tự nghe câu tiếp theo. Nói "dừng", "thôi" hoặc "tạm biệt" để kết thúc.
- **Ấn giữ nút micro nửa giây**: mở bảng **Chọn giọng đọc**. Chạm một giọng là nghe thử và dùng luôn.
  - **✨ Giọng AI của Google**: Zephyr (nữ, tươi sáng, mặc định), Erinome (nữ, rõ ràng), Leda (nữ, trẻ trung), Kore (nữ, chắc chắn), Iapetus (nam, rõ ràng), Charon (nam, kiểu đọc tin). Dùng khoá Gemini trên VPS, tối đa 150 lượt đọc mỗi ngày; câu trả lời ngắn tốn 1 lượt, nghe lại câu vừa đọc và nghe thử lại thì thường không tốn thêm. Cần VPS bản mới.
  - **📱 Giọng trong máy**: đọc ngay, không tốn lượt. Giọng AI hết lượt, quá tải hoặc mất mạng thì app tự đọc tiếp bằng giọng này và ghi lý do.
- Cài đặt → 🧠 AI Agent → **🗣️ Giọng nói**: cũng chọn được giọng (giọng máy "nét, cần mạng" thường trong nhất), độ trong (giọng trong máy), tốc độ, đọc to cả khi gõ chữ, tải giọng Việt. Đổi mục nào app đọc thử ngay mục đó. Mạng yếu thì app tự đọc tiếp bằng giọng không cần mạng.
- Giọng nói chỉ để hỏi đáp. Agent soạn đề xuất thì app nhắc xem màn hình và ngừng nghe: gửi lệnh vẫn phải bấm ✅ và quét vân tay.
- Rời tab AI, tắt màn hình hoặc chuyển app khác thì micro và giọng đọc tắt ngay.
- VPS bản mới: câu hỏi bằng giọng nói được Agent trả lời ngắn 3-6 câu cho dễ nghe (VPS cũ vẫn trả lời, nhưng dài hơn).

## 🧠 AI Agent: trợ lý có bộ công cụ, tự lấy số liệu trên VPS
Mở app → tab **AI** → nút **🧠 Agent VPS**. Hỏi bằng lời thường ("H1 với H4 đang thế nào?", "lệnh của tôi nên giữ không?",
"hôm nay tôi thua vì sao?"). Agent tự chọn công cụ, gọi nhiều bước rồi mới trả lời; app hiện từng bước Agent đang làm:
- 💲 giá · 🕯️ nến các khung · 📋 bảng tín hiệu XIKE (Kết quả, MACD, Stoch RSI, TRIX, EMA 34/80, BOLL, ⚡ cảnh báo đặc biệt, ATR, khung lớn, tin mạnh)
- 🧭 Kết quả XIKE mọi khung M5 → D1 · 📸 chụp ảnh biểu đồ XIKE (chậm, chỉ khi cần nhìn hình) · 📰 lịch tin (số thực tế, tin sắp ra)
- 💰 tài khoản + 🛡️ Bảo vệ (còn được lỗ bao nhiêu hôm nay) · 📂 lệnh đang mở / lệnh chờ · 📜 lịch sử · 📊 báo cáo kèm lỗi hay mắc
- 📏 quy tắc XIKE + quy tắc riêng của bạn · 🤖 các lần AI trên VPS phân tích gần đây · 📝 ghi nhớ điều bạn dặn (lần sau vẫn nhớ)
**Biểu 30 phút (M30):** mỗi khi bạn hỏi về M30, gửi ảnh biểu đồ, hoặc Agent tự xem nến / ảnh M30 hay soạn lệnh mới, VPS luôn kèm
**bảng chỉ báo XIKE M30** để Agent đối chiếu (app hiện bước "📋 Đối chiếu bảng chỉ báo M30 + xu hướng BOLL"). Bảng có 2 dòng 📐: xu hướng theo BOLL 20/2 (đường giữa dốc
lên / xuống qua 5 nến, giá trên / dưới đường giữa, dải mở rộng / bó hẹp: TĂNG, GIẢM, MẠNH, ĐI NGANG, ĐANG ĐỔI CHIỀU) và kết luận sau khi so với EMA 34/80.
Xu hướng chỉ để tham khảo, không đổi Kết quả. Lệnh ngược bảng hoặc bảng đang đứng ngoài thì
Agent phải nói rõ.

Agent **không tự đặt, sửa hay đóng lệnh**. Khi bạn muốn vào / sửa / đóng lệnh (hoặc lệnh đang mở cần bảo vệ), Agent chỉ **soạn đề xuất**:
🧾 vào lệnh (thị trường / Limit / Stop, VPS tự tính lot theo % rủi ro mặc định và phần lỗ còn được phép hôm nay của 🛡️ Bảo vệ),
sửa SL / TP, đóng cả hoặc một phần, huỷ lệnh chờ. VPS kiểm tra trước (SL / TP đúng phía, 🛡️ Bảo vệ) rồi lưu đề xuất, KHÔNG gửi sang MT5.
**SL / TP của đề xuất vào lệnh:** VPS luôn đặt SL 20 giá, TP 20 giá tính từ giá vào (giống khung Đặt lệnh), thẻ ghi "theo mặc định". Muốn mức khác
thì nói rõ trong câu hỏi, ví dụ "Soạn lệnh bán, SL 15 giá, TP 30 giá" hoặc "SL 3644, TP 3600".
**Bấm ✅ thì tính lại:** với lệnh thị trường, VPS tính lại SL / TP theo giá lúc bạn bấm ✅ nên luôn đúng 20 / 20, thẻ ghi mức đã gửi. Mức bạn tự nêu và lệnh chờ
giữ nguyên. Giá đã chạy qua SL hoặc TP lúc soạn thì VPS không gửi, hỏi Agent soạn lại.
Trong Chat hiện thẻ đề xuất (giá, SL, TP, R:R, rủi ro bằng tiền, lý do, giờ hết hạn): bấm **✅ Xác nhận gửi (vân tay)** → quét vân tay →
app gửi qua đúng cổng đặt / sửa / đóng lệnh như lệnh tay (vẫn qua 🛡️ Bảo vệ); bấm **Bỏ qua** thì thôi. Đề xuất hết hạn sau 10 phút
(chỉnh được), gửi lỗi thì thẻ báo lý do và cho thử lại. Lần hỏi sau Agent biết đề xuất nào bạn đã gửi / bỏ qua.

Cài đặt: ⚙️ Cài đặt → 🔔 Cảnh báo → nút **🧠 Agent**:
- Bộ não **Gemini** (mặc định): dùng khoá Gemini và model của thẻ 🤖 AI trên VPS, miễn phí nhưng có giới hạn lượt mỗi ngày.
- Bộ não **Claude**: dán khoá Claude (tạo ở console.anthropic.com, mục API Keys, trả phí theo lượt). Model: Opus 5.5 (mặc định),
  Sonnet 5.5 (rẻ hơn), Haiku 5.5 (rẻ nhất), Fable 5.2 (mạnh nhất, đắt nhất); mức suy nghĩ Nhanh / Vừa / Kỹ. Khoá chỉ lưu trên VPS
  (agent_khoa.json), app chỉ thấy 4 ký tự cuối. Khi Claude từ chối vì bộ lọc an toàn, máy chủ Claude tự chạy lại bằng model dự phòng.
- Tối đa số lần gọi AI mỗi ngày (mỗi câu hỏi thường 2-6 lần) và số bước mỗi câu; danh sách điều Agent đang nhớ (xoá được); 🧹 xoá cuộc trò chuyện.
- Ô **Cho Agent soạn đề xuất lệnh** (bỏ tích thì Agent chỉ phân tích), **Rủi ro mặc định** (0.5–5% số dư) và **Đề xuất hết hạn sau** (5–30 phút).
**🛰️ Trực 24/7** (mặc định bật, trong thẻ 🧠 Agent): Agent tự thức dậy khi VPS gửi cảnh báo ⚡ Đặc biệt (từ bậc 3), 🧭 Kết quả XIKE
đổi chiều, 📰 tin mạnh vừa ra số liệu (và tin sắp ra khi đang có lệnh), ⚠️ lệnh có thể quay đầu; tự soi lệnh đang mở mỗi 30 giây
(gần SL còn ≤ 25% quãng SL, lời ≥ 1R mà SL vẫn bên lỗ, không có SL). Agent xem số liệu rồi gửi bản tin ngắn về điện thoại
("XIKE 🧠 ..."), lưu vào tab AI → 🧠 Agent; sự kiện không đáng làm phiền thì Agent bỏ qua. Có **bản tin sáng** (07:30) và
**trước phiên Mỹ** (19:00), thứ Hai – thứ Sáu giờ VN, đổi giờ hoặc tắt được; nút **🗞️ Thử bản tin ngay**. Giới hạn mặc định 4 lần / giờ,
20 lần / ngày (bản tin theo giờ không tính giới hạn giờ); mỗi lần thức dậy tốn 2–5 lần gọi AI. Khi trực, Agent vẫn chỉ soạn đề xuất,
không tự gửi lệnh. Nhật ký trực (thức dậy lúc nào, vì sao, đã báo / bỏ qua / giới hạn) xem trong thẻ.
**🎓 Huấn luyện** (trong mục Trực 24/7): app tự gửi 📓 Nhật Ký gấp thếp lên VPS khi mở tab 🧠 Agent (chỉ gửi khi có thay đổi,
không gửi ảnh); Agent đọc được kế hoạch bậc / lot / mục tiêu ngày và kết quả từng ngày. Lịch sử lệnh ghi rõ **Kết quả XIKE lúc vào**
từng lệnh (thuận / ngược / vào khi đứng ngoài). Agent nhận xét ngắn mỗi **lệnh vừa đóng**, gửi **tổng kết cuối ngày** (23:30, thứ Hai –
thứ Sáu: điểm kỷ luật 0-10, lệnh tốt / tệ nhất, so với kế hoạch gấp thếp, lỗi lặp lại, 1-3 việc cho ngày mai) và **tổng kết tuần**
(thứ Bảy 09:00); lỗi lặp lại nhiều lần thì tự ghi nhớ thành "Bài học". Ngày không có lệnh thì không tổng kết. Nút **🎓 Thử tổng kết ngay**
và nút hỏi nhanh **🎓 Huấn luyện hôm nay** trong Chat.
**📊 Thống kê quá khứ:** công cụ thong_ke_qua_khu (tỉ lệ thắng trong ~2500 nến với SL / TP cho trước, gom theo Kết quả XIKE lúc vào:
cùng hướng / đứng ngoài / ngược) và mỗi đề xuất lệnh mới tự kèm dòng "📊 Quá khứ (M30, khi Kết quả XIKE cùng hướng): thắng X% / N lần ·
hoà vốn cần Y%" (xanh khi hơn hoà vốn 5% trở lên, đỏ khi thấp hơn hoà vốn).
**💰 Lượt / tiền:** thẻ Agent hiện hôm nay đã gọi AI bao nhiêu lần, token Gemini, tiền Claude ước tính (giá theo bảng của model, chỉ để
ước tính) và mấy ngày trước; báo về điện thoại khi dùng 80% / hết lượt mỗi ngày và khi tiền Claude tới 80% / 100% **hạn mức tiền mỗi ngày**
(mặc định 3 $, chọn 1 / 3 / 10 / 30 $ hoặc không giới hạn); tới hạn mức thì Agent tạm dừng tới 0:00 giờ VN.
**📏 Giá hoà vốn:** mọi câu hỏi đều kèm sẵn các lệnh đang mở với giá hoà vốn và vùng SL khoá được lãi. Đề xuất sửa SL ghi rõ "SL mới X = khoá lãi Y giá"
hoặc "vẫn lỗ Y giá nếu chạm". Câu trả lời nào có khuyên dời SL thì VPS tự tính lại theo giá vào thật và ghi thêm dòng "📏 VPS tính SL" ở cuối (chưa gồm phí, swap, trượt giá).
**📸 Gửi ảnh:** nút 📎 Ảnh trong Chat Agent: gửi ảnh biểu đồ (TradingView, MT5...) kèm câu hỏi hoặc không; Agent đọc ảnh rồi đối chiếu số liệu
thật trên VPS. Ảnh chỉ gửi cho AI ở câu hỏi đó; VPS cất một ảnh nhỏ để hiện lại trong Chat.
**🔕 Chỉ nhận bản tin Agent** (mục Trực 24/7, mặc định tắt): cảnh báo gốc của các sự kiện Agent trực (⚡, Kết quả, tin, lệnh quay đầu, lệnh đóng)
không gửi nữa, chỉ nhận bản tin Agent; Agent lỗi / hết lượt / quá giới hạn / quá hạn hay tin sắp ra mà không có lệnh thì vẫn gửi cảnh báo gốc.
Các cảnh báo khác (sự cố VPS, cuối tuần, giá chạm mức, Bảo vệ, dời SL...) vẫn gửi như cũ.
Cuộc trò chuyện lưu trên VPS (agent.json): mở app trên điện thoại nào cũng thấy. Sao lưu cài đặt có cả phần Agent (và khoá Claude, đã mã hoá).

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

## 🧭 Báo khi Kết quả XIKE đổi sang MUA / BÁN
**Cách tính Kết quả** (bảng Chỉ báo XIKE trong app và VPS tính giống hệt nhau, trên nến đã đóng **khung M30**):
- **MACD**: trên đường tín hiệu là Mua, dưới là Bán.
- **Stoch RSI** (K) theo luật của bạn:
  - Vượt lên **80**: **lực mua mạnh**.
  - Đang ở trên cao (từ 80, thường sát 100) mà xuống dưới **80**: **đang bán**. Giữ "đang bán" tới khi K lại vượt 80 hoặc xuống dưới 20.
  - Xuống dưới **20**: **lực bán mạnh**.
  - Đang dưới 20 mà lên qua **50**: **đang mua**. Lên khỏi 20 mà chưa qua 50 thì **chưa có chiều**. Giữ "đang mua" tới khi K xuống dưới 20 hoặc vượt 80.
  - Đang mua / mua mạnh tính là Mua; đang bán / bán mạnh tính là Bán.
- **MACD và Stoch RSI cùng Mua** là **MUA**, **cùng Bán** là **BÁN** (Stoch RSI ở vùng 80 / 20 thì **MUA MẠNH / BÁN MẠNH**). Ngược chiều nhau, hoặc Stoch RSI chưa có chiều, là **ĐỨNG NGOÀI**; thẻ Kết quả ghi đang chờ chỉ báo nào. (Bản trước cần thêm TRIX cùng chiều.)
- **TRIX** chỉ để tham khảo: cùng chiều thì tín hiệu chắc hơn; ngược chiều là tín hiệu sớm, nên đánh lot nhỏ hoặc chờ TRIX cắt.
- **BOLL 20/2** chỉ để tham khảo: giá chạm dải cùng phía tín hiệu thì dễ hồi về đường giữa; dải bó hẹp là giá đi ngang, dễ có tín hiệu giả.
- **EMA 34/80** là xu hướng, chỉ để tham khảo (không đổi Kết quả): EMA 34 trên EMA 80 là xu hướng tăng, dưới là giảm. Cùng chiều tín hiệu thì ghi **xu hướng đã rõ**; ngược chiều thì ghi "xu hướng chưa rõ, nên đánh lot nhỏ".
- Thẻ Kết quả có 3 hàng: **Tín hiệu** (MACD, Stoch RSI ▲ / ▼), **Xu hướng** (EMA 34/80) và **Tham khảo** (TRIX, BOLL), cùng ô **Stoch RSI · mua / bán** (thang 0–100, vạch 20 / 50 / 80, đường K 40 nến gần nhất).
- Kết quả luôn tính trên M30, dù biểu đồ đang xem khung nào. Khung lớn: H1 và H4, cùng quy tắc.
- Phần 🧪 Kiểm tra trên dữ liệu cũ (khung M30) có các dòng so sánh: quy tắc trước (thêm TRIX, cả 3 cùng chiều), thêm BOLL, chỉ vào khi xu hướng đã rõ (thêm EMA 34/80 cùng chiều), chỉ vào khi MUA MẠNH / BÁN MẠNH, cùng chiều và cột MACD từ 70%, bỏ Stoch RSI, bản trước (theo MACD, có đảo chiều sớm), cách cũ.

**% sức mạnh xu hướng theo cột MACD** (cột Hist = MACD − đường tín hiệu):
- Lấy độ cao cột MACD của nến vừa đóng, so với **200 cột gần nhất** (không kể màu xanh hay đỏ). Cột này cao hơn bao nhiêu % số cột đó thì xu hướng mạnh bấy nhiêu %. Ví dụ "Tăng 85%": cột xanh hiện tại cao hơn 85% số cột trong 200 nến.
- Từ **70%** là **mạnh**, 40–69% là **vừa**, dưới **40%** là **yếu**. Vừa cắt thì cột còn thấp nên % thấp, cột lớn dần thì % tăng.
- Kèm **cột cao dần N nến liền** (xu hướng đang mạnh lên) hoặc **cột thấp dần** (đang yếu đi, thấp dần từ 3 nến thì coi chừng MACD cắt ngược).
- Hiện ở: thẻ Kết quả (thanh đo Yếu / Vừa / Mạnh và 40 cột MACD gần nhất), chú thích ô MACD trên biểu đồ (theo nến đang chạm), số liệu gửi AI, tin báo của VPS.
- % chỉ để tham khảo, **không đổi** Kết quả MUA / BÁN / ĐỨNG NGOÀI. Dưới 40% thì Kết quả ghi lưu ý "xu hướng yếu, nên đánh lot nhỏ".

EMA 34/80 và khung lớn không đổi Kết quả, chỉ để tham khảo.

**Báo về điện thoại:** mặc định tắt. Bật trong ⚙️ Cài đặt → 🔔 Cảnh báo → 🧭 **Kết quả XIKE đổi chiều**. Chọn được:
- khung nến (M5 tới H4; nên để **M30** cho khớp bảng trong app, bản mới tự chuyển sang M30 một lần);
- có tính tin mạnh không.

Mỗi khi nến của khung đã chọn đóng mà Kết quả vừa đổi sang MUA hoặc BÁN, VPS báo kèm:
- **Khung lớn**: Kết quả của 2 khung lớn hơn (vd M30 thì H1, H4), ✓ cùng hướng, ✗ ngược hướng, và tóm tắt thuận / ngược khung lớn (thẻ Kết quả trong app và widget cũng hiện);
- MACD, Stoch RSI cùng chiều, TRIX thuận hay ngược, vị trí BOLL, **% sức mạnh xu hướng** theo cột MACD, cột cao dần hay thấp dần, Stoch RSI K bao nhiêu và đang ở trạng thái nào;
- EMA 34/80 cùng chiều (xu hướng đã rõ) hay ngược chiều (xu hướng chưa rõ, lot nhỏ);
- SL / TP gợi ý theo luật đặt lệnh: SL 20 giá (200 pip), TP 20 giá (giống khung Đặt lệnh trong app);
- tỉ lệ thắng theo thống kê trên khoảng 1000 nến gần nhất.

Nếu bật tuỳ chọn tin mạnh thì không báo từ 30 phút trước tới 15 phút sau tin mạnh (Kết quả là ĐỨNG NGOÀI). Không còn luật giờ cấm 18h–22h. Mỗi đợt MACD cùng một phía báo tối đa **hai lần**: một lần khi Kết quả đổi sang MUA / BÁN, một lần khi Stoch RSI vừa vượt 80 / xuống 20 cùng chiều thành **MUA MẠNH / BÁN MẠNH** (nếu hai việc xảy ra cùng nến thì chỉ một tin "Kết quả đổi sang MUA MẠNH"). K ra vào vùng nhiều lần trong cùng đợt thì không báo lại. Trong cùng đợt MACD, Kết quả lỡ về ĐỨNG NGOÀI vì 1 chỉ báo lệch chiều rồi quay lại thì không báo lại (trừ khi lý do là tin mạnh). Kết quả đổi về ĐỨNG NGOÀI thì không báo. Chỉ là gợi ý: tự kiểm tra trước khi vào lệnh.

## ⚡ Cảnh báo đặc biệt: chỉ báo cùng chiều
Mặc định **bật**, khung **M30**, báo **từ bậc 2**. Trên nến vừa đóng:
- **⚡ Bậc 2**: MACD và Stoch RSI cùng chiều, tức là Kết quả MUA / BÁN (báo thường, biểu tượng ⚡). Nếu 🧭 Báo Kết quả đang bật và vừa báo cùng nến đó thì không báo thêm bậc 2.
- **⚡⚡ Bậc 3**: thêm TRIX hoặc EMA 34/80 cùng chiều đó (báo mức cao, biểu tượng 🔥).
- **⚡⚡⚡ Bậc 4**: cả 4 cùng chiều: MACD, Stoch RSI, TRIX, EMA 34/80 (báo khẩn, biểu tượng 🚨).

Một đợt cùng chiều (MACD và Stoch RSI giữ cùng một hướng) chỉ báo khi lên bậc cao hơn bậc đã báo; lệch 1–2 nến rồi về lại vẫn tính đợt cũ.
Thẻ Kết quả trên màn Hệ thống hiện dải màu cùng bậc (vàng / cam / hồng tím nhấp nháy). Chỉnh trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → nút **⚡ Đặc biệt**
(bật / tắt, khung nến, báo từ bậc 2, 3 hoặc 4). Đây là tín hiệu, VPS không tự vào lệnh: kiểm tra tin mạnh và SL trước khi vào.

## 🔺🔻 Thông báo đặc biệt: BOLL chạm dải trên / dải dưới
Mặc định **bật**, **chỉ báo khung M30** (không đổi khung được). VPS xem giá vài giây một lần, giá chạm dải BOLL 20/2 là báo ngay (mức cao), không đợi đóng nến:
- **🔺 BOLL CHẠM DẢI TRÊN** / **🔻 BOLL CHẠM DẢI DƯỚI**, kèm mức ba dải, giá cách đường giữa bao nhiêu, xu hướng BOLL và bảng tín hiệu nến vừa đóng.
- Râu nến quét nhanh giữa hai lần xem giá thì báo lúc nến đóng.
- Giá bám dải nhiều nến liền chỉ báo một lần; báo lại khi giá đã về đường giữa, hoặc rời dải hơn 3 nến, rồi chạm lần nữa.

Chỉnh trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → nút **🔺 BOLL**. Chạm dải chưa phải tín hiệu vào lệnh, Kết quả XIKE không đổi; Agent trực 24/7 không thức dậy vì tin này nên không tốn lượt AI.

## 📉 Báo khi lực mua / bán MACD yếu đi
Mặc định **bật**, khung **M30**, mức **46%**, lọc EMA 34/80 sát nhau **0,5 ATR**. Trên biểu đồ, chỉ báo "Lực MACD yếu đi" vẽ BUY (lực bán yếu) / SELL (lực mua yếu) theo cùng luật, **chỉ tính trên khung đã chọn** (mặc định M30, trùng đúng các lần VPS báo). Xem khung khác thì tín hiệu M30 vẫn hiện trên khung đó với nhãn "BUY M30" / "SELL M30": khung nhỏ hơn (1m, 5m, 15m) đặt vào cây nến cuối của nến M30 (lúc nến M30 đóng) để xem giá ở khung nhỏ; khung lớn hơn đặt vào cây nến chứa nến M30 đó. Mức % chỉnh riêng cho lực mua (→ SELL) và lực bán (→ BUY). Chỉnh trong app: ⚙️ Cài đặt → 🔔 Cảnh báo → nút **📉 Lực MACD**.

% cột giống dòng MACD trong bảng tín hiệu ("MACD Bán · cột 46% · lực bán yếu đi"): cột MACD của nến vừa đóng cao hơn bao nhiêu % số cột trong 200 nến gần nhất. Trên mỗi nến vừa đóng, VPS báo khi:
- đợt MACD đang chạy (Mua hoặc Bán) đã từng có cột cao hơn mức đặt;
- cột đang thấp dần so với cột trước (lực yếu đi);
- và % cột tụt về mức đặt trở xuống.

**Lọc chỗ EMA 34 / EMA 80 đi sát nhau** (giá đi ngang): lúc lực yếu về mức đặt mà hai EMA cách nhau dưới **0,5 × ATR14** thì bỏ qua, không báo cả đợt MACD đó. Tự chỉnh mức (x ATR, 0 = không lọc) và chu kỳ ATR ở thẻ 📉 Lực MACD, hoặc chạm chỉ báo "Lực MACD yếu" trên biểu đồ (lưu là gửi luôn lên VPS, nhãn vẽ lại ngay).

**Lọc theo vùng EMA 34–80** (mặc định bật, ô "Không BUY khi nến nằm trên vùng EMA 34/80..."): **không BUY** (lực bán yếu) khi cả cây nến, kể cả râu, nằm trên vùng giữa EMA 34 và EMA 80 (đáy nến cao hơn EMA cao hơn); **không SELL** (lực mua yếu) khi cả cây nến nằm dưới vùng (đỉnh nến thấp hơn EMA thấp hơn). Nến chạm hoặc nằm trong vùng vẫn tính, trừ luật dưới. Tiêu đề thông báo ghi rõ BUY / SELL.

**Nến nằm trong vùng EMA 34–80** (chạm hoặc nằm giữa hai EMA; mặc định bật, ô "Nến nằm trong vùng EMA 34/80..."): khi **EMA 34 trên EMA 80** thì **không SELL**; khi **EMA 80 trên EMA 34** thì **không BUY**.

Mỗi đợt MACD (từ lúc MACD cắt đường tín hiệu tới lần cắt sau) chỉ báo một lần. Thông báo có % cột, đỉnh của đợt, số nến cột thấp dần, gợi ý (chốt bớt / dời SL lệnh đang lời) và 📋 bảng tín hiệu.

## ⏰ Cuối tuần: nhắc hoặc tự đóng lệnh
Vàng nghỉ từ khoảng **5h sáng thứ Bảy** tới **6h sáng thứ Hai** (giờ VN; mùa hè ở Mỹ sớm hơn 1 giờ). Chỉnh trong ⚙️ Cài đặt → 🔔 Cảnh báo → ⏰ **cuối tuần**:
- **Chỉ nhắc** (mặc định): còn lệnh mở thì báo trước 60 phút và 15 phút, kèm danh sách lệnh, lãi/lỗ, SL/TP.
- **Nhắc + tự đóng**: thêm việc VPS tự đóng mọi lệnh đang mở trước giờ nghỉ 5, 10, 15 hoặc 30 phút. Mỗi lệnh thử tối đa 3 lần. Đóng xong báo kết quả, đóng không được thì báo để bạn tự đóng.
  - Tuỳ chọn huỷ luôn lệnh chờ.

Chưa tính ngày lễ (Giáng sinh, Năm mới...): những ngày đó sàn có thể đóng sớm hơn.

## 📸 Ảnh biểu đồ lúc vào lệnh và lúc đóng lệnh
Mặc định bật. Chỉnh khung nến trong ⚙️ Cài đặt → 🔔 Cảnh báo → 📸 **Ảnh lệnh**. Áp dụng cho mọi lệnh, kể cả lệnh đặt tay trên MT5:
- Ảnh cỡ **8K (7680 × 4320)**, khoảng 0,7 MB, phóng to vẫn nét. Chỉ có nến, dấu mũi tên tròn chỗ vào / chỗ ra và giá ở ô bên phải:
  **OP** giá vào, **CL** giá đóng, **SL**, **TP**. Cạnh chữ TP / SL có số tiền lời / lỗ nếu chạm mức đó, cạnh chữ OP có số lot vào lệnh,
  cạnh chữ CL có số tiền lời / lỗ đã nhận (gồm phí, swap). Mũi tên xanh chỉ lên là mua, mũi tên đỏ chỉ xuống là bán. VPS yếu không vẽ nổi 8K thì tự xuống 4K.
- Lệnh mở: ảnh có dấu vào, OP, SL, TP. Lệnh đóng: thêm dấu ra và CL. Lệnh giữ lâu thì VPS tự lên khung lớn hơn để thấy cả điểm vào lẫn điểm ra.
- Ảnh chụp trước bản này: lần đầu mở xem, VPS tự vẽ lại theo kiểu mới (lấy từ lịch sử MT5). Ngày đã lưu trong Nhật Ký thì mở ô ngày → **📈 Từ VPS** → **Lưu**.
- **Tải ảnh về điện thoại:** mở ảnh rồi bấm nút mũi tên ở góc trên. Ảnh gốc 8K lưu vào Thư viện, album AIXIKE (cần bản APK từ 24/12/2026).

Xem ảnh ở đâu:
- 💼 Vị thế → Lịch sử → chạm vào lệnh: hiện một ảnh lúc đóng (đã có cả điểm vào và điểm ra), chạm ảnh để phóng to.
- Nhật Ký → **⬇️ Nhập lệnh từ MT5**: ngày nào chưa có ảnh thì tự gắn, **mỗi lệnh một ảnh lúc đóng** (đã có cả điểm vào và điểm ra; tối đa 20 lệnh một ngày). Ảnh lúc vào không đưa vào Nhật Ký.
  - Trong hộp ghi ngày còn có nút **📈 Từ VPS** để lấy lại ảnh.

Ảnh lưu trong `C:\xike\vps\anh_lenh`, giữ 45 ngày.

## 🧠 Bộ não AI chung (Gemini hoặc Claude)
Trong app: ⚙️ Cài đặt → tab **🧠 AI Agent** → thẻ **🧠 Bộ não AI** có 2 nút **Gemini** / **Claude** (đổi nhanh ở tab AI, nút gạt "Bộ não"). Một lựa chọn áp dụng cho cả 3 phần:
- **🧠 Agent VPS**: như trước.
- **🤖 AI trên VPS** (tự phân tích khi MACD / TRIX cắt): chọn Claude thì VPS hỏi Claude (kèm ảnh biểu đồ) thay Gemini.
- **💬 Chat AI**: chọn Claude thì app gửi câu hỏi qua VPS (`POST /agent/chat`, app hỏi lại `GET /agent/chat?id=` tới khi có câu trả lời), lời dặn kèm quy tắc XIKE + quy tắc riêng trên VPS + Nhật Ký nếu bật; chọn Gemini thì vẫn hỏi Gemini ngay trên điện thoại như cũ.

Khoá Claude chỉ cần dán một lần ở thẻ 🧠 AI Agent (lưu trên VPS). Mọi lần gọi Claude (Agent, AI trên VPS, Chat AI) tính chung **hạn mức tiền mỗi ngày**; tới hạn mức thì cả 3 phần tạm dừng tới 0:00 giờ VN. Thẻ 🧠 AI Agent đã chuyển từ tab 🔔 Cảnh báo sang tab riêng **🧠 AI Agent**.

## 🔒 Khoá gốc khi đạt mục tiêu ngày (🛡️ Bảo vệ tài khoản)

- **Mục tiêu ngày** = % / ngày × vốn ban đầu của bậc Nhật Ký (app tự gửi Nhật Ký lên VPS; bậc theo số dư đầu ngày). Ví dụ Bậc 1 vốn $200, 10% / ngày → +$20.
- **Lãi đã đóng hôm nay chạm mục tiêu** → VPS khoá số dư đầu ngày và báo về điện thoại "🎯 Đạt mục tiêu ngày: đã khoá gốc". Từ đó chỉ được đánh tiếp bằng phần lãi: lệnh mới (hoặc nới SL) mà nếu chạm SL làm lãi ngày xuống dưới 0 thì VPS từ chối, kèm lot tối đa còn được.
- **Lãi đã đóng về 0** (lỗ hết phần lãi) → VPS không nhận lệnh mới tới 5h sáng hôm sau, báo "🔒 Khoá gốc: nghỉ giao dịch hôm nay". Lệnh đang mở giữ nguyên SL / TP, VPS không tự đóng.
- Bật / tắt ở app: Vị thế → 🛡️ Bảo vệ tài khoản → ô "🔒 Khoá gốc khi đạt mục tiêu ngày" (mặc định bật). Đã khoá gốc trong ngày thì muốn tắt phải chờ sang ngày sau. Lệnh đặt tay trong app MT5 thì VPS không chặn được.
- Trạng thái xem qua `GET /guard` (trường `goal`: amount, t, von, pct, hit, room).

## 🚫 Đóng ngay lệnh mở ngoài app (🛡️ Bảo vệ tài khoản)

- VPS xem danh sách lệnh **mỗi giây**. Lệnh không đặt từ app AI XIKE / Agent (đặt tay trong MT5, web, phần mềm khác; mọi mã) bị đóng ngay theo giá thị trường, lệnh chờ đặt ngoài app bị huỷ, và báo về điện thoại kèm lãi / lỗ. Lệnh của app nhận ra nhờ mã `MAGIC` 14014 gắn lúc đặt lệnh.
- Lệnh ngoài app **có từ trước** lúc bật luật (hoặc có sẵn trong tài khoản MT5 vừa đăng nhập) được giữ nguyên: VPS dành 20 giây đầu để ghi nhận.
- Đóng hỏng (báo giá đổi, thị trường nghỉ, Algo Trading tắt...) thì thử lại liên tục, hỏng 2 lần liền mới báo. VPS tắt hoặc MT5 mất kết nối thì đóng khi chạy lại.
- Các lệnh này vẫn tính vào số lệnh, thua liên tiếp và lỗ trong ngày, vì là lệnh thật trên tài khoản.
- Bật / tắt ở app: Vị thế → 🛡️ Bảo vệ tài khoản (mặc định bật). Hôm nay đã thua hoặc đang khoá gốc thì muốn tắt phải chờ sang ngày sau.

## 📡 Giá trực tiếp hay bị ngắt

- App tự nối lại, không cần làm gì: kết nối đứng im thì bỏ và nối mới sau khoảng 10 giây (VPS bản cũ khoảng 20 giây), có mạng lại hoặc mở lại app thì nối ngay; trong lúc đó hỏi giá 3 giây một lần, màn Hệ thống ghi "⟳ Đang nối lại giá…". Mở app lúc mạng yếu thì tự tải lại nến sau 2, 4, 8, 15 giây. Mất mạng bao lâu thì lấp đủ bấy nhiêu nến.
- VPS (`GET /stream?cid=`): giá đứng yên thì 5 giây gửi một dòng ping; trang nối lại thì bỏ ngay kết nối cũ của trang đó; tối đa 5 kết nối, đủ chỗ thì bỏ kết nối cũ nhất.
- Vẫn thấy "Đang nối lại giá" nhiều lần khi mạng điện thoại tốt: lỗi nằm ở đường hầm Cloudflare hoặc mạng VPS. Trên VPS chạy `Get-Content C:\xike\canh_gac.log -Tail 20` xem cầu nối có bị mở lại không.

## 🕔 Giờ server MT5

VPS đo độ lệch giữa giờ server của sàn và giờ thật từ giá **vừa nhảy** (hai lần liền cho cùng kết quả mới tính), lưu vào `gio_server.json`. Lúc thị trường nghỉ thì giữ số đã đo. Bản trước 23/12/2026 đo cả lúc nghỉ nên có thể lưu số sai, làm lệnh bị tính sang ngày khác.

## 📓 Lô theo bậc và 📈 Đường vốn (Nhật Ký)
- **Lô theo bậc:** khung Đặt lệnh có ô **📓 Lô theo bậc Nhật Ký** (mặc định bật). Bật thì lô tự điền = lô của bậc hiện tại (vốn bậc × % vốn ÷ (TP × 100), giống Nhật Ký), bậc tính theo số dư MT5 nếu Nhật Ký bật "lấy từ số dư". 🛡️ Bảo vệ tài khoản vẫn là giới hạn cứng: lô bậc vượt mức rủi ro thì tự giảm và ghi rõ SL tối đa để đủ lô bậc. Agent soạn đề xuất cũng dùng lô bậc (trừ khi bạn nói rõ lot hoặc % rủi ro). Tắt ô này thì quay về tính lô theo ô Rủi ro %.
- **Tự ghi kết quả ngày:** Nhật Ký có ô **🔄 Tự ghi kết quả mỗi ngày từ MT5** (mặc định bật). Ngày giao dịch tính từ 5h sáng tới 5h sáng hôm sau (giờ VN, giống 🛡️), lệnh đóng lúc 1–4h sáng vẫn thuộc ngày hôm trước. Mở app (không cần mở Nhật Ký) là ngày đã xong mà chưa ghi được tự ghi lãi / lỗ (đã gồm swap, phí) kèm ảnh lệnh, vào bậc của **số dư đầu ngày** đó (chưa tính tiền nạp / rút trong ngày, giống 🛡️), xếp theo thứ tự ngày; app đang mở thì 10 phút kiểm tra một lần. Ô do MT5 ghi mà thiếu lệnh hoặc nhầm ngày thì tự sửa; ô bạn ghi / sửa tay thì giữ nguyên, lệch với MT5 từ $1 trở lên thì nhắc, bấm **⬇️ Nhập lệnh từ MT5** để xem và chọn sửa. Ô trống ghi các ngày giao dịch kế tiếp (bỏ thứ Bảy, Chủ nhật).
- **Widget màn hình chính:** cạnh chữ KẾT QUẢ có dòng **BẬC 3 · $1 033 · còn $567** (bậc Nhật Ký, vốn thực tế, còn bao nhiêu lên bậc tiếp; bật ẩn số dư thì chỉ hiện bậc). VPS gửi kèm trong `GET /widget` (khoá `nk`) khi app đã gửi Nhật Ký lên VPS; cần APK mới.
- **Đường vốn:** Nhật Ký có thẻ **📈 ĐƯỜNG VỐN**: số dư MT5 cuối mỗi ngày giao dịch (5:00 sáng → 5:00 sáng hôm sau giờ VN, lệnh đóng lúc 0:00–5:00 thuộc ngày hôm trước; VPS dựng từ lịch sử lệnh qua `GET /balance_days?days=`, đã gồm phí, swap, nạp / rút) so với kế hoạch mỗi ngày = tài khoản đầu ngày + **% / ngày** (mặc định 10%) **của vốn ban đầu của bậc** (Bậc 1 vốn $200 → +$20 / ngày; bậc tính theo tài khoản đầu ngày), kèm các mốc vốn bậc. Dòng trên cùng ghi kế hoạch hôm nay (+$, mục tiêu), hôm nay đã lãi bao nhiêu và còn thiếu bao nhiêu; cuối tuần ghi kế hoạch cho phiên thứ Hai. Chạm vào biểu đồ để xem số liệu từng ngày. VPS bản cũ hoặc chế độ Exness API thì vẽ theo Nhật Ký (vốn đầu + lãi / lỗ đã ghi).

## 📊 Báo cáo tuần
Mặc định VPS gửi lúc **6:00 sáng thứ Bảy** (giờ VN, sau khi thị trường vàng đóng cửa tuần) về điện thoại qua kênh cảnh báo, và qua Gmail nếu đã bật Gmail. Chỉnh ngày (thứ Bảy / Chủ nhật), giờ, bật/tắt trong ⚙️ Cài đặt → 🔔 Cảnh báo → 📊 **Báo cáo tuần**. Có nút **Gửi báo cáo ngay** và **Xem bản gần nhất**.

Ngay dưới phần lãi/lỗ tuần có mục **📓 Nhật Ký gấp thếp** (khi app đã gửi Nhật Ký lên VPS qua tab 🧠 Agent): bậc hiện tại, vốn bậc, lô, có lên / xuống bậc trong tuần không, vốn thực tế (số dư MT5 nếu Nhật Ký đang bật "lấy từ số dư"), lãi tuần so với mục tiêu tuần của bậc (5 ngày × mục tiêu ngày), và cần trung bình bao nhiêu mỗi ngày để lên bậc kế tiếp đúng số ngày mục tiêu.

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

Bảo vệ tài khoản: khôi phục sang VPS mới thì có hiệu lực ngay, luật đang hẹn đổi vẫn giữ đúng ngày đã hẹn. Khôi phục đè lên VPS đang dùng thì mức nào khác luật đang chạy phải chờ 30 ngày. Quy tắc cho AI trên VPS lấy từ tab 📚 Quy tắc của app.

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
