# QUY TẮC GIAO DỊCH XIKE (theo Bảng tín hiệu các chỉ báo)
# AI trên VPS đọc file này mỗi lần phân tích (ai_vps.py). Mỗi dòng bắt đầu bằng "- " là một quy tắc.
# Sửa được bằng Notepad: lưu lại là lần phân tích sau dùng ngay. Chạy lại cai_dat.ps1 sẽ ghi đè bằng bản trên GitHub.

## A. Chỉ báo (tính trên nến đã đóng gần nhất, khung M30)
- Kết quả XIKE tính trên khung M30. 2 chỉ báo quyết định tín hiệu: MACD 12/26/9 và Stoch RSI 14/14/3/3 (đường K).
- TRIX 25/15, EMA 34/80 (xu hướng) và BOLL 20/2 chỉ để tham khảo (không đổi Kết quả). ATR 14, Gann Fan chỉ để lưu ý vùng cản, không dùng đặt SL, TP.

## B. Chiều của từng chỉ báo
- MACD trên đường tín hiệu (cột Hist dương): Mua. Dưới đường tín hiệu: Bán.
- Stoch RSI Đang mua hoặc Mua mạnh: Mua. Đang bán hoặc Bán mạnh: Bán. Chưa qua 50 hoặc chưa rõ: chưa có chiều.
- TRIX (tham khảo) trên đường tín hiệu: Mua. Dưới đường tín hiệu: Bán.
- Xu hướng (tham khảo): EMA 34 trên EMA 80 là xu hướng tăng; dưới là xu hướng giảm.

## C. Trạng thái Stoch RSI (đường K)
- K từ 80 trở lên: Mua mạnh.
- K từ trên 80 rơi xuống dưới 80: Đang bán (giữ tới khi K lại lên 80 hoặc xuống 20).
- K từ 20 trở xuống: Bán mạnh.
- K từ dưới 20 đi lên nhưng chưa qua 50: Chưa qua 50 (chưa có chiều).
- K từ dưới 20 đi lên qua 50: Đang mua (giữ tới khi K xuống 20 hoặc lên 80).

## D. Kết quả XIKE: MACD và Stoch RSI cùng chiều là có tín hiệu vào lệnh
- MACD trên tín hiệu và Stoch RSI Đang mua / Mua mạnh: MUA. Stoch RSI Mua mạnh thì MUA MẠNH.
- MACD dưới tín hiệu và Stoch RSI Đang bán / Bán mạnh: BÁN. Stoch RSI Bán mạnh thì BÁN MẠNH.
- MACD và Stoch RSI ngược chiều, hoặc Stoch RSI chưa có chiều: ĐỨNG NGOÀI.
- Quy tắc này thay quy tắc cũ (cần thêm TRIX, đủ 3 chỉ báo). TRIX cùng chiều: tín hiệu chắc hơn. TRIX ngược chiều: tín hiệu sớm, nên đánh lot nhỏ hoặc chờ TRIX cắt.
- EMA 34/80 cùng chiều tín hiệu: xu hướng đã rõ. Ngược chiều tín hiệu: xu hướng chưa rõ, vào ngược xu hướng nên đánh lot nhỏ.
- Tin mạnh (tác động cao) từ 30 phút trước khi ra đến 15 phút sau: luôn ĐỨNG NGOÀI.

## E. Đứng ngoài thì chờ gì
- Nói rõ MACD và Stoch RSI đang ở phía nào (ví dụ MACD Mua, Stoch RSI Bán) và chờ chỉ báo nào đổi.
- MACD thiếu: chờ MACD cắt đường tín hiệu theo hướng đó.
- Stoch RSI thiếu khi chờ MUA: Đang bán thì chờ K vượt lại 80, hoặc xuống dưới 20 rồi lên qua 50; Bán mạnh / Chưa qua 50 thì chờ K lên qua 50.
- Stoch RSI thiếu khi chờ BÁN: Đang mua thì chờ K xuống dưới 20, hoặc vượt 80 rồi rơi xuống dưới 80; Mua mạnh thì chờ K rơi xuống dưới 80; Chưa qua 50 thì chờ K xuống lại dưới 20.

## G. Lực mua / bán theo cột MACD (so với các cột trước)
- Cột cao (sâu) hơn cột trước: lực phía đó đang mạnh lên; thấp (nông) hơn: đang yếu đi; vừa đổi phía: lực phía mới vừa bắt đầu.
- Lực yếu dần từ 3 nến liền: coi chừng MACD cắt ngược; đang có lệnh theo phía đó thì cân nhắc dời SL hoặc chốt bớt.
- Lực mạnh lên trở lại sau ít nhất 2 nến yếu dần: xu hướng tiếp diễn.

