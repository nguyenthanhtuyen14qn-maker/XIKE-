"""📸 Ảnh biểu đồ lúc vào lệnh và lúc đóng lệnh (chế độ MT5).

canh_bao.py thấy lệnh mới mở / lệnh vừa đóng thì báo sang đây; một luồng nền vẽ ảnh 8K bằng Chrome chạy ngầm
(chup_bieu_do.trade_shot): nến, dấu mũi tên tròn chỗ vào / chỗ ra, vạch OP (giá vào), CL (giá đóng), SL, TP và giá bên phải.
Ảnh lưu trong thư mục anh_lenh cạnh server.py, giữ 45 ngày. App lấy ảnh qua cổng /trade_img để gắn vào
Nhật Ký (nút ⬇️ Nhập lệnh từ MT5) và trang chi tiết lệnh đã đóng.
"""
import json
import math
import os
import queue
import threading
import time

KEEP_DAYS = 45
TF_LIST = ("M1", "M5", "M15", "M30", "H1", "H4")
SEC = {"M1": 60, "M5": 300, "M15": 900, "M30": 1800, "H1": 3600, "H4": 14400, "D1": 86400}
STYLE = 4                        # kiểu ảnh: 2 = nến + dấu mũi tên tròn + vạch giá OP / CL / SL / TP, cỡ 8K; 3 = thêm tiền ở TP / SL và số lot;
                                 # 4 = thêm tiền lời / lỗ ở CL


