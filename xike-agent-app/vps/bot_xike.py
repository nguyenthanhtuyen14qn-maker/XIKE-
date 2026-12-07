"""🤖 Bot giao dịch XIKE trên VPS: tự vào lệnh và tự thoát lệnh trên MT5 theo Kết quả XIKE.

Mỗi khi một nến của khung đã chọn đóng:
1. Tính Kết quả XIKE (canh_bao.verdict_dirs, giống hệt bảng Chỉ báo XIKE trong app), có tin mạnh thì đứng ngoài.
2. Thoát lệnh: lệnh của bot đang mở mà Kết quả đổi sang hướng ngược lại thì đóng (tuỳ chọn close_flip).
3. Vào lệnh: Kết quả vừa đổi sang MUA MẠNH / BÁN MẠNH (strong_only) hoặc vừa đổi sang MUA / BÁN, rồi nhờ AI trên VPS
   phân tích theo bộ quy tắc XIKE (need_ai): AI cũng ra BUY / SELL cùng hướng mới vào.
   SL / TP theo quy tắc J của bảng (Gann Fan hoặc ATR), lot theo % rủi ro, qua luật Bảo vệ tài khoản như lệnh bấm tay.
Mỗi lúc bot chỉ giữ 1 lệnh; tối đa max_day lệnh mỗi ngày (giờ VN); không vào lệnh trong 60 phút trước khi thị trường
nghỉ cuối tuần. Lệnh của bot có magic BOT_MAGIC và ghi chú "XIKE bot".
"""
import json
import math
import os
import threading
import time
from datetime import datetime, timedelta, timezone

import canh_bao as cb

BOT_MAGIC = 14015
TF_OK = ("M5", "M15", "M30", "H1")
RISK_OK = (0.25, 0.5, 1.0, 1.5, 2.0, 3.0)
VN = timezone(timedelta(hours=7))


def default_config():
    return {
        "on": False,                 # bật trong app: Cài đặt → Cảnh báo → 🤖 Bot giao dịch XIKE
        "tf": "M30",
        "risk_pct": 1.0,             # % số dư mất nếu chạm SL (không vượt mức rủi ro của Bảo vệ tài khoản)
        "max_day": 3,                # tối đa số lệnh bot mở mỗi ngày (giờ VN)
        "strong_only": True,         # chỉ vào khi Kết quả MUA MẠNH / BÁN MẠNH
        "need_ai": True,             # cần AI trên VPS cùng hướng
        "close_flip": True,          # đóng lệnh khi Kết quả đổi sang hướng ngược lại
    }


def vn_day(ts):
    return datetime.fromtimestamp(ts, VN).strftime("%Y-%m-%d")


def _f2(x):
    return format(x, ".2f")


