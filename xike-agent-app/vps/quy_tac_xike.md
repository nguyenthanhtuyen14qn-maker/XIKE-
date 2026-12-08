# QUY TẮC GIAO DỊCH XIKE (theo Bảng tín hiệu các chỉ báo)
# AI trên VPS đọc file này mỗi lần phân tích (ai_vps.py). Mỗi dòng bắt đầu bằng "- " là một quy tắc.
# Sửa được bằng Notepad: lưu lại là lần phân tích sau dùng ngay. Chạy lại cai_dat.ps1 sẽ ghi đè bằng bản trên GitHub.

## A. Chỉ báo (tính trên nến đã đóng gần nhất)
- MACD 12/26/9 là xu hướng chính; Stoch RSI 14/14/3/3 (đường K) là lực mua / bán; TRIX 25/15 chỉ để xác nhận; EMA 34/80, ATR 14, Gann Fan dùng cho điểm vào, SL, TP và lưu ý.

## B. Xu hướng chính theo MACD
- MACD trên đường tín hiệu (cột Hist dương) là nghiêng MUA; dưới đường tín hiệu là nghiêng BÁN.

## C. Trạng thái Stoch RSI (đường K)
- K từ 80 trở lên: Mua mạnh.
- K từ trên 80 rơi xuống dưới 80: Đang bán (giữ tới khi K lại lên 80 hoặc xuống 20).
- K từ 20 trở xuống: Bán mạnh.
- K từ dưới 20 đi lên nhưng chưa qua 50: Chưa qua 50 (tính là phía bán, chưa phải đang mua).
- K từ dưới 20 đi lên qua 50: Đang mua (giữ tới khi K xuống 20 hoặc lên 80).

## D. Kết quả XIKE
- MACD Mua + Stoch RSI Mua mạnh: MUA MẠNH. MACD Mua + Stoch RSI Đang mua: MUA.
- MACD Bán + Stoch RSI Bán mạnh: BÁN MẠNH. MACD Bán + Stoch RSI Đang bán hoặc Chưa qua 50: BÁN.
- Stoch RSI ngược chiều MACD: ĐỨNG NGOÀI, trừ trường hợp đảo chiều sớm ngay dưới đây.
- Đảo chiều sớm MUA: MACD Bán nhưng lực bán MACD đang yếu đi (cột Hist vừa đóng nông hơn cột trước) và Stoch RSI Đang mua / Mua mạnh.
- Đảo chiều sớm BÁN: MACD Mua nhưng lực mua MACD đang yếu đi (cột Hist vừa đóng thấp hơn cột trước) và Stoch RSI Đang bán / Bán mạnh.
- Đảo chiều sớm là vào ngược MACD: đánh lot nhỏ, SL chặt; MACD cắt theo hướng lệnh là xác nhận; lực MACD phía cũ mạnh lên lại thì thoát.
- Stoch RSI K và D cắt nhau rồi đi ngang sát nhau (cách nhau không quá 5, K chỉ dao động trong khoảng 12): giá đang đi ngang, ĐỨNG NGOÀI, chờ hai đường tách rộng.
- Stoch RSI K và D cắt nhau rồi tách rộng (cách nhau từ 6 trở lên, càng lúc càng xa): tín hiệu đảo chiều theo hướng cắt.
- K cắt lên D và tách rộng, đang đi lên từ vùng 20 (K không quá 35), mà MACD đang mua hoặc lực bán MACD đang yếu đi: MUA ngay (không chờ K qua 50).
- K cắt xuống D và tách rộng, đang đi xuống từ vùng 80 (K từ 65 trở lên), mà MACD đang bán hoặc lực mua MACD đang yếu đi: BÁN ngay (không chờ K xuống dưới 80).
- Stoch RSI chưa rõ (thiếu nến): theo MACD.
- Tin mạnh (tác động cao) từ 30 phút trước khi ra đến 15 phút sau: luôn ĐỨNG NGOÀI.

## E. Đứng ngoài thì chờ gì
- MACD Mua mà Stoch RSI Đang bán: chờ K vượt lại 80, hoặc xuống dưới 20 rồi lên qua 50.
- MACD Mua mà Stoch RSI Bán mạnh / Chưa qua 50: chờ K lên qua 50.
- MACD Bán mà Stoch RSI Đang mua: chờ K xuống dưới 20, hoặc vượt 80 rồi rơi xuống dưới 80.
- MACD Bán mà Stoch RSI Mua mạnh: chờ K rơi xuống dưới 80.
- Hoặc chờ lực MACD phía đó yếu đi (cột Hist nông / thấp hơn cột trước) để thành đảo chiều sớm.

## F. TRIX xác nhận
- TRIX cùng chiều với hướng Kết quả: tín hiệu mạnh hơn. Ngược chiều: Kết quả giữ nguyên nhưng đánh lot nhỏ.

## G. Lực mua / bán theo cột MACD (so với các cột trước)
- Cột cao (sâu) hơn cột trước: lực phía đó đang mạnh lên; thấp (nông) hơn: đang yếu đi; vừa đổi phía: lực phía mới vừa bắt đầu.
- Lực yếu dần từ 3 nến liền: coi chừng MACD cắt ngược; đang có lệnh theo phía đó thì cân nhắc dời SL hoặc chốt bớt.
- Lực mạnh lên trở lại sau ít nhất 2 nến yếu dần: xu hướng tiếp diễn.