class TradeShots:
    def __init__(self, mt5, lock, folder):
        self.mt5, self.lock = mt5, lock
        self.dir = os.path.join(folder, "anh_lenh")
        self.path = os.path.join(folder, "anh_lenh.json")
        self.q = queue.Queue()
        self.busy = ""
        self.last_error = ""
        self.cfg = {"on": True, "tf": "M15"}
        self.index = {}            # "ticket" -> {"symbol", "side", "in": {t, file}, "out": {t, file, net}}
        try:
            with open(self.path, encoding="utf-8") as f:
                d = json.load(f)
            self.cfg.update({k: v for k, v in (d.get("cfg") or {}).items() if k in self.cfg})
            self.index = d.get("index") or {}
        except (OSError, ValueError):
            pass
        self._ilock = threading.Lock()
        self._rlock = threading.Lock()
        self._bad = {}             # (ticket, kind) -> lúc vẽ lại không được: 10 phút sau mới thử tiếp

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
    def _tf_for(self, start, end, base=None):
        """Khung nến cho ảnh: khung gốc; lệnh giữ lâu thì lên khung lớn hơn để thấy cả điểm vào lẫn điểm ra."""
        tfs = list(TF_LIST[TF_LIST.index(base or self.cfg["tf"]):]) + ["D1"]
        for tf in tfs:
            if (end - start) / SEC[tf] <= 40:
                return tf
        return tfs[-1]

    def _bars(self, sym, tf, t_in, t_out):
        """Các nến hiện trong ảnh: trước lúc vào ít nhất 12 nến (lệnh giữ lâu thì nhiều hơn), sau lúc đóng tối đa 8 nến, tổng ít nhất 36 nến (nếu có)."""
        m = self.mt5
        n = int(min(5000, max(60, (time.time() + 14 * 3600 - t_in) / SEC[tf] + 60)))      # giờ server có thể lệch UTC vài giờ
        with self.lock:
            rates = m.copy_rates_from_pos(sym, getattr(m, "TIMEFRAME_" + tf), 0, n)
            si = m.symbol_info(sym)
        bars = [{"t": int(r["time"]), "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]),
                 "c": float(r["close"])} for r in (rates if rates is not None else [])]
        i_in = max([i for i, b in enumerate(bars) if b["t"] <= t_in] or [-1])
        if len(bars) < 10 or i_in < 0:
            raise RuntimeError("chưa đủ nến " + tf)
        if t_out:
            i_out = max(i for i, b in enumerate(bars) if b["t"] <= max(t_in, t_out))
            end = min(len(bars), i_out + 9)
        else:
            end = i_in + 1                                # ảnh lúc vào: tới nến vào lệnh
        lead = max(12, math.ceil((end - i_in) * 0.36))        # chừa bên trái đủ rộng cho ô TP / SL / OP, dấu vào không bị ô che
        start = max(0, min(i_in - lead, end - 36))
        return bars[start:end], int(getattr(si, "digits", 2) or 2) if si else 2

    def _money(self, sym, side, vol, price, *levels):
        """Lời / lỗ theo tiền tài khoản nếu giá chạm từng mức (None: không tính được), và ký hiệu tiền."""
        m, out, cur = self.mt5, [], "$"
        with self.lock:
            for p in levels:
                v = None
                if p > 0 and vol > 0:
                    try:
                        v = m.order_calc_profit(m.ORDER_TYPE_BUY if side == "BUY" else m.ORDER_TYPE_SELL, sym, float(vol), float(price), float(p))
                    except Exception:
                        v = None
                out.append(None if v is None else round(float(v), 2))
            try:
                c = str(m.account_info().currency or "USD")
                cur = "$" if c == "USD" else c
            except Exception:
                pass
        return out, cur

    def _deals(self, ticket):
        """Từ lịch sử MT5: {vol: số lot lúc vào (đóng một phần vẫn là số lot ban đầu), price, time, net của lần đóng}. Thiếu gì thì không có mục đó."""
        m, r = self.mt5, {}
        try:
            with self.lock:
                ds = m.history_deals_get(position=int(ticket)) or ()
            vol = round(sum(d.volume for d in ds if d.entry == m.DEAL_ENTRY_IN), 3)
            if vol > 0:
                r["vol"] = vol
            outs = [d for d in ds if d.entry != m.DEAL_ENTRY_IN]
            if outs:
                z = max(outs, key=lambda d: d.time)
                r.update(price=float(z.price), time=int(z.time),
                         net=round(sum(d.profit + d.swap + d.commission + getattr(d, "fee", 0.0) for d in ds), 2))
        except Exception:
            pass
        return r

    def _draw(self, kind, ticket, sym, side, vol, t_in, price, sl, tp, t_out=0, price_out=0.0, net=0.0):
        import chup_bieu_do
        tf = self.cfg["tf"] if kind == "in" else self._tf_for(t_in, t_out)
        bars, digits = self._bars(sym, tf, t_in, t_out if kind == "out" else 0)
        (sl_m, tp_m), cur = self._money(sym, side, vol, price, sl, tp)
        info = {}
        jpg = chup_bieu_do.trade_shot(bars, {"type": side, "price_open": price, "sl": sl, "tp": tp, "volume": vol,
                                             "sl_money": sl_m, "tp_money": tp_m, "cur": cur},
                                      {"in": {"t": t_in}, "out": {"t": t_out, "price": price_out, "net": net} if kind == "out" else None},
                                      digits, info=info)
        os.makedirs(self.dir, exist_ok=True)
        fname = f"{ticket}_{kind}.jpg"
        tmp = os.path.join(self.dir, fname + ".tmp")
        with open(tmp, "wb") as f:
            f.write(jpg)
        os.replace(tmp, os.path.join(self.dir, fname))
        with self._ilock:
            it = self.index.setdefault(str(ticket), {"symbol": sym, "side": side})
            at = (it.get(kind) or {}).get("at") or int(time.time())       # vẽ lại ảnh cũ: vẫn tính 45 ngày từ lần chụp đầu
            it[kind] = {"t": t_out if kind == "out" else t_in, "file": fname, "tf": tf, "at": at, "v": STYLE, "w": info.get("w", 0),
                        "sl": sl, "tp": tp}
            if kind == "out":
                it["out"]["net"] = net
        self._save()

    def _shoot(self, kind, ticket, p, deal):
        self.busy = "Đang chụp ảnh lệnh #" + str(ticket)
        h = self._deals(ticket)
        d = dict(deal or {}, **{k: h[k] for k in ("price", "time", "net") if k in h})
        vol = h.get("vol") or float(p.get("volume") or 0)
        self._draw(kind, ticket, p["symbol"], p["side"], vol, int(p.get("time") or time.time()), float(p["price"]),
                   float(p.get("sl") or 0), float(p.get("tp") or 0),
                   int(d.get("time") or time.time()), float(d.get("price") or p["price"]), float(d.get("net") or 0))

    # ----- ảnh chụp theo kiểu cũ: vẽ lại kiểu mới khi app hỏi tới -----
    def is_old(self, ticket, kind):
        e = (self.index.get(str(ticket)) or {}).get(kind) or {}
        return bool(e) and e.get("v") != STYLE and time.time() - self._bad.get((ticket, kind), 0) > 600

    def redraw(self, ticket, kind, t):
        """t: lệnh đã đóng lấy từ lịch sử MT5 {symbol, side, volume, time_in, price_in, sl, tp, time_out, price_out, net}. Không vẽ được thì giữ ảnh cũ."""
        with self._rlock:
            if not self.is_old(ticket, kind):
                return
            try:
                it = self.index.get(str(ticket)) or {}
                net, e = float(t["net"] if "net" in t else (it.get("out") or {}).get("net") or 0), it.get(kind) or {}
                sl, tp = (e[k] if k in e else float(t.get(k) or 0) for k in ("sl", "tp"))      # lần chụp trước có ghi SL / TP thì dùng lại
                self._draw(kind, ticket, t["symbol"], t["side"], float(t.get("volume") or 0), int(t["time_in"]), float(t["price_in"]),
                           sl, tp, int(t["time_out"]), float(t["price_out"]), net)
            except Exception as e:
                self._bad[(ticket, kind)] = time.time()
                self.last_error = "Vẽ lại ảnh lệnh #" + str(ticket) + ": " + str(e)[:200]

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
