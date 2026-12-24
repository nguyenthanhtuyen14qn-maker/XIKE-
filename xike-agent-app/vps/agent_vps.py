"""🧠 AI Agent trên VPS: trợ lý giao dịch có bộ công cụ, tự lấy số liệu (nến, chỉ báo XIKE, nhiều khung, ảnh biểu đồ,
tin tức, tài khoản, lệnh đang mở, lịch sử, báo cáo, quy tắc) để trả lời, suy nghĩ nhiều bước, có trí nhớ lâu dài.

Bộ não: Gemini (khoá Gemini của 🤖 AI trên VPS) hoặc Claude (khoá Claude riêng), chọn trong app.
Agent KHÔNG đặt / sửa / đóng lệnh: mọi công cụ chỉ đọc số liệu (bạn đã dặn không làm bot giao dịch).

Dữ liệu: agent.json (cài đặt + trí nhớ + cuộc trò chuyện), agent_khoa.json (khoá Claude, không gửi ngược về app).
"""
import json
import os
import re
import secrets
import threading
import time
import unicodedata
from datetime import datetime, timedelta, timezone

import canh_bao as cb
import nao_ai

VN = timezone(timedelta(hours=7))
KEEP_CHAT = 80              # số tin giữ lại trong cuộc trò chuyện
MAX_TIER = 60               # 📓 Nhật Ký gấp thếp: bậc không giới hạn, 60 chỉ là mốc chặn kỹ thuật (vốn đầu × 2^59)
# 💬 Chat AI của app khi chọn bộ não Claude (giống lời dặn của Chat AI trên điện thoại)
CHAT_SYSTEM = """Bạn là trợ lý phân tích kỹ thuật XAUUSD (vàng) cho một trader Việt Nam.
Luôn trả lời bằng tiếng Việt, văn bản thuần, không dùng Markdown (không dùng **, #, bảng).
Khi có ảnh biểu đồ: chỉ dùng các con số đọc được trên ảnh. Chỗ nào không đọc rõ thì nói là không đọc được, không bịa số.
Áp dụng đúng các quy tắc người dùng đã dạy. Nếu điều kiện chưa đủ thì nói rõ là chưa có tín hiệu, không ép ra lệnh.
Quy ước pip theo nhật ký của người dùng: 1 pip = 0.1 giá vàng, giá chạy 10 giá (10 USD) là 100 pip.
1 lot = 100 oz: giá chạy 1 giá thì 1 lot lãi hoặc lỗ 100 USD.
Khi nêu khoảng cách SL, TP hãy ghi cả số giá và số pip, ví dụ 10 giá (100 pip)."""
# 🤖 AI trên VPS khi chọn bộ não Claude (lời dặn chi tiết nằm trong câu hỏi)
VPS_SYSTEM = "Bạn là AI phân tích vàng (XAUUSD) chạy trên VPS của một trader Việt Nam. Trả lời bằng tiếng Việt, làm đúng định dạng câu hỏi yêu cầu."
CHAT_KEEP = 20              # số câu trả lời Chat AI giữ trên VPS để app lấy về
KEEP_MEM = 40               # số điều ghi nhớ tối đa
HIST_TURNS = 12             # số tin cũ gửi kèm mỗi lần hỏi (chỉ phần chữ)
HIST_CHARS = 2500           # mỗi tin cũ cắt còn chừng này chữ
TFS = ("M1", "M5", "M15", "M30", "H1", "H4", "D1")

SYSTEM = """Bạn là 🧠 AI Agent của app AI XIKE: trợ lý giao dịch vàng (XAUUSD) riêng cho một người dùng, chạy trên VPS cạnh MT5.

Cách làm việc:
- Luôn trả lời bằng tiếng Việt, ngắn gọn, đi thẳng vào ý; giờ giấc dùng giờ Việt Nam.
- Cần số liệu thì gọi công cụ (gọi được nhiều công cụ trong một bước, nhiều bước liên tiếp). Chỉ dùng số liệu thật từ công cụ, không bịa số. Công cụ lỗi thì nói rõ phần nào chưa xem được.
- Người dùng có thể gửi kèm ảnh (biểu đồ chụp từ app khác như TradingView, MT5): đọc ảnh, rồi đối chiếu với số liệu thật bằng công cụ; ảnh và số liệu VPS khác nhau thì nói rõ.
- Trước khi khuyên hay soạn đề xuất vào lệnh, nên xem thong_ke_qua_khu (tỉ lệ thắng trong quá khứ với cùng SL / TP khi Kết quả XIKE cùng hướng) và so với tỉ lệ hoà vốn.
- Chọn công cụ vừa đủ: câu hỏi nhanh về xu hướng thì chi_bao / nhieu_khung; chỉ chụp ảnh biểu đồ (xem_bieu_do, chậm) khi thật cần nhìn hình.
- Quy tắc XIKE của người dùng: MACD và Stoch RSI cùng chiều trên nến đã đóng là có tín hiệu vào lệnh (Kết quả MUA / BÁN); ngược chiều hoặc Stoch RSI chưa có chiều là ĐỨNG NGOÀI; có tin mạnh thì đứng ngoài. TRIX, EMA 34/80, BOLL chỉ tham khảo, không đổi Kết quả. Quy tắc này thay quy tắc cũ cần cả TRIX: ghi nhớ hay tin cũ nói "đủ 3 chỉ báo" thì bỏ qua. Gọi quy_tac khi cần chi tiết hoặc quy tắc riêng của người dùng.
- BẮT BUỘC với khung M30 (biểu 30 phút, khung chính): mỗi lần xem hay nói về M30, và mỗi lần khuyên hoặc soạn đề xuất vào lệnh, phải đối chiếu [BẢNG CHỈ BÁO XIKE M30] (VPS tự kèm, hoặc gọi chi_bao với tf M30). Trong câu trả lời nêu Kết quả của bảng, chiều MACD và Stoch RSI, rồi TRIX, EMA 34/80, BOLL nếu đáng chú ý. Nhận định bằng mắt hay từ ảnh mà khác bảng thì nói rõ chỗ khác và theo bảng.
{LENH}
- Xu hướng M30 tính theo BOLL 20/2: mỗi lần xem hay nói về biểu đồ M30, nêu xu hướng ngay sau Kết quả, lấy đúng 2 dòng "📐 Xu hướng M30 theo BOLL" và "📐 Kết luận xu hướng M30" trong bảng (VPS tính từ độ dốc đường giữa, giá trên hay dưới đường giữa, dải mở rộng hay bó hẹp, rồi so với EMA 34/80), không tự đoán xu hướng từ ảnh. Xu hướng KHÔNG đổi Kết quả MUA / BÁN / ĐỨNG NGOÀI; Kết quả ngược xu hướng BOLL hoặc BOLL chưa có xu hướng thì nói rõ là rủi ro hơn.
- SL / TP lệnh mới: luật đặt lệnh của người dùng là SL 20 giá, TP 20 giá tính từ giá vào (thắng bằng thua, cần thắng trên 50% mới có lãi). Khuyên vào lệnh hay soạn đề xuất đều dùng mức này; khi soạn đề xuất thì bỏ trống sl và tp để VPS tự điền. Chỉ dùng mức khác khi người dùng nói rõ SL hoặc TP trong câu hỏi. Luật này thay các ghi nhớ hay tin cũ nói SL / TP theo Gann Fan, ATR. Thấy vùng cản, hỗ trợ hay tin mạnh làm mức 20 giá không hợp thì nói cho người dùng biết, không tự đổi.
- Dời SL lệnh đang mở: lấy đúng giá hoà vốn VPS tính sẵn ở mục "Lệnh đang mở" trong Bối cảnh. Lệnh BÁN chỉ khoá lãi khi SL THẤP hơn giá vào, lệnh MUA chỉ khoá lãi khi SL CAO hơn giá vào; SL bằng giá vào là hoà vốn; SL ở phía kia dù chỉ lệch 1 giá là VẪN LỖ, không được gọi là khoá lãi hay bảo toàn lợi nhuận. Nêu mức SL nào thì ghi luôn "khoá lãi X giá" hoặc "vẫn lỗ X giá" bên cạnh.
- Bạn cũng là huấn luyện viên giao dịch: khi xem lại lệnh / tổng kết, nói thẳng lệnh nào đúng quy tắc XIKE, lệnh nào sai (vào ngược Kết quả XIKE, không SL, lot vượt kế hoạch gấp thếp, gồng lỗ, vào lúc tin mạnh...), chỉ ra lỗi lặp lại và 1-3 việc cụ thể để sửa; khen khi giữ kỷ luật. Kế hoạch gấp thếp và kết quả từng ngày của người dùng xem bằng nhat_ky_gap_thep.
- Khi người dùng dặn điều cần nhớ lâu dài (thói quen, giới hạn rủi ro, quy tắc riêng), gọi ghi_nho. Điều đã ghi nhớ có trong phần Bối cảnh.
- Định dạng: chữ thường, xuống dòng rõ ràng, có thể dùng gạch đầu dòng "•" và **in đậm** vài chữ quan trọng; không dùng bảng markdown hay tiêu đề #."""

LENH_NO = ("- Bạn KHÔNG đặt, sửa hay đóng lệnh và không có công cụ nào làm việc đó: người dùng đã dặn không làm bot giao dịch tự động. "
           "Khi khuyên vào lệnh, nêu rõ hướng, vùng vào, SL, TP, lý do và rủi ro, để người dùng tự quyết và tự đặt trong app.")
LENH_PROP = ("- Bạn KHÔNG tự đặt, sửa hay đóng lệnh (người dùng đã dặn không làm bot giao dịch tự động). Bạn chỉ được SOẠN ĐỀ XUẤT bằng công cụ "
             "de_xuat_lenh / de_xuat_sua_lenh / de_xuat_dong_lenh / de_xuat_huy_lenh_cho: đề xuất hiện thành thẻ trong app, chỉ được gửi sang MT5 khi "
             "người dùng tự bấm ✅ Xác nhận và quét vân tay (vẫn qua 🛡️ Bảo vệ tài khoản). Không bao giờ nói là đã đặt / đã sửa / đã đóng lệnh.\n"
             "- Chỉ soạn đề xuất khi người dùng muốn vào / sửa / đóng lệnh hoặc hỏi kế hoạch cụ thể, hoặc khi lệnh đang mở cần bảo vệ (ví dụ dời SL); "
             "xem số liệu bằng công cụ trước, đề xuất phải theo quy tắc XIKE, luôn có SL, tối đa 1-2 đề xuất mỗi câu trả lời. Đề xuất lệnh mới không "
             "cần ghi lot: VPS tự tính lot theo % rủi ro mặc định (trừ khi người dùng nói lot hoặc % rủi ro). Công cụ báo lỗi (ví dụ 🛡️ Bảo vệ sẽ chặn) "
             "thì nói rõ cho người dùng, không cố lách. Trong câu trả lời, tóm tắt đề xuất và nhắc bấm ✅ Xác nhận trong thẻ đề xuất nếu đồng ý.")

TOOLS = [
    {"name": "gia_hien_tai", "desc": "Giá Bid / Ask, spread, giá mở / cao / thấp trong ngày của mã (mặc định XAUUSD).",
     "params": {"ma": {"type": "string", "desc": "Mã, ví dụ XAUUSD (bỏ trống = mã chính)"}}},
    {"name": "nen", "desc": "Các nến gần nhất (giờ VN, mở / cao / thấp / đóng) của một khung, kèm biên độ. Nến cuối là nến đang chạy.",
     "params": {"tf": {"type": "string", "desc": "Khung", "enum": list(TFS)},
                "so_nen": {"type": "integer", "desc": "Số nến, 10 đến 150 (mặc định 50)"}},
     "required": ["tf"]},
    {"name": "chi_bao", "desc": "Bảng tín hiệu XIKE trên nến vừa đóng của một khung: Kết quả MUA / BÁN / ĐỨNG NGOÀI, MACD (cột %, lực), "
                                "Stoch RSI, TRIX, EMA 34/80, BOLL, mẫu nến, cảnh báo đặc biệt cùng chiều, ATR, đồng thuận khung lớn, có tin mạnh không.",
     "params": {"tf": {"type": "string", "desc": "Khung", "enum": list(TFS)}}, "required": ["tf"]},
    {"name": "nhieu_khung", "desc": "Kết quả XIKE trên nến vừa đóng của mọi khung M5, M15, M30, H1, H4, D1 (mỗi khung một dòng) để xem đồng thuận.",
     "params": {}},
    {"name": "xem_bieu_do", "desc": "Chụp ảnh biểu đồ XIKE (nến, EMA, BOLL, MACD, TRIX, Stoch RSI, lệnh đang mở) kèm bảng tín hiệu chi tiết. "
                                    "Chậm (tới 1 phút): chỉ dùng khi cần nhìn hình (vùng giá, mẫu hình, cản).",
     "params": {"tf": {"type": "string", "desc": "Khung", "enum": ["M5", "M15", "M30", "H1", "H4"]}}, "required": ["tf"]},
    {"name": "tin_tuc", "desc": "Lịch tin kinh tế: tin đã ra trong 24 giờ (có số thực tế, ảnh hưởng tới vàng) và tin sắp ra.",
     "params": {}},
    {"name": "tai_khoan", "desc": "Số dư, vốn, ký quỹ, lãi / lỗ đang chạy và tình trạng 🛡️ Bảo vệ tài khoản (lỗ hôm nay, còn được lỗ bao nhiêu, thua liên tiếp, đang nghỉ không).",
     "params": {}},
    {"name": "lenh_dang_mo", "desc": "Các lệnh đang mở (giá vào, SL, TP, lãi / lỗ, cách SL / TP bao nhiêu giá) và lệnh chờ.",
     "params": {}},
    {"name": "lich_su_lenh", "desc": "Lệnh đã đóng trong N ngày gần nhất: thống kê thắng / thua, lãi / lỗ, sụt giảm, chuỗi thua và danh sách lệnh.",
     "params": {"so_ngay": {"type": "integer", "desc": "Số ngày, 1 đến 60 (mặc định 7)"}}},
    {"name": "bao_cao_giao_dich", "desc": "Báo cáo giao dịch N ngày gần nhất như báo cáo tuần: tổng kết, lỗi hay mắc kèm lời khuyên, "
                                          "vào lệnh thuận / ngược Kết quả XIKE, theo giờ, so với kỳ trước.",
     "params": {"so_ngay": {"type": "integer", "desc": "Số ngày, 1 đến 31 (mặc định 7)"}}},
    {"name": "thong_ke_qua_khu", "desc": "Tỉ lệ thắng trong quá khứ (khoảng 2500 nến) nếu vào lệnh MUA / BÁN với SL, TP (tính bằng giá) cho trước, "
                                         "gom theo Kết quả XIKE lúc vào: cùng hướng / đứng ngoài / ngược hướng; kèm tỉ lệ cần để hoà vốn.",
     "params": {"huong": {"type": "string", "desc": "MUA hoặc BAN", "enum": ["MUA", "BAN"]},
                "sl_gia": {"type": "number", "desc": "Khoảng cách SL tính bằng giá; bỏ trống = 20 giá (luật đặt lệnh)"},
                "tp_gia": {"type": "number", "desc": "Khoảng cách TP tính bằng giá; bỏ trống = 20 giá, hoặc bằng SL nếu có nêu SL"},
                "tf": {"type": "string", "desc": "Khung; bỏ trống = khung Kết quả XIKE (thường M30)", "enum": ["M5", "M15", "M30", "H1", "H4"]}},
     "required": ["huong"]},
    {"name": "nhat_ky_gap_thep", "desc": "Nhật Ký gấp thếp của người dùng (app gửi lên VPS): kế hoạch (vốn, % mỗi lệnh, TP, số ngày mỗi bậc, bậc gấp đôi không giới hạn), "
                                         "đang ở bậc / ngày nào, lot và mục tiêu mỗi ngày của bậc, kết quả thắng / thua từng ngày gần đây, chuỗi thua, lỗ lớn nhất.",
     "params": {"so_ngay": {"type": "integer", "desc": "Số ngày gần nhất muốn xem, 1 đến 60 (mặc định 20)"}}},
    {"name": "quy_tac", "desc": "Quy tắc giao dịch XIKE đầy đủ và các quy tắc riêng người dùng đã nhập trong app.",
     "params": {}},
    {"name": "ai_vps_gan_day", "desc": "Các lần 🤖 AI trên VPS tự phân tích gần nhất (khi MACD / TRIX cắt): thời gian, khung, lý do, nhận định.",
     "params": {"so": {"type": "integer", "desc": "Số lần, 1 đến 5 (mặc định 3)"}}},
    {"name": "ghi_nho", "desc": "Ghi nhớ lâu dài một điều người dùng dặn (một câu ngắn, rõ ràng). Lần sau vẫn nhớ.",
     "params": {"noi_dung": {"type": "string", "desc": "Điều cần nhớ"}}, "required": ["noi_dung"]},
    {"name": "xoa_ghi_nho", "desc": "Xoá một điều đã ghi nhớ (theo mã trong phần Bối cảnh) khi người dùng bảo quên đi hoặc điều đó đã sai.",
     "params": {"id": {"type": "string", "desc": "Mã điều ghi nhớ"}}, "required": ["id"]},
]

