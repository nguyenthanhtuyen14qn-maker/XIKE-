# XI KE LAUNCHER — Màn hình chính phong cách AI viễn tưởng

App riêng, độc lập với app XI KE Agent. Không cần mạng, không thu thập dữ liệu.

## Có gì
- **Lõi AI XI KE** ở giữa màn hình: vòng chia vạch, các cung xoay ngược chiều, sóng âm, lõi phát sáng đập theo nhịp. Chạm lõi để mở Claude; khi đang nghe lệnh lõi quay nhanh và sáng hơn.
- **Nền HUD động**: lưới, hạt sáng bay lên, tia quét chạy dọc màn hình, ngoặc 4 góc.
- **Đồng hồ + ngày** phát sáng, chạm đồng hồ để mở báo thức.
- **Dòng hội thoại** gõ từng chữ: chào theo giờ trong ngày, báo khi mở hoặc ghim ứng dụng.
- **Chỉ số hệ thống**: năng lượng (pin, đổi màu khi yếu, ⚡ khi sạc), RAM, bộ nhớ lưu trữ.
- **Dock** tối đa 5 ứng dụng ghim.
- **Kho ứng dụng** với ô lệnh `>`: gõ không dấu vẫn tìm được ("cai dat" → "Cài đặt"), gõ chữ cái đầu ("gm" → "Google Maps"). Enter = mở kết quả đầu tiên; không có kết quả thì tìm trên web.

## Thao tác
| Thao tác | Kết quả |
|---|---|
| Vuốt lên / chạm dòng "Vuốt lên…" | Mở kho ứng dụng |
| Chạm lõi XI KE | Mở app Claude (chưa cài thì mở claude.ai) |
| Chạm dòng hội thoại | Mở kho + bàn phím để gõ lệnh |
| Vuốt xuống ở màn hình chính | Kéo thanh thông báo |
| Vuốt xuống ở đầu kho / Back / Home | Đóng kho |
| Nhấn giữ ứng dụng | Mở, ghim/bỏ ghim dock, dời trái, ẩn, thông tin, gỡ cài đặt |
| Nhấn giữ lõi XI KE | Lõi tự nghe lệnh (lần đầu xin quyền micro, không qua Gemini; chạm lõi để huỷ): "mở Zalo", "Zalo", "tìm thời tiết Hà Nội", "cài đặt", "hỏi Claude" |
| Nhấn giữ vùng trống | Bảng cấu hình |

Lệnh đặc biệt trong ô lệnh: `cai dat` (bảng cấu hình), `an` (ứng dụng đã ẩn).

## Tiện ích (widget), ví dụ "XIKE · giá vàng" của AI XI KE
1. Nhấn giữ vùng trống trên màn hình chính → **＋ Thêm tiện ích (widget)** (hoặc gõ `tien ich` vào ô lệnh).
2. Chọn **AIXIKE — XIKE · giá vàng** (tiện ích của XI KE luôn nằm đầu danh sách).
3. Lần đầu, Android hỏi "Cho phép XI KE Launcher tạo tiện ích?" → bấm **Cho phép** (đánh dấu "Luôn cho phép" nếu có).
4. Tiện ích hiện ở màn hình chính, dưới dòng hội thoại. Gỡ: Cấu hình → **－ Gỡ tiện ích**.

## Đưa phong cách XI KE ra toàn bộ điện thoại
Launcher chỉ thay được màn hình chính. Cài đặt, thanh thông báo, bàn phím do hệ thống (ColorOS) vẽ, app ngoài không đổi được. Làm như sau để cả máy đồng bộ:

1. **Hình nền động XI KE** (lõi quay trên màn hình khóa): nhấn giữ vùng trống → Cấu hình → **◉ Hình nền động XI KE** → **Đặt hình nền** → chọn *Màn hình chính và màn hình khóa*. Nếu máy không cho hình nền động ở màn hình khóa, dùng bước 2.
2. **Ảnh nền XI KE tĩnh**: Cấu hình → **▣ Ảnh nền XI KE cho cả máy** → **Đặt**.
3. **Chế độ tối**: Cài đặt → **Màn hình và độ sáng** → **Chế độ tối**.
4. **Màu hệ thống xanh** (nút bấm, công tắc, thanh thông báo): Cài đặt → **Hình nền và kiểu** → **Màu** → chọn màu lấy từ hình nền (tông xanh). Có thể chọn sẵn màu xanh lam/xanh ngọc nếu máy cho.
5. **Phông chữ** (tuỳ chọn): Hình nền và kiểu → **Phông chữ**, chọn kiểu gọn, hiện đại.

Muốn đổi cả giao diện Cài đặt/thanh thông báo thành HUD như launcher thì phải là gói *Chủ đề* đăng trên Kho chủ đề OPPO; app ngoài không cài được loại này.

## Bảng cấu hình
Đặt làm màn hình chính mặc định • 5 màu giao diện (Xanh lượng tử, Tím plasma, Lục ma trận, Cam hồng ngoại, Đỏ báo động) • Biểu tượng hologram (biểu tượng nhuộm theo màu giao diện) • Bật/tắt hiệu ứng chuyển động (tiết kiệm pin) • Nhìn xuyên hình nền điện thoại • Đổi hình nền • Tên XI KE gọi bạn • Ứng dụng đã ẩn.

