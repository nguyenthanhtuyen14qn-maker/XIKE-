"""📸 Ảnh biểu đồ lúc vào lệnh và lúc đóng lệnh (chế độ MT5).

canh_bao.py thấy lệnh mới mở / lệnh vừa đóng thì báo sang đây; một luồng nền chụp biểu đồ XIKE bằng Chrome chạy ngầm
(chup_bieu_do.trade_shot): giá vào, SL, TP của lệnh, ảnh lúc đóng thêm điểm ra và lãi/lỗ.
Ảnh lưu trong thư mục anh_lenh cạnh server.py, giữ 45 ngày. App lấy ảnh qua cổng /trade_img để gắn vào
Nhật Ký (nút ⬇️ Nhập lệnh từ MT5) và trang chi tiết lệnh đã đóng.
"""
import json
import os
import queue
import threading
import time

KEEP_DAYS = 45
TF_LIST = ("M1", "M5", "M15", "M30", "H1", "H4")
SEC = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}
REASON = {"chạm SL": "chạm SL", "chạm TP": "chạm TP", "bị cắt (stop out)": "stop out", "đóng": "đóng tay"}
BOT_MAGIC = 14015                 # lệnh của 🤖 bot: ảnh theo khung của bot (bot_tf), không theo khung trong cài đặt ảnh
BOT_M5_MAGIC = 14016              # lệnh của 🤖 bot nến 5 phút: ảnh theo nến M1 để thấy rõ 5 cây M1 của nến M5


