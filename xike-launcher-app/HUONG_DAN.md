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
| Nhấn giữ vùng trống hoặc lõi | Bảng cấu hình |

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

## Cài đặt
1. Vào tab **Actions** của repo → **Build XI KE Launcher APK** → bản chạy mới nhất → tải `XiKeLauncher-apk` → giải nén ra file `.apk`.
2. Cài APK trên điện thoại (cho phép cài từ nguồn không xác định).
3. Bấm nút Home → chọn **XI KE Launcher** → **Luôn luôn**. Hoặc mở app → nhấn giữ vùng trống → "Đặt XI KE làm màn hình chính mặc định".

Muốn quay lại launcher cũ: Cài đặt Android → Ứng dụng → Ứng dụng mặc định → Ứng dụng màn hình chính.

Yêu cầu Android 8.0 (API 26) trở lên. Hiệu ứng chỉ chạy khi màn hình chính đang hiện, nên gần như không tốn pin khi dùng app khác.