TOOLS_PROP = [
    {"name": "de_xuat_lenh", "desc": "Soạn ĐỀ XUẤT một lệnh mới (KHÔNG gửi sang MT5: người dùng tự bấm Xác nhận + quét vân tay). "
                                     "SL / TP mặc định 20 giá / 20 giá: VPS tự điền. VPS kiểm tra SL/TP đúng phía, tự tính lot (theo bậc Nhật Ký nếu người dùng bật 'Lô theo bậc', không thì theo % rủi ro), xem trước 🛡️ Bảo vệ tài khoản; lỗi thì báo lại.",
     "params": {"huong": {"type": "string", "desc": "MUA hoặc BAN", "enum": ["MUA", "BAN"]},
                "loai": {"type": "string", "desc": "thi_truong (khớp ngay), limit hoặc stop (lệnh chờ)", "enum": ["thi_truong", "limit", "stop"]},
                "gia_vao": {"type": "number", "desc": "Giá đặt cho lệnh limit / stop (bỏ trống với lệnh thị trường)"},
                "sl": {"type": "number", "desc": "Giá cắt lỗ, CHỈ điền khi người dùng nói rõ SL trong câu hỏi; bỏ trống = VPS đặt cách giá vào 20 giá"},
                "tp": {"type": "number", "desc": "Giá chốt lời, CHỈ điền khi người dùng nói rõ TP trong câu hỏi; bỏ trống = VPS đặt cách giá vào 20 giá"},
                "lot": {"type": "number", "desc": "Khối lượng, chỉ khi người dùng nói rõ; bỏ trống = tự tính theo % rủi ro"},
                "rui_ro_pct": {"type": "number", "desc": "% số dư chấp nhận mất nếu chạm SL, chỉ khi người dùng nói rõ; bỏ trống = mức mặc định trong cài đặt"},
                "ly_do": {"type": "string", "desc": "Lý do ngắn gọn theo quy tắc XIKE"}},
     "required": ["huong", "ly_do"]},
    {"name": "de_xuat_sua_lenh", "desc": "Soạn ĐỀ XUẤT sửa SL / TP của một lệnh đang mở (ví dụ dời SL về hoà vốn, khoá lãi). Người dùng tự xác nhận.",
     "params": {"ticket": {"type": "integer", "desc": "Số vé lệnh (#...) từ lenh_dang_mo"},
                "sl": {"type": "number", "desc": "SL mới (bắt buộc)"},
                "tp": {"type": "number", "desc": "TP mới; bỏ trống = giữ TP cũ, 0 = bỏ TP"},
                "ly_do": {"type": "string", "desc": "Lý do ngắn gọn"}},
     "required": ["ticket", "sl", "ly_do"]},
    {"name": "de_xuat_dong_lenh", "desc": "Soạn ĐỀ XUẤT đóng một lệnh đang mở (cả lệnh hoặc một phần). Người dùng tự xác nhận.",
     "params": {"ticket": {"type": "integer", "desc": "Số vé lệnh (#...) từ lenh_dang_mo"},
                "lot": {"type": "number", "desc": "Đóng một phần bao nhiêu lot; bỏ trống = đóng cả lệnh"},
                "ly_do": {"type": "string", "desc": "Lý do ngắn gọn"}},
     "required": ["ticket", "ly_do"]},
    {"name": "de_xuat_huy_lenh_cho", "desc": "Soạn ĐỀ XUẤT huỷ một lệnh chờ (limit / stop). Người dùng tự xác nhận.",
     "params": {"ticket": {"type": "integer", "desc": "Số vé lệnh chờ từ lenh_dang_mo"},
                "ly_do": {"type": "string", "desc": "Lý do ngắn gọn"}},
     "required": ["ticket", "ly_do"]},
]
VOICE_NOTE = ("\n\n[CÁCH TRẢ LỜI] Người dùng hỏi bằng giọng nói và sẽ NGHE câu trả lời (chữ nhận từ giọng nói có thể sai vài từ, hiểu theo ngữ cảnh "
              "giao dịch vàng). Trả lời ngắn 3-6 câu, văn nói tự nhiên, kết luận trước, không bảng, không gạch đầu dòng, chỉ nêu các con số quan trọng nhất. "
              "Vẫn phải lấy số liệu thật bằng công cụ như bình thường.")
PROP_TOOLS = tuple(t["name"] for t in TOOLS_PROP)
MAX_PROPS_RUN = 3
KEEP_PROPS = 50

LABEL = {
    "gia_hien_tai": "💲 Xem giá", "nen": "🕯️ Xem nến {tf}", "chi_bao": "📋 Đọc chỉ báo {tf}", "nhieu_khung": "🧭 So các khung",
    "xem_bieu_do": "📸 Chụp biểu đồ {tf}", "tin_tuc": "📰 Đọc lịch tin", "tai_khoan": "💰 Xem tài khoản",
    "lenh_dang_mo": "📂 Xem lệnh đang mở", "lich_su_lenh": "📜 Xem lịch sử {so_ngay} ngày", "bao_cao_giao_dich": "📊 Làm báo cáo {so_ngay} ngày",
    "quy_tac": "📏 Đọc quy tắc", "nhat_ky_gap_thep": "📓 Đọc Nhật Ký gấp thếp", "thong_ke_qua_khu": "📊 Thống kê quá khứ {huong}", "ai_vps_gan_day": "🤖 Xem AI VPS phân tích", "ghi_nho": "📝 Ghi nhớ", "xoa_ghi_nho": "🗑️ Xoá ghi nhớ",
    "de_xuat_lenh": "🧾 Soạn đề xuất lệnh {huong}", "de_xuat_sua_lenh": "🧾 Soạn đề xuất sửa #{ticket}",
    "de_xuat_dong_lenh": "🧾 Soạn đề xuất đóng #{ticket}", "de_xuat_huy_lenh_cho": "🧾 Soạn đề xuất huỷ #{ticket}",
}


WATCH_PROMPT = ("[CHẾ ĐỘ TRỰC 24/7] Bạn tự thức dậy vì sự kiện dưới đây (người dùng không hỏi). Xem nhanh số liệu thật cần thiết "
                "(vài công cụ là đủ), rồi viết bản tin NGẮN để gửi về điện thoại: dòng đầu là tiêu đề dưới 60 ký tự; sau đó tối đa 5 dòng: "
                "chuyện gì xảy ra, ảnh hưởng tới lệnh đang mở (nếu có), nên làm gì. Không bịa số. Chỉ soạn đề xuất khi lệnh đang mở cần bảo vệ "
                "gấp hoặc tín hiệu rất rõ theo quy tắc XIKE. Nếu sự kiện không đáng làm phiền người dùng (tín hiệu yếu, không ảnh hưởng gì, "
                "trùng bản tin vừa gửi), trả lời đúng hai chữ: BỎ QUA")
BRIEF_PROMPT = ("[BẢN TIN] {name}: viết bản tin tổng quan vàng cho người dùng. Xem giá và biên độ (gia_hien_tai), Kết quả XIKE các khung "
                "(nhieu_khung), tin mạnh hôm nay (tin_tuc), lệnh đang mở và 🛡️ còn được lỗ bao nhiêu (lenh_dang_mo, tai_khoan). Dòng đầu là "
                "tiêu đề dưới 60 ký tự; sau đó tối đa 8 dòng; kết thúc bằng kế hoạch: chờ mua / bán ở vùng nào, tránh giờ tin nào. "
                "Không soạn đề xuất trừ khi lệnh đang mở cần bảo vệ.")
REVIEW_PROMPT = ("[TỔNG KẾT NGÀY] {name}: huấn luyện người dùng về ngày giao dịch hôm nay. Xem lich_su_lenh (so_ngay 1, và 7 để so lỗi lặp lại; "
                 "mỗi lệnh có Kết quả XIKE lúc vào), nhat_ky_gap_thep, tai_khoan. Viết: dòng đầu là tiêu đề dưới 60 ký tự; điểm kỷ luật hôm nay 0-10 "
                 "theo quy tắc XIKE; lệnh tốt nhất / tệ nhất và vì sao; so với kế hoạch gấp thếp (lot, mục tiêu ngày); lỗi lặp lại trong 7 ngày; "
                 "1-3 việc cụ thể cho ngày mai. Tối đa 10 dòng. Nếu một lỗi lặp lại từ 3 lần trong 7 ngày và chưa có trong ghi nhớ thì ghi_nho "
                 "'Bài học: ...'. Hôm nay không có lệnh nào đóng thì trả lời đúng hai chữ: BỎ QUA")
WEEK_PROMPT = ("[TỔNG KẾT TUẦN] {name}: huấn luyện người dùng về tuần giao dịch vừa qua. Xem bao_cao_giao_dich (so_ngay 7), lich_su_lenh (so_ngay 7), "
               "nhat_ky_gap_thep. Viết: dòng đầu là tiêu đề dưới 60 ký tự; kết quả tuần và so với kế hoạch gấp thếp; 3 lỗi tốn tiền nhất (số lệnh, "
               "số tiền); điều đã làm tốt; kế hoạch tuần tới (3 việc). Tối đa 12 dòng. Lỗi lặp lại nhiều lần mà chưa có trong ghi nhớ thì ghi_nho "
               "'Bài học: ...'. Tuần không có lệnh nào thì trả lời đúng hai chữ: BỎ QUA")
CLOSED_PROMPT = ("[LỆNH VỪA ĐÓNG] Nhận xét ngắn lệnh vừa đóng dưới đây như huấn luyện viên. Xem lich_su_lenh (so_ngay 1) để biết giá vào / ra, SL, "
                 "Kết quả XIKE lúc vào. Dòng đầu là tiêu đề dưới 60 ký tự; sau đó tối đa 4 dòng: vào lệnh có đúng quy tắc XIKE không, ra lệnh hợp lý "
                 "không, một bài học ngắn. Không soạn đề xuất.")
WATCH_COOL = {"combo": 1800, "verdict": 1200, "news": 1800, "news_soon": 1800, "pos": 7200, "brief": 0, "closed": 3600, "review": 0, "week": 0}
SCHEDULED = ("brief", "review", "week")         # theo giờ hẹn: không tính giới hạn mỗi giờ
WATCH_KIND_VI = {"combo": "⚡ Cảnh báo đặc biệt", "verdict": "🧭 Kết quả XIKE đổi", "news": "📰 Tin vừa ra", "news_soon": "📰 Tin sắp ra",
                 "pos": "📂 Lệnh đang mở", "brief": "🗞️ Bản tin", "closed": "🎓 Lệnh vừa đóng", "review": "🎓 Tổng kết", "week": "🎓 Tổng kết tuần"}
KEEP_WLOG = 40
# Người dùng có nêu SL / TP không: có thì Agent được dùng mức khác, không thì VPS luôn đặt 20 / 20 giá (cb.SL_FIX, cb.TP_FIX)
SAID_SL_RE = re.compile(r"(?i)\bS\s?L\b|stop\s?loss|cắt lỗ|dừng lỗ|lỗ\s*(?:tối đa\s*)?\d")
SAID_TP_RE = re.compile(r"(?i)\bT\s?P\b|take\s?profit|chốt lời|(?:ăn|lời|lãi)\s*\d|\bR\s?:?\s?R\b|\b1\s?:\s?\d")
NO_TP_RE = re.compile(r"(?i)\b(?:không|ko|k|khỏi|bỏ)\s+(?:cần\s+|đặt\s+|để\s+|có\s+)?TP\b")
SL_FOOT = "📏 VPS tính SL (chưa gồm phí, trượt giá):"
SL_MOVE_RE = re.compile(r"(?i)(?:dời|kéo|chuyển|đưa|nâng|hạ|siết|thắt|dịch)[^\n]{0,40}?\b(?:SL|stop\s?loss|dừng lỗ|cắt lỗ)\b|\bSL\b[^\n]{0,12}\b(?:về|lên|xuống)\b")
SL_PX_RE = re.compile(r"(?<![\d.,#])\d{4,5}(?:[.,]\d{1,3})?(?!\d)")
M30_HEAD = "[BẢNG CHỈ BÁO XIKE M30] (VPS tự kèm, bắt buộc đối chiếu trước khi nhận định M30 hoặc vào lệnh)\n"
M30_RE = re.compile(r"(?i)\bm\s?30\b|\b30\s?m\b|\b30\s?p\b|\b30\s?ph[uú]t\b|\b(?:khung|bi[eể]u(?:\s?đ[oồ])?|n[eế]n)\s?30\b")   # câu hỏi nhắc tới biểu 30 phút


def watch_default():
    return {"on": True, "combo": True, "combo_min": 3, "verdict": True, "news": True, "pos": True,
            "brief1": "07:30", "brief2": "19:00", "per_hour": 4, "per_day": 20,
            "closed": True, "review": "23:30", "week": "09:00",
            "only_agent": False}      # 🔕 chỉ nhận bản tin Agent: cảnh báo gốc của sự kiện Agent trực không gửi (Agent không xử lý được thì vẫn gửi)


def step_label(name, args):
    a = {"tf": "", "so_ngay": 7, "huong": "", "ticket": ""}
    a.update({k: v for k, v in (args or {}).items() if isinstance(v, (str, int, float))})
    try:
        return LABEL.get(name, "🔧 " + name).format(**a).strip()
    except (KeyError, IndexError, ValueError):
        return LABEL.get(name, "🔧 " + name).split(" {")[0]


def default_config():
    return {
        "brain": "gemini",            # gemini | claude
        "g_model": "",                # trống: dùng model của 🤖 AI trên VPS (và model dự phòng)
        "c_model": nao_ai.CLAUDE_DEFAULT,
        "effort": "medium",           # Claude: mức suy nghĩ low / medium / high
        "day_max": 150,               # tối đa số lần gọi máy chủ AI mỗi ngày (giờ VN), mỗi câu hỏi thường 2-6 lần
        "steps": 8,                   # tối đa số bước gọi công cụ cho một câu hỏi
        "props": True,                # cho Agent soạn đề xuất lệnh (người dùng bấm ✅ + quét vân tay mới gửi)
        "risk_pct": 1.0,              # % rủi ro mặc định khi Agent tự tính lot cho đề xuất lệnh mới
        "prop_ttl": 10,               # đề xuất hết hạn sau bao nhiêu phút (giá đã chạy xa)
        "watch": watch_default(),     # 🛰️ trực 24/7: tự thức dậy theo sự kiện / bản tin theo giờ, báo về điện thoại
        "usd_day_max": 3.0,           # Claude: dừng khi ước tính tiền hôm nay tới mức này (USD); 0 = không giới hạn
    }


def _int(v, lo, hi, dflt):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return dflt


