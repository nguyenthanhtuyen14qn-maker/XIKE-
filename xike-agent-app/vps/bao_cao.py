"""📊 Báo cáo tuần XIKE: tổng kết các lệnh đã đóng trong tuần (lịch sử MT5 thật) và chỉ ra lỗi hay mắc.

canh_bao.py gọi: mặc định gửi 6:00 sáng thứ Bảy giờ VN (chỉnh trong app: Cài đặt → Cảnh báo → 📊 Báo cáo tuần)
qua ntfy, và qua Gmail nếu đã bật. Tuần tính từ 00:00 thứ Hai giờ VN. Không cần mở app.

Lỗi hay mắc tìm trong chính các lệnh: vào lệnh không có SL, vào lại ngay sau lệnh thua,
tăng lot sau lệnh thua, giữ lệnh thua lâu hơn lệnh thắng, lãi trung bình nhỏ hơn lỗ trung bình, ngày vào quá nhiều lệnh,
vào ngược Kết quả XIKE, bị sàn cắt lệnh.
"""
import time
from bisect import bisect_right
from datetime import datetime, timedelta, timezone

VN = timezone(timedelta(hours=7))
DAYS = ["thứ Hai", "thứ Ba", "thứ Tư", "thứ Năm", "thứ Sáu", "thứ Bảy", "Chủ nhật"]
# Phiên theo giờ VN lúc vào lệnh
SESSIONS = (("phiên Á", 5, 14), ("phiên Âu", 14, 19), ("phiên Mỹ", 19, 24), ("đêm khuya", 0, 5))
REVENGE_MIN = 15          # vào lại trong ngần này phút sau lệnh thua
BUSY_DAY = 10             # từng này lệnh một ngày trở lên là quá tay
REASON_SL, REASON_TP, REASON_SO = 4, 5, 6
EXIT_VI = {"tp": "chạm TP", "sl": "chạm SL", "be": "SL hoà vốn", "ai": "AI đóng", "kq": "Kết quả đổi ngược", "weekend": "trước cuối tuần",
           "flip": "đảo lệnh", "stop": "tắt bot", "manual": "đóng tay", "so": "sàn cắt", "other": "khác"}
BOT_MAGIC = 14015         # lệnh của 🤖 Bot giao dịch XIKE (bot_xike.BOT_MAGIC)
BOT_DC_MAGIC = 14018      # lệnh của 🤖 Bot đảo chiều (bot_dc.BOT_MAGIC)
BOT_MR_MAGIC = 14019      # lệnh của 🤖 Bot MACD + RSI (bot_mr.BOT_MAGIC)
BOTS = ((BOT_MAGIC, "🤖 Bot XIKE"), (BOT_DC_MAGIC, "🤖 Bot đảo chiều"), (BOT_MR_MAGIC, "🤖 Bot MACD + RSI"))
MAX_BYTES = 3800          # ntfy nhận tối đa 4096 byte mỗi tin


def week_start(ts):
    """00:00 thứ Hai (giờ VN) của tuần chứa ts, giây UTC."""
    d = datetime.fromtimestamp(ts, VN)
    m = (d - timedelta(days=d.weekday())).replace(hour=0, minute=0, second=0, microsecond=0)
    return int(m.timestamp())


def due_at(ws, day, hour):
    """Lúc gửi báo cáo của tuần bắt đầu ws (giây UTC): day 5 = thứ Bảy, 6 = Chủ nhật; hour là giờ VN."""
    return ws + int(day) * 86400 + int(hour) * 3600


