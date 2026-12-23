# XI KE Camera

App chụp ảnh Android (từ Android 10), ảnh ra 8K. Chỉ dùng Camera2 và bộ ghép ảnh tự viết, chạy hoàn toàn trên máy, không cần mạng.

## Cài đặt
1. Vào tab **Actions** của repo → workflow **Build XI KE Camera APK** → lần chạy mới nhất có dấu xanh.
2. Tải **XiKeCamera-apk** ở mục Artifacts, giải nén, mở file `.apk` trên điện thoại và cho phép cài từ nguồn này.
3. Mỗi lần build ký bằng khoá tạm khác nhau: nếu báo "không cài được bản cập nhật" thì gỡ bản cũ trước. Ảnh đã chụp không bị mất.

## Chế độ chụp
| Chế độ | Kết quả | Dùng khi |
|---|---|---|
| **8K PRO** | 7680×5760 (4:3) hoặc 7680×4320 (16:9), ghép tối đa 8 khung | Phong cảnh, sản phẩm, kiến trúc, thiếu sáng |
| **ẢNH** | JPEG độ phân giải thường của máy | Trẻ em, thú cưng, thể thao |
| **RAW** | DNG + JPEG | Hậu kỳ bằng Lightroom/Snapseed. Chỉ hiện nếu máy hỗ trợ |
| **CẢM BIẾN GỐC** | 48/50/108/200 MP trực tiếp từ cảm biến | Ngoài trời đủ sáng. Chỉ hiện nếu hãng mở cho app ngoài |

Chỉnh tay: ISO, tốc độ, EV, lấy nét, cân bằng trắng (bấm AUTO để trả về tự động). Có thêm chạm lấy nét, chụm để zoom, lưới, thước cân bằng, histogram, hẹn giờ, đèn. Phím âm lượng cũng là nút chụp. Ảnh nằm trong `DCIM/XiKeCamera`.

## "8K" ở đây nghĩa là gì
Cảm biến điện thoại thường cho ra ảnh 12 MP, còn ảnh 8K cần 33 MP. Chế độ 8K PRO chụp liền nhiều khung; tay rung nhẹ làm mỗi khung lệch một phần pixel, app căn chỉnh rồi gộp lại nên có thêm chi tiết thật và giảm nhiễu mạnh. Không dùng AI vẽ thêm chi tiết.

- Chi tiết tăng rõ so với một khung, nhưng **không bằng** máy ảnh có cảm biến và ống kính 33 MP thật.
- Vật chuyển động được lấy từ một khung duy nhất để không bị bóng ma, nên vùng đó chỉ nét như ảnh thường.
- Giữ yên máy đến khi hiện "Đang ghép". Gắn chân máy thì ít nhiễu hơn nhưng gần như không tăng chi tiết, vì các khung không còn lệch nhau.
- Máy ít RAM sẽ ghép ít khung hơn; số khung hiện ngay dưới khung ngắm.

## Mã nguồn
- `Fusion.kt` — căn chỉnh và ghép đa khung, không phụ thuộc Android, có kiểm thử trong `FusionTest.kt`
- `CameraEngine.kt` — điều khiển Camera2
- `PhotoStore.kt` — nén, EXIF, lưu thư viện
- `MainActivity.kt`, `Views.kt` — giao diện
- `ci/smoke.py` — chụp thử trên máy ảo mỗi lần build