## Trợ lý AI (AI agent)
Bật trong bảng cấu hình → 🤖 Trợ lý AI: chọn bộ não Gemini hoặc Claude rồi dán API key
(Gemini: aistudio.google.com, có gói miễn phí; Claude: console.anthropic.com, trả phí theo lượt).
Key chỉ lưu trong máy, không nằm trong file sao lưu.

Nhấn giữ lõi rồi nói, hoặc gõ vào ô lệnh. Ví dụ:
- "đặt báo thức 6 giờ sáng", "hẹn giờ 10 phút luộc trứng"
- "bật đèn pin", "mở cài đặt wifi", "pin còn bao nhiêu"
- "chỉ đường tới hồ Hoàn Kiếm", "mở nhạc Sơn Tùng"
- "gọi cho mẹ", "nhắn anh Hùng là tối nay về muộn" (tìm số trong danh bạ, lần đầu xin quyền; máy điền sẵn, bạn tự bấm gọi/gửi)
- "giá vàng hôm nay", hoặc hỏi bất cứ điều gì
AI tự làm nhiều bước liên tiếp, trả lời ngắn và đọc to. Nói đúng tên ứng dụng thì mở ngay, không cần chờ AI.

## Trợ lý Gemini của máy
Nói hoặc gõ "Gemini", "mở Gemini", "nói chuyện với Gemini": mở trợ lý Gemini của máy (giống nhấn giữ nút nguồn) để nói chuyện trực tiếp.
Trợ lý Gemini tên SOPHIA (đổi được trong 🤖 Trợ lý AI → Tên trợ lý Gemini): nói "Sophia", "Sophia ơi" cũng mở Gemini.
Gọi rảnh tay: 🤖 Trợ lý AI → "Gọi SOPHIA rảnh tay" → BẬT. Khi đang ở màn hình chính, chỉ cần gọi "Sophia" là tự mở Gemini
(micro nghe liên tục khi ở màn hình chính nên tốn pin hơn; tự tắt khi sang ứng dụng khác, tắt màn hình hoặc tiết kiệm pin).
Muốn nhấn giữ lõi là mở Gemini luôn: bảng cấu hình → 🤖 Trợ lý AI → "Nhấn giữ lõi".

## Lõi theo pin
- Pin ≤ 15% (không sạc): lõi chuyển đỏ, nhấp nháy chậm, ghi "PIN YẾU • x%".
- Đang sạc: tia năng lượng chạy từ vòng ngoài vào lõi, ghi "ĐANG SẠC • x%".

## Cá voi
- Chạm vào cá voi: nó phun nước.
- Chạm vùng trống trên màn hình chính: cá voi bơi về phía chỗ chạm, rồi từ từ quay lại đường bơi.
- Bật/tắt: Cấu hình → **Cá voi ánh sao**.

## Thư mục trên dock
Nhấn giữ một ứng dụng → **▦ Thêm vào thư mục…** → chọn thư mục có sẵn hoặc **＋ Thư mục mới…**. Thư mục hiện trên dock (tính vào 5 ô), biểu tượng là 4 ứng dụng nhỏ bên trong. Chạm để mở; nhấn giữ để đổi tên, dời chỗ hoặc xoá thư mục (ứng dụng vẫn còn trong kho).

## Tiết kiệm pin
Khi máy bật *Tiết kiệm pin*, XI KE tự ẩn cá voi, vẽ thưa hơn và dừng hiệu ứng quanh biểu tượng; tắt tiết kiệm pin là chạy lại đầy đủ. Có thể tắt tính năng này trong Cấu hình.

## Sao lưu / khôi phục
Cấu hình → **⤓ Sao lưu cài đặt ra file** (lưu ứng dụng ghim, thư mục, ứng dụng ẩn, màu, tên...) và **⤒ Khôi phục cài đặt từ file**. Tiện ích (widget) không sao lưu được, cần thêm lại.

## Cập nhật
XI KE tự kiểm tra bản mới (tối đa 6 giờ/lần) và hỏi **Cập nhật**. Lần đầu Android hỏi quyền *Cài ứng dụng từ nguồn này* → bật cho XI KE Launcher rồi bấm cập nhật lại. Bản mới cài đè, giữ nguyên mọi thứ. Kiểm tra tay: Cấu hình → **⟳ Kiểm tra cập nhật**.

## Cài đặt
1. Tải `XiKeLauncher.apk` ở mục **Releases** của repo (bản mới nhất). Từ bản 1.0.18 trở đi các bản cài đè lên nhau được.
2. Cài APK trên điện thoại (cho phép cài từ nguồn không xác định).
3. Bấm nút Home → chọn **XI KE Launcher** → **Luôn luôn**. Hoặc mở app → nhấn giữ vùng trống → "Đặt XI KE làm màn hình chính mặc định".

Muốn quay lại launcher cũ: Cài đặt Android → Ứng dụng → Ứng dụng mặc định → Ứng dụng màn hình chính.

Yêu cầu Android 8.0 (API 26) trở lên. Hiệu ứng chỉ chạy khi màn hình chính đang hiện, nên gần như không tốn pin khi dùng app khác.
