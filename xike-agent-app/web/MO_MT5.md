# Nút "📲 Mở MT5 đặt lệnh tay"

Nút nằm trong khung **Đặt lệnh** của tab Biểu đồ (AI Cloud). Bấm vào thì app AI XIKE mở app
**MetaTrader 5** trên điện thoại để bạn đặt lệnh **bằng tay**. Lệnh tay không bị chặn như lệnh tự động:
tài khoản bị Exness tắt giao dịch thuật toán (lỗi 10026, `trade_expert = False`) vẫn đặt tay được.

## Cách hoạt động

Trang mở link `aixike://open-app?package=net.metaquotes.metatrader5&fallback=<link CH Play>`.
`MainActivity.kt` bắt link này trong `shouldOverrideUrlLoading` và mở MT5. Nếu máy chưa cài MT5 thì mở trang cài trên CH Play.
Chỉ các app trong danh sách `OPENABLE_APPS` mới mở được.

App bản cũ chưa bắt link này thì bấm nút không có gì xảy ra. Khi đó trang hiện **lệnh điền sẵn**
(mã, lot, SL, TP) và nút **Chép lệnh** để bạn tự mở MT5 rồi đặt.

## Cần sửa trong project Android

Bản đầy đủ nằm trong `sao-chep/android/`. Chép đè cả file:

1. `app/src/main/AndroidManifest.xml`: thêm khối `<queries>` cho gói `net.metaquotes.metatrader5`.
   Thiếu khối này thì Android 11 trở lên không "thấy" MT5 và nút chỉ mở CH Play.
2. `app/src/main/java/com/example/aixike/MainActivity.kt`: thêm nhánh bắt `aixike://open-app`
   và hàm `openOtherApp`.

Build lại APK rồi cài đè lên app cũ. Nhật ký và cài đặt vẫn giữ nguyên.