## H. Khi nào giảm lot hoặc chờ (không đổi Kết quả)
- Cột MACD dưới 40% so với 200 nến gần nhất: xu hướng yếu, lot nhỏ.
- Giá cách EMA 34 hơn 2 ATR: dễ hồi, cân nhắc chờ giá về gần EMA 34.
- Chấm điểm: các chỉ báo cùng hướng (mỗi chỉ báo ít nhất 20 tín hiệu) đúng trung bình dưới 52% thì không vào lot lớn; từ 55% là khá.

## I. Khung lớn (H1 và H4, cùng quy tắc MACD, Stoch RSI)
- Thuận cả 2 khung lớn: lot bình thường. Ngược 1 khung: lot nhỏ. Ngược cả 2 khung: bỏ qua lệnh.

## J. Vào lệnh, SL, TP
- Chỉ vào khi Kết quả là MUA / BÁN, tốt nhất ngay lúc Kết quả vừa đổi sang MUA / BÁN trên nến vừa đóng.
- Không vào lệnh, không đặt lệnh chờ ngược xu hướng Stoch RSI khung M30. Đang mua / Mua mạnh: không BÁN. Đang bán / Bán mạnh / Chưa qua 50: không MUA. VPS từ chối lệnh ngược và huỷ lệnh chờ khi RSI đổi sang ngược chiều.
- SL cách giá vào 20 giá (200 pip), TP cách giá vào 20 giá (200 pip), trừ khi người dùng nói rõ mức khác. Không lấy SL, TP theo Gann Fan hay ATR.
- Thắng bằng thua (R:R 1 : 1) nên cần thắng trên 50% mới có lãi.
- Gann Fan, hỗ trợ, kháng cự chỉ để nhận xét: vùng cản nằm trước TP hoặc SL dễ bị quét thì nói rõ, không tự đổi mức.
- Đang có lệnh mà Kết quả đổi ngược chiều lệnh: nói rõ nên dời SL, chốt bớt hay đóng.
- Dời SL khoá lãi: lệnh BÁN thì SL phải thấp hơn giá vào, lệnh MUA thì SL phải cao hơn giá vào; bằng giá vào là hoà vốn, phía kia là vẫn lỗ.

## L. EMA 34 / EMA 80 (giá hay phản ứng ở đây, phải theo sát)
- Giá chạm EMA 34 hoặc EMA 80 thường phản ứng: bật lại theo xu hướng hoặc xuyên qua. Khi giá chạm EMA 34 / 80 phải xem cùng lúc MACD và Stoch RSI để biết bật lại hay phá.
- MACD và Stoch RSI còn cùng hướng xu hướng khi giá chạm EMA 34 / 80: EMA là hỗ trợ (xu hướng tăng) / kháng cự (xu hướng giảm), dễ bật lại.
- Lực MACD đang yếu đi và Stoch RSI quay ngược khi giá chạm EMA 34 / 80: dễ xuyên qua, là tín hiệu đảo chiều.
- Đang có lệnh mà giá chạm EMA 34 / 80 ngược hướng lệnh và MACD / Stoch RSI cũng quay ngược: đóng lệnh trước khi tới TP.

## N. Mẫu nến (chỉ tham khảo thời điểm vào, không đổi Kết quả)
- Xét nến vừa đóng: nhấn chìm tăng / giảm, búa (pin bar tăng, râu dưới dài), sao băng (pin bar giảm, râu trên dài), sao mai / sao hôm (3 nến), nến thân dài, doji (do dự), nến trong (tích luỹ).
- Mẫu nến cùng hướng Kết quả: thêm tự tin. Mẫu nến ngược hướng Kết quả: cân nhắc chờ thêm 1 nến.

## M. BOLL 20/2 (chỉ tham khảo, không đổi Kết quả)
- Đường giữa là trung bình 20 nến; dải trên, dải dưới cách đường giữa 2 lần độ lệch chuẩn. Giá trên đường giữa là nửa trên, dưới là nửa dưới.
- Có tín hiệu MUA mà giá đang chạm / vượt dải trên, hoặc BÁN mà giá đang chạm / thủng dải dưới: dễ hồi về đường giữa, cân nhắc chờ.
- Dải bó hẹp: giá đi ngang, dễ có tín hiệu giả, chờ giá phá dải thì chắc hơn. Dải đang mở rộng: giá chạy mạnh.

## K. Tín hiệu tham khảo (chỉ để chọn thời điểm, không thay Kết quả)
- EMA 34 cắt lên EMA 80 khi MACD > 0 là BUY; cắt xuống khi MACD < 0 là SELL.
- BUY P: EMA 34 trên EMA 80, giá đóng trên EMA 80, MACD > 0, giá hồi chạm EMA 34 và giữ 3 nến, nến thứ 3 vắt qua vùng EMA 34–80. SELL P ngược lại.
- TRIX cắt lên đường tín hiệu là Buy, cắt xuống là Sell. Stoch RSI K cắt lên 20 là BUY, cắt xuống 80 là SELL.
