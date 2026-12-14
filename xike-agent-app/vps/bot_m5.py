"""🤖 Bot nến 5 phút trên VPS: mỗi nến M5 dựng từ 5 cây M1, hướng nến = giá đóng cây M1 thứ k so với giá mở nến M5.

Luật vào lệnh mặc định (entry = "rsi", bạn chọn): mỗi khi một cây M1 đóng, RSI(rsi_n = 14) khung M1 cắt lên trên mức rsi_lv (50)
thì MUA, cắt xuống dưới thì BÁN. Mỗi nến M5 tối đa 1 lệnh; thoát lệnh như dưới (SL / TP cố định, chưa chạm thì đóng cuối nến M5).
Luật cũ vẫn chọn được (entry = "fixed" / "any"):
Nến M5 mở ở phút chia hết cho 5 (giờ server MT5). Mỗi nến:
1. Cây M1 thứ k đóng (mặc định k = 2; hoặc chế độ "any": cây M1 nào trong 4 cây đầu đủ điều kiện trước):
   hướng = dấu của (giá đóng cây M1 đó - giá mở nến M5), cao hơn là MUA, thấp hơn là BÁN.
   Lọc volume tuỳ chọn: volume cây M1 đó lớn hơn trung bình N cây M1 trước, hoặc lớn hơn cây liền trước.
2. Có hướng thì vào lệnh cùng hướng: SL / TP cố định (mặc định SL 3 giá = 300 pip, TP 1 giá = 100 pip), lot theo % rủi ro
   (mặc định 1% số dư nếu chạm SL), qua luật lỗ trong ngày của 🛡️ Bảo vệ tài khoản. Mỗi lúc 1 lệnh; số lệnh mỗi ngày không giới hạn
   (max_day = 0), lệnh của bot không tính vào giới hạn số lệnh / thua liên tiếp của lệnh bấm tay.
3. Chưa chạm SL / TP thì đóng lệnh cuối nến M5 (end_sec giây trước khi nến kết thúc).
Chế độ mode: off | paper (giả lập: ghi tín hiệu và kết quả giả định, KHÔNG đặt lệnh) | live (đặt lệnh thật).
Lệnh thật có magic BOT_MAGIC 14016 và ghi chú "XIKE bot M5". Làm lại theo yêu cầu: chạy THẬT ngay khi cài (mặc định mode "live").
"""
import json
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

BOT_MAGIC = 14016
MODES = ("off", "paper", "live")
ENTRY_OK = ("fixed", "any", "rsi")
VOL_OK = ("off", "ma", "prev")
WIN = 300                      # một nến M5 = 300 giây = 5 cây M1
LATE_SEC = 20                  # cây M1 đã đóng quá ngần này giây thì bỏ lượt (vd bật bot giữa nến)
FINAL_WAIT = 3                 # chờ thấy giá của phút kế tiếp (cây M1 đã chốt) tối đa ngần này giây rồi mới xét
STALE_SEC = 120                # không có giá mới quá ngần này giây (thị trường nghỉ): bot đứng yên
VN = timezone(timedelta(hours=7))


def default_config():
    return {
        "mode": "paper",          # off | paper (giả lập) | live (đặt lệnh thật) — luật RSI: bạn chọn chạy giả lập trước
        "entry": "rsi",           # rsi: RSI M1 cắt mức rsi_lv; fixed: sau cây M1 thứ entry_k so giá mở M5; any: cây M1 nào (1-4) đủ trước
        "entry_k": 2,
        "rsi_n": 14,              # chu kỳ RSI (số cây M1)
        "rsi_lv": 50.0,           # RSI cắt lên trên mức này thì MUA, cắt xuống dưới thì BÁN
        "vol_mode": "off",        # off | ma (volume cao hơn trung bình vol_ma cây trước) | prev (cao hơn cây liền trước)
        "vol_ma": 20,
        "min_move": 0.0,          # giá đóng cây M1 phải cách giá mở nến M5 ít nhất chừng này giá (0 = chỉ cần khác nhau)
        "sl_pts": 3.0,            # SL cách giá vào (giá): 3 giá = 300 pip (1 pip = 0.01)
        "tp_pts": 1.0,            # TP cách giá vào (giá): 1 giá = 100 pip
        "risk_pct": 1.0,          # % số dư mất nếu chạm SL (không vượt mức rủi ro mỗi lệnh của Bảo vệ tài khoản)
        "max_day": 0,             # tối đa số lệnh THẬT mỗi ngày (giờ VN); 0 = không giới hạn
        "exit_end": True,         # chưa chạm SL / TP thì đóng lệnh cuối nến M5
        "end_sec": 5,             # đóng trước khi nến M5 kết thúc ngần này giây
        "max_spread": 0.6,        # bỏ qua khi spread (giá) lớn hơn mức này (0 = tắt)
        "news_stop": True,        # đứng ngoài khi có tin mạnh (cùng quy tắc 🤖 Bot XIKE)
    }


def vn_day(ts):
    return datetime.fromtimestamp(ts, VN).strftime("%Y-%m-%d")


def _f2(x):
    return format(x, ".2f")


def _sg(x):
    return ("+" if x > 0 else "") + _f2(x)