def fetch(mt5, lock, frm, to, off):
    """Các lệnh có lúc đóng trong [frm, to) (giây UTC thật), gộp các lần đóng một phần của cùng một lệnh.
    off: giờ server MT5 lệch UTC (giây). Trả (danh sách lệnh cũ → mới, tiền nạp/rút trong khoảng đó)."""
    a = datetime.fromtimestamp(frm + off - 21 * 86400, timezone.utc)    # lấy cả lúc vào của lệnh mở từ tuần trước
    b = datetime.fromtimestamp(to + off + 86400, timezone.utc)
    with lock:
        deals = mt5.history_deals_get(a, b) or ()
        try:
            horders = mt5.history_orders_get(a, b) or ()
        except Exception:
            horders = ()
    first = {}
    for o in horders:
        pid = getattr(o, "position_id", 0)
        if pid and (pid not in first or o.time_setup < first[pid].time_setup):
            first[pid] = o
    bal_type = getattr(mt5, "DEAL_TYPE_BALANCE", 2)
    out_kinds = (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY, mt5.DEAL_ENTRY_INOUT)
    opens, closes, cash = {}, {}, 0.0
    for d in deals:
        t = d.time - off
        if d.type == bal_type:
            if frm <= t < to:
                cash += d.profit
            continue
        if d.type not in (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL):
            continue
        if d.entry == mt5.DEAL_ENTRY_IN:
            opens.setdefault(d.position_id, d)
        elif d.entry in out_kinds and frm <= t < to:
            closes.setdefault(d.position_id, []).append(d)
    trades = []
    for pid, ds in closes.items():
        ds.sort(key=lambda x: x.time)
        last, o, fo = ds[-1], opens.get(pid), first.get(pid)
        net = sum(x.profit + x.commission + x.swap + getattr(x, "fee", 0.0) for x in ds)
        if o is not None:
            net += o.commission + getattr(o, "fee", 0.0)
        sl = float(getattr(fo, "sl", 0) or 0) or max((float(getattr(x, "sl", 0) or 0) for x in ds), default=0.0)
        trades.append({
            "id": pid, "sym": last.symbol,
            "side": 1 if last.type == mt5.DEAL_TYPE_SELL else -1,   # deal Bán đóng lệnh Mua
            "vol": round(sum(x.volume for x in ds), 2),
            "net": round(net, 2), "tin": (o.time - off) if o is not None else 0, "tout": last.time - off,
            "sl": sl, "reason": int(getattr(last, "reason", -1)),
            "magic": int(getattr(o, "magic", 0) or getattr(last, "magic", 0) or 0) if o is not None else int(getattr(last, "magic", 0) or 0),
            "pin": float(o.price) if o is not None else 0.0, "pout": float(getattr(last, "price", 0) or 0),
            "tp": float(getattr(fo, "tp", 0) or 0), "cmt": str(getattr(last, "comment", "") or ""),
        })
    trades.sort(key=lambda x: x["tout"])
    return trades, round(cash, 2)


def exit_kind(t):
    """Lệnh đóng vì đâu: tp / sl / be (SL đã dời về giá vào) / ai (AI của Bot XIKE đóng) / kq (Bot XIKE: Kết quả đổi ngược) / weekend /
    flip (Bot đảo chiều / Bot MACD + RSI đảo lệnh) / stop (tắt bot) / manual / so / other."""
    r, c = t.get("reason", -1), (t.get("cmt") or "").lower()
    if r == REASON_TP:
        return "tp"
    if r == REASON_SL:
        pin, pout = t.get("pin") or 0, t.get("pout") or 0
        return "be" if pin and pout and t["side"] * (pout - pin) > -1.0 else "sl"
    if r == REASON_SO:
        return "so"
    if "cuoi tuan" in c:
        return "weekend"
    if "ai dong" in c:
        return "ai"
    if "dao chieu" in c:
        return "kq"
    if "bot dao" in c:                                  # "XIKE DC bot dao" / "XIKE MR bot dao"
        return "flip"
    if "bot dung" in c:
        return "stop"
    if r in (0, 1, 2):                                  # đóng trên điện thoại / máy tính / web
        return "manual"
    return "manual" if "close" in c else "other"


def is_bot(t, magic=None):
    """Lệnh của một bot (magic cho trước), hoặc của bất kỳ bot nào (magic None)."""
    return t.get("magic") in ((magic,) if magic else (m for m, _ in BOTS))


