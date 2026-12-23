# XI KE Camera

App chụp ảnh Android (từ Android 10), ảnh ra 8K. Mỗi lần bấm chụp đúng một ảnh, không ghép nhiều ảnh. Chạy hoàn toàn trên máy, không cần mạng.

## Cài đặt
1. Mở trang **Releases** của repo bằng điện thoại, tải `XiKeCamera.apk` ở bản mới nhất.
2. Mở file vừa tải và cho phép cài từ nguồn này.
3. Mỗi lần build ký bằng khoá tạm khác nhau: nếu báo "không cài được bản cập nhật" thì gỡ bản cũ trước. Ảnh đã chụp không bị mất.

## Chế độ chụp
| Chế độ | Kết quả | Dùng khi |
|---|---|---|
| **8K** | Một ảnh từ 7680 px chiều rộng trở lên | Mặc định |
| **ẢNH** | JPEG độ phân giải thường của máy | Trẻ em, thú cưng, thể thao |
| **RAW** | DNG + JPEG | Hậu kỳ bằng Lightroom/Snapseed. Chỉ hiện nếu máy hỗ trợ |
| **CẢM BIẾN GỐC** | Cỡ lớn nhất của cảm biến (ví dụ 108/200 MP) | Ngoài trời đủ sáng. Chỉ hiện nếu lớn hơn hẳn chế độ 8K |

Chỉnh tay: ISO, tốc độ, EV, lấy nét, cân bằng trắng (bấm AUTO để trả về tự động). Có thêm chạm lấy nét, chụm để zoom, lưới, thước cân bằng, histogram, hẹn giờ, đèn. Phím âm lượng cũng là nút chụp. Ảnh nằm trong `DCIM/XiKeCamera`.

## 8K gốc và 8K phóng
Ảnh 8K cần ít nhất 33 MP. Dòng chữ dưới khung ngắm cho biết máy bạn thuộc loại nào:

- **"8K gốc ... từ cảm biến"**: máy có cảm biến 48 MP trở lên và hãng cho app ngoài dùng. Ảnh là 8K thật, giữ nguyên bản từ camera.
- **"một ảnh, phóng từ 12 MP"**: máy chỉ cho app ngoài lấy ảnh 12 MP. App phóng ảnh đó lên 7680×5760 (hoặc 7680×4320) và làm nét. File đúng cỡ 8K nhưng chi tiết vẫn là của ảnh 12 MP.

Chạm vào dòng chữ đó để xem và sao chép thông số mọi camera trên máy. Nếu có camera sau khác chụp được 8K gốc, nút **Đổi camera** sẽ chuyển qua nó.

Một số máy có cảm biến 50/108 MP nhưng chỉ camera của hãng dùng được độ phân giải đó. App không thể vượt qua giới hạn này.

## Mã nguồn
- `Upscaler.kt` — phóng một ảnh lên 8K, có kiểm thử trong `UpscalerTest.kt`
- `CameraEngine.kt` — điều khiển Camera2
- `PhotoStore.kt` — nén, EXIF, lưu thư viện
- `MainActivity.kt`, `Views.kt` — giao diện
- `ci/smoke.py` — chụp thử trên máy ảo mỗi lần build