def sign(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def vol_check(mode, ma_n, prev_vols, v):
    """Lọc volume cho cây M1 vừa đóng (volume = tick_volume của MT5). prev_vols: volume các cây M1 ngay trước nó (cũ → mới).
    Trả (đạt, chữ giải thích)."""
    if mode == "off":
        return True, ""
    if mode == "prev":
        if not prev_vols:
            return False, "chưa có cây M1 trước để so volume"
        ref = prev_vols[-1]
        return v > ref, "volume " + format(v, "g") + (" > " if v > ref else " ≤ ") + "cây trước " + format(ref, "g")
    ref_list = prev_vols[-int(ma_n):]
    if len(ref_list) < 3:
        return False, "chưa đủ cây M1 để tính volume trung bình"
    ref = sum(ref_list) / len(ref_list)
    return v > ref, ("volume " + format(v, "g") + (" > " if v > ref else " ≤ ") + "trung bình " + str(len(ref_list))
                     + " cây " + format(ref, ".0f"))


def window_signal(open5, bar, prev_vols, c):
    """Hướng nến M5 lúc cây M1 `bar` = (t, o, h, l, c, v) vừa đóng. Trả (hướng 1 / -1 / 0, chênh giá, đạt volume, chữ volume)."""
    chg = bar[4] - open5
    side = sign(chg) if abs(chg) >= max(float(c.get("min_move") or 0), 1e-9) else 0
    ok, txt = vol_check(c.get("vol_mode", "off"), c.get("vol_ma", 20), prev_vols, bar[5])
    return side, chg, ok, txt


def rsi_list(closes, n):
    import canh_bao                                   # cùng cách tính RSI với app (Wilder / RMA)
    return canh_bao.rsi(closes, int(n))


def rsi_signal(r0, r1, lv):
    """RSI cây trước r0, cây vừa đóng r1: 1 cắt lên trên lv, -1 cắt xuống dưới lv, 0 không cắt (hoặc chưa đủ dữ liệu)."""
    if not (r0 == r0 and r1 == r1):
        return 0
    if r0 <= lv < r1:
        return 1
    if r0 >= lv > r1:
        return -1
    return 0


def simulate(bars, c, spread=0.0):
    """Chạy luật của bot trên các cây M1 đã đóng (cũ → mới, mỗi cây (t, o, h, l, c, v)) để kiểm tra nhanh.
    Chỉ xét nến M5 đủ 5 cây M1; luôn đóng lệnh cuối nến M5. Giá cây M1 của MT5 là giá Bán (bid): mua vào ở bid + spread,
    bán vào ở bid, thoát theo chiều ngược lại. Một cây M1 chạm cả SL lẫn TP thì tính là chạm SL trước (cách tính thận trọng).
    Trả thống kê, đơn vị là giá (1 giá = 100 pip)."""
    idx = {b[0]: i for i, b in enumerate(bars)}
    sl, tp = float(c["sl_pts"]), float(c["tp_pts"])
    use_rsi = c.get("entry") == "rsi"
    ks = [0, 1, 2, 3, 4] if use_rsi else [int(c["entry_k"])] if c.get("entry", "fixed") == "fixed" else [1, 2, 3, 4]
    rs = rsi_list([b[4] for b in bars], c.get("rsi_n", 14)) if use_rsi else None
    lv = float(c.get("rsi_lv", 50))
    out = {"windows": 0, "signals": 0, "wins": 0, "dir_ok": 0, "net": 0.0, "by": {}, "spread": round(spread, 2),
           "days": round((bars[-1][0] - bars[0][0]) / 86400, 1) if len(bars) > 1 else 0}
    for t0 in sorted({b[0] // WIN * WIN for b in bars}):
        ids = [idx.get(t0 + j * 60) for j in range(5)]
        if any(i is None for i in ids):
            continue
        out["windows"] += 1
        w = [bars[i] for i in ids]
        open5 = w[0][1]
        for k in ks:
            ik = ids[k - 1] if k else idx.get(t0 - 60)   # k = 0: cây M1 cuối của nến M5 trước vừa đóng lúc nến này mở
            if ik is None or ik < 1:
                continue
            if use_rsi:
                side = rsi_signal(rs[ik - 1], rs[ik], lv)
                vok, _ = vol_check(c.get("vol_mode", "off"), c.get("vol_ma", 20), [b[5] for b in bars[max(0, ik - 200):ik]], bars[ik][5])
            else:
                side, chg, vok, _ = window_signal(open5, bars[ik], [b[5] for b in bars[max(0, ik - 200):ik]], c)
            if side == 0 or not vok:
                continue
            buy = side > 0
            px_in = bars[ik][4] + spread if buy else bars[ik][4]
            slp = px_in - sl if buy else px_in + sl
            tpp = px_in + tp if buy else px_in - tp
            px_out, why = None, "time"
            for b in w[k:]:
                hit_sl = b[3] <= slp if buy else b[2] + spread >= slp
                hit_tp = b[2] >= tpp if buy else b[3] + spread <= tpp
                if hit_sl:
                    px_out, why = slp, "sl"
                    break
                if hit_tp:
                    px_out, why = tpp, "tp"
                    break
            if px_out is None:
                px_out = w[-1][4] if buy else w[-1][4] + spread
            net = (px_out - px_in) if buy else (px_in - px_out)
            out["signals"] += 1
            out["wins"] += 1 if net > 0 else 0
            out["net"] += net
            # luật RSI: giá cuối nến M5 đi đúng hướng so với lúc vào; luật cũ: hướng nến M5 đúng
            out["dir_ok"] += 1 if sign(w[-1][4] - (bars[ik][4] if use_rsi else open5)) == side else 0
            g = out["by"].setdefault(why, {"n": 0, "net": 0.0})
            g["n"] += 1
            g["net"] += net
            break                                     # mỗi nến M5 tối đa một lệnh
    out["net"] = round(out["net"], 2)
    for g in out["by"].values():
        g["net"] = round(g["net"], 2)
    return out


def new_pstat():
    return {"n": 0, "w": 0, "net": 0.0, "by": {}, "day": {"d": "", "n": 0, "w": 0, "net": 0.0}, "last": []}


class XikeBotM5:
    def __init__(self, mt5, lock, symbols, folder, alerts=None, guard=None, opener=None, closer=None):
        self.mt5, self.lock, self.symbols = mt5, lock, list(symbols)
        self.alerts, self.guard, self.opener, self.closer = alerts, guard, opener, closer
        self.path = os.path.join(folder, "bot_m5.json")
        self.cfg_lock = threading.Lock()
        self.cfg = default_config()
        self.log = []                # [{t, kind: in / out / skip / err / info, text}] mới nhất ở cuối
        self.days = {}               # ngày VN -> số lệnh thật đã mở
        self.why = {}                # ticket (chữ) -> lý do vào lệnh
        self.t0s = {}                # ticket (chữ) -> giờ mở nến M5 lúc vào lệnh (giờ server), để đóng đúng cuối nến
        self.paper = None            # lệnh giả lập đang mở
        self.pstat = new_pstat()     # thống kê giả lập
        self.last = None             # quyết định ở cây M1 gần nhất
        self.bt = None               # kết quả kiểm tra nhanh gần nhất
        self.busy = ""
        self.last_error = ""
        self.feed = ""               # "" chưa biết | ok | stale (không có giá mới / thị trường nghỉ) | mt5 (MT5 chưa sẵn sàng)
        self.win_t0, self.done, self.traded = 0, set(), False
        self._tk_s, self._tk_w = 0.0, 0.0      # giá mới nhất: giờ server và giờ máy lúc nhận
        self._st, self._st_at = None, 0        # thống kê lệnh thật (lưu tạm 60 giây)
        self._cl_try = {}                      # ticket -> (lần thử đóng gần nhất, số lần)
        self._err_at = {}                      # chữ lỗi -> lần ghi gần nhất (khỏi ghi lặp mỗi giây)
        self._once_at = {}                     # khoá -> lần ghi nhật ký / báo điện thoại gần nhất (khỏi báo lặp mỗi nến)
        self._off_v, self._off_at = None, 0    # độ lệch giờ server MT5 so với UTC (giây), đo lại mỗi 60 giây
        self._mig3 = False                     # vừa chuyển tệp cài đặt cũ sang luật RSI M1 (báo một lần lúc chạy)
        self._load()

    # ----- lưu trữ -----
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        try:
            self.cfg = self._merge(default_config(), dict(d.get("cfg") or {}))
        except (TypeError, ValueError):
            c = default_config()                      # file cài đặt hỏng / sửa tay sai: về mặc định nhưng để TẮT cho an toàn
            c["mode"] = "off"
            self.cfg = c
        if int(d.get("ver") or 1) < 2 and self.cfg.get("risk_pct") == 5.0:
            self.cfg["risk_pct"] = 1.0                # bạn đổi từ 5% sang 1% mỗi lệnh: tệp cài đặt cũ chuyển một lần
        if int(d.get("ver") or 1) < 3:                # bạn đổi sang vào lệnh theo RSI M1 và chạy giả lập trước: chuyển một lần
            self.cfg["entry"] = "rsi"
            if self.cfg.get("mode") == "live":
                self.cfg["mode"] = "paper"
            self._mig3 = True
        self.log = list(d.get("log") or [])[-40:]
        self.days = dict(d.get("days") or {})
        self.why = dict(list((d.get("why") or {}).items())[-100:])
        self.t0s = dict(list((d.get("t0s") or {}).items())[-100:])
        ps = d.get("pstat")
        if isinstance(ps, dict):
            base = new_pstat()
            base.update({k: ps[k] for k in base if k in ps})
            self.pstat = base
        pp = d.get("paper")
        if isinstance(pp, dict) and {"side", "pin", "sl", "tp", "t0"} <= set(pp) and time.time() - float(pp.get("t") or 0) < 600:
            self.paper = pp                           # lệnh giả lập còn dở lúc VPS khởi động lại: chỉ giữ nếu mới mở dưới 10 phút

    def _save(self):
        tmp = self.path + ".tmp"
        with self.cfg_lock:
            d = {"ver": 3, "cfg": dict(self.cfg), "log": self.log[-40:], "days": dict(list(self.days.items())[-10:]),
                 "why": dict(list(self.why.items())[-100:]), "t0s": dict(list(self.t0s.items())[-100:]),
                 "pstat": self.pstat, "paper": self.paper}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _note(self, kind, text, push=None, prio=3, sig=None):
        """Ghi nhật ký bot; push = tiêu đề thông báo (None: không báo về điện thoại); sig = mã: gửi kèm bảng tín hiệu."""
        self.log.append({"t": int(time.time()), "kind": kind, "text": text})
        self._st_at = 0
        self.log = self.log[-40:]
        if kind == "err":
            self.last_error = text
        try:
            self._save()
        except OSError:
            pass
        if push and self.alerts:                      # gửi thông báo ở luồng riêng: mạng chậm không làm chậm vòng lặp đóng lệnh
            threading.Thread(target=self._push, args=(push, text, prio, sig), daemon=True).start()

    def _push(self, title, text, prio, sig=None):
        try:
            if sig and getattr(self.alerts, "_sig_block", None):
                text += self.alerts._sig_block(sig)
            self.alerts.push(title, text, prio, "robot")
        except Exception:
            pass

    def _once(self, key, sec):
        """True nếu khoá này chưa được báo trong `sec` giây qua (và ghi nhận luôn lần này)."""
        now = time.time()
        if now - self._once_at.get(key, 0) < sec:
            return False
        self._once_at[key] = now
        if len(self._once_at) > 60:
            self._once_at = dict(list(self._once_at.items())[-20:])
        return True

    def _err_once(self, text):
        """Lỗi lặp từng giây chỉ ghi một lần mỗi 60 giây."""
        if self._once("err:" + text, 60):
            self._note("err", text)

    def _srv_off(self):
        """Độ lệch giờ server MT5 so với UTC (giây) do canh_bao đo từ tick; None nếu chưa đo được."""
        now = time.time()
        if now - self._off_at > 60:
            self._off_at = now
            try:
                if self.alerts is not None and getattr(self.alerts, "offset", None):
                    with self.lock:
                        v = self.alerts.offset()
                    self._off_v = None if v is None else int(v)
            except Exception:
                pass
        return self._off_v

    def _say(self, k, chg, side, text):
        self.last = {"t": int(time.time()), "k": k, "chg": round(chg, 2), "side": side, "text": text}

    # ----- cổng /bot_m5 -----
    def public(self):
        with self.cfg_lock:
            out = {"ok": True, "cfg": dict(self.cfg)}
        today = vn_day(time.time())
        pp = self.paper
        out.update({
            "today": self.days.get(today, 0), "log": self.log[-15:], "busy": self.busy, "last_error": self.last_error,
            "positions": self._positions_safe(), "magic": BOT_MAGIC, "guard_risk": self._guard_risk(),
            "last": self.last, "feed": self.feed, "stats": self.stats(), "bt": self.bt,
            "paper_open": ({"side": pp["side"], "pin": pp["pin"], "sl": pp["sl"], "tp": pp["tp"], "t": pp.get("t")} if pp else None),
            "paper": self._paper_public(),
        })
        return out

    def _paper_public(self):
        ps = self.pstat
        day = ps.get("day") or {}
        today = vn_day(time.time())
        return {"n": ps["n"], "w": ps["w"], "net": round(ps["net"], 2), "by": ps["by"], "last": ps["last"][-5:],
                "today": ({"n": day["n"], "w": day["w"], "net": round(day["net"], 2)} if day.get("d") == today else {"n": 0, "w": 0, "net": 0.0})}

    def stats(self):
        """Thống kê lệnh THẬT của bot đã đóng (lịch sử MT5): tuần này (từ 00:00 thứ Hai giờ VN) và 30 ngày. Lưu tạm 60 giây."""
        now = int(time.time())
        if self._st is not None and now - self._st_at < 60:
            return self._st
        try:
            import bao_cao
            off = 0
            if self.alerts is not None and getattr(self.alerts, "offset", None):
                with self.lock:
                    off = int(self.alerts.offset() or 0)
            tr, _ = bao_cao.fetch(self.mt5, self.lock, now - 30 * 86400, now + 60, off)
            ws = bao_cao.week_start(now)
            self._st = {"week": bao_cao.bot_stats([t for t in tr if t["tout"] >= ws], BOT_MAGIC),
                        "d30": bao_cao.bot_stats(tr, BOT_MAGIC)}
        except Exception as e:
            self._st = {"error": str(e)[:160]}
        self._st_at = now
        return self._st

    def _merge(self, c, body):
        """Gộp các ô trong body vào bản cài đặt c, có kiểm tra giá trị (sai thì ValueError / TypeError)."""
        if "mode" in body:
            if body["mode"] not in MODES:
                raise ValueError("Chế độ phải là tắt / giả lập / thật")
            c["mode"] = body["mode"]
        if body.get("entry") in ENTRY_OK:
            c["entry"] = body["entry"]
        if "entry_k" in body:
            k = int(body["entry_k"])
            if not 1 <= k <= 4:
                raise ValueError("Cây M1 vào lệnh phải từ 1 đến 4")
            c["entry_k"] = k
        if "rsi_n" in body:
            n = int(body["rsi_n"])
            if not 2 <= n <= 50:
                raise ValueError("Chu kỳ RSI phải từ 2 đến 50 cây M1")
            c["rsi_n"] = n
        if "rsi_lv" in body:
            v = float(body["rsi_lv"])
            if not 10 <= v <= 90:
                raise ValueError("Mức RSI cắt phải từ 10 đến 90")
            c["rsi_lv"] = v
        if body.get("vol_mode") in VOL_OK:
            c["vol_mode"] = body["vol_mode"]
        if "vol_ma" in body:
            n = int(body["vol_ma"])
            if not 3 <= n <= 100:
                raise ValueError("Số cây M1 tính volume trung bình phải từ 3 đến 100")
            c["vol_ma"] = n
        if "min_move" in body:
            v = float(body["min_move"] or 0)
            if not 0 <= v <= 50:
                raise ValueError("Biên độ tối thiểu phải trong khoảng 0 – 50 giá")
            c["min_move"] = v
        for k in ("sl_pts", "tp_pts"):
            if k in body:
                v = float(body[k])
                if not 0.2 <= v <= 500:
                    raise ValueError("SL / TP phải trong khoảng 0,2 – 500 giá")
                c[k] = v
        if "risk_pct" in body:
            r = float(body["risk_pct"])
            if not 0.1 <= r <= 10:
                raise ValueError("Rủi ro mỗi lệnh phải trong khoảng 0,1% – 10%")
            c["risk_pct"] = r
        if "max_day" in body:
            c["max_day"] = max(0, min(500, int(body["max_day"] or 0)))        # 0 = không giới hạn
        if "max_spread" in body:
            v = float(body["max_spread"] or 0)
            if not 0 <= v <= 20:
                raise ValueError("Spread tối đa phải trong khoảng 0 – 20 giá (0 = tắt)")
            c["max_spread"] = v
        if "end_sec" in body:
            c["end_sec"] = max(1, min(30, int(body["end_sec"])))
        for k in ("exit_end", "news_stop"):
            if k in body:
                c[k] = bool(body[k])
        return c

    def update(self, body):
        if isinstance(body.get("test"), dict):        # chạy thử luật trên nến M1 gần đây: không lưu, không đặt lệnh
            return self._test(body["test"])
        with self.cfg_lock:
            c = dict(self.cfg)
        old = c["mode"]
        c = self._merge(c, body)
        with self.cfg_lock:
            self.cfg = c
        if c["mode"] != "paper" and self.paper:
            self.paper = None                         # đổi khỏi giả lập: bỏ lệnh giả lập đang mở
        if body.get("stop"):                          # 🛑 tắt bot và đóng mọi lệnh thật của bot
            with self.cfg_lock:
                self.cfg["mode"] = "off"
            self.paper = None
            n, errs = 0, []
            for p in self._positions():
                ok, msg = self.closer(p.ticket, "XIKE M5 bot dung") if self.closer else (False, "chưa nối hàm đóng lệnh")
                if ok:
                    n += 1
                else:
                    errs.append("#" + str(p.ticket) + ": " + msg)
            self._note("out", "Đã tắt bot nến 5 phút" + (" và đóng " + str(n) + " lệnh của bot" if n else "")
                       + ("; chưa đóng được " + "; ".join(errs) if errs else "") + ".",
                       push="XIKE 🤖 Bot M5 đã tắt", prio=4)
        else:
            self._note("info", "Đã lưu cài đặt bot nến 5 phút: " + {"off": "TẮT", "paper": "GIẢ LẬP", "live": "BẬT THẬT"}[c["mode"]]
                       + (self._cfg_text() if c["mode"] != "off" or old != "off" else "") + ".")
        self._st_at = 0
        return self.public()

    def _test(self, over):
        """Kiểm tra nhanh: các ô trong `over` ghi đè cài đặt hiện tại (trừ chế độ) chỉ để chạy thử, không lưu."""
        with self.cfg_lock:
            c = dict(self.cfg)
        c = self._merge(c, {k: v for k, v in over.items() if k != "mode"})
        try:
            self.bt = self.backtest(c)
        except ValueError as e:
            self.bt = {"error": str(e), "at": int(time.time())}
        return self.public()

    def _cfg_text(self):
        c = self.cfg
        return (" · " + ("vào khi RSI M1(" + str(c["rsi_n"]) + ") cắt " + format(c["rsi_lv"], "g") + " (mỗi nến M5 tối đa 1 lệnh)" if c["entry"] == "rsi"
                         else "vào sau cây M1 thứ " + str(c["entry_k"]) if c["entry"] == "fixed" else "vào ở cây M1 nào (1-4) đủ điều kiện trước")
                + {"off": "", "ma": " · volume cao hơn trung bình " + str(c["vol_ma"]) + " cây", "prev": " · volume cao hơn cây trước"}[c["vol_mode"]]
                + (" · biên độ tối thiểu " + format(c["min_move"], "g") + " giá" if c["min_move"] and c["entry"] != "rsi" else "")
                + " · SL " + format(c["sl_pts"], "g") + " / TP " + format(c["tp_pts"], "g") + " giá"
                + " · rủi ro " + format(c["risk_pct"], "g") + "%/lệnh · " + ("tối đa " + str(c["max_day"]) + " lệnh/ngày" if c["max_day"] else "không giới hạn số lệnh")
                + (" · đóng cuối nến M5" if c["exit_end"] else " · không đóng cuối nến")
                + (" · spread tối đa " + format(c["max_spread"], "g") if c["max_spread"] else ""))

    def backup(self):
        with self.cfg_lock:
            return dict(self.cfg)

    def restore(self, cfg):
        if isinstance(cfg, dict):
            self.update({k: v for k, v in cfg.items() if k in default_config()})

    def why_of(self, ticket):
        return self.why.get(str(ticket), "")

    def backtest(self, c=None):
        """Kiểm tra nhanh luật (cài đặt hiện tại hoặc `c`) trên các cây M1 gần đây của MT5 (tối đa ~10 ngày giao dịch)."""
        if c is None:
            with self.cfg_lock:
                c = dict(self.cfg)
        if not self.symbols:
            raise ValueError("VPS chưa có mã giao dịch")
        sym = self.symbols[0]
        bars = self._m1(sym, 14000)
        if len(bars) < 300:
            raise ValueError("MT5 chưa có đủ dữ liệu M1 để kiểm tra (cần ít nhất 300 cây)")
        m = self.mt5
        with self.lock:
            tk = m.symbol_info_tick(sym)
        spread = max(0.0, float(tk.ask - tk.bid)) if tk is not None and tk.bid and tk.ask else 0.25
        res = simulate(bars[:-1], c, spread)                 # bỏ cây M1 đang chạy
        res["at"] = int(time.time())
        res["cfg"] = {k: c[k] for k in ("entry", "entry_k", "rsi_n", "rsi_lv", "vol_mode", "vol_ma", "min_move", "sl_pts", "tp_pts")}
        return res

    # ----- vòng lặp -----
    def start(self):
        if not os.path.exists(self.path) and self.cfg["mode"] == "live":     # lần đầu cài: báo bot đang chạy thật
            self._note("info", "Bot nến 5 phút đã BẬT, đặt lệnh thật" + self._cfg_text() + ". Tắt trong app: Cài đặt → Cảnh báo → 🤖 Bot 5 phút.",
                       push="XIKE 🤖 Bot M5 đang chạy THẬT", prio=4)
        elif self._mig3 or not os.path.exists(self.path):
            self._mig3 = False
            self._note("info", "Bot nến 5 phút đổi sang luật RSI M1: " + {"off": "đang TẮT", "paper": "đang chạy GIẢ LẬP (không đặt lệnh thật)",
                                                                              "live": "đang chạy THẬT"}[self.cfg["mode"]] + self._cfg_text()
                       + ". Xem kết quả giả lập trong app: Cài đặt → Cảnh báo → 🤖 Bot 5 phút; muốn chạy thật thì chọn Bật thật rồi Lưu.",
                       push="XIKE 🤖 Bot M5: luật RSI M1, chạy giả lập", prio=3)
        threading.Thread(target=self._loop, name="xike-bot-m5", daemon=True).start()

    def _loop(self):
        while True:
            try:
                self._tick()
            except Exception as e:                    # không để bot chết vì một lỗi lẻ
                self.busy = ""
                self._err_once("Bot nến 5 phút gặp lỗi: " + str(e)[:200])
            time.sleep(1)

    def _guard_risk(self):
        g = self.guard
        try:
            if g is not None and g.cfg.get("on"):
                return float(g.cfg.get("risk_pct") or 0) or None
        except Exception:
            pass
        return None

    def _positions(self, sym=None):
        m = self.mt5
        with self.lock:
            ps = m.positions_get() or ()
        return [p for p in ps if getattr(p, "magic", 0) == BOT_MAGIC and (sym is None or p.symbol == sym)]

    def _positions_safe(self):
        try:
            m = self.mt5
            return [{"ticket": p.ticket, "type": "BUY" if p.type == m.POSITION_TYPE_BUY else "SELL", "volume": p.volume,
                     "price_open": p.price_open, "sl": p.sl, "tp": p.tp, "profit": p.profit} for p in self._positions()]
        except Exception:
            return []

    def _ready(self):
        m = self.mt5
        with self.lock:
            a, t = m.account_info(), m.terminal_info()
        return bool(a and a.login and t and t.connected)

    def _m1(self, sym, n):
        m = self.mt5
        with self.lock:
            m.symbol_select(sym, True)
            rates = m.copy_rates_from_pos(sym, m.TIMEFRAME_M1, 0, n)
        if rates is None:
            return []
        return [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["tick_volume"]))
                for r in rates]

    def _m1_final(self, sym, t_next):
        """Cây M1 đã chốt khi MT5 đã có cây M1 của phút kế tiếp (nghĩa là đã có tick của phút đó)."""
        return any(b[0] >= t_next for b in self._m1(sym, 3))

    def _tick(self):
        with self.cfg_lock:
            c = dict(self.cfg)
        if not self.symbols or not self._ready():
            self.feed = "mt5"
            return
        sym, m = self.symbols[0], self.mt5
        with self.lock:
            m.symbol_select(sym, True)
            tk = m.symbol_info_tick(sym)
        if tk is None or not (tk.bid and tk.ask):
            self.feed = "stale"
            return
        tms = float(getattr(tk, "time_msc", 0) or tk.time * 1000) / 1000.0
        if tms != self._tk_s:                         # giá mới: lấy giờ server làm mốc, giữa hai giá thì chạy theo giờ máy
            self._tk_s, self._tk_w = tms, time.time()
        now_s = self._tk_s + (time.time() - self._tk_w)
        off = self._srv_off()
        if time.time() - self._tk_w > STALE_SEC or (off is not None and abs(time.time() + off - now_s) > STALE_SEC):
            self.feed = "stale"                       # không có giá mới (thị trường nghỉ / mất kết nối) hoặc giá cũ so với giờ server
            return
        self.feed = "ok"
        self._exit_live(c, sym, now_s)                # lệnh thật còn mở luôn được đóng đúng cuối nến, kể cả khi vừa tắt bot
        self._exit_paper(c, tk, now_s)
        if c["mode"] == "off":
            return
        t0 = int(now_s // WIN) * WIN
        el = now_s - t0
        if t0 != self.win_t0:                         # sang nến M5 mới
            self.win_t0, self.done, self.traded = t0, set(), False
        for k in ([0, 1, 2, 3, 4] if c["entry"] == "rsi" else [c["entry_k"]] if c["entry"] == "fixed" else [1, 2, 3, 4]):
            if self.traded:
                break
            if k in self.done or el < k * 60 + 0.5 or el > k * 60 + LATE_SEC:
                continue
            if el < k * 60 + FINAL_WAIT and not self._m1_final(sym, t0 + k * 60):
                continue                              # chưa thấy giá của phút kế tiếp: cây M1 này chưa chốt, chờ giây sau
            self.done.add(k)
            self._eval(c, sym, tk, t0, k)

    # ----- xét cây M1 vừa đóng -----
    def _eval(self, c, sym, tk, t0, k):
        if c["entry"] == "rsi":
            return self._eval_rsi(c, sym, tk, t0, k)
        bars = self._m1(sym, int(c["vol_ma"]) + 15)
        byt = {b[0]: b for b in bars}
        bk = byt.get(t0 + (k - 1) * 60)
        if bk is None:
            self._say(k, 0, 0, "chưa có cây M1 thứ " + str(k) + " (không có giá trong phút đó)")
            return
        first = byt.get(t0) or next((b for b in bars if b[0] >= t0), None)
        if first is None:
            return
        prev_vols = [b[5] for b in bars if b[0] < bk[0]]
        side, chg, vok, vtxt = window_signal(first[1], bk, prev_vols, c)
        head = "cây M1 #" + str(k) + " " + _sg(chg) + " so với giá mở nến M5"
        if side == 0:
            self._say(k, chg, 0, head + ": chưa đủ biên độ, không có hướng")
            return
        word = "MUA" if side > 0 else "BÁN"
        if not vok:
            self._say(k, chg, side, head + " → " + word + ", bỏ qua vì " + vtxt)
            return
        name = head + (" · " + vtxt if vtxt else "")
        self._go(c, sym, tk, side, k, chg, name, t0, head, word)

    def _eval_rsi(self, c, sym, tk, t0, k):
        """Luật RSI: cây M1 vừa đóng (k = 0: cây cuối của nến M5 trước) làm RSI M1 cắt mức rsi_lv thì vào lệnh."""
        bars = self._m1(sym, max(300, int(c["vol_ma"]) + 15))
        tk_t = t0 + (k - 1) * 60
        closed = [b for b in bars if b[0] <= tk_t]
        if not closed or closed[-1][0] != tk_t:
            self._say(k, 0, 0, "chưa có cây M1 lúc " + time.strftime("%H:%M", time.gmtime(tk_t)) + " (không có giá trong phút đó)")
            return
        n, lv = int(c["rsi_n"]), float(c["rsi_lv"])
        if len(closed) < n + 20:
            self._say(k, 0, 0, "chưa đủ cây M1 để tính RSI")
            return
        rs = rsi_list([b[4] for b in closed], n)
        r0, r1 = rs[-2], rs[-1]
        side = rsi_signal(r0, r1, lv)
        head = "RSI M1(" + str(n) + ") " + format(r0, ".1f") + " → " + format(r1, ".1f")
        if side == 0:
            self._say(k, r1 - r0, 0, head + ": chưa cắt " + format(lv, "g"))
            return
        word = "MUA" if side > 0 else "BÁN"
        head += (" cắt lên " if side > 0 else " cắt xuống ") + format(lv, "g")
        vok, vtxt = vol_check(c.get("vol_mode", "off"), c.get("vol_ma", 20), [b[5] for b in closed[:-1]], closed[-1][5])
        if not vok:
            self._say(k, r1 - r0, side, head + " → " + word + ", bỏ qua vì " + vtxt)
            return
        self._go(c, sym, tk, side, k, r1 - r0, head + (" · " + vtxt if vtxt else ""), t0, head, word)

    def _go(self, c, sym, tk, side, k, chg, name, t0, head, word):
        """Có hướng: kiểm tra lệnh đang mở / số lệnh / spread / thị trường rồi vào lệnh thật hoặc giả lập."""
        live = c["mode"] == "live"
        sp = float(tk.ask - tk.bid)
        holding = self._positions(sym) if live else self.paper
        if holding:
            why = "bot đang có lệnh mở (mỗi lúc 1 lệnh)"
        elif live and c["max_day"] and self.days.get(vn_day(time.time()), 0) >= c["max_day"]:
            why = "đã đủ " + str(c["max_day"]) + " lệnh hôm nay"
        elif c["max_spread"] and sp > c["max_spread"]:
            why = "spread " + _f2(sp) + " giá lớn hơn mức " + format(c["max_spread"], "g")
        else:
            why = self._market_block(c, time.time())
        if why:
            self._say(k, chg, side, head + " → " + word + ", bỏ qua vì " + why)
            if live and why.startswith("đã đủ") and self._once("maxday:" + vn_day(time.time()), 86400):
                self._note("skip", head + " → " + word + ": bỏ qua vì " + why + ".")
            return
        if live:
            self._enter_live(c, sym, tk, side, k, chg, name, t0)
        else:
            self._enter_paper(c, sym, tk, side, k, name, t0)

    def _market_block(self, c, now):
        """Lý do đứng ngoài vì thị trường (nghỉ hoặc sắp nghỉ, có tin mạnh), rỗng nếu được vào."""
        try:
            import canh_bao as cb
            if not (cb.gold_open(now) and cb.gold_open(now + 150)):
                return "thị trường vàng đang nghỉ hoặc sắp nghỉ"
        except Exception:
            pass
        if c.get("news_stop") and self.alerts is not None:
            try:
                ev = self.alerts._news_hard(now)
            except Exception:
                ev = None
            if ev:
                return "có tin mạnh sắp ra / vừa ra"
        return ""

    # ----- lệnh thật -----
    def _enter_live(self, c, sym, tk, side, k, chg, name, t0):
        m = self.mt5
        buy = side > 0
        word = "MUA" if buy else "BÁN"
        with self.lock:
            info = m.symbol_info(sym)
            a = m.account_info()
        if info is None or a is None:
            self._note("err", name + ": chưa vào lệnh vì MT5 không trả thông tin mã / tài khoản.", push="XIKE 🤖 Bot M5 chưa vào lệnh")
            return
        price = tk.ask if buy else tk.bid
        dist = float(c["sl_pts"])
        sl = round(price - dist if buy else price + dist, info.digits)
        tp = round(price + c["tp_pts"] if buy else price - c["tp_pts"], info.digits)
        risk = c["risk_pct"]
        gr = self._guard_risk()
        if gr:
            risk = min(risk, gr)
        tv = getattr(info, "trade_tick_value_loss", 0) or info.trade_tick_value
        ts = info.trade_tick_size or info.point
        per_lot = dist / ts * tv if ts and tv else 0
        if not (per_lot > 0):
            self._note("err", name + ": chưa vào lệnh vì không tính được giá trị mỗi lot.")
            return
        if not (a.balance > 0):
            self._note("err", name + ": chưa vào lệnh vì số dư tài khoản không dương.")
            return
        money = a.balance * risk / 100
        g = self.guard
        if g is not None and g.cfg.get("on"):             # 🛡️ lỗ ngày: bot đánh nhỏ lại cho vừa phần rủi ro còn lại hôm nay
            try:
                with self.lock:
                    gs = g.stats_locked()
            except Exception:
                gs = None
            if gs:
                if gs.get("lock") == "day" or gs.get("day_hit"):
                    self._say(k, chg, side, "bỏ qua: hôm nay đã chạm giới hạn lỗ ngày, bot nghỉ tới ngày giao dịch sau")
                    if self._once("dayloss:" + vn_day(time.time()), 86400):
                        self._note("skip", "Bot nghỉ: " + (g._why(dict(gs, lock="day")) if gs.get("day_hit") else "đã chạm giới hạn lỗ trong ngày."),
                                   push="XIKE 🤖 Bot M5 nghỉ hôm nay", prio=4)
                    return
                room = gs.get("room")
                if room is not None and room * 0.98 < money:
                    money = max(0.0, room * 0.98)
        step = info.volume_step or 0.01
        vol = math.floor(money / per_lot / step + 1e-9) * step
        vol = round(min(vol, info.volume_max), 8)
        if vol < info.volume_min - 1e-9 and money < a.balance * risk / 100 - 1e-6:
            self._say(k, chg, side, "bỏ qua: hôm nay chỉ còn được rủi ro ~" + _f2(money) + " " + str(a.currency)
                      + ", chưa đủ cho lot nhỏ nhất (luật lỗ ngày của 🛡️ Bảo vệ tài khoản)")
            if self._once("room:" + vn_day(time.time()), 86400):
                self._note("skip", "Bot tạm nghỉ: hôm nay chỉ còn được rủi ro ~" + _f2(money) + " " + str(a.currency)
                           + " trước khi chạm giới hạn lỗ ngày, chưa đủ cho lot nhỏ nhất " + format(info.volume_min, "g")
                           + ". Lệnh đang mở chạm TP thì bot vào lại.", push="XIKE 🤖 Bot M5 tạm nghỉ", prio=4)
            return
        if vol < info.volume_min - 1e-9:
            need = info.volume_min * per_lot / a.balance * 100
            self._say(k, chg, side, "bỏ qua: lot nhỏ nhất " + format(info.volume_min, "g") + " đã rủi ro " + format(need, ".1f") + "% số dư")
            if self._once("lot", 3600):
                self._note("skip", name + " → " + word + ": bỏ qua vì lot nhỏ nhất " + format(info.volume_min, "g") + " đã rủi ro "
                           + format(need, ".1f") + "% số dư (> " + format(risk, "g") + "%). SL cách " + _f2(dist) + " giá. Cần số dư từ ~"
                           + _f2(info.volume_min * per_lot / (risk / 100)) + " " + str(a.currency) + " thì " + format(risk, "g") + "% mới đủ cho lot "
                           + format(info.volume_min, "g") + " (hoặc tăng rủi ro mỗi lệnh trong app).",
                           push="XIKE 🤖 Bot M5 chưa vào được lệnh" if self._once("lotpush:" + vn_day(time.time()), 86400) else None, prio=4)
            return
        self.busy = "đang đặt lệnh " + word
        try:
            ok, msg, ticket = (self.opener(sym, buy, vol, sl, tp, "XIKE bot M5", magic=BOT_MAGIC)
                               if self.opener else (False, "chưa nối hàm đặt lệnh", 0))
        finally:
            self.busy = ""
        if not ok:
            self._say(k, chg, side, "sàn / Bảo vệ tài khoản chưa cho vào lệnh: " + msg)
            if self._once("fail:" + re.sub(r"[\d.,]+", "#", msg), 1800):   # cùng một lý do (bỏ qua số) chỉ báo lại sau 30 phút
                self._note("err", name + ": sàn / Bảo vệ tài khoản chưa cho vào lệnh: " + msg, push="XIKE 🤖 Bot M5 chưa vào lệnh", prio=4)
            return
        self.traded = True
        today = vn_day(time.time())
        self.days[today] = self.days.get(today, 0) + 1
        self.last_error = ""
        self.why[str(ticket)] = name + " · cố định SL " + format(c["sl_pts"], "g") + " / TP " + format(c["tp_pts"], "g") + " giá"
        self.t0s[str(ticket)] = t0
        self._say(k, chg, side, "đã vào lệnh " + word)
        self._note("in", ("Vào MUA " if buy else "Vào BÁN ") + format(vol, "g") + " lot #" + str(ticket) + " giá ~" + _f2(price)
                   + " · SL " + _f2(sl) + " · TP " + _f2(tp) + " (rủi ro " + format(risk, "g") + "% ≈ " + _f2(vol * per_lot) + " "
                   + str(a.currency) + ") · vì " + name,
                   push="XIKE 🤖 Bot M5 vào " + ("MUA " if buy else "BÁN ") + format(vol, "g") + " lot", prio=3, sig=sym)

    def _exit_live(self, c, sym, now_s):
        """Lệnh thật của bot chưa chạm SL / TP thì đóng cuối nến M5 (end_sec giây trước khi nến kết thúc)."""
        if not c["exit_end"]:
            return
        for p in self._positions(sym):
            t0 = self.t0s.get(str(p.ticket))
            if t0 is None:
                t_in = int(getattr(p, "time", 0) or 0)
                if not t_in:
                    continue
                t0 = t_in // WIN * WIN
            if now_s < t0 + WIN - c["end_sec"]:
                continue
            at, n = self._cl_try.get(p.ticket, (0, 0))
            if time.time() - at < 5 or n >= 8:        # MT5 từ chối: thử lại sau 5 giây, tối đa 8 lần
                continue
            self._cl_try[p.ticket] = (time.time(), n + 1)
            ok, msg = self.closer(p.ticket, "XIKE M5 het nen") if self.closer else (False, "chưa nối hàm đóng lệnh")
            side = "Mua" if p.type == self.mt5.POSITION_TYPE_BUY else "Bán"
            self._note("out" if ok else "err",
                       ("Đóng" if ok else "Chưa đóng được") + " lệnh " + side + " " + format(p.volume, "g") + " lot #" + str(p.ticket)
                       + " vì hết nến M5 · " + msg + (" · lãi/lỗ " + _f2(p.profit) if ok else ""),
                       push=None if ok else "XIKE 🤖 Bot M5 chưa đóng được lệnh", prio=4)   # đóng được: cảnh báo vị thế đã báo kèm lãi / lỗ
        if len(self._cl_try) > 50:
            self._cl_try = dict(list(self._cl_try.items())[-20:])

    # ----- lệnh giả lập -----
    def _enter_paper(self, c, sym, tk, side, k, name, t0):
        buy = side > 0
        price = tk.ask if buy else tk.bid
        info = None
        try:
            with self.lock:
                info = self.mt5.symbol_info(sym)
        except Exception:
            pass
        dg = getattr(info, "digits", 2) or 2
        sl = round(price - c["sl_pts"] if buy else price + c["sl_pts"], dg)
        tp = round(price + c["tp_pts"] if buy else price - c["tp_pts"], dg)
        self.paper = {"side": side, "pin": price, "sl": sl, "tp": tp, "t0": t0, "k": k, "t": int(time.time()), "name": name}
        self.traded = True
        self._say(k, 0, side, "đã vào lệnh giả lập " + ("MUA" if buy else "BÁN"))
        self._note("in", "GIẢ LẬP · " + ("Vào MUA " if buy else "Vào BÁN ") + "giá ~" + _f2(price) + " · SL " + _f2(sl) + " · TP " + _f2(tp)
                   + " · vì " + name + " (không đặt lệnh thật)")

    def _exit_paper(self, c, tk, now_s):
        pp = self.paper
        if not pp:
            return
        buy = pp["side"] > 0
        px = tk.bid if buy else tk.ask                  # giá thoát: Mua thoát ở giá Bán, Bán thoát ở giá Mua
        why, out = "", px
        if (px <= pp["sl"]) if buy else (px >= pp["sl"]):
            why, out = "sl", pp["sl"]
        elif (px >= pp["tp"]) if buy else (px <= pp["tp"]):
            why, out = "tp", pp["tp"]
        elif c["exit_end"] and now_s >= pp["t0"] + WIN - c["end_sec"]:
            why = "time"
        elif not c["exit_end"] and now_s >= pp["t0"] + 3600:
            why = "time"                                # không đóng cuối nến: lệnh giả lập tối đa 1 giờ
        if not why:
            return
        pts = (out - pp["pin"]) if buy else (pp["pin"] - out)
        ps, now = self.pstat, time.time()
        today = vn_day(now)
        if ps["day"].get("d") != today:
            ps["day"] = {"d": today, "n": 0, "w": 0, "net": 0.0}
        for g in (ps, ps["day"]):
            g["n"] += 1
            g["w"] += 1 if pts > 0 else 0
            g["net"] = round(g["net"] + pts, 2)
        b = ps["by"].setdefault(why, {"n": 0, "net": 0.0})
        b["n"] += 1
        b["net"] = round(b["net"] + pts, 2)
        ps["last"] = (ps["last"] + [{"t": int(now), "side": pp["side"], "pin": round(pp["pin"], 2), "pout": round(out, 2),
                                     "pts": round(pts, 2), "exit": why}])[-20:]
        self.paper = None
        self._note("out", "GIẢ LẬP · Đóng lệnh " + ("MUA" if buy else "BÁN") + " " + {"sl": "chạm SL", "tp": "chạm TP", "time": "hết nến M5"}[why]
                   + " · giá vào " + _f2(pp["pin"]) + " → ra " + _f2(out) + " · " + _sg(pts) + " giá (" + _sg(pts * 100) + " pip)")