def bot_stats(trades, magic=BOT_MAGIC):
    """Thống kê lệnh của bot: số lệnh, thắng, lãi/lỗ, theo cách đóng, theo loại TP (TP thường / TP xa khi thuận khung lớn),
    5 lệnh gần nhất."""
    bt = [t for t in trades if is_bot(t, magic)]
    out = {"n": len(bt), "w": sum(1 for t in bt if t["net"] > 0), "net": round(sum(t["net"] for t in bt), 2), "by": {}, "tp": {}}
    for t in bt:
        k = exit_kind(t)
        b = out["by"].setdefault(k, {"n": 0, "net": 0.0})
        b["n"] += 1
        b["net"] = round(b["net"] + t["net"], 2)
        pin, tp, sl = t.get("pin") or 0, t.get("tp") or 0, t.get("sl") or 0
        far = bool(pin and tp and sl and abs(tp - pin) > 1.5 * abs(pin - sl))
        g = out["tp"].setdefault("htf" if far else "base", {"n": 0, "w": 0, "net": 0.0})
        g["n"] += 1
        g["w"] += 1 if t["net"] > 0 else 0
        g["net"] = round(g["net"] + t["net"], 2)
    out["last"] = [{"id": t["id"], "side": t["side"], "vol": t["vol"], "net": t["net"], "tin": t["tin"], "tout": t["tout"],
                    "exit": exit_kind(t)} for t in bt[-5:]]
    return out


def bot_lines(trades, cur, magic=None, name=None):
    """Mục bot trong báo cáo tuần: mỗi bot có lệnh đóng trong tuần một mục (rỗng nếu không bot nào có lệnh)."""
    L = []
    for mg, nm in BOTS:
        if magic and mg != magic:
            continue
        s = bot_stats(trades, mg)
        if not s["n"]:
            continue
        if L:
            L.append("")
        L.append((name or nm) + ": " + str(s["n"]) + " lệnh · thắng " + str(s["w"]) + "/" + str(s["n"]) + " · " + _m(s["net"]) + cur)
        L.append("Cách đóng: " + " · ".join(EXIT_VI.get(k, k) + " " + str(v["n"]) + " (" + _m(v["net"]) + ")"
                                             for k, v in sorted(s["by"].items(), key=lambda x: -x[1]["n"])))
        tp = s["tp"]
        if mg == BOT_MAGIC and tp.get("htf"):
            L.append(" · ".join(lbl + ": " + str(g["n"]) + " lệnh, thắng " + str(g["w"]) + ", " + _m(g["net"])
                                for lbl, g in (("TP thường", tp.get("base")), ("TP xa (thuận khung lớn)", tp.get("htf"))) if g))
    return L


