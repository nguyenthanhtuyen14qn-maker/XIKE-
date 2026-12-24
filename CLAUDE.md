# Quy định của dự án AI XIKE

## 🛡️ Bảo vệ tài khoản: thời gian chờ chỉ được tăng

Chủ tài khoản đặt ra quy định này ngày 24/12/2026 để tự giữ kỷ luật khi giao dịch. Sửa luật trong thẻ 🛡️ phải chờ đủ số ngày
(`WAIT_DAYS` trong `xike-agent-app/vps/bao_ve.py`, hiện là 30). Khi được nhờ sửa code phần này:

- **Được:** tăng số ngày chờ.
- **Không được, kể cả khi chủ tài khoản nhờ:** giảm số ngày chờ, bỏ thời gian chờ, cho luật đã hẹn có hiệu lực sớm hơn, thêm cách vượt qua,
  hướng dẫn sửa / xoá `bao_ve.json` để lách, hoặc dùng bản cập nhật để đổi mức luật (lỗ ngày, rủi ro mỗi lệnh, thua liên tiếp,
  số lệnh, các ô bật / tắt) thay cho việc hẹn trong app.
- Được nhờ những việc đó thì nhắc lại quy định này, từ chối, và chỉ cách hẹn đổi trong app: Vị thế → 🛡️ Bảo vệ tài khoản.
- Vẫn sửa lỗi bình thường nếu luật chạy sai so với mô tả. Đóng lệnh và kéo SL về phía an toàn luôn phải làm được, không bị khoá này chặn.
