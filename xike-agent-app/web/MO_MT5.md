# Nút "📲 Mở MT5 đặt lệnh tay"

Nút nằm trong khung **Đặt lệnh** của tab Biểu đồ. Bấm vào thì app AI XIKE mở app
**MetaTrader 5** trên điện thoại để bạn đặt lệnh **bằng tay**. Lệnh tay không bị chặn
như lệnh tự động: tài khoản bị Exness tắt giao dịch thuật toán (lỗi 10026,
`trade_expert = False`) vẫn đặt tay được.

Trang `ai_1.html` gọi `AndroidBridge.call("openApp", {"package": "...", "fallback": "..."}, id)`.
Nếu code Kotlin của app chưa có lệnh này, nút hiện hướng dẫn kèm lệnh đã điền sẵn
(mã, lot, SL, TP) để bạn tự mở MT5 và chép qua.

## Thêm lệnh `openApp` vào code Kotlin

Trong chỗ xử lý `AndroidBridge.call(method, args, id)` (hàm có `@JavascriptInterface`),
thêm một nhánh cho `"openApp"`. Ví dụ, nếu code đang dùng `when (method)`:

```kotlin
"openApp" -> {
    val a = org.json.JSONObject(args)
    val pkg = a.optString("package")
    val launch = packageManager.getLaunchIntentForPackage(pkg)
    val result = if (launch != null) {
        launch.addFlags(android.content.Intent.FLAG_ACTIVITY_NEW_TASK)
        startActivity(launch)
        "opened"
    } else {
        // Chưa cài MT5: mở trang cài đặt trên CH Play
        startActivity(android.content.Intent(android.content.Intent.ACTION_VIEW,
            android.net.Uri.parse(a.optString("fallback"))))
        "store"
    }
    // Trả kết quả về trang web theo đúng cách các lệnh khác đang trả, ví dụ:
    // resolve(id, """{"ok":true,"data":"$result"}""")
}
```

Gọi `startActivity` trên luồng giao diện (UI thread). Nếu hàm `call` chạy ở luồng khác,
bọc phần trên trong `runOnUiThread { ... }`.

Android 11 trở lên chỉ cho app "nhìn thấy" app khác khi khai báo trong
`AndroidManifest.xml` (đặt trong thẻ `<manifest>`, ngoài thẻ `<application>`):

```xml
<queries>
    <package android:name="net.metaquotes.metatrader5" />
</queries>
```

Thiếu khai báo này thì `getLaunchIntentForPackage` luôn trả `null` và nút sẽ mở CH Play
dù máy đã cài MT5.