class TradeShots:
    def __init__(self, mt5, lock, folder):
        self.mt5, self.lock = mt5, lock
        self.dir = os.path.join(folder, "anh_lenh")
        self.path = os.path.join(folder, "anh_lenh.json")
        self.q = queue.Queue()
        self.busy = ""
        self.last_error = ""
        self.cfg = {"on": True, "tf": "M15"}
        self.bot_tf = None                 # server.py gán: hàm trả khung nến của bot (vd "M30")
        self.index = {}            # "ticket" -> {"symbol", "side", "in": {t, file}, "out": {t, file, net}}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.cfg.update({k: v for k, v in (d.get("cfg") or {}).items() if k in self.cfg})
            self.index = d.get("index") or {}
        except (OSError, ValueError):
            pass
        self._ilock = threading.Lock()

    # ----- cấu hình, lưu -----
    def _save(self):
        tmp = self.path + ".tmp"
        with self._ilock:
            data = {"cfg": self.cfg, "index": self.index}
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, self.path)

    def public(self):
        return {"ok": True, "on": bool(self.cfg["on"]), "tf": self.cfg["tf"], "count": len(self.index),
                "busy": self.busy, "last_error": self.last_error, "pending": self.q.qsize()}

    def update(self, body):
        if "on" in body:
            self.cfg["on"] = bool(body["on"])
        if "tf" in body:
            if body["tf"] not in TF_LIST:
                raise ValueError("Khung ảnh lệnh không hợp lệ")
            self.cfg["tf"] = body["tf"]
        self._save()
        return self.public()

    # ----- nhận việc từ canh_bao.py -----
    def on_open(self, ticket, p):
        if self.cfg["on"]:
            self.q.put(("in", int(ticket), dict(p), None))

    def on_close(self, ticket, p, deal):
        if self.cfg["on"]:
            self.q.put(("out", int(ticket), dict(p), dict(deal)))

    def start(self):
        threading.Thread(target=self._loop, name="xike-trade-shots", daemon=True).start()

    def _loop(self):
        last_prune = 0.0
        while True:
            kind, ticket, p, deal = self.q.get()
            try:
                if kind == "out":
                    time.sleep(2)                       # chờ nến cập nhật giá đóng
                self._shoot(kind, ticket, p, deal)
                self.last_error = ""
            except Exception as e:                       # thiếu Chrome, MT5 lỗi...: ghi lại, làm lệnh sau
                self.last_error = "Ảnh lệnh #" + str(ticket) + ": " + str(e)[:200]
            finally:
                self.busy = ""
            if time.time() - last_prune > 6 * 3600:
                last_prune = time.time()
                self.prune()

    # ----- chụp -----
    def _base_tf(self, p):
        """Khung nến gốc của ảnh: lệnh của bot theo khung bot vào lệnh, lệnh bot nến 5 phút theo M1, lệnh tay theo khung trong cài đặt."""
        if p.get("magic") == BOT_M5_MAGIC:
            return "M1"
        if p.get("magic") == BOT_MAGIC and self.bot_tf:
            try:
                tf = self.bot_tf()
                if tf in TF_LIST:
                    return tf
            except Exception:
                pass
        return self.cfg["tf"]

    def _tf_for(self, start, end, base=None):
        """Khung nến cho ảnh: khung gốc; lệnh giữ lâu thì lên khung lớn hơn để thấy cả điểm vào lẫn điểm ra."""
        tfs = list(TF_LIST[TF_LIST.index(base or self.cfg["tf"]):]) + ["D1"]
        for tf in tfs:
            if (end - start) / SEC[tf] <= 40:
                return tf
        return tfs[-1]

    def _shoot(self, kind, ticket, p, deal):
        import chup_bieu_do
        sym, side = p["symbol"], p["side"]
        t_in = int(p.get("time") or time.time())
        t_out = int((deal or {}).get("time") or time.time())
        base = self._base_tf(p)
        tf = base if kind == "in" else self._tf_for(t_in, t_out, base)
        self.busy = "Đang chụp ảnh lệnh #" + str(ticket)
        m = self.mt5
        with self.lock:
            rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, 400)
        if rates is None or len(rates) < 120:
            raise RuntimeError("chưa đủ nến " + tf)
        bars = [{"t": int(r["time"]), "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]),
                 "c": float(r["close"]), "v": float(r["tick_volume"])} for r in rates]
        vol = float(p.get("volume") or 0)
        pos = {"ticket": ticket, "symbol": sym, "type": side, "volume": vol, "price_open": float(p["price"]),
               "sl": float(p.get("sl") or 0), "tp": float(p.get("tp") or 0), "profit": 0.0, "price_current": float(p["price"])}
        mk = {"in": {"t": t_in}, "out": None}
        who = "🤖 Bot · " if p.get("magic") == BOT_MAGIC else "🤖 Bot M5 · " if p.get("magic") == BOT_M5_MAGIC else ""
        name = who + ("Mua " if side == "BUY" else "Bán ") + f"{vol:g} {sym} #{ticket}"
        if kind == "in":
            mk["caption"] = "Lúc vào · " + name + " · " + tf
        else:
            net = float(deal.get("net") or 0)
            pos["profit"], pos["price_current"] = net, float(deal.get("price") or p["price"])
            rs = str(deal.get("reason", ""))
            rs = rs[4:] if rs.startswith("bot ") else rs
            label = f"{net:+.2f} · " + REASON.get(rs, rs or "đóng")
            mk["out"] = {"t": t_out, "price": float(deal.get("price") or p["price"]), "net": net, "label": label}
            mk["caption"] = "Lúc đóng · " + name + " · " + tf + " · " + label
        jpg = chup_bieu_do.trade_shot(bars, tf, sym, pos, mk)
        os.makedirs(self.dir, exist_ok=True)
        fname = f"{ticket}_{kind}.jpg"
        tmp = os.path.join(self.dir, fname + ".tmp")
        with open(tmp, "wb") as f:
            f.write(jpg)
        os.replace(tmp, os.path.join(self.dir, fname))
        with self._ilock:
            it = self.index.setdefault(str(ticket), {"symbol": sym, "side": side})
            it[kind] = {"t": t_out if kind == "out" else t_in, "file": fname, "tf": tf, "at": int(time.time())}
            if kind == "out":
                it["out"]["net"] = float(deal.get("net") or 0)
        self._save()

    # ----- đọc ảnh -----
    def image_path(self, ticket, kind):
        it = self.index.get(str(ticket)) or {}
        e = it.get(kind) if kind in ("in", "out") else None
        if not e:
            return None
        path = os.path.join(self.dir, e["file"])
        return path if os.path.exists(path) else None

    def flags(self, ticket):
        it = self.index.get(str(ticket))
        if not it:
            return None
        return {"in": bool(it.get("in")), "out": bool(it.get("out"))}

    def prune(self):
        cut = time.time() - KEEP_DAYS * 86400
        with self._ilock:
            old = [k for k, it in self.index.items() if max((it.get(x) or {}).get("at", 0) for x in ("in", "out")) < cut]
            for k in old:
                for x in ("in", "out"):
                    e = self.index[k].get(x)
                    if e:
                        try:
                            os.remove(os.path.join(self.dir, e["file"]))
                        except OSError:
                            pass
                del self.index[k]
        if old:
            self._save()