class XikeBot:
    def __init__(self, mt5, lock, symbols, folder, alerts=None, ai=None, guard=None, opener=None, closer=None):
        self.mt5, self.lock, self.symbols = mt5, lock, list(symbols)
        self.alerts, self.ai, self.guard, self.opener, self.closer = alerts, ai, guard, opener, closer
        self.path = os.path.join(folder, "bot_xike.json")
        self.cfg_lock = threading.Lock()
        self.cfg = default_config()
        self.log = []                # [{t, kind: in / out / skip / err, text}] mới nhất ở cuối
        self.days = {}               # ngày VN -> số lệnh bot đã mở
        self.busy = ""
        self.last_error = ""
        self._bar = {}               # (mã, khung) -> nến đã xét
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
        self.cfg = c
        self.log = list(d.get("log") or [])[-40:]
        self.days = dict(d.get("days") or {})

    def _save(self):
        tmp = self.path + ".tmp"
        with self.cfg_lock:
            d = {"cfg": dict(self.cfg), "log": self.log[-40:], "days": dict(list(self.days.items())[-10:])}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=1)
        os.replace(tmp, self.path)

    def _note(self, kind, text, push=None, prio=3):
        """Ghi nhật ký bot; push = tiêu đề thông báo (None: không báo về điện thoại)."""
        self.log.append({"t": int(time.time()), "kind": kind, "text": text})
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
        })
        return out

    def update(self, body):
        with self.cfg_lock:
            c = self.cfg
            for k in ("on", "strong_only", "need_ai", "close_flip"):
                if k in body:
                    c[k] = bool(body[k])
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
                + (" · chỉ MUA/BÁN MẠNH" if c["strong_only"] else "") + (" · cần AI đồng ý" if c["need_ai"] else "")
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

    def _loop(self):
        while True:
            try:
                self._tick()
            except Exception as e:                    # không để bot chết vì một lỗi lẻ
                self.busy = ""
                self._note("err", "Bot gặp lỗi: " + str(e)[:200])
            time.sleep(5)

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
        if self._bar.get(key) == bars[idx][0]:
            return
        self._bar[key] = bars[idx][0]
        if first:                                     # vừa bật / vừa chạy: chờ nến kế tiếp đóng
            return
        self._on_bar(c, sym, tf, bars, idx)

    def _on_bar(self, c, sym, tf, bars, idx):
        now = time.time()
        dirs, info = cb.verdict_dirs([b[:5] for b in bars], detail_from=idx - 1)
        d, d0 = info.get(idx) or {}, info.get(idx - 1) or {}
        final = dirs[idx]
        news = self.alerts._news_hard(now) if (final and self.alerts) else None
        if news:
            final = 0
        strong = bool(final and d.get("strong") and final == d.get("trend"))
        word = ("MUA" if final > 0 else "BÁN" if final < 0 else "ĐỨNG NGOÀI") + (" MẠNH" if strong else "") + (" (đảo chiều sớm)" if d.get("flip") and final else "")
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
                self._note("err", name + ": chưa vào lệnh vì AI không trả lời (" + str(e)[:160] + ").", push="XIKE 🤖 Bot chưa vào lệnh")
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
        if plan:
            try:
                sl, tp, src = float(plan.get("sl") or 0), float(plan.get("tp") or 0), str(plan.get("src") or "bảng")
            except (TypeError, ValueError):
                sl = tp = 0.0
        # SL phải đúng phía và không quá sát (ít nhất 0,3 ATR); sai thì theo ATR: SL 1,5 ATR, TP 1,5 lần quãng SL (quy tắc J)
        if not (A > 0):
            self._note("err", name + ": chưa vào lệnh vì chưa tính được ATR.")
            return
        if not sl or (buy and price - sl < 0.3 * A) or (not buy and sl - price < 0.3 * A):
            sl, src = (price - 1.5 * A if buy else price + 1.5 * A), "ATR"
        dist = abs(price - sl)
        if not tp or (buy and tp - price < 0.5 * dist) or (not buy and price - tp < 0.5 * dist):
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
        ok, msg, ticket = self.opener(sym, buy, vol, sl, tp, "XIKE bot") if self.opener else (False, "chưa nối hàm đặt lệnh", 0)
        if not ok:
            self._note("err", name + ": sàn / Bảo vệ tài khoản chưa cho vào lệnh: " + msg, push="XIKE 🤖 Bot chưa vào lệnh", prio=4)
            return
        today = vn_day(time.time())
        self.days[today] = self.days.get(today, 0) + 1
        self.last_error = ""
        self._note("in", ("Vào MUA " if buy else "Vào BÁN ") + format(vol, "g") + " lot #" + str(ticket) + " giá ~" + _f2(price)
                   + " · SL " + _f2(sl) + " · TP " + _f2(tp) + " (" + src + ", rủi ro " + format(risk, "g") + "% ≈ "
                   + _f2(vol * per_lot) + " " + str(a.currency) + ") · vì " + name + (" · " + ai_txt if ai_txt else ""),
                   push="XIKE 🤖 Bot vào " + ("MUA " if buy else "BÁN ") + format(vol, "g") + " lot", prio=5)