class Agent:
    def __init__(self, mt5, lock, symbols, folder, alerts=None, ai=None, guard=None, offset=None):
        self.mt5, self.lock, self.symbols = mt5, lock, list(symbols) or ["XAUUSD"]
        self.alerts, self.ai, self.guard, self.offset = alerts, ai, guard, offset
        self.path = os.path.join(folder, "agent.json")
        self.key_path = os.path.join(folder, "agent_khoa.json")
        self.cfg = default_config()
        self.mem, self.chat, self.props = [], [], []
        self._run_props = []          # mã các đề xuất soạn trong lượt đang chạy
        self.wq, self.wlog, self.wakes, self.briefs_done = [], [], [], {}
        self.journal = {}             # Nhật Ký gấp thếp app gửi lên: {at, data}
        self.usage = {}               # ngày (giờ VN) -> token / tiền đã dùng
        self._warned = {}
        self._chats = {}                    # 💬 Chat AI qua VPS (Claude): mã -> {done, text | error}
        self._cool, self._pos_at = {}, 0.0
        self.calls = {"day": "", "n": 0}
        self.claude_key = ""
        self.run = None               # lượt đang chạy / vừa xong: {id, q, status, steps, t0, brain, error}
        self.lk = threading.RLock()
        self._run_lock = threading.Lock()
        self._load()

    # ----- lưu trữ -----
    def _read(self, path, default):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return default

    def _write(self, path, data):
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)

    def _load(self):
        d = self._read(self.path, {})
        for k in self.cfg:
            if k in (d.get("cfg") or {}):
                self.cfg[k] = d["cfg"][k] if k != "watch" else dict(watch_default(), **(d["cfg"][k] or {}))
        self.mem = [m for m in d.get("mem") or [] if isinstance(m, dict) and m.get("text")][-KEEP_MEM:]
        self.wlog = [x for x in d.get("wlog") or [] if isinstance(x, dict)][-KEEP_WLOG:]
        self.wakes = [float(x) for x in d.get("wakes") or [] if isinstance(x, (int, float))][-200:]
        self.briefs_done = d.get("briefs_done") if isinstance(d.get("briefs_done"), dict) else {}
        self.journal = d.get("journal") if isinstance(d.get("journal"), dict) else {}
        self.usage = d.get("usage") if isinstance(d.get("usage"), dict) else {}
        self.chat = [m for m in d.get("chat") or [] if isinstance(m, dict) and m.get("id")][-KEEP_CHAT:]
        self.calls = d.get("calls") or {"day": "", "n": 0}
        self.props = [x for x in d.get("props") or [] if isinstance(x, dict) and x.get("id")][-KEEP_PROPS:]
        self.claude_key = str(self._read(self.key_path, {}).get("claude", ""))

    def _save(self):
        with self.lk:
            self._write(self.path, {"cfg": self.cfg, "mem": self.mem, "chat": self.chat, "calls": self.calls, "props": self.props,
                                    "wlog": self.wlog, "wakes": self.wakes, "briefs_done": self.briefs_done, "journal": self.journal,
                                    "usage": self.usage})

    # ----- app đọc / sửa -----
    def _today(self):
        day = datetime.now(VN).strftime("%Y-%m-%d")
        if self.calls.get("day") != day:
            self.calls = {"day": day, "n": 0}
        return self.calls

    def public(self, after=""):
        with self.lk:
            c = self._today()
            chat = [m for m in self.chat if m["id"] > after] if after else self.chat[-30:]
            g_models = []
            if self.ai is not None:
                with self.ai.cfg_lock:
                    g_models = [self.ai.cfg.get("model", ""), self.ai.cfg.get("fallback", "")]
            return {"ok": True, "cfg": dict(self.cfg), "mem": list(self.mem), "chat": chat, "props": self._props_view(),
                    "run": dict(self.run, steps=list(self.run["steps"])) if self.run else None,
                    "today": c["n"], "has_claude": bool(self.claude_key),
                    "claude_tail": self.claude_key[-4:] if len(self.claude_key) > 12 else "",
                    "has_gemini": bool(self.ai and self.ai.key), "g_models": [m for m in g_models if m],
                    "claude_models": list(nao_ai.CLAUDE_MODELS),
                    "watch_log": list(self.wlog[-15:]), "watch_queue": len(self.wq), "watch_today": self._wakes_today(),
                    "watch_hour": sum(1 for x in self.wakes if time.time() - x < 3600),
                    "journal_at": self.journal.get("at", 0), "journal_days": len((self.journal.get("data") or {}).get("days") or []),
                    "usage": self._usage_view()}

    def _props_view(self):
        """Đề xuất gần đây (mới nhất sau cùng), đề xuất còn chờ mà quá hạn thì ghi là hết hạn."""
        now = time.time()
        for x in self.props:
            if x.get("status") in ("pending", "failed") and now > x.get("exp", 0):
                x["status"] = "expired"
        return [dict(x) for x in self.props[-20:]]

    def _prop_find(self, pid):
        for x in self.props:
            if x["id"] == str(pid):
                return x
        raise ValueError("Không có đề xuất " + str(pid))

    def update(self, body):
        with self.lk:
            c = self.cfg
            if body.get("brain") in ("gemini", "claude"):
                c["brain"] = body["brain"]
            for k in ("g_model", "c_model"):
                if k in body:
                    v = str(body[k] or "").strip()
                    if v and not re.fullmatch(r"[A-Za-z0-9._-]{3,64}", v):
                        raise ValueError("Tên model không hợp lệ")
                    c[k] = v if (v or k == "g_model") else nao_ai.CLAUDE_DEFAULT
            if body.get("effort") in nao_ai.EFFORTS:
                c["effort"] = body["effort"]
            if "day_max" in body:
                c["day_max"] = _int(body["day_max"], 10, 2000, c["day_max"])
            if "steps" in body:
                c["steps"] = _int(body["steps"], 2, 15, c["steps"])
            if "usd_day_max" in body:
                try:
                    v = float(body["usd_day_max"])
                    c["usd_day_max"] = 0.0 if v <= 0 else max(0.0001, min(1000.0, round(v, 4)))     # 0 = không giới hạn
                except (TypeError, ValueError):
                    raise ValueError("Hạn mức tiền không hợp lệ")
            if "props" in body:
                c["props"] = bool(body["props"])
            if "risk_pct" in body:
                try:
                    c["risk_pct"] = max(0.1, min(10.0, round(float(body["risk_pct"]), 2)))
                except (TypeError, ValueError):
                    raise ValueError("% rủi ro không hợp lệ")
            if "prop_ttl" in body:
                c["prop_ttl"] = _int(body["prop_ttl"], 2, 60, c["prop_ttl"])
            if isinstance(body.get("watch"), dict):
                w, b = dict(c.get("watch") or watch_default()), body["watch"]
                for k in ("on", "combo", "verdict", "news", "pos", "closed", "only_agent"):
                    if k in b:
                        w[k] = bool(b[k])
                if "combo_min" in b:
                    w["combo_min"] = _int(b["combo_min"], 2, 4, w["combo_min"])
                for k in ("brief1", "brief2", "review", "week"):
                    if k in b:
                        v = str(b[k] or "").strip()
                        if v and not re.fullmatch(r"([01][0-9]|2[0-3]):[0-5][0-9]", v):
                            raise ValueError("Giờ bản tin phải dạng HH:MM")
                        w[k] = v
                if "per_hour" in b:
                    w["per_hour"] = _int(b["per_hour"], 1, 20, w["per_hour"])
                if "per_day" in b:
                    w["per_day"] = _int(b["per_day"], 1, 200, w["per_day"])
                c["watch"] = w
                if not w["on"]:
                    for ev in self.wq:
                        self._raw_push(ev)
                    self.wq = []
            if isinstance(body.get("journal"), dict):
                self.journal = {"at": int(time.time()), "data": self._journal_clean(body["journal"])}
            if body.get("review_now"):
                if not (c.get("watch") or {}).get("on"):
                    raise ValueError("Bật 🛰️ Trực 24/7 và bấm Lưu trước khi thử tổng kết")
                self._enqueue("review", "Tổng kết thử (bạn bấm)", "", key="review:now:" + str(int(time.time())))
            if body.get("brief_now"):
                if not (c.get("watch") or {}).get("on"):
                    raise ValueError("Bật 🛰️ Trực 24/7 và bấm Lưu trước khi thử bản tin")
                self._enqueue("brief", "Bản tin thử (bạn bấm)", "", key="brief:now:" + str(int(time.time())))
            if body.get("prop_reject"):
                x = self._prop_find(body["prop_reject"])
                if x["status"] in ("pending", "failed"):
                    x["status"], x["done_at"] = "rejected", int(time.time())
            if isinstance(body.get("prop_result"), dict):
                r = body["prop_result"]
                x = self._prop_find(r.get("id"))
                if x["status"] not in ("pending", "failed", "expired"):
                    raise ValueError("Đề xuất này đã " + {"done": "gửi xong", "rejected": "bị bỏ qua"}.get(x["status"], x["status"]))
                x["status"] = "done" if r.get("ok") else "failed"
                x["result"] = str(r.get("msg") or "")[:300] + (" · " + x["sent"] if r.get("ok") and x.get("sent") else "")
                if r.get("ticket"):
                    try:
                        x["res_ticket"] = int(r["ticket"])
                    except (TypeError, ValueError):
                        pass
                x["done_at"] = int(time.time())
            if body.get("mem_del"):
                self.mem = [m for m in self.mem if m["id"] != str(body["mem_del"])]
            if body.get("mem_clear"):
                self.mem = []
            if body.get("clear_chat"):
                if self.run and self.run.get("status") == "running":
                    raise ValueError("Agent đang trả lời, chờ xong rồi xoá")
                self.chat, self.run = [], None
            self._save()
        if "claude_key" in body:
            k = str(body["claude_key"] or "").strip()
            if k and not re.fullmatch(r"[A-Za-z0-9_-]{20,300}", k):
                raise ValueError("Khoá Claude không đúng dạng (bắt đầu bằng sk-ant-...)")
            self.claude_key = k
            self._write(self.key_path, {"claude": k})
        return self.public()

    def backup(self):
        with self.lk:
            return {"cfg": dict(self.cfg), "mem": list(self.mem)}, self.claude_key

    def restore(self, data, key=None):
        with self.lk:
            for k in self.cfg:
                if k in (data.get("cfg") or {}):
                    self.cfg[k] = data["cfg"][k]
            if isinstance(data.get("mem"), list):
                self.mem = [m for m in data["mem"] if isinstance(m, dict) and m.get("text")][-KEEP_MEM:]
            self._save()
        if key is not None and re.fullmatch(r"[A-Za-z0-9_-]{20,300}", str(key)):
            self.claude_key = str(key)
            self._write(self.key_path, {"claude": self.claude_key})

    # ----- hỏi -----
    def _msg(self, role, text, **extra):
        m = {"id": f"{int(time.time() * 1000):013d}-{secrets.token_hex(3)}", "role": role, "text": text, "t": int(time.time())}
        m.update(extra)
        return m

    def _add(self, m):
        with self.lk:
            self.chat.append(m)
            self.chat = self.chat[-KEEP_CHAT:]
            self._save()

    # ----- 💰 lượt / token / tiền -----
    def _uday(self):
        day = datetime.now(VN).strftime("%Y-%m-%d")
        u = self.usage.get(day)
        if u is None:
            u = self.usage[day] = {"g_in": 0, "g_out": 0, "c_in": 0, "c_out": 0, "c_cr": 0, "c_cw": 0, "usd": 0.0}
            for k in sorted(self.usage)[:-14]:
                self.usage.pop(k, None)
        return day, u

    def on_usage(self, brain, model, tin, tout, cread, cwrite):
        with self.lk:
            _day, u = self._uday()
            if brain == "gemini":
                u["g_in"] += tin
                u["g_out"] += tout
            else:
                u["c_in"] += tin
                u["c_out"] += tout
                u["c_cr"] += cread
                u["c_cw"] += cwrite
                cost = nao_ai.claude_cost(model, tin, tout, cread, cwrite)
                if cost:
                    u["usd"] = round(u["usd"] + cost, 6)
        cap = float(self.cfg.get("usd_day_max") or 0)
        if brain == "claude" and cap > 0 and u["usd"] >= 0.8 * cap:
            self._warn_once("usd80" if u["usd"] < cap else "usd100", "XIKE 🧠 Agent: tiền Claude hôm nay ≈ " + format(u["usd"], ".2f") + " $ / hạn mức "
                            + format(cap, "g") + " $", "Tới hạn mức thì Agent tạm dừng tới 0:00 giờ VN. Đổi hạn mức trong thẻ 🧠 Agent.")

    def _warn_once(self, key, title, msg):
        day = datetime.now(VN).strftime("%Y-%m-%d")
        with self.lk:
            got = self._warned.setdefault(day, set())
            if key in got:
                return
            got.add(key)
        if self.alerts is not None:
            try:
                self.alerts.push(title, msg, 3, "brain")
            except Exception:
                pass

    def _usage_view(self):
        _day, u = self._uday()
        days = [dict(self.usage[k], day=k) for k in sorted(self.usage)[-7:]]
        return {"today": dict(u), "days": days, "usd_day_max": self.cfg.get("usd_day_max", 0)}

    def brain(self):
        cfg = dict(self.cfg)

        def on_call():
            with self.lk:
                c = self._today()
                if c["n"] >= cfg["day_max"]:
                    raise nao_ai.BrainQuota("Đã dùng hết " + str(cfg["day_max"]) + " lần gọi AI hôm nay (giới hạn trong thẻ 🧠 AI Agent)")
                cap = float(cfg.get("usd_day_max") or 0)
                if cfg["brain"] == "claude" and cap > 0 and self._uday()[1]["usd"] >= cap:
                    raise nao_ai.BrainQuota("Đã tới hạn mức tiền Claude hôm nay (≈ " + format(cap, "g") + " $, đổi trong thẻ 🧠 AI Agent)")
                c["n"] += 1
                n = c["n"]
            if n == int(cfg["day_max"] * 0.8) or n == cfg["day_max"]:
                self._warn_once("calls" + str(n), "XIKE 🧠 Agent đã dùng " + str(n) + "/" + str(cfg["day_max"]) + " lần gọi AI hôm nay",
                                "Hết lượt thì Agent (kể cả trực 24/7) tạm dừng tới 0:00 giờ VN. Đổi giới hạn trong thẻ 🧠 Agent.")
        if cfg["brain"] == "claude":
            return nao_ai.ClaudeBrain(self.claude_key, cfg["c_model"], cfg["effort"], on_call=on_call, on_usage=self.on_usage)
        models = [cfg["g_model"]] if cfg["g_model"] else []
        spent = None
        if self.ai is not None:
            with self.ai.cfg_lock:
                models += [self.ai.cfg.get("model", ""), self.ai.cfg.get("fallback", "")]
            spent = self.ai._spent
        seen = []
        for m in models:
            if m and m not in seen:
                seen.append(m)
        return nao_ai.GeminiBrain(self.ai.key if self.ai else "", seen, on_call=on_call, spent=spent, on_usage=self.on_usage)

    # ----- 🧠 Một bộ não cho mọi phần AI: AI trên VPS và 💬 Chat AI cũng dùng Claude khi chọn Claude -----
    def use_claude(self):
        return self.cfg.get("brain") == "claude"

    def claude_once(self, system, user_text, turns=None, images=None):
        """Gọi Claude một lượt (không công cụ) bằng khoá + model + mức suy nghĩ của Agent. Tiền tính chung hạn mức mỗi ngày.
        Trả (chữ, model). Lỗi: nao_ai.BrainError / BrainBusy / BrainQuota (chữ tiếng Việt)."""
        cfg = dict(self.cfg)

        def on_call():
            cap = float(cfg.get("usd_day_max") or 0)
            with self.lk:
                spent = self._uday()[1]["usd"]
            if cap > 0 and spent >= cap:
                raise nao_ai.BrainQuota("Đã tới hạn mức tiền Claude hôm nay (≈ " + format(cap, "g") + " $, đổi trong Cài đặt → 🧠 AI Agent)")
        brain = nao_ai.ClaudeBrain(self.claude_key, cfg["c_model"], cfg["effort"], on_call=on_call, on_usage=self.on_usage)
        r = brain.run(system, list(turns or []), user_text, [], None, images=images)
        return r["text"], r["model"]

    def claude_analyze(self, prompt, img_b64):
        """🤖 AI trên VPS hỏi Claude: câu hỏi đầy đủ + ảnh biểu đồ JPEG. Trả (chữ, model)."""
        return self.claude_once(VPS_SYSTEM, prompt, images=[{"mime": "image/jpeg", "data": img_b64}] if img_b64 else None)

    def _chat_system(self, extra):
        import ai_vps
        xk, _n = ai_vps.xike_rules()
        rules, size = [], 0
        for r in (list(self.ai.rules) if self.ai is not None else []):
            t = str(r.get("text", "")).strip()[:2500]
            if not t or size + len(t) > 20000:
                break
            rules.append(t)
            size += len(t)
        s = CHAT_SYSTEM
        if xk:
            s += "\n\nQUY TẮC GIAO DỊCH XIKE (luôn áp dụng):\n" + xk
        s += ("\n\nCÁC QUY TẮC NGƯỜI DÙNG ĐÃ DẠY:" + "".join("\n\n[" + str(i + 1) + "] " + t for i, t in enumerate(rules))) if rules else "\n\nNgười dùng chưa dạy quy tắc nào."
        if extra:
            s += "\n\n" + str(extra)[:8000]
        return s

    def chat_start(self, body):
        """💬 Chat AI của app khi chọn Claude: {history: [{role: user|model, text}], image (base64), mime, extra}.
        Chạy nền (Claude có thể mất tới 1–2 phút); trả mã để app hỏi chat_get. Ném ValueError nếu dữ liệu sai."""
        if not self.claude_key:
            raise ValueError("Chưa có khoá Claude trên VPS: dán khoá trong Cài đặt → 🧠 AI Agent")
        hist = [h for h in (body.get("history") or []) if isinstance(h, dict) and str(h.get("text", "")).strip()][-12:]
        while hist and hist[0].get("role") == "model":
            hist.pop(0)
        if not hist or hist[-1].get("role") == "model":
            raise ValueError("Chưa có nội dung để gửi")
        turns = []
        for h in hist:                                   # gộp các tin liền nhau cùng một bên (Claude cần hỏi / đáp xen kẽ)
            role = "agent" if h.get("role") == "model" else "user"
            if turns and turns[-1]["role"] == role:
                turns[-1]["text"] += "\n\n" + str(h["text"])[:20000]
            else:
                turns.append({"role": role, "text": str(h["text"])[:20000]})
        text = turns.pop()["text"][:30000]
        images = None
        if body.get("image"):
            img = self._image(body["image"])
            images = [img]
            text += "\n\n(Ảnh biểu đồ cần phân tích ở trên.)"
        system = self._chat_system(body.get("extra") or "")
        cid = "c" + secrets.token_hex(5)
        with self.lk:
            self._chats[cid] = {"t": time.time(), "done": False}
            for k in sorted(self._chats, key=lambda x: self._chats[x]["t"])[:-CHAT_KEEP]:
                self._chats.pop(k, None)

        def work():
            try:
                out, model = self.claude_once(system, text, turns, images)
                res = {"done": True, "text": out, "model": model}
            except nao_ai.BrainError as e:
                res = {"done": True, "error": str(e)}
            except Exception as e:
                res = {"done": True, "error": "Claude lỗi: " + str(e)[:200]}
            with self.lk:
                if cid in self._chats:
                    self._chats[cid].update(res)
        threading.Thread(target=work, name="xike-chat", daemon=True).start()
        return cid

    def chat_get(self, cid):
        with self.lk:
            c = self._chats.get(str(cid))
            return dict(c) if c else None

    @staticmethod
    def _image(data):
        """Ảnh app gửi (data URL hoặc base64) -> {"mime", "data"}; kiểm tra đúng ảnh JPEG / PNG / WEBP, tối đa 5 MB."""
        import base64
        raw = str(data or "").strip()
        mime = "image/jpeg"
        m = re.match(r"data:(image/(?:jpeg|png|webp));base64,", raw)
        if m:
            mime, raw = m.group(1), raw[m.end():]
        try:
            b = base64.b64decode(raw, validate=True)
        except Exception:
            raise ValueError("Ảnh gửi lên không hợp lệ")
        if len(b) > 5 * 1024 * 1024:
            raise ValueError("Ảnh quá lớn (tối đa 5 MB)")
        if b[:3] == b"\xff\xd8\xff":
            mime = "image/jpeg"
        elif b[:8] == b"\x89PNG\r\n\x1a\n":
            mime = "image/png"
        elif b[:4] == b"RIFF" and b[8:12] == b"WEBP":
            mime = "image/webp"
        else:
            raise ValueError("Chỉ nhận ảnh JPEG, PNG hoặc WEBP")
        return {"mime": mime, "data": base64.b64encode(b).decode("ascii")}

    def ask(self, text, src="app", image=None, thumb=None, voice=False):
        """Bắt đầu một lượt hỏi (chạy nền). Trả mã tin câu hỏi. Đang có lượt khác chạy thì báo lỗi."""
        text = str(text or "").strip()
        images = [self._image(image)] if image else []
        if images and not text:
            text = "Xem ảnh biểu đồ này giúp tôi: đọc ảnh, đối chiếu số liệu thật trên VPS và cho nhận định."
        if not text:
            raise ValueError("Nhập câu hỏi cho Agent")
        th = str(thumb or "")
        th = th if images and th.startswith("data:image/") and len(th) <= 120000 else ""
        if len(text) > 4000:
            text = text[:4000]
        if not self._run_lock.acquire(blocking=False):
            if self.run and self.run.get("watch"):
                raise ValueError("Agent đang tự xem một sự kiện (khoảng 20–40 giây), chờ chút rồi gửi lại")
            raise ValueError("Agent đang trả lời câu trước, chờ một chút")
        try:
            br = self.brain()
            if br.name == "claude" and not self.claude_key:
                raise ValueError("Chưa có khoá Claude: nhập trong thẻ 🧠 AI Agent, hoặc chọn bộ não Gemini")
            if br.name == "gemini" and not (self.ai and self.ai.key):
                raise ValueError("Chưa có khoá Gemini: nhập trong thẻ 🤖 AI trên VPS, hoặc chọn bộ não Claude")
            with self.lk:
                turns = [m for m in self.chat if m["role"] in ("user", "agent") and not m.get("err")][-HIST_TURNS:]
                q = self._msg("user", text, src=src)
                if voice:
                    q["voice"] = True
                if images:
                    q["img"] = True
                    if th:
                        q["thumb"] = th
                self.chat.append(q)
                self.chat = self.chat[-KEEP_CHAT:]
                self.run = {"id": q["id"], "q": q["id"], "status": "running", "steps": [], "t0": time.time(), "brain": br.name, "error": ""}
                self._save()
        except Exception:
            self._run_lock.release()
            raise
        threading.Thread(target=self._go, args=(br, turns, q, None, images), name="xike-agent", daemon=True).start()
        return q["id"]

    def _go(self, br, turns, q, ev=None, images=None):
        run = self.run
        try:
            hist = [{"role": m["role"], "text": m["text"][:HIST_CHARS] + (" [có gửi kèm ảnh]" if m.get("img") else "")} for m in turns]
            if hist and hist[0]["role"] == "agent":          # tin đầu phải là của người dùng
                hist = hist[1:]
            self._ask_txt = q["text"] if ev is None else ""     # để biết người dùng có tự nêu SL / TP không
            if ev is None and not (SAID_SL_RE.search(q["text"]) or SAID_TP_RE.search(q["text"])):
                prev = next((m["text"] for m in reversed(turns) if m["role"] == "user" and m.get("src") != "watch"), "")
                if re.search(r"(?i)\b[ST]\s?[LP]\D{0,12}\d", prev) and not re.search(r"(?i)dời|sửa|kéo", prev):
                    self._ask_txt += "\n" + prev            # câu trước vừa nêu mức SL / TP cụ thể, câu này chỉ là "soạn đi"
            self._m30_seen = False                       # lượt này đã đưa bảng chỉ báo M30 cho AI chưa
            if ev is None:
                tab = self._m30_table() if images or M30_RE.search(q["text"]) else ""
                user = self._context() + ("\n\n" + tab if tab else "") + "\n\n[CÂU HỎI]\n" + q["text"] + (VOICE_NOTE if q.get("voice") else "")
            elif ev["kind"] == "brief":
                user = self._context() + "\n\n[CÂU HỎI]\n" + BRIEF_PROMPT.replace("{name}", ev["title"])
            elif ev["kind"] in ("review", "week"):
                user = self._context() + "\n\n[CÂU HỎI]\n" + (REVIEW_PROMPT if ev["kind"] == "review" else WEEK_PROMPT).replace("{name}", ev["title"])
            elif ev["kind"] == "closed":
                user = self._context() + "\n\n[CÂU HỎI]\n" + CLOSED_PROMPT + "\n\n[LỆNH] " + ev["title"] + ("\n" + ev["msg"][:800] if ev.get("msg") else "")
            else:
                only = (self.cfg.get("watch") or {}).get("only_agent")
                user = (self._context() + "\n\n[CÂU HỎI]\n" + WATCH_PROMPT
                        + ("\nNgười dùng đã tắt cảnh báo gốc, chỉ nhận tin từ bạn: chỉ BỎ QUA khi sự kiện thật sự không quan trọng." if only else "")
                        + "\n\n[SỰ KIỆN] " + WATCH_KIND_VI.get(ev["kind"], ev["kind"])
                        + ": " + ev["title"] + ("\n" + ev["msg"][:1500] if ev.get("msg") else ""))

            def on_step(name, args):
                with self.lk:
                    run["steps"].append({"t": int(time.time()), "tool": name, "label": step_label(name, args)})

            props_on = bool(self.cfg.get("props", True))
            self._run_props = []
            system = SYSTEM.replace("{LENH}", LENH_PROP if props_on else LENH_NO)
            tools = TOOLS + (TOOLS_PROP if props_on else [])
            steps = int(self.cfg["steps"]) if ev is None else min(int(self.cfg["steps"]), 8 if ev["kind"] in ("review", "week") else 6)
            out = br.run(system, hist, user, tools, self.exec_tool, on_step=on_step, max_steps=steps, images=images or None)
            text = re.sub(r"\s*" + re.escape(SL_FOOT) + r".*\Z", "", out["text"], flags=re.S) or out["text"]     # AI chép lại dòng của VPS thì bỏ, VPS tự tính
            if ev is None or ev["kind"] not in ("closed", "review", "week"):
                text += self._sl_foot(text)
            a = self._msg("agent", text, q=q["id"], model=out.get("model", ""), brain=br.name,
                          steps=[s["label"] for s in run["steps"]], dur=round(time.time() - run["t0"], 1))
            if self._run_props:
                a["props"] = list(self._run_props)
            with self.lk:
                run["status"] = "done"
            if ev is None:
                self._add(a)
            else:
                self._watch_done(ev, q, a)
        except Exception as e:
            msg = str(e) if isinstance(e, (nao_ai.BrainError, ValueError)) else "Agent gặp lỗi: " + str(e)[:200]
            a = self._msg("agent", "⚠️ " + msg, q=q["id"], err=True, brain=br.name, steps=[s["label"] for s in run["steps"]])
            if self._run_props:
                a["props"] = list(self._run_props)
            with self.lk:
                run["status"], run["error"] = "error", msg
            if ev is None:
                self._add(a)
            else:
                self._wlog_add(ev, "lỗi", msg)
                self._raw_push(ev)
        finally:
            self._run_lock.release()

    def _context(self):
        now = datetime.now(VN)
        lines = ["[BỐI CẢNH]", "Bây giờ: " + now.strftime("%H:%M %A %d/%m/%Y") + " (giờ Việt Nam). Mã chính: " + self.symbols[0] + "."]
        with self.lk:
            mem = list(self.mem)
        if mem:
            lines.append("Điều đã ghi nhớ về người dùng:")
            lines += ["• [" + m["id"] + "] " + m["text"] for m in mem]
        lines += self._pos_lines()
        with self.lk:
            recent = [x for x in self._props_view() if time.time() - x["t"] < 86400][-6:]
        if recent:
            st = {"pending": "đang chờ người dùng xác nhận", "done": "người dùng đã xác nhận, gửi sang MT5 xong", "failed": "gửi sang MT5 lỗi",
                  "rejected": "người dùng bỏ qua", "expired": "hết hạn, chưa gửi"}
            lines.append("Đề xuất gần đây của bạn:")
            lines += ["• " + datetime.fromtimestamp(x["t"], VN).strftime("%H:%M") + " " + x.get("text", "") + " → " + st.get(x["status"], x["status"])
                      + (" (" + x["result"] + ")" if x.get("result") else "") for x in recent]
        return "\n".join(lines)

    def _positions(self):
        """Lệnh đang mở; None khi không đọc được MT5."""
        try:
            with self.lock:
                ps = self.mt5.positions_get()
            return None if ps is None else list(ps)
        except Exception:
            return None

    def _side(self, p):
        return "BUY" if p.type == self.mt5.POSITION_TYPE_BUY else "SELL"

    def _pos_lines(self):
        """📏 Lệnh đang mở kèm giá hoà vốn và vùng SL khoá lãi: có trong mọi câu hỏi, vì Agent có thể khuyên dời SL mà không gọi lenh_dang_mo."""
        ps = self._positions()
        if ps is None:
            return []
        if not ps:
            return ["Lệnh đang mở: không có."]
        out = ["Lệnh đang mở (VPS tính sẵn giá hoà vốn, chưa gồm phí và trượt giá):"]
        for p in ps[:8]:
            sd = self._side(p)
            out.append("• #" + str(p.ticket) + " " + ("MUA " if sd == "BUY" else "BÁN ") + format(p.volume, ".2f") + " " + p.symbol + " · giá giờ "
                       + format(p.price_current, ".2f") + " · " + cb.be_note(sd, p.price_open, p.price_current, p.sl, p.symbol))
        if len(ps) > 8:
            out.append("• và " + str(len(ps) - 8) + " lệnh nữa (xem bằng lenh_dang_mo)")
        return out

    def _sl_foot(self, text):
        """Câu trả lời có khuyên dời SL: VPS tự ghi thêm mức SL đó khoá lãi hay vẫn lỗ, theo giá vào thật. "" nếu không cần."""
        t = unicodedata.normalize("NFC", re.sub(r"[*_`]", "", str(text or "")))
        if not SL_MOVE_RE.search(t):
            return ""
        out, ps = [], self._positions() or []
        for p in ps[:4]:
            sd, e, cur = self._side(p), p.price_open, p.price_current
            buy, said = sd == "BUY", []
            for m in re.finditer(r"(?i)\b(?:SL|stop\s?loss)\b", t):
                win = re.split(r"\n|\bTP\b", t[m.end():m.end() + 90])[0]
                for n in SL_PX_RE.finditer(win):
                    x = float(n.group(0).replace(",", "."))
                    if abs(x - e) > e * 0.1 or (x >= cur if buy else x <= cur) or (p.sl and abs(x - p.sl) < 0.005):
                        continue                          # không phải giá của mã này, sai phía giá hiện tại, hoặc là SL cũ
                    if x not in said:
                        said.append(x)
                    break
            who = ("#" + str(p.ticket) + " " if len(ps) > 1 else "Lệnh ") + ("MUA" if buy else "BÁN") + " vào " + cb._fmt(e) + ": "
            lose = cur <= e if buy else cur >= e
            rule = ("lệnh đang lỗ nên dời SL lúc này chưa khoá lãi được" if lose else
                    "SL " + ("cao" if buy else "thấp") + " hơn " + cb._fmt(e) + " mới khoá lãi, đúng " + cb._fmt(e) + " là hoà vốn")
            out.append("• " + who + "; ".join(["SL " + cb._fmt(x) + " → " + cb.sl_effect(sd, e, x, p.symbol) for x in said[:3]] + [rule]) + ".")
        return "\n\n" + SL_FOOT + "\n" + "\n".join(out) if out else ""

    # ----- 🛰️ trực 24/7: tự thức dậy theo sự kiện, bản tin theo giờ, soi lệnh đang mở; báo về điện thoại -----
    def on_alert(self, title, msg="", priority=3, tags=""):
        """canh_bao.Alerts gọi mỗi lần gửi cảnh báo (trong luồng cảnh báo, có thể đang giữ khoá MT5): chỉ xếp hàng, không gọi MT5 ở đây."""
        t = str(title or "")
        w = self.cfg.get("watch") or {}
        if not w.get("on") or t.startswith("XIKE 🧠"):
            return
        kind = None
        if "XIKE ĐẶC BIỆT" in t:
            tier = t.split("XIKE")[0].count("⚡") + 1          # tiêu đề: ⚡ = bậc 2, ⚡⚡ = bậc 3, ⚡⚡⚡ = bậc 4 (canh_bao.COMBO_LOOK)
            if w.get("combo") and tier >= int(w.get("combo_min", 3)):
                kind = "combo"
        elif t.startswith("XIKE 🟢 ") or t.startswith("XIKE 🔴 "):
            kind = "verdict" if w.get("verdict") else None
        elif t.startswith("XIKE 📰 Tin vừa ra"):
            kind = "news" if w.get("news") else None
        elif t.startswith("XIKE: tin mạnh sau"):
            kind = "news_soon" if w.get("news") else None
        elif t.startswith("XIKE ⚠️ ") and "quay đầu" in t:
            kind = "pos" if w.get("pos") else None
        elif re.match(r"XIKE: (BUY|SELL) \S+ .+ · [+-]?\d", t):
            kind = "closed" if w.get("closed", True) else None
        if kind:
            got = self._enqueue(kind, t, str(msg or ""), raw=[t, str(msg or ""), priority, tags] if w.get("only_agent") else None)
            return bool(got and w.get("only_agent"))         # True: canh_bao không gửi cảnh báo gốc, Agent gửi bản tin thay
        return False

    def _raw_push(self, ev):
        """Chế độ chỉ nhận bản tin Agent: Agent không xử lý được sự kiện (lỗi, hết lượt, quá hạn...) thì gửi cảnh báo gốc."""
        raw = ev.get("raw")
        if not raw or self.alerts is None:
            return
        ev["raw"] = None
        try:
            self.alerts.push(raw[0], raw[1], raw[2], raw[3], via_agent=True)
        except TypeError:
            self.alerts.push(raw[0], raw[1], raw[2], raw[3])
        except Exception:
            pass

    def _enqueue(self, kind, title, msg, key=None, raw=None):
        key = key or (kind + ":" + title[:90])
        now = time.time()
        with self.lk:
            if now - self._cool.get(key, 0) < WATCH_COOL.get(kind, 1200):
                return False
            self._cool[key] = now
            self.wq = [e for e in self.wq if e["key"] != key] + [{"kind": kind, "title": title, "msg": msg, "key": key, "t": now, "raw": raw}]
            self.wq = self.wq[-10:]
        return True

    def _wlog_add(self, ev, result, note=""):
        with self.lk:
            self.wlog.append({"t": int(time.time()), "kind": ev["kind"], "title": ev["title"][:120], "result": result, "note": str(note)[:200]})
            self.wlog = self.wlog[-KEEP_WLOG:]
            self._save()

    def _wakes_today(self):
        day = datetime.now(VN).date()
        return sum(1 for x in self.wakes if datetime.fromtimestamp(x, VN).date() == day)

    def _rate_ok(self, w, now):
        hour = sum(1 for x in self.wakes if now - x < 3600)
        return hour < int(w.get("per_hour", 4)) and self._wakes_today() < int(w.get("per_day", 20))

    def start(self):
        threading.Thread(target=self._wloop, name="xike-agent-watch", daemon=True).start()

    def _wloop(self):
        while True:
            try:
                self._wtick()
            except Exception as e:                      # không để luồng trực chết
                self._wlog_add({"kind": "?", "title": "luồng trực"}, "lỗi", str(e)[:160])
            time.sleep(3)

    def _wtick(self, now=None):
        w = self.cfg.get("watch") or {}
        now = now or time.time()
        if not w.get("on"):
            with self.lk:
                old, self.wq = self.wq, []
            for ev in old:
                self._raw_push(ev)
            return
        self._brief_check(w)
        if now - self._pos_at >= 30:
            self._pos_at = now
            try:
                self._pos_check(w)
            except Exception:
                pass
        if self._run_lock.locked():
            return
        with self.lk:
            if not self.wq:
                return
            ev = self.wq.pop(0)
        if now - ev["t"] > 1200:
            self._raw_push(ev)
            return self._wlog_add(ev, "quá hạn", "chờ quá 20 phút")
        if ev["kind"] == "news_soon" and not self._has_positions():
            self._raw_push(ev)
            return self._wlog_add(ev, "bỏ qua", "không có lệnh đang mở")
        if ev["kind"] not in SCHEDULED and not self._rate_ok(w, now):
            self._raw_push(ev)
            return self._wlog_add(ev, "giới hạn", "đủ " + str(w.get("per_hour")) + " lần / giờ hoặc " + str(w.get("per_day")) + " lần / ngày")
        self._watch_run(ev)

    def _brief_check(self, w):
        vn = datetime.now(VN)
        slots = [("week", "Tổng kết tuần", "week")] if vn.weekday() == 5 else []          # thứ Bảy: tổng kết tuần
        if vn.weekday() < 5:                                                               # thứ Hai - thứ Sáu
            slots += [("brief1", "Bản tin sáng", "brief"), ("brief2", "Bản tin trước phiên Mỹ", "brief"), ("review", "Tổng kết cuối ngày", "review")]
        for slot, name, kind in slots:
            hhmm = str(w.get(slot) or "")
            if not re.fullmatch(r"\d\d:\d\d", hhmm):
                continue
            at = vn.replace(hour=int(hhmm[:2]), minute=int(hhmm[3:]), second=0, microsecond=0)
            day = vn.strftime("%Y-%m-%d")
            if at <= vn < at + timedelta(minutes=60) and self.briefs_done.get(slot) != day:
                with self.lk:
                    self.briefs_done[slot] = day
                    self._save()
                self._enqueue(kind, name + " " + hhmm, "", key=kind + ":" + slot + ":" + day)

    def _has_positions(self):
        with self.lock:
            return bool(self.mt5.positions_get())

    def _pos_check(self, w):
        if not w.get("pos"):
            return
        m = self.mt5
        with self.lock:
            ps = list(m.positions_get() or ())
        for p in ps:
            buy = p.type == m.POSITION_TYPE_BUY
            side, cur = ("MUA" if buy else "BÁN"), float(p.price_current)
            head = "Lệnh #" + str(p.ticket) + " " + side + " " + format(p.volume, ".2f") + " " + p.symbol + " vào " + format(p.price_open, ".2f")
            if not p.sl:
                self._enqueue("pos", head + " KHÔNG CÓ SL (giá " + format(cur, ".2f") + ", lãi/lỗ " + format(p.profit, "+.2f") + ")", "", key="nosl:" + str(p.ticket))
                continue
            risk_d = abs(p.price_open - p.sl)
            loss_side = (buy and p.sl < p.price_open) or (not buy and p.sl > p.price_open)
            if not loss_side or risk_d <= 0:
                continue
            left = (cur - p.sl) if buy else (p.sl - cur)
            if 0 < left <= 0.25 * risk_d:
                self._enqueue("pos", head + " còn cách SL " + format(p.sl, ".2f") + " chỉ " + format(left, ".2f") + " giá ("
                              + format(left / risk_d * 100, ".0f") + "% quãng SL), lãi/lỗ " + format(p.profit, "+.2f"), "", key="slnear:" + str(p.ticket))
            gain = (cur - p.price_open) if buy else (p.price_open - cur)
            if gain >= risk_d:
                self._enqueue("pos", head + " đã lời " + format(gain, ".2f") + " giá (≥ 1R) mà SL " + format(p.sl, ".2f") + " vẫn bên lỗ, lãi "
                              + format(p.profit, "+.2f"), "", key="protect:" + str(p.ticket))

    def _watch_run(self, ev):
        if not self._run_lock.acquire(blocking=False):
            with self.lk:
                self.wq.insert(0, ev)
            return
        try:
            br = self.brain()
            if (br.name == "claude" and not self.claude_key) or (br.name == "gemini" and not (self.ai and self.ai.key)):
                self._run_lock.release()
                self._raw_push(ev)
                return self._wlog_add(ev, "lỗi", "chưa có khoá " + ("Claude" if br.name == "claude" else "Gemini"))
            with self.lk:
                turns = [m for m in self.chat if m["role"] in ("user", "agent") and not m.get("err")][-6:]
                label = ("🗞️ " + ev["title"] if ev["kind"] == "brief" else "🎓 " + ev["title"] if ev["kind"] in ("review", "week")
                         else "🛰️ " + WATCH_KIND_VI.get(ev["kind"], ev["kind"]) + ": " + ev["title"])
                q = self._msg("user", label, src="watch", kind=ev["kind"])
                self.run = {"id": q["id"], "q": q["id"], "status": "running", "steps": [], "t0": time.time(), "brain": br.name, "error": "",
                            "watch": True, "label": label}
                self.wakes.append(time.time())
                self.wakes = self.wakes[-200:]
                self._save()
        except Exception as e:
            self._run_lock.release()
            self._raw_push(ev)
            return self._wlog_add(ev, "lỗi", str(e)[:160])
        self._go(br, turns, q, ev)                       # chạy ngay trong luồng trực; _go tự mở khoá khi xong

    def _watch_done(self, ev, q, a):
        text = a["text"].strip()
        if re.sub(r"[^A-ZÀ-Ỹ ]", "", text.upper()).strip().startswith(("BỎ QUA", "BO QUA")) and not a.get("props"):
            return self._wlog_add(ev, "bỏ qua", "Agent thấy không cần báo")
        a["watch"], a["kind"] = True, ev["kind"]
        with self.lk:
            self.chat += [q, a]
            self.chat = self.chat[-KEEP_CHAT:]
            self._save()
        lines = [x.strip() for x in text.splitlines() if x.strip()]
        head = re.sub(r"[*#_`]", "", lines[0] if lines else "Agent báo").strip()[:90]
        body = "\n".join(re.sub(r"\*\*(.+?)\*\*", r"\1", x) for x in lines[1:])[:900]
        if a.get("props"):
            body += "\n🧾 Có đề xuất lệnh chờ bạn xác nhận trong app (tab AI → 🧠 Agent)."
        pr = 4 if ev["kind"] in ("combo", "pos", "news") or a.get("props") else 3
        if ev["kind"] in ("review", "week", "closed") and not head.startswith("🎓"):
            head = ("🎓 " + head)[:92]
        sent = False
        if self.alerts is not None:
            try:
                sent = self.alerts.push("XIKE 🧠 " + head, body or head, pr, "brain")
            except Exception:
                sent = False
        self._wlog_add(ev, "đã báo", "" if sent else "chưa gửi được thông báo (xem kênh ntfy)")

    # ----- công cụ (chỉ đọc) -----
    def _m30_table(self):
        """📋 Bảng chỉ báo XIKE M30 kèm vào lượt đang chạy (mỗi lượt một lần), hiện thành một bước trong app. "" nếu đã có hoặc chưa tính được."""
        if getattr(self, "_m30_seen", False):
            return ""
        try:
            txt = M30_HEAD + self.t_chi_bao("M30")["text"]
        except Exception:
            return ""
        self._m30_seen = True
        run = self.run
        if run and run.get("status") == "running":
            with self.lk:
                run["steps"].append({"t": int(time.time()), "tool": "chi_bao", "label": "📋 Đối chiếu bảng chỉ báo M30 + xu hướng BOLL"})
        return txt

    def _m30_attach(self, name, args, out):
        """Agent xem M30 (nến, ảnh biểu đồ) hoặc soạn lệnh mới thì kết quả công cụ luôn kèm bảng chỉ báo M30; lệnh ngược bảng thì nhắc rõ."""
        tf = str((args or {}).get("tf") or "").upper()
        if name == "chi_bao" and tf == "M30" and not out.get("error"):
            self._m30_seen = True
            return out
        if not (name == "de_xuat_lenh" or (name in ("nen", "xem_bieu_do") and tf == "M30")):
            return out
        tab, extra = self._m30_table(), ""
        if name == "de_xuat_lenh" and not out.get("error"):
            try:
                bars = self._bars(self.symbols[0], "M30", 600)
                d = cb.verdict_dirs(bars)[0][len(bars) - 2]
                side = 1 if str((args or {}).get("huong") or "").strip().upper() in ("MUA", "BUY") else -1
                if d != side:
                    extra = ("⚠️ Đề xuất này " + ("NGƯỢC Kết quả M30 (" + ("MUA" if d > 0 else "BÁN") + ")" if d else "không có tín hiệu M30 (Kết quả đang ĐỨNG NGOÀI)")
                             + ": phải nói rõ điều này với người dùng trong câu trả lời.")
            except Exception:
                extra = ""
        add = "\n\n".join(x for x in (extra, tab) if x)
        return dict(out, text=str(out.get("text", "")) + "\n\n" + add) if add else out

    def exec_tool(self, name, args):
        fn = getattr(self, "t_" + str(name), None)
        if fn is None or name not in LABEL or (name in PROP_TOOLS and not self.cfg.get("props", True)):
            return {"text": "Không có công cụ " + str(name), "error": True}
        try:
            out = fn(**{k: v for k, v in (args or {}).items() if isinstance(k, str)})
            out = out if isinstance(out, dict) else {"text": str(out)}
        except TypeError as e:
            out = {"text": "Sai tham số cho " + name + ": " + str(e)[:160], "error": True}
        except Exception as e:
            out = {"text": "Lỗi khi chạy " + name + ": " + str(e)[:200], "error": True}
        return self._m30_attach(name, args, out)

    def _sym(self, ma=None):
        ma = str(ma or "").strip().upper()
        if not ma:
            return self.symbols[0]
        if ma not in self.symbols:
            raise ValueError("Mã " + ma + " không nằm trong danh sách cho phép (" + ", ".join(self.symbols) + ")")
        return ma

    def _off(self):
        try:
            return int(self.offset() or 0) if self.offset else 0
        except Exception:
            return 0

    def _vn(self, srv_t, off=None):
        """Giờ server MT5 -> chữ giờ VN."""
        off = self._off() if off is None else off
        return datetime.fromtimestamp(int(srv_t) - off, VN).strftime("%d/%m %H:%M")

    def _bars(self, sym, tf, n):
        if tf not in TFS:
            raise ValueError("Khung phải là một trong " + ", ".join(TFS))
        m = self.mt5
        with self.lock:
            rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, n)
        if rates is None or len(rates) == 0:
            raise ValueError("MT5 chưa trả nến " + sym + " " + tf)
        return [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]

    def _digits(self, sym):
        with self.lock:
            info = self.mt5.symbol_info(sym)
        return int(getattr(info, "digits", 2) or 2)

    def t_gia_hien_tai(self, ma=None):
        sym = self._sym(ma)
        m = self.mt5
        with self.lock:
            tk = m.symbol_info_tick(sym)
            d1 = m.copy_rates_from_pos(sym, m.TIMEFRAME_D1, 0, 2)
        if tk is None:
            raise ValueError("MT5 chưa trả giá " + sym)
        dg = self._digits(sym)
        f = lambda x: format(float(x), "." + str(dg) + "f")
        out = [sym + ": Bid " + f(tk.bid) + " · Ask " + f(tk.ask) + " · spread " + format(tk.ask - tk.bid, ".2f") + " giá"
               + " · lúc " + self._vn(tk.time)]
        if d1 is not None and len(d1):
            r = d1[-1]
            chg = tk.bid - float(r["open"])
            out.append("Hôm nay (nến D1 của sàn): mở " + f(r["open"]) + " · cao " + f(r["high"]) + " · thấp " + f(r["low"])
                       + " · so với giá mở " + ("+" if chg >= 0 else "") + format(chg, ".2f") + " giá")
            if len(d1) > 1:
                p = d1[-2]
                out.append("Hôm qua: cao " + f(p["high"]) + " · thấp " + f(p["low"]) + " · đóng " + f(p["close"]))
        return {"text": "\n".join(out)}

    def t_nen(self, tf, so_nen=50):
        sym = self.symbols[0]
        n = _int(so_nen, 10, 150, 50)
        bars = self._bars(sym, tf, n)
        dg = self._digits(sym)
        off = self._off()
        f = lambda x: format(x, "." + str(dg) + "f")
        hi, lo = max(b[2] for b in bars), min(b[3] for b in bars)
        rows = [self._vn(b[0], off) + "  " + " ".join(f(x) for x in b[1:5]) for b in bars]
        head = (sym + " " + tf + ": " + str(len(bars)) + " nến (giờ VN, mở cao thấp đóng; nến cuối đang chạy). Cao nhất " + f(hi)
                + " · thấp nhất " + f(lo) + " · biên độ " + format(hi - lo, ".2f") + " giá · từ đóng nến đầu tới giá hiện tại "
                + format(bars[-1][4] - bars[0][4], "+.2f") + " giá")
        return {"text": head + "\n" + "\n".join(rows)}

    def t_chi_bao(self, tf):
        sym = self.symbols[0]
        bars = self._bars(sym, tf, 1000)
        if len(bars) < cb.BT_WARM + 50:
            raise ValueError("Chưa đủ nến " + tf + " để tính chỉ báo")
        idx = len(bars) - 2
        dirs, info = cb.verdict_dirs(bars, detail_from=idx)
        d = info.get(idx)
        if not d:
            raise ValueError("Chưa tính được chỉ báo " + tf)
        off = self._off()
        out = [cb.sig_table(bars, idx, tf, "nến đóng " + self._vn(bars[idx][0], off), d)]
        side, tier, parts = cb.combo_tier(d.get("al"))
        out.append(("⚡ Cảnh báo đặc biệt bậc " + str(tier) + "/4: " + ", ".join(parts) + " cùng chiều " + ("Mua" if side > 0 else "Bán"))
                   if tier else "⚡ Chưa có cảnh báo đặc biệt (MACD và Stoch RSI chưa cùng chiều)")
        bt = cb.boll_trend(bars, idx)
        if bt:                                           # 📐 xu hướng: BOLL là chính, EMA 34/80 xác nhận; không đổi Kết quả
            e = d["al"][0]
            ew = "tăng" if e > 0 else "giảm"
            if bt["d"]:
                both = ("XU HƯỚNG " + ("TĂNG" if e > 0 else "GIẢM") + " RÕ: BOLL và EMA 34/80 cùng " + ew if bt["d"] == e else
                        "XU HƯỚNG CHƯA RÕ: BOLL " + ("tăng" if bt["d"] > 0 else "giảm") + " nhưng EMA 34/80 còn " + ew + " (nhịp hồi hoặc xu hướng mới bắt đầu)")
            else:
                both = "KHÔNG CÓ XU HƯỚNG RÕ: BOLL " + ("đi ngang" if bt["flat"] else "đang đổi chiều") + ", EMA 34/80 " + ew
            out.append("📐 Xu hướng " + tf + " theo BOLL 20/2: " + bt["text"])
            out.append("📐 Kết luận xu hướng " + tf + ": " + both)
            if dirs[idx]:
                kq = "MUA" if dirs[idx] > 0 else "BÁN"
                out.append("Kết quả " + kq + (" cùng xu hướng BOLL: thuận." if bt["d"] == dirs[idx] else
                           " NGƯỢC xu hướng BOLL: rủi ro cao hơn, nên đánh lot nhỏ hoặc chờ giá " + ("vượt lên trên" if dirs[idx] > 0 else "xuống dưới") + " đường giữa "
                           + format(bt["m"], ".2f") + "." if bt["d"] else " lúc BOLL chưa có xu hướng: dễ có tín hiệu giả, nên đánh lot nhỏ."))
        if dirs[idx]:
            out.append("TRIX " + ("cùng chiều: tín hiệu chắc hơn." if d["al"][2] == dirs[idx] else "ngược chiều: tín hiệu sớm, nên đánh lot nhỏ hoặc chờ TRIX cắt."))
            out += cb.boll_note(cb.boll_at(bars, idx), dirs[idx])
        run = 0
        for i in range(idx, max(cb.BT_WARM, idx - 300), -1):
            if dirs[i] != dirs[idx]:
                break
            run += 1
        out.append("Kết quả này đã giữ " + str(run) + " nến liên tiếp.")
        atr = cb.atr14(bars)[idx]
        if cb._fin(atr):
            out.append("ATR14: " + format(atr, ".2f") + " giá · giá hiện tại " + format(bars[-1][4], ".2f"))
        if self.alerts is not None:
            try:
                v = self.alerts.verdict_for(sym, tf)
                if v and v.get("stand") and dirs[idx]:   # có tín hiệu mà vẫn đứng ngoài: sắp có tin mạnh
                    out.append("Thẻ Kết quả trong app đang ĐỨNG NGOÀI vì: " + str(v["stand"]))
                hs = self.alerts.htf_text((v or {}).get("htf") or [], (v or {}).get("final") or dirs[idx])
                if hs:
                    out.append("Khung lớn: " + hs)
            except Exception:
                pass
        return {"text": "\n".join(x for x in out if x)}

    def t_nhieu_khung(self):
        sym = self.symbols[0]
        out = ["Kết quả XIKE trên nến vừa đóng (MACD và Stoch RSI cùng chiều; TRIX, EMA 34/80 tham khảo):"]
        for tf in ("M5", "M15", "M30", "H1", "H4", "D1"):
            try:
                bars = self._bars(sym, tf, 600)
                idx = len(bars) - 2
                d = cb.verdict_dirs(bars, detail_from=idx)[1].get(idx)
                if not d:
                    out.append(tf + ": chưa đủ nến")
                    continue
                e, mc, tr, sr = d["al"]
                dd = mc if mc and sr == mc else 0
                res = (("MUA" if dd > 0 else "BÁN") + (" MẠNH" if d.get("strong") else "")) if dd else "ĐỨNG NGOÀI"
                w = lambda x: "Mua" if x > 0 else "Bán" if x < 0 else "chưa rõ"
                out.append(tf + ": " + res + " · MACD " + w(mc) + " · Stoch RSI "
                           + cb.SR_TAG.get(d.get("sst", 0), "Chưa rõ") + " · TRIX " + w(tr) + " · EMA " + ("tăng" if e > 0 else "giảm"))
            except Exception as ex:
                out.append(tf + ": lỗi " + str(ex)[:80])
        return {"text": "\n".join(out)}

    def t_xem_bieu_do(self, tf):
        import chup_bieu_do
        sym = self.symbols[0]
        if tf not in ("M5", "M15", "M30", "H1", "H4"):
            raise ValueError("Khung chụp phải là M5, M15, M30, H1 hoặc H4")
        as_dict = lambda bs: [{"t": b[0], "o": b[1], "h": b[2], "l": b[3], "c": b[4], "v": 0} for b in bs]
        bars = self._bars(sym, tf, 400)
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
        pos = [{"ticket": p.ticket, "symbol": p.symbol, "type": "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL",
                "volume": p.volume, "price_open": p.price_open, "sl": p.sl, "tp": p.tp, "profit": p.profit} for p in ps]
        htf = {}
        for h in cb.HTF2.get(tf, ()):
            try:
                hb = self._bars(sym, h, 400)
                if len(hb) >= 100:
                    htf[h] = as_dict(hb)
            except Exception:
                pass
        news = []
        if self.alerts is not None:
            try:
                news = self.alerts.public().get("news_list") or []
            except Exception:
                news = []
        snap = chup_bieu_do.snapshot(as_dict(bars), tf, sym, pos, htf=htf, news=news)
        img = str(snap.get("image") or "")
        return {"text": "Ảnh biểu đồ " + sym + " " + tf + " (đính kèm). Số liệu:\n" + str(snap.get("text") or ""),
                "image": img.split(",", 1)[1] if "," in img else ""}

    def t_tin_tuc(self):
        if self.alerts is None:
            raise ValueError("Chưa có lịch tin")
        lst = self.alerts.public().get("news_list") or []
        now = time.time()
        fmt = lambda e: (datetime.fromtimestamp(e["t"], VN).strftime("%d/%m %H:%M") + " · " + str(e.get("country", "")) + " · "
                         + ("🔴 mạnh" if e.get("impact") == "High" else "🟠 vừa" if e.get("impact") == "Medium" else "thấp") + " · "
                         + str(e.get("vi") or e.get("title", "")) + " (" + str(e.get("title", "")) + ")"
                         + " · dự báo " + (e.get("forecast") or "—") + " · kỳ trước " + (e.get("previous") or "—")
                         + ((" · thực tế " + str(e["actual"]) + (" · " + str(e.get("gold")) if e.get("gold") else "")) if e.get("actual") else ""))
        past = [fmt(e) for e in lst if e["t"] < now]
        nxt = [fmt(e) for e in lst if e["t"] >= now]
        return {"text": "Giờ VN.\nTin đã ra (24 giờ qua):\n" + ("\n".join(past) or "(không có)")
                        + "\n\nTin sắp ra:\n" + ("\n".join(nxt) or "(không có)")}

    def t_tai_khoan(self):
        m = self.mt5
        with self.lock:
            a = m.account_info()
        if a is None or not getattr(a, "login", 0):
            raise ValueError("MT5 chưa đăng nhập tài khoản")
        cur = a.currency
        out = ["Số dư " + format(a.balance, ".2f") + " " + cur + " · vốn (equity) " + format(a.equity, ".2f")
               + " · lãi/lỗ đang chạy " + format(a.profit, "+.2f") + " · ký quỹ " + format(a.margin, ".2f")
               + " · ký quỹ trống " + format(a.margin_free, ".2f")
               + (" · tỷ lệ ký quỹ " + format(a.margin_level, ".0f") + "%" if a.margin else "") + " · đòn bẩy 1:" + str(a.leverage)]
        if self.guard is not None:
            try:
                s = self.guard.status()
                g = s.get("cfg") or {}
                if g.get("on"):
                    out.append("🛡️ Bảo vệ tài khoản đang bật: lỗ ngày tối đa " + str(g.get("day_pct")) + "% · thua liên tiếp tối đa "
                               + str(g.get("streak")) + " · rủi ro mỗi lệnh " + str(g.get("risk_pct")) + "% · tối đa "
                               + str(g.get("max_orders", "—")) + " lệnh/ngày")
                    out.append("Hôm nay: đã chốt " + format(s.get("realized", 0), "+.2f") + " · lỗ xấu nhất nếu chạm hết SL "
                               + format(s.get("worst", 0), ".2f") + " · còn được lỗ " + (format(s["room"], ".2f") if s.get("room") is not None else "không giới hạn")
                               + " · thua liên tiếp " + str(s.get("streak", 0)) + " · đã vào " + str(s.get("used", 0)) + " lệnh")
                    if s.get("lock"):
                        out.append("⛔ Đang nghỉ giao dịch: " + str(s["lock"]))
                    if s.get("why"):
                        out.append("Ghi chú bảo vệ: " + str(s["why"])[:300])
                else:
                    out.append("🛡️ Bảo vệ tài khoản đang tắt")
            except Exception as e:
                out.append("Chưa đọc được Bảo vệ tài khoản: " + str(e)[:100])
        return {"text": "\n".join(out)}

    def t_lenh_dang_mo(self):
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
            os_ = m.orders_get() or ()
        off = self._off()
        out = []
        for p in ps:
            buy = p.type == m.POSITION_TYPE_BUY
            cur = p.price_current
            line = ("#" + str(p.ticket) + " " + ("MUA" if buy else "BÁN") + " " + format(p.volume, ".2f") + " " + p.symbol
                    + " vào " + format(p.price_open, ".2f") + " lúc " + self._vn(p.time, off) + " · giá giờ " + format(cur, ".2f")
                    + " · lãi/lỗ " + format(p.profit, "+.2f"))
            line += " · SL " + (format(p.sl, ".2f") + " (cách " + format(abs(cur - p.sl), ".2f") + " giá)" if p.sl else "KHÔNG CÓ")
            line += " · TP " + (format(p.tp, ".2f") + " (cách " + format(abs(p.tp - cur), ".2f") + " giá)" if p.tp else "không có")
            if getattr(p, "comment", ""):
                line += " · ghi chú: " + str(p.comment)
            line += "\n  " + cb.be_note("BUY" if buy else "SELL", p.price_open, cur, p.sl, p.symbol)
            out.append(line)
        kinds = {2: "Mua Limit", 3: "Bán Limit", 4: "Mua Stop", 5: "Bán Stop"}
        pend = ["#" + str(o.ticket) + " " + kinds.get(int(o.type), "lệnh chờ") + " " + format(o.volume_current, ".2f") + " " + o.symbol
                + " giá " + format(o.price_open, ".2f") + " · SL " + (format(o.sl, ".2f") if o.sl else "không") + " · TP "
                + (format(o.tp, ".2f") if o.tp else "không") for o in os_]
        return {"text": ("Lệnh đang mở:\n" + "\n".join(out) if out else "Không có lệnh đang mở.")
                        + ("\nLệnh chờ:\n" + "\n".join(pend) if pend else "\nKhông có lệnh chờ.")}

    def t_lich_su_lenh(self, so_ngay=7):
        import bao_cao
        days = _int(so_ngay, 1, 60, 7)
        now = int(time.time())
        trades, cash = bao_cao.fetch(self.mt5, self.lock, now - days * 86400, now, self._off())
        if not trades:
            return {"text": "Không có lệnh nào đóng trong " + str(days) + " ngày qua."}
        s = bao_cao.summary(trades)
        tf = "M30"
        try:
            if self.alerts is not None:
                v = (self.alerts.cfg.get("verdict") or {}).get("tf")
                tf = v if v in cb.TF_SEC else "M30"
            xk = bao_cao.xike_at(self.mt5, self.lock, trades, self._off(), tf, cb.TF_SEC[tf], cb.verdict_dirs, cb.BT_WARM)
        except Exception:
            xk = {}
        out = [str(days) + " ngày qua: " + str(s["n"]) + " lệnh · thắng " + str(s["w"]) + " · thua " + str(s["l"])
               + " · tổng " + format(s["net"], "+.2f") + " · lời TB " + format(s["avg_w"], ".2f") + " · lỗ TB " + format(s["avg_l"], ".2f")
               + " · hệ số lợi nhuận " + (format(s["pf"], ".2f") if s["pf"] else "—") + " · sụt giảm lớn nhất " + format(s["dd"], ".2f")
               + " · chuỗi thua dài nhất " + str(s["streak"]) + (" · nạp/rút " + format(cash, "+.2f") if cash else "")]
        if xk:
            ok_n = sum(1 for t in trades if xk.get(t["id"]) == t["side"])
            bad_n = sum(1 for t in trades if xk.get(t["id"]) == -t["side"])
            out_n = sum(1 for t in trades if t["id"] in xk and xk[t["id"]] == 0)
            out.append("Kết quả XIKE " + tf + " lúc vào: thuận " + str(ok_n) + " lệnh · ngược " + str(bad_n) + " · vào khi đứng ngoài " + str(out_n)
                       + " · lời / lỗ lệnh thuận " + format(sum(t["net"] for t in trades if xk.get(t["id"]) == t["side"]), "+.2f")
                       + " · lệnh ngược / đứng ngoài " + format(sum(t["net"] for t in trades if t["id"] in xk and xk[t["id"]] != t["side"]), "+.2f"))
        out.append("Các lệnh (giờ VN, cũ → mới):")
        for t in trades[-30:]:
            kind = bao_cao.exit_kind(t)
            out.append(datetime.fromtimestamp(t["tin"], VN).strftime("%d/%m %H:%M") + " → " + datetime.fromtimestamp(t["tout"], VN).strftime("%H:%M")
                       + " " + ("Mua" if t["side"] > 0 else "Bán") + " " + format(t["vol"], ".2f") + " " + t["sym"] + " " + format(t["pin"], ".2f")
                       + " → " + format(t["pout"], ".2f") + " · " + format(t["net"], "+.2f") + " · " + bao_cao.EXIT_VI.get(kind, kind)
                       + (" · SL " + format(t["sl"], ".2f") if t["sl"] else " · không SL")
                       + ("" if t["id"] not in xk else " · XIKE lúc vào " + ("Mua" if xk[t["id"]] > 0 else "Bán" if xk[t["id"]] < 0 else "đứng ngoài")
                          + (" ✓ thuận" if xk[t["id"]] == t["side"] else " ✗ ngược" if xk[t["id"]] else " ✗ vào khi đứng ngoài")))
        return {"text": "\n".join(out)}

    def t_bao_cao_giao_dich(self, so_ngay=7):
        if self.alerts is None:
            raise ValueError("Chưa có báo cáo")
        days = _int(so_ngay, 1, 31, 7)
        now = int(time.time())
        title, text, n = self.alerts.report_make(now - days * 86400, now)
        return {"text": title + "\n" + text}

    def _journal_clean(self, d):
        def num(v, dflt):
            try:
                x = float(v)
                return x if x == x else dflt
            except (TypeError, ValueError):
                return dflt
        days = []
        for x in (d.get("days") or [])[-400:]:
            if not isinstance(x, dict):
                continue
            try:
                t, i, v = int(x.get("t")), int(x.get("i")), int(x.get("v"))
            except (TypeError, ValueError):
                continue
            if v in (1, -1) and 1 <= t <= MAX_TIER and i >= 1:
                days.append({"t": t, "i": i, "v": v, "amt": round(num(x.get("amt"), 0.0), 2), "date": str(x.get("date") or "")[:10]})
        pct = num(d.get("percent"), 5.0)
        return {"capital": num(d.get("capital"), 1000.0), "percent": pct, "day_percent": num(d.get("day_percent"), pct), "tp": num(d.get("tp"), 10.0),
                "days_per_tier": max(1, int(num(d.get("days_per_tier"), 20))), "tier": max(1, min(MAX_TIER, int(num(d.get("tier"), 1)))),
                "start": str(d.get("start") or "")[:10], "days": days,
                "acct_sync": bool(d.get("acct_sync")), "acct_bal": max(0.0, round(num(d.get("acct_bal"), 0.0), 2)),
                "lot_tier": bool(d.get("lot_tier"))}

    def t_nhat_ky_gap_thep(self, so_ngay=20):
        j = self.journal or {}
        d = j.get("data")
        if not d:
            return {"text": "App chưa gửi Nhật Ký gấp thếp lên VPS (mở app AI XIKE → tab AI → 🧠 Agent là app tự gửi). Tạm thời chỉ dùng lịch sử lệnh MT5."}
        n = _int(so_ngay, 1, 60, 20)
        cap, pct, tp, per, tier = d["capital"], d["percent"], d["tp"], d["days_per_tier"], d["tier"]
        dpct = d.get("day_percent", pct)
        base = lambda t: cap * 2 ** (t - 1)
        win_day = lambda t: base(t) * dpct / 100                          # mục tiêu lãi mỗi ngày
        lot = lambda t: max(0.01, round(base(t) * pct / 100 / (tp * 100), 2))   # lô mỗi lệnh
        days = sorted(d["days"], key=lambda x: (x["date"] or "9999", x["t"], x["i"]))
        real, src = cap + sum(x["amt"] for x in days), "vốn đầu + lãi / lỗ mọi ngày"
        if d.get("acct_sync"):
            # App bật "vốn thực tế lấy từ số dư MT5": đọc số dư ngay trên VPS (mới hơn số app gửi), bậc tính lại theo số dư
            real, src = d.get("acct_bal") or real, "số dư tài khoản MT5"
            try:
                with self.lock:
                    a = self.mt5.account_info()
                if a is not None and getattr(a, "login", 0) and a.balance > 0:
                    real = a.balance / 100.0 if str(a.currency).upper() == "USC" else a.balance
            except Exception:
                pass
            tier = 1
            while tier < MAX_TIER and real >= base(tier + 1):
                tier += 1
        cur = [x for x in days if x["t"] == tier]
        out = ["Nhật Ký gấp thếp (app gửi lên lúc " + datetime.fromtimestamp(j.get("at", 0), VN).strftime("%H:%M %d/%m") + "):",
               "Kế hoạch: vốn đầu " + format(cap, ",.0f") + " $, mỗi lệnh " + format(pct, "g") + "% vốn của bậc (dùng tính lô), mục tiêu mỗi ngày " + format(dpct, "g") + "% vốn của bậc, TP " + format(tp, "g")
               + " giá, mục tiêu " + str(per) + " ngày mỗi bậc, không giới hạn số bậc, vốn bậc k = vốn đầu × 2^(k-1)" + (", bắt đầu " + d["start"] if d.get("start") else "")
               + ". Bậc đi theo vốn thực tế (" + src + "): gấp đôi vốn bậc thì tự lên bậc, tụt dưới vốn bậc thì tự xuống bậc.",
               "Đang ở bậc " + str(tier) + ", đã ghi " + str(len(cur)) + " ngày (mục tiêu " + str(per) + "): vốn bậc " + format(base(tier), ",.0f")
               + " $, lot " + format(lot(tier), ".2f") + ", mục tiêu " + format(win_day(tier), ",.2f") + " $ mỗi ngày, lời của bậc tới giờ "
               + format(sum(x["amt"] for x in cur), "+,.2f") + " $. Vốn thực tế " + format(real, ",.2f") + " $" + (" (số dư MT5)" if d.get("acct_sync") else "")
               + (" · lên bậc " + str(tier + 1) + " khi đạt " + format(base(tier + 1), ",.0f") + " $ (còn " + format(max(0.0, base(tier + 1) - real), ",.2f") + " $)" if tier < MAX_TIER else "")
               + (" · xuống bậc " + str(tier - 1) + " nếu dưới " + format(base(tier), ",.0f") + " $" if tier > 1 else "") + "."]
        if days:
            w = sum(1 for x in days if x["v"] == 1)
            streak = best = 0
            for x in days:
                streak = streak + 1 if x["v"] == -1 else 0
                best = max(best, streak)
            out.append("Tổng " + str(len(days)) + " ngày đã ghi: thắng " + str(w) + " · thua " + str(len(days) - w) + " · cộng "
                       + format(sum(x["amt"] for x in days), "+,.2f") + " $ · lỗ ngày lớn nhất " + format(min(x["amt"] for x in days), ",.2f")
                       + " $ · chuỗi thua dài nhất " + str(best) + " · đang thua liên tiếp " + str(streak) + " ngày.")
            out.append(str(min(n, len(days))) + " ngày gần nhất:")
            for x in days[-n:]:
                out.append((x["date"] or "?") + " · bậc " + str(x["t"]) + " ngày " + str(x["i"]) + " · " + ("Thắng" if x["v"] == 1 else "Thua")
                           + " " + format(x["amt"], "+,.2f") + " $ (mục tiêu bậc " + format(win_day(x["t"]), ",.2f") + " $, lot " + format(lot(x["t"]), ".2f") + ")")
        else:
            out.append("Chưa ghi ngày nào.")
        return {"text": "\n".join(out)}

    def tier_info(self, balance, currency):
        """📓 Bậc Nhật Ký lúc này: {t, lot, von, real, next, need, src} theo số dư MT5 (Nhật Ký bật "lấy từ số dư")
        hoặc vốn đầu + lãi / lỗ đã ghi. None khi app chưa gửi Nhật Ký lên VPS. Widget hỏi mỗi giây nên chỉ tính nhẹ."""
        d = (self.journal or {}).get("data")
        if not d:
            return None
        cap, pct, tp = d["capital"], d["percent"], d["tp"]
        if d.get("acct_sync"):
            real, src = (balance / 100.0 if str(currency).upper() == "USC" else balance), "mt5"
        else:
            real, src = cap + sum(x["amt"] for x in d["days"]), "nk"
        t = 1
        while t < MAX_TIER and real >= cap * 2 ** t:
            t += 1
        von = cap * 2 ** (t - 1)
        nxt = cap * 2 ** t if t < MAX_TIER else None
        return {"t": t, "lot": max(0.01, round(von * pct / 100 / (tp * 100), 2)), "von": round(von, 2), "real": round(real, 2),
                "next": round(nxt, 2) if nxt else None, "need": round(max(0.0, nxt - real), 2) if nxt else 0.0, "src": src}

    def day_goal(self, start_balance, currency):
        """🎯 Mục tiêu lãi ngày cho 🔒 khoá gốc (bao_ve.py): % / ngày × vốn ban đầu của bậc Nhật Ký, bậc theo số dư đầu ngày
        (Nhật Ký bật "lấy từ số dư") hoặc vốn theo Nhật Ký. amount tính theo tiền tài khoản (tài khoản cent ×100).
        None khi app chưa gửi Nhật Ký lên VPS."""
        d = (self.journal or {}).get("data")
        if not d:
            return None
        cap, dpct = d["capital"], d.get("day_percent", d["percent"])
        usc = str(currency).upper() == "USC"
        if d.get("acct_sync"):
            real = start_balance / 100.0 if usc else start_balance
        else:
            real = cap + sum(x["amt"] for x in d["days"])
        t = 1
        while t < MAX_TIER and real >= cap * 2 ** t:
            t += 1
        von = cap * 2 ** (t - 1)
        amt = von * dpct / 100
        return {"amount": round(amt * (100 if usc else 1), 2), "t": t, "von": round(von, 2), "pct": dpct}

    def tier_lot(self, balance, currency):
        """📓 Lô theo bậc Nhật Ký (app bật ô "Lô theo bậc"): (bậc, lô, vốn bậc). None = không dùng."""
        d = (self.journal or {}).get("data")
        if not d or not d.get("lot_tier"):
            return None
        x = self.tier_info(balance, currency)
        return (x["t"], x["lot"], x["von"]) if x else None

    def journal_week(self, ws, to, balance, currency, trades, cash):
        """Dòng 📓 Nhật Ký gấp thếp cho báo cáo tuần: bậc đầu / cuối tuần, lãi tuần so với mục tiêu tuần của bậc, còn bao xa lên bậc.
        None khi app chưa gửi Nhật Ký lên VPS."""
        d = (self.journal or {}).get("data")
        if not d:
            return None
        cap, pct, tp, per = d["capital"], d["percent"], d["tp"], d["days_per_tier"]
        dpct = d.get("day_percent", pct)
        base = lambda t: cap * 2 ** (t - 1)
        win_day = lambda t: base(t) * dpct / 100
        lot = lambda t: max(0.01, round(base(t) * pct / 100 / (tp * 100), 2))

        def tier_of(v):
            t = 1
            while t < MAX_TIER and v >= base(t + 1):
                t += 1
            return t
        usd = lambda v: "$" + format(v, ",.2f")
        sgn = lambda v: ("+" if v >= 0 else "-") + "$" + format(abs(v), ",.2f")
        d0 = datetime.fromtimestamp(ws, VN).strftime("%Y-%m-%d")
        d1 = datetime.fromtimestamp(ws + 7 * 86400, VN).strftime("%Y-%m-%d")
        days = d["days"]
        wk = [x for x in days if d0 <= (x["date"] or "") < d1]
        if d.get("acct_sync"):
            k = 0.01 if str(currency).upper() == "USC" else 1.0
            net = sum(t["net"] for t in trades) * k
            real, start, src = balance * k, (balance - sum(t["net"] for t in trades) - cash) * k, "số dư MT5"
        else:
            net = sum(x["amt"] for x in wk)
            real = cap + sum(x["amt"] for x in days)
            start, src = real - net, "vốn đầu + lãi / lỗ đã ghi"
        tier, t0 = tier_of(real), tier_of(start)
        L = ["📓 Nhật Ký gấp thếp: Bậc " + str(tier) + " · vốn bậc " + usd(base(tier)) + " · lô " + format(lot(tier), ".2f")
             + " · TP " + format(tp, "g") + " giá"]
        if t0 != tier:
            L.append(("🎉 Tuần này lên Bậc " if tier > t0 else "⚠️ Tuần này xuống Bậc ") + str(t0) + " → Bậc " + str(tier)
                     + " (vốn " + usd(start) + " → " + usd(real) + ")")
        L.append("Vốn thực tế " + usd(real) + " (" + src + ")"
                 + (" · lên Bậc " + str(tier + 1) + " khi đạt " + usd(base(tier + 1)) + " (còn " + usd(max(0.0, base(tier + 1) - real)) + ")" if tier < MAX_TIER else "")
                 + (" · xuống Bậc " + str(tier - 1) + " nếu dưới " + usd(base(tier)) if tier > 1 else ""))
        goal = win_day(tier) * 5
        L.append("Lãi tuần " + sgn(net) + " / mục tiêu tuần " + usd(goal) + " (5 ngày × " + usd(win_day(tier)) + ")"
                 + (" → đạt " + str(round(net / goal * 100)) + "%" if goal > 0 else ""))
        if wk:
            w = sum(1 for x in wk if x["v"] == 1)
            L.append("Nhật Ký tuần này: ghi " + str(len(wk)) + " ngày · thắng " + str(w) + " · thua " + str(len(wk) - w))
        if tier < MAX_TIER:
            n = sum(1 for x in days if x["t"] == tier)
            gap = max(0.0, base(tier + 1) - real)
            if n < per:
                L.append("Bậc " + str(tier) + " đã ghi " + str(n) + "/" + str(per) + " ngày: muốn lên Bậc " + str(tier + 1) + " đúng mục tiêu cần TB "
                         + usd(gap / (per - n)) + " mỗi ngày trong " + str(per - n) + " ngày còn lại.")
            else:
                L.append("Bậc " + str(tier) + " đã ghi " + str(n) + " ngày, quá mục tiêu " + str(per) + " ngày: còn thiếu " + usd(gap) + " để lên bậc.")
        return L

    def t_quy_tac(self):
        import ai_vps
        xk, _n = ai_vps.xike_rules()
        out = ["QUY TẮC XIKE:\n" + (xk or "(chưa có)")]
        out.append("LUẬT ĐẶT LỆNH: SL " + format(cb.SL_FIX, "g") + " giá, TP " + format(cb.TP_FIX, "g")
                   + " giá tính từ giá vào, trừ khi người dùng nói rõ mức khác."
                   + (" Không vào lệnh, không đặt lệnh chờ ngược xu hướng Stoch RSI M30: VPS từ chối." if self.guard is not None
                      and self.guard.cfg.get("on") and self.guard.cfg.get("rsi_side") else ""))
        rules = list(self.ai.rules) if self.ai is not None else []
        if rules:
            out.append("QUY TẮC RIÊNG CỦA NGƯỜI DÙNG:")
            out += ["• " + r.get("text", "").strip()[:1500] for r in rules[:40]]
        return {"text": "\n".join(out)}

    def t_ai_vps_gan_day(self, so=3):
        n = _int(so, 1, 5, 3)
        items = [it for it in (self.ai.items if self.ai is not None else []) if not it.get("error")][-n:]
        if not items:
            return {"text": "🤖 AI trên VPS chưa có lần phân tích nào."}
        out = []
        for it in items:
            out.append(datetime.fromtimestamp(it["t"], VN).strftime("%d/%m %H:%M") + " · " + str(it.get("symbol", "")) + " " + str(it.get("tf", ""))
                       + " · vì: " + "; ".join(it.get("reasons") or []) + "\n" + str(it.get("text", ""))[:1500])
        return {"text": "\n\n".join(out)}

    def t_ghi_nho(self, noi_dung):
        text = re.sub(r"\s+", " ", str(noi_dung or "")).strip()[:300]
        if not text:
            raise ValueError("Nội dung ghi nhớ trống")
        with self.lk:
            if any(m["text"].lower() == text.lower() for m in self.mem):
                return {"text": "Điều này đã có trong ghi nhớ."}
            mid = "n" + secrets.token_hex(2)
            self.mem.append({"id": mid, "t": int(time.time()), "text": text})
            self.mem = self.mem[-KEEP_MEM:]
            self._save()
        return {"text": "Đã ghi nhớ [" + mid + "]: " + text}

    def t_xoa_ghi_nho(self, id):
        with self.lk:
            before = len(self.mem)
            self.mem = [m for m in self.mem if m["id"] != str(id)]
            self._save()
            return {"text": "Đã xoá ghi nhớ " + str(id) if len(self.mem) < before else "Không có ghi nhớ mã " + str(id),
                    "error": len(self.mem) == before}

    # ----- 📊 thống kê quá khứ: vào ở mọi nến với SL / TP cho trước, gom theo Kết quả XIKE lúc vào -----
    def _vtf(self):
        try:
            v = ((self.alerts.cfg.get("verdict") or {}).get("tf")) if self.alerts is not None else None
        except Exception:
            v = None
        return v if v in cb.TF_SEC and v != "D1" else "M30"

    def _stats(self, buy, sl_d, tp_d, tf=None):
        tf = tf if tf in cb.TF_SEC and tf not in ("M1", "D1") else self._vtf()
        sym = self.symbols[0]
        bars = self._bars(sym, tf, 2500)
        if len(bars) < cb.BT_WARM + 200 or not (sl_d > 0 and tp_d > 0):
            return None
        dirs, _ = cb.verdict_dirs(bars)
        with self.lock:
            tk = self.mt5.symbol_info_tick(sym)
        sp = (tk.ask - tk.bid) if tk is not None and tk.ask > tk.bid else 0.3
        g = cb.win_sim(bars[:-1], [1.0] * (len(bars) - 1), dirs[:-1], 1 if buy else -1, sl_d, tp_d, sp)
        w, n = sum(v["w"] for v in g.values()), sum(v["n"] for v in g.values())
        return {"tf": tf, "bars": len(bars) - 1, "same": g[1], "flat": g[0], "against": g[-1],
                "all": {"w": w, "n": n, "p": (w / n) if n else None}, "be": sl_d / (sl_d + tp_d)}

    def t_thong_ke_qua_khu(self, huong, sl_gia=None, tp_gia=None, tf=None):
        h = str(huong or "").strip().upper().replace("Á", "A")
        if h not in ("MUA", "BAN", "BUY", "SELL"):
            raise ValueError("huong phải là MUA hoặc BAN")
        sl_in = self._num(sl_gia, "sl_gia", False)
        sl_d = sl_in or cb.SL_FIX
        tp_d = self._num(tp_gia, "tp_gia", False) or sl_in or cb.TP_FIX
        st = self._stats(h in ("MUA", "BUY"), sl_d, tp_d, tf)
        if not st:
            raise ValueError("Chưa đủ nến để thống kê")
        pc = lambda g: (format(g["p"] * 100, ".0f") + "% (" + str(g["w"]) + "/" + str(g["n"]) + " lần)") if g["n"] else "chưa có lần nào"
        return {"text": "Thống kê " + str(st["bars"]) + " nến " + st["tf"] + ": vào " + ("MUA" if h in ("MUA", "BUY") else "BÁN") + " ở giá mở nến sau, SL "
                        + format(sl_d, "g") + " giá, TP " + format(tp_d, "g") + " giá (giữ tối đa 100 nến, có tính spread):\n"
                        + "• Khi Kết quả XIKE cùng hướng: thắng " + pc(st["same"]) + "\n"
                        + "• Khi Kết quả XIKE đứng ngoài: thắng " + pc(st["flat"]) + "\n"
                        + "• Khi Kết quả XIKE ngược hướng: thắng " + pc(st["against"]) + "\n"
                        + "• Hoà vốn cần thắng " + format(st["be"] * 100, ".0f") + "% (chưa tính phí qua đêm). Quá khứ không bảo đảm tương lai."}

    # ----- đề xuất lệnh: chỉ soạn và lưu, KHÔNG gửi sang MT5 (app gửi khi người dùng bấm ✅ + quét vân tay) -----
    def _num(self, v, name, required=True):
        if v is None or v == "":
            if required:
                raise ValueError("Thiếu " + name)
            return None
        try:
            x = float(v)
        except (TypeError, ValueError):
            raise ValueError(name + " không phải số")
        if x != x or x < 0:
            raise ValueError(name + " không hợp lệ")
        return x

    def _loss(self, sym, buy, vol, p_open, p_close, info):
        """Tiền mất (số dương) nếu lệnh vol lot đi từ p_open tới p_close."""
        if self.guard is not None:
            return max(0.0, -self.guard._calc(sym, buy, vol, p_open, p_close, info))
        d = (p_close - p_open) if buy else (p_open - p_close)
        ts = getattr(info, "trade_tick_size", 0) or 0
        v = (d / ts * (getattr(info, "trade_tick_value", 0) or 0) * vol) if ts > 0 else d * getattr(info, "trade_contract_size", 100) * vol
        return max(0.0, -v)

    def _new_prop(self, kind, text, **data):
        with self.lk:
            if len(self._run_props) >= MAX_PROPS_RUN:
                raise ValueError("Mỗi câu trả lời tối đa " + str(MAX_PROPS_RUN) + " đề xuất")
            now = int(time.time())
            x = {"id": "p" + secrets.token_hex(4), "t": now, "exp": now + int(self.cfg.get("prop_ttl", 10)) * 60, "kind": kind,
                 "status": "pending", "text": text, "q": (self.run or {}).get("q", "")}
            x.update(data)
            self.props.append(x)
            self.props = self.props[-KEEP_PROPS:]
            self._run_props.append(x["id"])
            self._save()
        return x

    def _prop_reply(self, x):
        mins = int(self.cfg.get("prop_ttl", 10))
        return {"text": "Đã soạn đề xuất [" + x["id"] + "]: " + x["text"] + ". Đề xuất hiện thành thẻ trong app; CHƯA gửi sang MT5. "
                        "Người dùng bấm ✅ Xác nhận và quét vân tay thì mới gửi (hết hạn sau " + str(mins) + " phút)."}

    def _sl_tp_20(self, buy, price, sl, tp):
        """SL / TP của đề xuất: 20 / 20 giá trừ khi người dùng tự nêu mức khác. Trả (sl, tp, chữ ghi trên thẻ, {"sl": 20.0, "tp": 20.0} các mức VPS tự đặt)."""
        said = unicodedata.normalize("NFC", str(getattr(self, "_ask_txt", "") or ""))
        g, out, auto, gaps = 1 if buy else -1, [], [], {}
        for v, rx, dist, sign, name in ((sl, SAID_SL_RE, cb.SL_FIX, -g, "SL"), (tp, SAID_TP_RE, cb.TP_FIX, g, "TP")):
            if v and rx.search(said):
                out.append(round(price + sign * v, 2) if v < price * 0.2 else v)      # số nhỏ (vd 15) là khoảng cách, không phải mức giá
            elif name == "TP" and not v and NO_TP_RE.search(said):
                out.append(0.0)                          # người dùng dặn không đặt TP
            else:
                out.append(round(price + sign * dist, 2))
                auto.append(name + " " + format(dist, "g") + " giá")
                gaps[name.lower()] = float(dist)
        return out[0], out[1], (" và ".join(auto) + " theo mặc định" if auto else ""), gaps

    def order_gaps(self, cid, sym, side):
        """server.py /order hỏi trước khi gửi: lệnh thị trường này có phải đề xuất của Agent với SL / TP do VPS tự đặt không.
        Trả {"sl": 20.0, "tp": 20.0} (chỉ mức VPS tự đặt) để tính lại theo giá lúc bấm ✅; mức người dùng tự nêu thì giữ nguyên."""
        if not str(cid).startswith("ag-"):
            return {}
        with self.lk:
            x = next((p for p in self.props if p["id"] == str(cid)[3:]), None)
            if not x or x.get("kind") != "order" or x.get("otype") != "market" or x.get("sym") != sym or x.get("side") != side:
                return {}
            return dict(x.get("gaps") or {}, price=x.get("price"))

    def order_sent(self, cid, price, sl, tp):
        """server.py báo lại mức thật vừa gửi sang MT5 (đã tính lại): thẻ đề xuất ghi đúng mức này."""
        with self.lk:
            x = next((p for p in self.props if p["id"] == str(cid)[3:]), None)
            if x:
                x["sent"] = "SL " + format(sl, ".2f") + " · TP " + (format(tp, ".2f") if tp else "không") + " (tính lại theo giá " + format(price, ".2f") + " lúc bấm ✅)"

    def t_de_xuat_lenh(self, huong, ly_do="", sl=None, loai="thi_truong", gia_vao=None, tp=None, lot=None, rui_ro_pct=None):
        sym = self.symbols[0]
        h = str(huong or "").strip().upper().replace("Á", "A")
        if h not in ("MUA", "BAN", "BUY", "SELL"):
            raise ValueError("huong phải là MUA hoặc BAN")
        buy = h in ("MUA", "BUY")
        kind = {"thi_truong": "market", "market": "market", "limit": "limit", "stop": "stop"}.get(str(loai or "thi_truong").strip().lower())
        if not kind:
            raise ValueError("loai phải là thi_truong, limit hoặc stop")
        sl = self._num(sl, "SL", False)
        tp = self._num(tp, "TP", False)
        entry = self._num(gia_vao, "giá vào", kind != "market")
        m = self.mt5
        with self.lock:
            a = m.account_info()
            info = m.symbol_info(sym)
            tk = m.symbol_info_tick(sym)
            if a is None or not getattr(a, "login", 0) or info is None or tk is None:
                raise ValueError("MT5 chưa sẵn sàng (chưa đăng nhập hoặc chưa có giá)")
            mkt = tk.ask if buy else tk.bid
            price = mkt if kind == "market" else entry
            if kind != "market":
                below = (kind == "limit") == buy
                if below and price >= mkt:
                    raise ValueError("Giá " + kind.upper() + (" MUA" if buy else " BÁN") + " phải thấp hơn giá hiện tại " + format(mkt, ".2f"))
                if not below and price <= mkt:
                    raise ValueError("Giá " + kind.upper() + (" MUA" if buy else " BÁN") + " phải cao hơn giá hiện tại " + format(mkt, ".2f"))
            sl, tp, auto, gaps = self._sl_tp_20(buy, price, sl, tp)
            if kind != "market":
                gaps = {}                                # lệnh chờ: giá đặt cố định nên SL / TP không phải tính lại
            if (buy and sl >= price) or (not buy and sl <= price):
                raise ValueError("SL " + format(sl, ".2f") + " sai phía giá vào " + format(price, ".2f") + (" (lệnh MUA: SL phải thấp hơn)" if buy else " (lệnh BÁN: SL phải cao hơn)"))
            if tp and ((buy and tp <= price) or (not buy and tp >= price)):
                raise ValueError("TP " + format(tp, ".2f") + " sai phía giá vào " + format(price, ".2f"))
            vmin = float(getattr(info, "volume_min", 0.01) or 0.01)
            vmax = float(getattr(info, "volume_max", 100) or 100)
            step = float(getattr(info, "volume_step", 0.01) or 0.01)
            bal = float(a.balance)
            loss1 = self._loss(sym, buy, 1.0, price, sl, info)
            if loss1 <= 0:
                raise ValueError("Không tính được tiền rủi ro cho SL này")
            note = ""
            tl = None if lot or rui_ro_pct else self.tier_lot(bal, a.currency)
            if lot:
                vol = self._num(lot, "lot")
            elif tl:
                vol, note = tl[1], " (lô Bậc " + str(tl[0]) + " Nhật Ký)"
                if self.guard is not None and self.guard.cfg.get("on"):      # 🛡️ vẫn là giới hạn cứng: giảm lô cho vừa
                    try:
                        gs = self.guard.stats_locked()
                        caps = [x for x in (gs.get("risk_cap"), gs.get("room")) if x is not None]
                        if caps and vol * loss1 > max(0.0, min(caps)):
                            v2 = int(max(0.0, min(caps)) / loss1 / step + 1e-9) * step
                            if v2 >= vmin:
                                vol, note = v2, " (lô Bậc " + str(tl[0]) + " là " + format(tl[1], ".2f") + ", giảm cho vừa 🛡️ Bảo vệ tài khoản)"
                    except Exception:
                        pass
            else:
                rp = self._num(rui_ro_pct, "% rủi ro", False) or float(self.cfg.get("risk_pct", 1.0))
                money = bal * rp / 100
                if self.guard is not None and self.guard.cfg.get("on"):      # 🛡️ không vượt rủi ro mỗi lệnh và phần lỗ còn được phép hôm nay
                    try:
                        gs = self.guard.stats_locked()
                        caps = [x for x in (gs.get("risk_cap"), gs.get("room")) if x is not None]
                        if caps and min(caps) < money:
                            money, note = max(0.0, min(caps)), " (giảm lot cho vừa 🛡️ Bảo vệ tài khoản)"
                    except Exception:
                        pass
                vol = int(money / loss1 / step + 1e-9) * step
                if vol < vmin:
                    vol, note = vmin, " (lot nhỏ nhất của sàn, rủi ro cao hơn mức " + format(rp, "g") + "%)"
            vol = round(min(max(vol, vmin), vmax), 2)
            risk = self._loss(sym, buy, vol, price, sl, info)
            why = self.guard.check_order_locked(sym, buy, vol, price, sl, info) if self.guard is not None else None
        if why:
            raise ValueError("🛡️ Bảo vệ tài khoản sẽ chặn lệnh này nên không soạn đề xuất: " + str(why))
        rr = abs(tp - price) / abs(price - sl) if tp else None
        stat = None
        try:
            st = self._stats(buy, abs(price - sl), abs(tp - price) if tp else abs(price - sl))
            if st:
                stat = {"tf": st["tf"], "p": st["same"]["p"], "n": st["same"]["n"], "p_all": st["all"]["p"], "n_all": st["all"]["n"],
                        "be": round(st["be"], 4), "r1": not tp}
        except Exception:
            stat = None
        side = "MUA" if buy else "BÁN"
        kname = {"market": "thị trường", "limit": "Limit", "stop": "Stop"}[kind]
        text = (side + " " + format(vol, ".2f") + " " + sym + " " + kname + (" giá " + format(price, ".2f") if kind != "market" else " (giá lúc soạn " + format(price, ".2f") + ")")
                + " · SL " + format(sl, ".2f") + " · TP " + (format(tp, ".2f") if tp else "không") + " · rủi ro ≈ " + format(risk, ".2f") + " " + a.currency
                + " (" + format(risk / bal * 100 if bal > 0 else 0, ".1f") + "%)" + note
                + ((" · quá khứ " + stat["tf"] + " khi XIKE cùng hướng thắng " + format(stat["p"] * 100, ".0f") + "% / " + str(stat["n"])
                    + " lần (hoà vốn cần " + format(stat["be"] * 100, ".0f") + "%)") if stat and stat["p"] is not None else ""))
        x = self._new_prop("order", text, sym=sym, side="BUY" if buy else "SELL", otype=kind, price=round(price, 3), sl=sl, tp=tp, vol=vol,
                           risk=round(risk, 2), risk_pct=round(risk / bal * 100, 2) if bal > 0 else None, rr=round(rr, 2) if rr else None,
                           cur=a.currency, reason=((auto + (", VPS tính lại theo giá lúc bạn bấm ✅" if gaps else "") + ". ") if auto else "") + str(ly_do or "")[:300], stat=stat, gaps=gaps)
        r = self._prop_reply(x)
        if auto:
            r["text"] += " VPS đã đặt " + auto + " (luật đặt lệnh của người dùng): trong câu trả lời dùng đúng SL " + format(sl, ".2f") + ", TP " + format(tp, ".2f") + " này."
            if gaps:
                r["text"] += " Lúc người dùng bấm ✅, VPS tự tính lại " + " và ".join(k.upper() + " cách " + format(v, "g") + " giá" for k, v in gaps.items()) + " theo giá lúc đó."
        return r

    def _position(self, ticket):
        try:
            t = int(ticket)
        except (TypeError, ValueError):
            raise ValueError("Số vé lệnh không hợp lệ")
        with self.lock:
            ps = self.mt5.positions_get(ticket=t) or ()
        if not ps:
            raise ValueError("Không có lệnh đang mở #" + str(t) + " (xem lại bằng lenh_dang_mo)")
        return ps[0]

    def t_de_xuat_sua_lenh(self, ticket, sl, ly_do, tp=None):
        p = self._position(ticket)
        m = self.mt5
        buy = p.type == m.POSITION_TYPE_BUY
        sl = self._num(sl, "SL")
        new_tp = p.tp if tp is None or tp == "" else (self._num(tp, "TP") or 0.0)
        with self.lock:
            tk = m.symbol_info_tick(p.symbol)
            info = m.symbol_info(p.symbol)
            now = (tk.bid if buy else tk.ask) if tk else p.price_current
            if (buy and sl >= now) or (not buy and sl <= now):
                raise ValueError("SL " + format(sl, ".2f") + " sai phía giá hiện tại " + format(now, ".2f"))
            if new_tp and ((buy and new_tp <= now) or (not buy and new_tp >= now)):
                raise ValueError("TP " + format(new_tp, ".2f") + " sai phía giá hiện tại " + format(now, ".2f"))
            why = self.guard.check_modify_locked(p, sl, info) if self.guard is not None else None
        if why:
            raise ValueError("🛡️ Bảo vệ tài khoản sẽ chặn sửa lệnh này: " + str(why))
        eff = cb.sl_effect("BUY" if buy else "SELL", p.price_open, sl, p.symbol)
        text = ("Sửa lệnh #" + str(p.ticket) + " " + ("MUA" if buy else "BÁN") + " " + format(p.volume, ".2f") + ": SL "
                + (format(p.sl, ".2f") if p.sl else "không") + " → " + format(sl, ".2f") + " (" + eff + ") · TP " + (format(p.tp, ".2f") if p.tp else "không")
                + " → " + (format(new_tp, ".2f") if new_tp else "không"))
        x = self._new_prop("modify", text, sym=p.symbol, ticket=int(p.ticket), side="BUY" if buy else "SELL", vol=p.volume,
                           old_sl=p.sl, old_tp=p.tp, sl=sl, tp=new_tp, price=round(now, 3), price_open=p.price_open,
                           reason="SL mới " + format(sl, ".2f") + " = " + eff + (" nếu chạm" if eff.startswith("vẫn lỗ") else "") + ". " + str(ly_do or "")[:300])
        r = self._prop_reply(x)
        if eff.startswith("vẫn lỗ"):
            r["text"] += (" ⚠️ SL mới " + eff + " nếu chạm (hoà vốn là " + cb._fmt(p.price_open)
                          + "): phải nói rõ điều này, không được gọi là khoá lãi hay bảo toàn lợi nhuận.")
        return r

    def t_de_xuat_dong_lenh(self, ticket, ly_do, lot=None):
        p = self._position(ticket)
        m = self.mt5
        buy = p.type == m.POSITION_TYPE_BUY
        vol = p.volume
        if lot:
            vol = round(self._num(lot, "lot"), 2)
            with self.lock:
                info = m.symbol_info(p.symbol)
            vmin = float(getattr(info, "volume_min", 0.01) or 0.01)
            if vol <= 0 or vol > p.volume + 1e-9:
                raise ValueError("Lot đóng phải từ " + format(vmin, "g") + " tới " + format(p.volume, ".2f"))
            if vol < p.volume - 1e-9 and p.volume - vol < vmin - 1e-9:
                raise ValueError("Phần còn lại phải từ " + format(vmin, "g") + " lot trở lên")
        part = vol < p.volume - 1e-9
        text = ("Đóng " + (format(vol, ".2f") + "/" if part else "cả ") + format(p.volume, ".2f") + " lot lệnh #" + str(p.ticket) + " "
                + ("MUA" if buy else "BÁN") + " vào " + format(p.price_open, ".2f") + " (đang " + format(p.profit, "+.2f") + ")")
        x = self._new_prop("close", text, sym=p.symbol, ticket=int(p.ticket), side="BUY" if buy else "SELL", vol=vol, pos_vol=p.volume,
                           part=part, price_open=p.price_open, profit=round(p.profit, 2), price=round(p.price_current, 3),
                           reason=str(ly_do or "")[:300])
        return self._prop_reply(x)

    def t_de_xuat_huy_lenh_cho(self, ticket, ly_do):
        try:
            t = int(ticket)
        except (TypeError, ValueError):
            raise ValueError("Số vé lệnh không hợp lệ")
        with self.lock:
            os_ = [o for o in (self.mt5.orders_get() or ()) if int(o.ticket) == t]
        if not os_:
            raise ValueError("Không có lệnh chờ #" + str(t))
        o = os_[0]
        kinds = {2: "Mua Limit", 3: "Bán Limit", 4: "Mua Stop", 5: "Bán Stop"}
        text = "Huỷ lệnh chờ #" + str(t) + " " + kinds.get(int(o.type), "") + " " + format(o.volume_current, ".2f") + " giá " + format(o.price_open, ".2f")
        x = self._new_prop("cancel", text, sym=o.symbol, ticket=t, otype=kinds.get(int(o.type), ""), vol=o.volume_current,
                           price=o.price_open, reason=str(ly_do or "")[:300])
        return self._prop_reply(x)