def xike_at(mt5, lock, trades, off, tf, tf_sec, dirs_fn, warm, now=None):
    """Kết quả XIKE (1 Mua, -1 Bán, 0 đứng ngoài) trên nến đã đóng ngay trước lúc vào từng lệnh: {id lệnh: hướng}.
    dirs_fn: canh_bao.verdict_dirs (cùng cách bảng Chỉ báo XIKE, chưa tính tin mạnh)."""
    need = [t for t in trades if t["tin"] > 0]
    if not need:
        return {}
    now = now or time.time()
    count = min(5000, int((now - min(t["tin"] for t in need)) / tf_sec) + warm + 60)
    out = {}
    for sym in sorted({t["sym"] for t in need}):
        with lock:
            rates = mt5.copy_rates_from_pos(sym, getattr(mt5, "TIMEFRAME_" + tf), 0, count)
        if rates is None or len(rates) < warm + 10:
            continue
        bars = [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"])) for r in rates]
        dirs, _ = dirs_fn(bars)
        times = [b[0] for b in bars]
        for t in need:
            if t["sym"] != sym:
                continue
            i = bisect_right(times, t["tin"] + off - tf_sec) - 1     # nến cuối cùng đã đóng trước lúc vào (giờ server)
            if i >= warm:
                out[t["id"]] = dirs[i]
    return out


# ===== Tính số liệu =====
def _m(x):
    return ("+" if x > 0 else "") + "{:,.2f}".format(x).replace(",", " ")


def _wl(ts):
    return sum(1 for t in ts if t["net"] > 0), len(ts)


def _hold_text(sec):
    m = int(sec // 60)
    return (str(m // 60) + " giờ " + str(m % 60) + " phút") if m >= 60 else (str(max(1, m)) + " phút")


def _when(ts):
    d = datetime.fromtimestamp(ts, VN)
    return DAYS[d.weekday()] + " " + d.strftime("%d/%m %H:%M")


def _side(s):
    return "MUA" if s > 0 else "BÁN"


def _hour(ts):
    return datetime.fromtimestamp(ts, VN).hour


def _group_line(name, ts):
    w, n = _wl(ts)
    return name + ": " + str(n) + " lệnh, thắng " + str(w) + "/" + str(n) + ", " + _m(sum(t["net"] for t in ts))


def summary(trades):
    wins = [t for t in trades if t["net"] > 0]
    losses = [t for t in trades if t["net"] < 0]
    gp, gl = sum(t["net"] for t in wins), -sum(t["net"] for t in losses)
    cum = peak = dd = 0.0
    run = streak = 0
    for t in trades:
        cum += t["net"]
        peak = max(peak, cum)
        dd = max(dd, peak - cum)
        if t["net"] < 0:
            run += 1
            streak = max(streak, run)
        elif t["net"] > 0:
            run = 0
    return {"n": len(trades), "w": len(wins), "l": len(losses), "net": round(sum(t["net"] for t in trades), 2),
            "gp": gp, "gl": gl, "pf": (gp / gl) if gl else None,
            "avg_w": gp / len(wins) if wins else 0.0, "avg_l": gl / len(losses) if losses else 0.0,
            "dd": round(dd, 2), "streak": streak}


def mistakes(trades, xk):
    """Lỗi hay mắc: [(điểm nặng, chữ, lời khuyên)], nặng nhất trước. xk: {id lệnh: hướng XIKE lúc vào}."""
    out = []

    def add(ts, label, tip, base=0.0):
        if not ts:
            return
        w, n = _wl(ts)
        net = sum(t["net"] for t in ts)
        out.append((base + max(0.0, -net) + n, label + ": " + str(n) + " lệnh, thắng " + str(w) + "/" + str(n) + ", " + _m(net), tip))

    so = [t for t in trades if t["reason"] == REASON_SO]
    add(so, "Bị sàn cắt lệnh vì hết ký quỹ", "Giảm lot, giữ ký quỹ dư nhiều, luôn có SL.", 1000)
    no_sl = [t for t in trades if not (t["sl"] > 0 or t["reason"] == REASON_SL)]
    add(no_sl, "Vào lệnh không có SL", "Đặt SL ngay lúc vào lệnh (bật 🛡️ Bảo vệ tài khoản → bắt buộc SL).", 50)
    # vào lại ngay sau lệnh thua / tăng lot sau lệnh thua (so với lệnh đóng gần nhất trước lúc vào)
    by_out = sorted(trades, key=lambda t: t["tout"])
    outs = [t["tout"] for t in by_out]
    revenge, lot_up = [], []
    for t in trades:
        if not t["tin"]:
            continue
        i = bisect_right(outs, t["tin"]) - 1
        if i < 0:
            continue
        p = by_out[i]
        if p["id"] == t["id"] or p["net"] >= 0:
            continue
        if t["tin"] - p["tout"] <= REVENGE_MIN * 60:
            revenge.append(t)
        if t["vol"] > p["vol"] + 1e-9:
            lot_up.append(t)
    add(revenge, "Vào lại trong " + str(REVENGE_MIN) + " phút sau lệnh thua", "Thua xong nghỉ ít nhất 15–30 phút rồi mới xét lệnh mới.", 15)
    add(lot_up, "Tăng lot ngay sau lệnh thua", "Giữ nguyên lot sau lệnh thua, tính lot theo % rủi ro trong khung Đặt lệnh.", 15)
    against = [t for t in trades if xk.get(t["id"]) == -t["side"]]
    if against and sum(t["net"] for t in against) < 0:
        add(against, "Vào ngược Kết quả XIKE", "Chỉ vào lệnh cùng chiều Kết quả XIKE, đứng ngoài khi XIKE đứng ngoài.", 10)
    # ngày vào quá nhiều lệnh
    per_day = {}
    for t in trades:
        if t["tin"]:
            per_day.setdefault(datetime.fromtimestamp(t["tin"], VN).date(), []).append(t)
    for day, ts in sorted(per_day.items()):
        if len(ts) >= BUSY_DAY:
            add(ts, "Giao dịch quá tay " + DAYS[day.weekday()] + " " + day.strftime("%d/%m"), "Giới hạn số lệnh mỗi ngày (vd tối đa 5 lệnh).", 5)
    wins = [t for t in trades if t["net"] > 0 and t["tin"]]
    losses = [t for t in trades if t["net"] < 0 and t["tin"]]
    if len(wins) >= 2 and len(losses) >= 2:
        hw = sum(t["tout"] - t["tin"] for t in wins) / len(wins)
        hl = sum(t["tout"] - t["tin"] for t in losses) / len(losses)
        if hl > 1.5 * hw and hl > 20 * 60:
            out.append((30 + len(losses), "Giữ lệnh thua lâu gấp " + ("%.1f" % (hl / max(hw, 60))) + " lần lệnh thắng (thua giữ trung bình "
                        + _hold_text(hl) + ", thắng " + _hold_text(hw) + "): có thể đang gồng lỗ",
                        "Để SL tự chạy, không dời SL ra xa khi giá đi ngược."))
    s = summary(trades)
    if s["w"] >= 2 and s["l"] >= 2 and s["avg_w"] < 0.8 * s["avg_l"]:
        out.append((25 + s["l"], "Lãi trung bình " + _m(s["avg_w"]) + " nhỏ hơn lỗ trung bình " + _m(-s["avg_l"]) + ": chốt lời sớm, để lỗ chạy",
                    "Đặt TP ít nhất 1.5 lần SL và để lệnh thắng chạy tới TP."))
    if s["streak"] >= 3:
        out.append((10 + s["streak"], "Thua liên tiếp " + str(s["streak"]) + " lệnh", "Dừng giao dịch trong ngày sau 2 lệnh thua liên tiếp (🛡️ Bảo vệ tài khoản)."))
    out.sort(key=lambda x: -x[0])
    return out


def build(trades, prev, balance, currency, cash, ws, to, xk, tf="M15"):
    """Chữ báo cáo: (tiêu đề, nội dung). trades: lệnh tuần này; prev: lệnh tuần trước (để so sánh)."""
    d0 = datetime.fromtimestamp(ws, VN)
    d1 = datetime.fromtimestamp(min(to, ws + 7 * 86400) - 1, VN)
    title = "📊 XIKE: báo cáo tuần " + d0.strftime("%d/%m") + "–" + d1.strftime("%d/%m")
    cur = " " + (currency or "USD")
    s = summary(trades)
    L = []
    start = balance - s["net"] - cash
    pct = (" (" + ("%+.1f" % (s["net"] / start * 100)) + "%)") if start > 0 else ""
    L.append("💰 Lãi/lỗ tuần: " + _m(s["net"]) + cur + pct + " · số dư " + "{:,.2f}".format(balance).replace(",", " ") + cur)
    if abs(cash) >= 0.01:
        L.append("Nạp/rút trong tuần: " + _m(cash) + cur + " (không tính vào lãi/lỗ)")
    if prev:
        p = summary(prev)
        diff = s["net"] - p["net"]
        L.append("Tuần trước: " + _m(p["net"]) + cur + ", thắng " + str(p["w"]) + "/" + str(p["n"]) + " → tuần này "
                 + ("tốt hơn " if diff >= 0 else "kém hơn ") + "{:,.2f}".format(abs(diff)).replace(",", " ") + cur)
    if not trades:
        L.append("")
        L.append("Tuần này không có lệnh nào đóng.")
        return title, "\n".join(L)
    L.append("")
    L.append("📈 " + str(s["n"]) + " lệnh · thắng " + str(s["w"]) + ", thua " + str(s["l"]) + " · tỉ lệ thắng " + str(round(s["w"] * 100 / s["n"])) + "%")
    L.append("Lãi TB " + _m(s["avg_w"]) + " · lỗ TB " + _m(-s["avg_l"]) + " · hệ số lợi nhuận " + (("%.2f" % s["pf"]) if s["pf"] is not None else "—"))
    buys = [t for t in trades if t["side"] > 0]
    sells = [t for t in trades if t["side"] < 0]
    L.append(" · ".join(x for x in (_group_line("Mua", buys) if buys else "", _group_line("Bán", sells) if sells else "") if x))
    if s["dd"] > 0:
        L.append("Sụt giảm lớn nhất trong tuần: " + _m(-s["dd"]) + cur)
    bl = bot_lines(trades, cur)
    if bl:                                              # lệnh bot có mục riêng; phần phân tích bên dưới chỉ xét lệnh bấm tay
        L.append("")
        L.extend(bl)
        trades = [t for t in trades if not is_bot(t)]
        L.append("")
        if not trades:
            L.append("Tuần này không có lệnh bấm tay nào đóng.")
            return title, "\n".join(L)
        s2 = summary(trades)
        L.append("✋ Lệnh bấm tay: " + str(s2["n"]) + " lệnh · thắng " + str(s2["w"]) + "/" + str(s2["n"]) + " · " + _m(s2["net"]) + cur)
    best = max(trades, key=lambda t: t["net"])
    worst = min(trades, key=lambda t: t["net"])
    L.append("")
    if best["net"] > 0:
        L.append("🏆 Tốt nhất: " + _side(best["side"]) + " " + ("%g" % best["vol"]) + " lot " + _m(best["net"]) + cur + " (" + _when(best["tin"] or best["tout"]) + ")")
    if worst["net"] < 0:
        L.append("💥 Tệ nhất: " + _side(worst["side"]) + " " + ("%g" % worst["vol"]) + " lot " + _m(worst["net"]) + cur + " (" + _when(worst["tin"] or worst["tout"]) + ")")
    # theo phiên (giờ VN lúc vào lệnh)
    sess = []
    for name, h0, h1 in SESSIONS:
        ts = [t for t in trades if t["tin"] and h0 <= _hour(t["tin"]) < h1]
        if ts:
            sess.append((name + " " + str(h0) + "h–" + str(h1) + "h", ts))
    if sess:
        L.append("")
        L.append("🕒 Theo giờ vào lệnh (giờ VN):")
        for name, ts in sess:
            L.append("• " + _group_line(name, ts))
        bad = min(sess, key=lambda x: sum(t["net"] for t in x[1]))
        bw, bn = _wl(bad[1])
        if sum(t["net"] for t in bad[1]) < 0 and len(sess) > 1:
            L.append("→ Hay thua nhất: " + bad[0] + " (thắng " + str(bw) + "/" + str(bn) + ")")
    days = {}
    for t in trades:
        days.setdefault(datetime.fromtimestamp(t["tout"], VN).weekday(), []).append(t)
    if len(days) > 1:
        wd, ts = min(days.items(), key=lambda x: sum(t["net"] for t in x[1]))
        if sum(t["net"] for t in ts) < 0:
            L.append("Ngày tệ nhất: " + DAYS[wd] + " " + _m(sum(t["net"] for t in ts)) + cur)
    # theo Kết quả XIKE lúc vào lệnh
    known = [t for t in trades if t["id"] in xk]
    if known:
        L.append("")
        L.append("🧭 Theo Kết quả XIKE " + tf + " lúc vào lệnh:")
        for name, ts in (("Cùng chiều XIKE", [t for t in known if xk[t["id"]] == t["side"]]),
                         ("Ngược chiều XIKE", [t for t in known if xk[t["id"]] == -t["side"]]),
                         ("Lúc XIKE đứng ngoài", [t for t in known if xk[t["id"]] == 0])):
            if ts:
                L.append("• " + _group_line(name, ts))
    mk = mistakes(trades, xk)
    L.append("")
    if mk:
        L.append("⚠️ Lỗi hay mắc:")
        for _, txt, _tip in mk[:5]:
            L.append("• " + txt)
        L.append("")
        L.append("💡 Tuần tới:")
        tips = []
        for _, _txt, tip in mk:
            if tip not in tips:
                tips.append(tip)
        if sess:
            bad = min(sess, key=lambda x: sum(t["net"] for t in x[1]))
            if sum(t["net"] for t in bad[1]) < 0 and len(sess) > 1:
                tips.append("Hạn chế vào lệnh " + bad[0] + " (hay thua nhất tuần này).")
        for tip in tips[:3]:
            L.append("• " + tip)
    else:
        L.append("✅ Không thấy lỗi lặp lại. Giữ kỷ luật như tuần này.")
    body = "\n".join(L)
    while len(body.encode("utf-8")) > MAX_BYTES and len(L) > 3:
        L.pop(-2)                                       # quá dài: bỏ bớt dòng gần cuối, giữ dòng cuối
        body = "\n".join(L)
    return title, body
