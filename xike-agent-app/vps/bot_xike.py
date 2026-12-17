"""🤖 Bot giao dịch XIKE trên VPS: tự vào lệnh và tự thoát lệnh trên MT5 theo Kết quả XIKE.

Mỗi khi một nến của khung đã chọn đóng:
1. Tính Kết quả XIKE (canh_bao.verdict_dirs, giống hệt thẻ Kết quả trong app: luật hiện tại MACD, TRIX, Stoch RSI cùng chiều),
   có tin mạnh thì đứng ngoài. (Bot làm lại theo bản 10/12; luật Kết quả đã đổi ngày 11/12 nên bot dùng luật mới.)
2. Thoát lệnh: lệnh của bot đang mở mà Kết quả đổi sang hướng ngược lại thì đóng (tuỳ chọn close_flip).
3. Vào lệnh: Kết quả vừa đổi sang MUA MẠNH / BÁN MẠNH (strong_only) hoặc vừa đổi sang MUA / BÁN, rồi nhờ AI trên VPS
   phân tích theo bộ quy tắc XIKE (need_ai): AI cũng ra BUY / SELL cùng hướng mới vào.
   SL / TP theo quy tắc J của bảng (Gann Fan hoặc ATR), lot theo % rủi ro, qua luật Bảo vệ tài khoản như lệnh bấm tay.
Mỗi lúc bot chỉ giữ 1 lệnh; tối đa max_day lệnh mỗi ngày (giờ VN); không vào lệnh trong 60 phút trước khi thị trường
nghỉ cuối tuần. Lệnh của bot có magic BOT_MAGIC và ghi chú "XIKE bot".
SL / TP: cố định sl_pts / tp_pts giá (mặc định 20 / 20) hoặc theo quy tắc J của bảng (sl_mode "rule").
Khung bot cùng hướng với cả 2 khung lớn (vd M30 cùng H1 và H4, canh_bao.HTF2): TP = tp_htf giá (mặc định 50).
Theo dõi lệnh (ai_watch): đang giữ lệnh thì mỗi watch_sec giây (mặc định 300 = 5 phút) AI đọc số liệu MACD, Stoch RSI, EMA 34/80,
Kết quả trên nến đang chạy và vừa đóng; AI thấy tín hiệu đảo chiều thì bot đóng lệnh trước khi tới TP.
Hoà vốn (be_pts): lệnh của bot lời từ be_pts giá (mặc định 20) thì bot dời SL về đúng giá vào lệnh (0 = tắt).
"""
import json
import math
import os
import re
import threading
import time
from datetime import datetime, timedelta, timezone

import canh_bao as cb

BOT_MAGIC = 14015
AI_RETRY = (120, 300)          # Gemini quá tải lúc nến đóng: hỏi lại AI sau 2 phút, rồi sau 5 phút nữa (cùng nến)
TF_OK = ("M5", "M15", "M30", "H1")
RISK_OK = (0.25, 0.5, 1.0, 1.5, 2.0, 3.0)
VN = timezone(timedelta(hours=7))


def default_config():
    return {
        "on": False,                 # bật trong app: Cài đặt → Cảnh báo → 🤖 Bot giao dịch XIKE
        "tf": "M30",
        "risk_pct": 1.0,             # % số dư mất nếu chạm SL (không vượt mức rủi ro của Bảo vệ tài khoản)
        "max_day": 3,                # tối đa số lệnh bot mở mỗi ngày (giờ VN)
        "strong_only": False,        # True: chỉ vào khi MUA MẠNH / BÁN MẠNH; False: vào sớm khi Kết quả vừa đổi sang MUA / BÁN
        "f_htf": False,              # lọc: bỏ lệnh ngược cả 2 khung lớn (mục I)
        "f_ema": False,              # lọc: mua khi EMA 34 > EMA 80 và giá > EMA 80, bán ngược lại (mục L)
        "f_macd": False,             # lọc: bỏ khi cột MACD dưới 40% so với 200 nến (mục H)
        "need_ai": True,             # cần AI trên VPS cùng hướng
        "close_flip": True,          # đóng lệnh khi Kết quả đổi sang hướng ngược lại
        "sl_mode": "fixed",          # fixed: SL / TP cách giá vào sl_pts / tp_pts; rule: theo quy tắc J (Gann Fan hoặc ATR)
        "sl_pts": 20.0, "tp_pts": 20.0,
        "tp_htf": 50.0,              # TP khi khung bot cùng hướng với cả 2 khung lớn (0 = như TP thường)
        "ai_watch": True,            # đang giữ lệnh: AI tự phân tích mỗi watch_sec giây, thấy đảo chiều thì đóng
        "watch_sec": 300,
        "be_pts": 20.0,              # lời từ chừng này giá thì dời SL về giá vào lệnh (0 = tắt)
    }


def vn_day(ts):
    return datetime.fromtimestamp(ts, VN).strftime("%Y-%m-%d")


def _f2(x):
    return format(x, ".2f")


