# AI XIKE (app Android)

Project Android đầy đủ của app AI XIKE (gói `com.example.aixike`). Mỗi lần code trong thư mục này hoặc trang
`xike-agent-app/web/ai_1.html` / `nhat_ky.html` thay đổi trên nhánh `claude/new-session-seevus`, GitHub tự build APK
(`.github/workflows/aixike-apk.yml`) và đăng bản mới nhất ở một link cố định:

https://github.com/nguyenthanhtuyen14qn-maker/XIKE-/releases/download/aixike-apk/AIXIKE.apk

Mở link trên điện thoại → tải → cài đè lên app đang dùng (Nhật Ký, cài đặt giữ nguyên).
Có bản mới thì màn Hệ thống của app hiện dòng **📲 Có bản app Android mới** (app so số bản của mình với `[code:…]` trong ghi chú bản phát hành), bấm **⬇️ Tải APK**. Chỉ build khi phần Android thay đổi.

## Khoá ký (làm một lần)
APK phải ký bằng đúng khoá debug mà Code On the Go đã dùng thì mới cài đè được. Khoá cất trong mục bí mật
`AIXIKE_KEYSTORE` của repo (Settings → Secrets and variables → Actions), dạng base64:
```
base64 -w0 ~/.android/debug.keystore > /sdcard/Download/khoa_apk.txt
```
(chạy trong Terminal của Code On the Go, chép nội dung tệp vào mục bí mật, rồi xoá tệp).
Không bao giờ đưa `*.keystore`, `release.properties` lên repo: repo công khai.

## Ghi chú
- `versionCode` tăng theo giờ build nên bản sau luôn cài đè được bản trước.
- Trang AI Cloud vẫn tự cập nhật trong app (⬇️ Cập nhật); chỉ phần Android (widget, thông báo, vân tay...) mới cần APK mới.
- `widget_mo_phong.png`: ảnh mô phỏng widget màn hình chính.