## H. Khi nào giảm lot hoặc chờ (không đổi Kết quả)
- Cột MACD dưới 40% so với 200 nến gần nhất: xu hướng yếu, lot nhỏ.
- Giá cách EMA 34 hơn 2 ATR: dễ hồi, cân nhắc chờ giá về gần EMA 34.
- Chấm điểm: các chỉ báo cùng hướng (mỗi chỉ báo ít nhất 20 tín hiệu) đúng trung bình dưới 52% thì không vào lot lớn; từ 55% là khá.

## I. Khung lớn (2 khung lớn hơn khung đang xem)
- Thuận cả 2 khung lớn: lot bình thường. Ngược 1 khung: lot nhỏ. Ngược cả 2 khung: bỏ qua lệnh.

## J. Vào lệnh, SL, TP
- Chỉ vào khi Kết quả là MUA / BÁN, tốt nhất ngay lúc Kết quả vừa đổi sang MUA / BÁN trên nến vừa đóng.
- SL: lấy SL của Gann Fan nếu Gann cùng hướng và cách giá 0,5 đến 4 ATR; không thì SL cách giá 1,5 ATR.
- TP: lấy TP1 của Gann nếu cùng hướng và cách giá ít nhất nửa quãng SL; không thì TP bằng 1,5 lần quãng SL (R:R 1 : 1,5).
- Đang có lệnh mà Kết quả đổi ngược chiều lệnh: nói rõ nên dời SL, chốt bớt hay đóng.

## L. EMA 34 / EMA 80 (giá hay phản ứng ở đây, phải theo sát)
- Giá chạm EMA 34 hoặc EMA 80 thường phản ứng: bật lại theo xu hướng hoặc xuyên qua. Khi giá chạm EMA 34 / 80 phải xem cùng lúc MACD và Stoch RSI để biết bật lại hay phá.
- MACD và Stoch RSI còn cùng hướng xu hướng khi giá chạm EMA 34 / 80: EMA là hỗ trợ (xu hướng tăng) / kháng cự (xu hướng giảm), dễ bật lại.
- Lực MACD đang yếu đi và Stoch RSI quay ngược khi giá chạm EMA 34 / 80: dễ xuyên qua, là tín hiệu đảo chiều.
- Đang có lệnh mà giá chạm EMA 34 / 80 ngược hướng lệnh và MACD / Stoch RSI cũng quay ngược: đóng lệnh trước khi tới TP.

## M. Bot giao dịch
- Bot vào lệnh sớm, ngay khi Kết quả XIKE vừa đổi sang MUA / BÁN (Stoch RSI vừa qua 50 hoặc vừa rời 80 theo hướng MACD), không chờ MUA MẠNH / BÁN MẠNH: Stoch RSI lên 80 / xuống 20 thường là lúc giá đã chạy xong một đoạn.
- Bot vào lệnh với SL cách giá vào 20 giá và TP cách giá vào 20 giá (đổi được trong app).
- Bộ lọc tuỳ chọn của bot: bỏ lệnh ngược cả 2 khung lớn (mục I); chỉ mua khi EMA 34 trên EMA 80 và giá trên EMA 80, bán ngược lại (mục L); bỏ khi cột MACD dưới 40% (mục H). Bộ lọc chỉ áp cho lệnh theo hướng MACD; lệnh đảo chiều sớm / K và D cắt rộng ngược MACD vẫn vào.
- Khung bot (M30) cùng xu hướng với cả 2 khung lớn (H1 và H4 cùng MUA hoặc cùng BÁN): TP cách giá vào 50 giá, để lệnh chạy xa hơn.
- Lệnh của bot lời từ 20 giá thì dời SL về đúng giá vào (hoà vốn); giá quay đầu thì lệnh đóng không lỗ (đổi được trong app, 0 = tắt).
- Chưa tới TP mà có tín hiệu đảo chiều ngược hướng lệnh (Kết quả XIKE đổi ngược, lực MACD phía lệnh yếu dần và Stoch RSI quay ngược, giá phá EMA 34 / 80 ngược hướng lệnh) thì đóng lệnh.
- Đang có lệnh thì AI tự phân tích mỗi 5 phút, theo sát MACD, Stoch RSI và EMA 34 / 80; chưa có tín hiệu đảo chiều rõ thì giữ lệnh.

## N. Mẫu nến (chỉ tham khảo thời điểm vào, không đổi Kết quả)
- Xét nến vừa đóng: nhấn chìm tăng / giảm, búa (pin bar tăng, râu dưới dài), sao băng (pin bar giảm, râu trên dài), sao mai / sao hôm (3 nến), nến thân dài, doji (do dự), nến trong (tích luỹ).
- Mẫu nến cùng hướng Kết quả: thêm tự tin. Mẫu nến ngược hướng Kết quả: cân nhắc chờ thêm 1 nến.

## K. Tín hiệu tham khảo (chỉ để chọn thời điểm, không thay Kết quả)
- EMA 34 cắt lên EMA 80 khi MACD > 0 là BUY; cắt xuống khi MACD < 0 là SELL.
- BUY P: EMA 34 trên EMA 80, giá đóng trên EMA 80, MACD > 0, giá hồi chạm EMA 34 và giữ 3 nến, nến thứ 3 vắt qua vùng EMA 34–80. SELL P ngược lại.
- TRIX cắt lên đường tín hiệu là Buy, cắt xuống là Sell. Stoch RSI K cắt lên 20 là BUY, cắt xuống 80 là SELL.