class XikeBot:
    def __init__(self, mt5, lock, symbols, folder, alerts=None, ai=None, guard=None, opener=None, closer=None, modifier=None):
        self.mt5, self.lock, self.symbols = mt5, lock, list(symbols)
        self.alerts, self.ai, self.guard, self.opener, self.closer = alerts, ai, guard, opener, closer
        self.modifier = modifier         # modifier(ticket, sl, tp) -> (thành công, chữ): dời SL hoà vốn
        self._be_try = {}                # ticket -> (lần thử dời SL gần nhất, số lần)
        self._st, self._st_at = None, 0  # thống kê lệnh bot (lưu tạm 60 giây)
        self.path = os.path.join(folder, "bot_xike.json")
        self.cfg_lock = threading.Lock()
        self.cfg = default_config()
        self.log = []                # [{t, kind: in / out / skip / err, text}] mới nhất ở cuối
        self.days = {}               # ngày VN -> số lệnh bot đã mở
        self.busy = ""
        self.last_error = ""
        self._bar = {}               # (mã, khung) -> nến đã xét
        self.watch_last = None       # lần AI theo dõi lệnh gần nhất: {t, ticket, action, reason}
        self.watch_days = {}         # ngày VN -> số lượt AI theo dõi
        self._watch_at = 0
        self._pend = None            # hỏi lại AI: {bar, at, n}
        self.why = {}                # ticket (chữ) -> lý do bot vào lệnh, cho Lịch sử / Nhật Ký
        self._load()

    # ----- lưu trữ -----
    def _load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
        except (OSError, ValueError):
            return
        c = default_config()
        c.update({k: v for k, v in (d.get("cfg") or {}).items() if k in c})
        if int(d.get("ver", 1)) < 2 and c.get("watch_sec") == 60:    # bản đầu theo dõi mỗi 1 phút: đổi sang 5 phút như bạn dặn
            c["watch_sec"] = 300
        if int(d.get("ver", 1)) < 3:
            c["strong_only"] = False                  # bạn chọn vào sớm ở MUA / BÁN thường (Stoch MẠNH là lúc giá đã chạy xong)
        self.cfg = c
        self.log = list(d.get("log") or [])[-40:]
        self.days = dict(d.get("days") or {})
        self.watch_days = dict(d.get("watch_days") or {})
        self.why = dict(list((d.get("why") or {}).items())[-100:])

    def _save(self):
        tmp = self.path + ".tmp"
        with self.cfg_lock:
            d = {"ver": 3, "cfg": dict(self.cfg), "log": self.log[-40:], "days": dict(list(self.days.items())[-10:]),
                 "watch_days": dict(list(self.watch_days.items())[-10:]), "why": dict(list(self.why.items())[-100:])}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _note(self, kind, text, push=None, prio=3):
        """Ghi nhật ký bot; push = tiêu đề thông báo (None: không báo về điện thoại)."""
        self.log.append({"t": int(time.time()), "kind": kind, "text": text})
        self._st_at = 0                               # có việc mới (vào / đóng / dời SL): tính lại thống kê lần tới
        self.log = self.log[-40:]
        if kind == "err":
            self.last_error = text
        try:
            self._save()
        except OSError:
            pass
        if push and self.alerts:
            try:
                self.alerts.push(push, text, prio, "robot")
            except Exception:
                pass

    # ----- cổng /bot -----
    def public(self):
        with self.cfg_lock:
            out = {"ok": True, "cfg": dict(self.cfg)}
        today = vn_day(time.time())
        out.update({
            "today": self.days.get(today, 0), "log": self.log[-15:], "busy": self.busy, "last_error": self.last_error,
            "positions": self._positions_safe(), "magic": BOT_MAGIC,
            "ai_key": bool(self.ai and self.ai.key), "guard_risk": self._guard_risk(),
            "watch_last": self.watch_last, "watch_today": self.watch_days.get(today, 0),
            "stats": self.stats(),
        })
        return out

    def stats(self):
        """Thống kê lệnh bot đã đóng (lịch sử MT5 thật): tuần này (từ 00:00 thứ Hai giờ VN) và 30 ngày. Lưu tạm 60 giây."""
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
            self._st = {"week": bao_cao.bot_stats([t for t in tr if t["tout"] >= ws]), "d30": bao_cao.bot_stats(tr)}
        except Exception as e:
            self._st = {"error": str(e)[:160]}
        self._st_at = now
        return self._st

    def update(self, body):
        with self.cfg_lock:
            c = self.cfg
            for k in ("on", "strong_only", "need_ai", "close_flip", "ai_watch", "f_htf", "f_ema", "f_macd"):
                if k in body:
                    c[k] = bool(body[k])
            if body.get("sl_mode") in ("fixed", "rule"):
                c["sl_mode"] = body["sl_mode"]
            for k in ("sl_pts", "tp_pts"):
                if k in body:
                    v = float(body[k])
                    if not (0.5 <= v <= 500):
                        raise ValueError("SL / TP phải trong khoảng 0,5 – 500 giá")
                    c[k] = v
            if "tp_htf" in body:
                v = float(body["tp_htf"] or 0)
                if v and not (0.5 <= v <= 500):
                    raise ValueError("TP khi thuận khung lớn phải trong khoảng 0,5 – 500 giá (0 = tắt)")
                c["tp_htf"] = v
            if "be_pts" in body:
                v = float(body["be_pts"] or 0)
                if v and not (0.5 <= v <= 500):
                    raise ValueError("Mức lời để dời SL hoà vốn phải trong khoảng 0,5 – 500 giá (0 = tắt)")
                c["be_pts"] = v
            if "watch_sec" in body:
                c["watch_sec"] = max(30, min(900, int(body["watch_sec"])))
            if body.get("tf") in TF_OK:
                c["tf"] = body["tf"]
            if "risk_pct" in body:
                r = float(body["risk_pct"])
                if not (0.1 <= r <= 10):
                    raise ValueError("Rủi ro mỗi lệnh phải trong khoảng 0,1% – 10%")
                c["risk_pct"] = r
            if "max_day" in body:
                c["max_day"] = max(1, min(20, int(body["max_day"])))
            on = c["on"]
        if body.get("stop"):                          # 🛑 tắt bot và đóng mọi lệnh của bot
            with self.cfg_lock:
                self.cfg["on"] = False
            n, errs = 0, []
            for p in self._positions():
                ok, msg = self.closer(p.ticket, "XIKE bot dung") if self.closer else (False, "chưa nối hàm đóng lệnh")
                if ok:
                    n += 1
                else:
                    errs.append("#" + str(p.ticket) + ": " + msg)
            self._note("out", "Đã tắt bot" + (" và đóng " + str(n) + " lệnh của bot" if n else "")
                       + ("; chưa đóng được " + "; ".join(errs) if errs else "") + ".",
                       push="XIKE 🤖 Bot đã tắt", prio=4)
        else:
            self._note("info", "Đã lưu cài đặt bot: " + ("BẬT" if on else "tắt") + self._cfg_text() + ".")
        return self.public()

    def _cfg_text(self):
        c = self.cfg
        return (" · khung " + c["tf"] + " · rủi ro " + format(c["risk_pct"], "g") + "%/lệnh · tối đa " + str(c["max_day"]) + " lệnh/ngày"
                + (" · SL " + format(c["sl_pts"], "g") + " giá, TP " + format(c["tp_pts"], "g") + " giá"
                   + (" (" + format(c["tp_htf"], "g") + " giá khi thuận cả 2 khung lớn)" if c.get("tp_htf") else "") if c["sl_mode"] == "fixed" else " · SL/TP theo quy tắc J")
                + (" · lời " + format(c["be_pts"], "g") + " giá thì SL về giá vào" if c.get("be_pts") else "")
                + (" · AI theo dõi lệnh mỗi " + format(c["watch_sec"] / 60, "g") + " phút" if c["ai_watch"] else "")
                + (" · chỉ MUA/BÁN MẠNH" if c["strong_only"] else " · vào khi Kết quả vừa đổi sang MUA/BÁN")
                + (" · lọc khung lớn" if c.get("f_htf") else "") + (" · lọc EMA 34/80" if c.get("f_ema") else "")
                + (" · bỏ MACD yếu" if c.get("f_macd") else "") + (" · cần AI đồng ý" if c["need_ai"] else "")
                + (" · đóng khi Kết quả đổi ngược" if c["close_flip"] else ""))

    def backup(self):
        with self.cfg_lock:
            return dict(self.cfg)

    def restore(self, cfg):
        if isinstance(cfg, dict):
            self.update({k: v for k, v in cfg.items() if k in default_config()})

    # ----- vòng lặp -----
    def start(self):
        threading.Thread(target=self._loop, name="xike-bot", daemon=True).start()
        threading.Thread(target=self._watch_loop, name="xike-bot-watch", daemon=True).start()

    def _loop(self):
        while True:
            try:
                self._tick()
            except Exception as e:                    # không để bot chết vì một lỗi lẻ
                self.busy = ""
                self._note("err", "Bot gặp lỗi: " + str(e)[:200])
            try:
                self._breakeven()
            except Exception as e:
                self._note("err", "Bot dời SL hoà vốn lỗi: " + str(e)[:200])
            time.sleep(5)

    def _breakeven(self):
        """Lệnh của bot lời từ be_pts giá: dời SL về đúng giá vào lệnh (MT5 từ chối thì thử lại sau 60 giây, tối đa 3 lần)."""
        with self.cfg_lock:
            c = dict(self.cfg)
        be = float(c.get("be_pts") or 0)
        if not c["on"] or be <= 0 or not self.modifier or not self.symbols:
            return
        m = self.mt5
        for p in self._positions():
            buy = p.type == m.POSITION_TYPE_BUY
            e = float(p.price_open)
            if p.sl and (p.sl >= e - 1e-9 if buy else p.sl <= e + 1e-9):
                continue                              # SL đã ở giá vào hoặc đã khoá lời
            with self.lock:
                t = m.symbol_info_tick(p.symbol)
            if t is None:
                continue
            now = t.bid if buy else t.ask
            gain = now - e if buy else e - now
            at, n = self._be_try.get(p.ticket, (0, 0))
            if gain < be or n >= 3 or time.time() - at < 60:
                continue
            self._be_try[p.ticket] = (time.time(), n + 1)
            ok, msg = self.modifier(p.ticket, e, p.tp)
            side = "MUA" if buy else "BÁN"
            if ok:
                self._note("be", "Lệnh " + side + " #" + str(p.ticket) + " lời " + _f2(gain) + " giá: dời SL về giá vào "
                           + _f2(e) + " (hoà vốn).", push="XIKE 🤖 Bot dời SL hoà vốn #" + str(p.ticket), prio=3)
            else:
                self._note("err", "Chưa dời được SL hoà vốn lệnh #" + str(p.ticket) + " (lần " + str(n + 1) + "/3): " + msg)
        if len(self._be_try) > 50:
            self._be_try = dict(list(self._be_try.items())[-20:])

    def _filter(self, c, sym, tf, bars, idx, side):
        """Bộ lọc vào lệnh (bật trong app), chỉ cho lệnh theo hướng MACD; lệnh đảo chiều sớm / K-D cắt rộng ngược MACD
        vốn đi ngược EMA và khung lớn nên không lọc. Trả lý do bỏ qua, hoặc rỗng nếu được vào."""
        if c.get("f_htf"):
            htf = self._htf(sym, tf)
            if len(htf) >= 2 and all(h.get("d") == -side for h in htf):
                return "ngược cả " + " và ".join(str(h.get("tf")) for h in htf) + " (lọc khung lớn)"
        if not (c.get("f_ema") or c.get("f_macd")):
            return ""
        cl = [b[4] for b in bars[:idx + 1]]
        if c.get("f_ema"):
            e34, e80 = cb.ema(cl, 34)[-1], cb.ema(cl, 80)[-1]
            ok = (e34 > e80 and cl[-1] > e80) if side > 0 else (e34 < e80 and cl[-1] < e80)
            if not ok:
                return ("EMA 34 " + ("trên" if e34 > e80 else "dưới") + " EMA 80, giá " + ("trên" if cl[-1] > e80 else "dưới")
                        + " EMA 80 (lọc EMA 34/80)")
        if c.get("f_macd"):
            mac = cb.macd_line(cl, 12, 26)
            sg = cb.ema(mac, 9)
            hist = [a - b if cb._fin(a) and cb._fin(b) else cb.NAN for a, b in zip(mac, sg)]
            pw = cb.macd_power(hist, len(hist) - 1)
            if pw and (1 if hist[-1] > 0 else -1) == side and pw.get("pct", 100) < 40:
                return "cột MACD yếu " + str(pw.get("pct")) + "% (lọc MACD yếu)"
        return ""

    def why_of(self, ticket):
        """Lý do bot vào lệnh ticket (rỗng nếu không rõ)."""
        return self.why.get(str(ticket), "")

    def _guard_risk(self):
        g = self.guard
        try:
            if g is not None and g.cfg.get("on"):
                return float(g.cfg.get("risk_pct") or 0) or None
        except Exception:
            pass
        return None

    def _htf(self, sym, tf):
        """Kết quả 2 khung lớn hơn khung bot: [{tf, d: 1 / -1 / 0 / None, strong}] (canh_bao.Alerts.htf_dirs)."""
        try:
            return self.alerts.htf_dirs(sym, tf) if self.alerts else []
        except Exception:
            return []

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

    def _rates(self, sym, tf, n):
        m = self.mt5
        with self.lock:
            m.symbol_select(sym, True)
            rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, n)
        if rates is None:
            return []
        return [(int(r["time"]), float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]), float(r["tick_volume"]))
                for r in rates]

    def _tick(self):
        with self.cfg_lock:
            c = dict(self.cfg)
        if not c["on"] or not self.symbols or not self._ready():
            return
        sym, tf = self.symbols[0], c["tf"]
        bars = self._rates(sym, tf, 1000)
        if len(bars) < cb.BT_WARM + 50:
            return
        idx = len(bars) - 2                           # nến vừa đóng
        key = (sym, tf)
        first = key not in self._bar
        pd = self._pend
        if pd and pd["bar"] == bars[idx][0] == self._bar.get(key) and time.time() >= pd["at"]:
            self._pend = None                         # Gemini lỗi lúc nến đóng: hỏi lại AI cho đúng nến đó
            self._on_bar(c, sym, tf, bars, idx, again=pd["n"])
            return
        if self._bar.get(key) == bars[idx][0]:
            return
        self._bar[key] = bars[idx][0]
        self._pend = None
        if first:                                     # vừa bật / vừa chạy: chờ nến kế tiếp đóng
            return
        self._on_bar(c, sym, tf, bars, idx)

    def _on_bar(self, c, sym, tf, bars, idx, again=0):
        now = time.time()
        dirs, info = cb.verdict_dirs([b[:5] for b in bars], detail_from=idx - 1)
        d, d0 = info.get(idx) or {}, info.get(idx - 1) or {}
        final = dirs[idx]
        news = self.alerts._news_hard(now) if (final and self.alerts) else None
        if news:
            final = 0
        strong = bool(final and d.get("strong") and final == d.get("trend"))
        word = ("MUA" if final > 0 else "BÁN" if final < 0 else "ĐỨNG NGOÀI") + (" MẠNH" if strong else "") + (" (K/D Stoch RSI cắt rộng)" if d.get("cdir") and final else " (đảo chiều sớm)" if d.get("flip") and final else "")
        # Thoát lệnh: Kết quả đổi sang hướng ngược lệnh của bot
        if c["close_flip"] and final:
            for p in self._positions(sym):
                side = 1 if p.type == self.mt5.POSITION_TYPE_BUY else -1
                if final == -side and self.closer:
                    ok, msg = self.closer(p.ticket, "XIKE bot dao chieu")
                    self._note("out" if ok else "err",
                               ("Đóng" if ok else "Chưa đóng được") + " lệnh " + ("Mua" if side > 0 else "Bán") + " " + format(p.volume, "g")
                               + " lot #" + str(p.ticket) + " vì Kết quả " + tf + " đổi sang " + word + " · " + msg
                               + (" · lãi/lỗ " + _f2(p.profit) if ok else ""),
                               push="XIKE 🤖 Bot đóng lệnh" if ok else "XIKE 🤖 Bot chưa đóng được lệnh", prio=4)
        # Vào lệnh: Kết quả vừa đổi (sang MẠNH nếu chỉ vào khi mạnh)
        if not final:
            return
        prev_strong = dirs[idx - 1] == final and bool(d0.get("strong")) and final == d0.get("trend")
        event = (strong and not prev_strong) if c["strong_only"] else dirs[idx - 1] != final
        if not event:
            return
        side = final
        name = "Kết quả " + tf + " vừa đổi sang " + word
        if self._positions(sym):
            self._note("skip", name + ": bỏ qua vì bot đang có lệnh mở (mỗi lúc 1 lệnh).")
            return
        why = "" if d.get("flip") else self._filter(c, sym, tf, bars, idx, side)   # lệnh đảo chiều (ngược MACD): không qua bộ lọc
        if why:
            self._note("skip", name + ": bỏ qua vì " + why + ".")
            return
        today = vn_day(now)
        if self.days.get(today, 0) >= c["max_day"]:
            self._note("skip", name + ": bỏ qua vì đã đủ " + str(c["max_day"]) + " lệnh hôm nay.")
            return
        if cb.week_close(now) - now < 3600:
            self._note("skip", name + ": bỏ qua vì còn dưới 60 phút là thị trường nghỉ cuối tuần.")
            return
        plan, ai_txt = None, ""
        if c["need_ai"]:
            if not (self.ai and self.ai.key):
                self._note("err", name + ": chưa vào lệnh vì chưa có khoá Gemini trên VPS (bot đang cần AI đồng ý).",
                           push="XIKE 🤖 Bot chưa vào lệnh")
                return
            self.busy = "AI đang xét lệnh " + ("Mua" if side > 0 else "Bán")
            try:
                r = self.ai.bot_ask(sym, tf, bars, ["Bot XIKE: " + name + ". Chỉ trả BUY/SELL nếu đủ điều kiện vào lệnh ngay theo quy tắc XIKE."])
            except Exception as e:
                self.busy = ""
                busy = type(e).__name__ == "GeminiBusy"       # quá tải / quá giới hạn mỗi phút: hỏi lại sau ít phút
                if busy and again < len(AI_RETRY):
                    self._pend = {"bar": bars[idx][0], "at": time.time() + AI_RETRY[again], "n": again + 1}
                    self._note("err", name + ": AI chưa trả lời (" + str(e)[:200] + "), bot hỏi lại sau "
                               + str(AI_RETRY[again] // 60) + " phút (lần " + str(again + 1) + "/" + str(len(AI_RETRY)) + ").")
                    return
                self._note("err", name + ": chưa vào lệnh vì AI không trả lời (" + str(e)[:300] + ")"
                           + (" sau " + str(again + 1) + " lần hỏi" if again else "") + ".", push="XIKE 🤖 Bot chưa vào lệnh")
                return
            self.busy = ""
            draw = r.get("draw") or {}
            bias = str(draw.get("bias", "")).upper()
            want = "BUY" if side > 0 else "SELL"
            ai_txt = "AI: " + (bias or "không rõ") + (" · " + str(draw.get("note"))[:80] if draw.get("note") else "")
            if bias != want or not draw.get("entry"):
                self._note("skip", name + ": AI không đồng ý (" + (bias or "không rõ") + ("" if draw.get("entry") else ", không có entry")
                           + "), bot không vào lệnh.", push="XIKE 🤖 Bot bỏ qua " + word)
                return
            vd = r.get("vd") or {}
            p = vd.get("plan") if isinstance(vd, dict) else None
            if isinstance(p, dict) and p.get("bias") == want:
                plan = p
            elif draw.get("sl"):
                tps = draw.get("tp") or []
                plan = {"sl": draw.get("sl"), "tp": tps[0] if tps else 0, "src": "AI"}
        self._enter(c, sym, tf, bars, idx, side, name, plan, ai_txt)

    def _enter(self, c, sym, tf, bars, idx, side, name, plan, ai_txt):
        m = self.mt5
        buy = side > 0
        with self.lock:
            info = m.symbol_info(sym)
            tick = m.symbol_info_tick(sym)
            a = m.account_info()
        if info is None or tick is None or a is None:
            self._note("err", name + ": chưa vào lệnh vì MT5 không trả giá / thông tin tài khoản.", push="XIKE 🤖 Bot chưa vào lệnh")
            return
        price = tick.ask if buy else tick.bid
        A = cb.atr14([b[:5] for b in bars])[idx]
        sl = tp = 0.0
        src = "ATR"
        if c.get("sl_mode", "fixed") == "fixed":          # SL / TP cách giá vào cố định (mặc định 20 / 20 giá)
            tp_pts, why_tp = c["tp_pts"], ""
            htf = self._htf(sym, tf)
            if c.get("tp_htf") and len(htf) >= 2 and all(h.get("d") == side for h in htf):
                tp_pts = c["tp_htf"]                        # cùng hướng cả 2 khung lớn: để lệnh chạy xa hơn
                why_tp = ", thuận " + " + ".join(h["tf"] for h in htf) + " nên TP " + format(tp_pts, "g") + " giá"
            plan = {"sl": price - c["sl_pts"] if buy else price + c["sl_pts"],
                    "tp": price + tp_pts if buy else price - tp_pts,
                    "src": "cố định SL " + format(c["sl_pts"], "g") + " / TP " + format(tp_pts, "g") + " giá" + why_tp}
        if plan:
            try:
                sl, tp, src = float(plan.get("sl") or 0), float(plan.get("tp") or 0), str(plan.get("src") or "bảng")
            except (TypeError, ValueError):
                sl = tp = 0.0
        # SL phải đúng phía và không quá sát (ít nhất 0,3 ATR); sai thì theo ATR: SL 1,5 ATR, TP 1,5 lần quãng SL (quy tắc J)
        if not (A > 0):
            self._note("err", name + ": chưa vào lệnh vì chưa tính được ATR.")
            return
        fixed = c.get("sl_mode", "fixed") == "fixed"
        if not sl or (not fixed and ((buy and price - sl < 0.3 * A) or (not buy and sl - price < 0.3 * A))):
            sl, src = (price - 1.5 * A if buy else price + 1.5 * A), "ATR"
        dist = abs(price - sl)
        if not tp or (not fixed and ((buy and tp - price < 0.5 * dist) or (not buy and price - tp < 0.5 * dist))):
            tp = price + 1.5 * dist if buy else price - 1.5 * dist
        sl, tp = round(sl, info.digits), round(tp, info.digits)
        # Lot theo % rủi ro: mất risk% số dư nếu chạm SL; không vượt mức rủi ro của Bảo vệ tài khoản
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
        step = info.volume_step or 0.01
        vol = math.floor(a.balance * risk / 100 / per_lot / step + 1e-9) * step
        vol = round(min(vol, info.volume_max), 8)
        if vol < info.volume_min - 1e-9:
            need = info.volume_min * per_lot / a.balance * 100
            self._note("skip", name + ": bỏ qua vì lot nhỏ nhất " + format(info.volume_min, "g") + " đã rủi ro " + format(need, ".1f")
                       + "% số dư (> " + format(risk, "g") + "%). SL hiện cách " + _f2(dist) + ".", push="XIKE 🤖 Bot bỏ qua " + name.split("sang ")[-1])
            return
        ok, msg, ticket = self.opener(sym, buy, vol, sl, tp, "XIKE bot", magic=BOT_MAGIC) if self.opener else (False, "chưa nối hàm đặt lệnh", 0)
        if not ok:
            self._note("err", name + ": sàn / Bảo vệ tài khoản chưa cho vào lệnh: " + msg, push="XIKE 🤖 Bot chưa vào lệnh", prio=4)
            return
        today = vn_day(time.time())
        self.days[today] = self.days.get(today, 0) + 1
        self.last_error = ""
        self.why[str(ticket)] = name + (" · " + ai_txt if ai_txt else "") + " · " + src
        self._note("in", ("Vào MUA " if buy else "Vào BÁN ") + format(vol, "g") + " lot #" + str(ticket) + " giá ~" + _f2(price)
                   + " · SL " + _f2(sl) + " · TP " + _f2(tp) + " (" + src + ", rủi ro " + format(risk, "g") + "% ≈ "
                   + _f2(vol * per_lot) + " " + str(a.currency) + ") · vì " + name + (" · " + ai_txt if ai_txt else ""),
                   push="XIKE 🤖 Bot vào " + ("MUA " if buy else "BÁN ") + format(vol, "g") + " lot", prio=5)

    # ----- AI theo dõi lệnh đang mở (mỗi watch_sec giây) -----
    def _watch_loop(self):
        while True:
            time.sleep(5)
            try:
                with self.cfg_lock:
                    c = dict(self.cfg)
                if not (c["on"] and c["ai_watch"]) or not self.symbols or not (self.ai and self.ai.key):
                    continue
                if time.time() - self._watch_at < c["watch_sec"]:
                    continue
                if not self._ready():
                    continue
                sym = self.symbols[0]
                ps = self._positions(sym)
                if not ps:
                    continue
                self._watch_at = time.time()
                self._watch(c, sym, ps[0])
            except Exception as e:
                self.watch_last = {"t": int(time.time()), "action": "LỖI", "reason": str(e)[:200]}

    def watch_data(self, c, sym, p, bars):
        """Số liệu cho AI theo dõi lệnh: lệnh, giá, Kết quả, MACD, Stoch RSI, TRIX, EMA 34/80 (chạm hay chưa) trên nến
        đang chạy và các nến vừa đóng của khung bot. Trả chữ."""
        m = self.mt5
        tf = c["tf"]
        t5 = [b[:5] for b in bars]
        cl = [b[4] for b in bars]
        e34, e80 = cb.ema(cl, 34), cb.ema(cl, 80)
        mac = cb.macd_line(cl, 12, 26)
        sg = cb.ema(mac, 9)
        tx, ts = cb.trix_calc(cl, 25, 15)
        k, dd = cb.stoch_rsi(cl, 14, 14, 3, 3)
        st = cb.sr_state(k)
        dirs, info = cb.verdict_dirs(t5, detail_from=len(bars) - 8)
        hs = [a - b if cb._fin(a) and cb._fin(b) else cb.NAN for a, b in zip(mac, sg)]
        n = len(bars)
        buy = p.type == m.POSITION_TYPE_BUY
        with self.lock:
            tk = m.symbol_info_tick(sym)
        bid, ask = (getattr(tk, "bid", 0) or 0), (getattr(tk, "ask", 0) or 0)
        now_px = bid if buy else ask
        held = int((time.time() - getattr(p, "time", time.time())) / 60)
        word = lambda d, s_: ("MUA" if d > 0 else "BÁN" if d < 0 else "ĐỨNG NGOÀI") + (" MẠNH" if s_ and d else "")
        out = ["LỆNH CỦA BOT ĐANG MỞ: " + ("MUA" if buy else "BÁN") + " " + format(p.volume, "g") + " lot #" + str(p.ticket)
               + " · giá vào " + _f2(p.price_open) + " · SL " + _f2(p.sl) + " · TP " + _f2(p.tp)
               + " · giá hiện tại " + _f2(now_px) + " · lãi/lỗ " + _f2(p.profit)
               + " · còn " + _f2(abs(p.tp - now_px)) + " giá tới TP, " + _f2(abs(now_px - p.sl)) + " giá tới SL · đã giữ " + str(held) + " phút.",
               "Khung " + tf + ". Nến cuối là nến đang chạy (chưa đóng), các nến trước đã đóng."]
        i = n - 2
        d = info.get(i) or {}
        out.append("KẾT QUẢ XIKE nến vừa đóng: " + word(dirs[i], d.get("strong")) + (" (đảo chiều sớm)" if d.get("flip") else "")
                   + " · nến trước đó: " + word(dirs[i - 1], (info.get(i - 1) or {}).get("strong")) + ".")
        f = cb.macd_force(cb.macd_power(hs, i))
        if f:
            out.append("Lực cột MACD (nến vừa đóng): " + f["tag"] + ": " + f["text"] + ".")
        f2 = cb.macd_force(cb.macd_power(hs, n - 1))
        if f2:
            out.append("Lực cột MACD (nến đang chạy): " + f2["tag"] + ": " + f2["text"] + ".")
        out.append("Stoch RSI (nến vừa đóng): K " + format(k[i], ".0f") + ": " + cb.sr_text(st[i], cb.sr_run(st, i))
                   + " · nến đang chạy: K " + format(k[n - 1], ".0f") + " (" + cb.SR_WORD[st[n - 1]] + ").")
        # EMA 34 / 80: giá hay phản ứng khi chạm
        touch = []
        for j in range(n - 6, n):
            for nm, e in (("EMA 34", e34), ("EMA 80", e80)):
                if cb._fin(e[j]) and bars[j][3] <= e[j] <= bars[j][2]:
                    touch.append(nm + (" ở nến đang chạy" if j == n - 1 else " cách " + str(n - 1 - j) + " nến"))
        out.append("EMA 34 = " + _f2(e34[n - 1]) + " (giá cách " + _f2(now_px - e34[n - 1]) + "), EMA 80 = " + _f2(e80[n - 1])
                   + " (giá cách " + _f2(now_px - e80[n - 1]) + ") · " + ("giá vừa chạm: " + ", ".join(touch) if touch else "6 nến gần nhất chưa chạm EMA 34 / 80") + ".")
        out.append("Giờ | Mở | Cao | Thấp | Đóng | EMA34 | EMA80 | MACD | Signal | Hist | TRIX | TRIX sig | StochRSI K | D | Kết quả")
        for j in range(max(0, n - 25), n):
            b = bars[j]
            row = [datetime.fromtimestamp(b[0], VN).strftime("%d/%m %H:%M"), _f2(b[1]), _f2(b[2]), _f2(b[3]), _f2(b[4]),
                   _f2(e34[j]), _f2(e80[j]), format(mac[j], ".3f"), format(sg[j], ".3f"), format(mac[j] - sg[j], ".3f"),
                   format(tx[j], ".3f"), format(ts[j], ".3f"), format(k[j], ".1f"), format(dd[j], ".1f"),
                   ("đang chạy" if j == n - 1 else word(dirs[j], (info.get(j) or {}).get("strong")))]
            out.append(" | ".join(row))
        return "\n".join(out)

    def _watch(self, c, sym, p):
        import ai_vps
        bars = self._rates(sym, c["tf"], 400)
        if len(bars) < cb.BT_WARM + 30:
            return
        data = self.watch_data(c, sym, p, bars)
        rules, _n = ai_vps.xike_rules()
        buy = p.type == self.mt5.POSITION_TYPE_BUY
        prompt = "\n".join([
            "Bạn đang theo dõi một lệnh " + ("MUA" if buy else "BÁN") + " XAUUSD của bot (mỗi " + format(c["watch_sec"] / 60, "g")
            + " phút một lần). Quyết định: GIỮ lệnh hay ĐÓNG ngay.",
            "Theo sát MACD (cột Hist, lực mạnh lên / yếu đi so với các cột trước), Stoch RSI (trạng thái K) và phản ứng của giá ở EMA 34 / EMA 80 "
            "(giá chạm EMA hay bật lại hoặc xuyên qua). Chưa tới TP mà có tín hiệu đảo chiều ngược hướng lệnh thì ĐÓNG. "
            "Không có tín hiệu đảo chiều rõ thì GIỮ để lệnh chạy tới TP / SL. Chỉ dùng số trong dữ liệu.",
            "Trả lời đúng một dòng JSON, không thêm chữ khác: {\"action\": \"HOLD\" hoặc \"CLOSE\", \"reason\": \"lý do ngắn, tối đa 25 chữ\"}",
            "",
            "QUY TẮC GIAO DỊCH XIKE:", rules,
            "",
            "DỮ LIỆU:", data,
        ])
        today = vn_day(time.time())
        self.watch_days[today] = self.watch_days.get(today, 0) + 1
        try:
            text, model = self.ai.bot_watch(prompt)
        except Exception as e:
            self.watch_last = {"t": int(time.time()), "ticket": p.ticket, "action": "LỖI", "reason": "AI không trả lời: " + str(e)[:160]}
            return
        act, why = "HOLD", ""
        m_ = re.search(r"\{[\s\S]*\}", text or "")
        try:
            j = json.loads(m_.group(0)) if m_ else {}
            act = str(j.get("action", "HOLD")).upper()
            why = str(j.get("reason", ""))[:200]
        except ValueError:
            act = "CLOSE" if re.search(r"\bCLOSE\b", text or "") and not re.search(r"\bHOLD\b", text or "") else "HOLD"
            why = (text or "")[:200]
        self.watch_last = {"t": int(time.time()), "ticket": p.ticket, "action": act, "reason": why, "model": model}
        if act != "CLOSE":
            return
        # Lệnh vẫn còn (chưa chạm SL / TP trong lúc chờ AI) thì đóng
        if not any(x.ticket == p.ticket for x in self._positions(sym)):
            return
        ok, msg = self.closer(p.ticket, "XIKE bot AI dong") if self.closer else (False, "chưa nối hàm đóng lệnh")
        self._note("out" if ok else "err",
                   ("AI đóng" if ok else "AI muốn đóng nhưng chưa đóng được") + " lệnh " + ("Mua" if buy else "Bán") + " "
                   + format(p.volume, "g") + " lot #" + str(p.ticket) + " trước TP: " + why + " · " + msg
                   + (" · lãi/lỗ ~" + _f2(p.profit) if ok else ""),
                   push="XIKE 🤖 Bot: AI đóng lệnh" if ok else "XIKE 🤖 Bot chưa đóng được lệnh", prio=4)
