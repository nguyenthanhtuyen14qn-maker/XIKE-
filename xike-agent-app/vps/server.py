"""XIKE MT5 Bridge — cầu nối giữa app XIKE và MetaTrader 5 trên VPS Windows.

Cổng (mọi cổng cần header X-Token, trừ OPTIONS):
  GET  /health            trạng thái MT5
  POST /login             đăng nhập tài khoản MT5 {login, password, server}
  POST /logout            ngắt MT5
  GET  /account           số dư, vốn, ký quỹ
  GET  /positions         lệnh đang mở
  GET  /history?days=7&limit=100   lệnh đã đóng (srv_offset: giờ server lệch UTC, giây)
  POST /order             đặt lệnh thị trường
  POST /close             đóng lệnh theo ticket

  GET  /candles?symbol=XAUUSD&tf=M15&count=500   nến cho biểu đồ XIKE
  GET  /stream?symbol=XAUUSD                      tick trực tiếp (text/event-stream), mỗi tick mới một dòng
  GET  /symbol?symbol=XAUUSD                      thông số mã (cỡ hợp đồng, giá trị tick, lot nhỏ nhất) để tính lot theo rủi ro
  POST /order  {kind: market|limit|stop, price}   lệnh thị trường hoặc lệnh chờ
  GET  /orders                                    lệnh chờ
  POST /cancel {ticket}                           huỷ lệnh chờ
  POST /modify {ticket, sl, tp}                   sửa SL/TP lệnh đang mở (hoà vốn: sl = giá vào)
  POST /close  {ticket, volume?}                  đóng lệnh, có volume thì đóng một phần
  GET/POST /alerts                                cảnh báo về điện thoại qua ntfy (canh_bao.py), báo cáo tuần (bao_cao.py)
  GET  /widget                                    số liệu gọn cho widget màn hình chính (giá, Kết quả XIKE, lệnh mở)
  GET  /backup  (?info=1)                         sao lưu cài đặt để app cất trên điện thoại (chuyển sang VPS mới)
  POST /restore {data, from}                      khôi phục cài đặt từ bản sao lưu của app

Hai chế độ (biến XIKE_MODE):
  mt5     (mặc định) qua MetaTrader 5 trên VPS Windows
  exness  qua Exness Trader API, không cần MT5, chạy được trên Linux (xem exness_bridge.py)

Chạy:  set XIKE_TOKEN=chuoi-dai-ngau-nhien  &&  python server.py
"""
import gzip
import hmac
import json
import math
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone

from flask import Flask, Response, jsonify, request, send_file

MODE = os.environ.get("XIKE_MODE", "mt5").strip().lower()
if MODE == "exness":
    mt5 = None                     # không cần MetaTrader5
else:
    import MetaTrader5 as mt5

TOKEN = os.environ.get("XIKE_TOKEN", "").strip()
MT5_PATH = os.environ.get("MT5_PATH", "").strip()            # đường dẫn terminal64.exe, để trống = tự tìm
PORT = int(os.environ.get("XIKE_PORT", "8787"))
HOST = os.environ.get("XIKE_HOST", "127.0.0.1")               # 127.0.0.1 khi dùng Cloudflare Tunnel / Caddy
MAX_LOT = float(os.environ.get("XIKE_MAX_LOT", "0") or 0)    # 0 = không giới hạn lot (Bảo vệ tài khoản đã chặn theo % rủi ro)
# Giữ đúng chữ hoa/thường như trong MT5 (Exness Standard: XAUUSDm). So khớp không phân biệt hoa/thường.
ALLOWED = {s.strip() for s in os.environ.get("XIKE_SYMBOLS", "XAUUSD").split(",") if s.strip()}
ALLOWED_BY_KEY = {s.lower(): s for s in ALLOWED}
MAGIC = 14014
HIST_LIMIT = 100

app = Flask(__name__)
EXN = None                       # ExnessBridge khi MODE == "exness" (tạo trong main)


def exn_route(name, args=None, data=None):
    """Chuyển request sang Exness API; trả response Flask."""
    from exness_bridge import handle
    code, out = handle(EXN, name, args or {}, data or {}, ALLOWED_BY_KEY, MAX_LOT, SEEN)
    return jsonify(out), code
LOCK = threading.Lock()          # thư viện MetaTrader5 không an toàn khi gọi song song
SEEN = {}                        # client_id -> kết quả, chặn gửi trùng
LOGIN_FAILS = []                 # thời điểm đăng nhập sai, chặn đoán mật khẩu


def ok(data, code=200):
    return jsonify(data), code


def err(msg, code=400, **extra):
    body = {"ok": False, "error": msg}
    body.update(extra)
    return jsonify(body), code


@app.after_request
def cors(resp):
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "X-Token, Content-Type"
    resp.headers["Access-Control-Allow-Methods"] = "GET, POST, OPTIONS"
    resp.headers["Access-Control-Max-Age"] = "600"
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.before_request
def check_token():
    if request.method == "OPTIONS":
        return ("", 204)
    got = request.headers.get("X-Token", "")
    if not hmac.compare_digest(got.encode(), TOKEN.encode()):
        return err("Sai token", 401)
    return None


def body():
    """Nội dung JSON gửi lên, luôn là một bảng khoá → giá trị (gửi kiểu khác thì coi như trống)."""
    b = request.get_json(silent=True)
    return b if isinstance(b, dict) else {}


def finite(*xs):
    """Mọi số đều là số thật (không phải NaN / vô cực): lệnh có số hỏng thì không bao giờ được gửi đi."""
    return all(math.isfinite(x) for x in xs)


def mt5_error():
    code, text = mt5.last_error()
    return f"{code} {text}"


def ensure_mt5():
    """Mở kết nối tới terminal MT5 nếu chưa có. Trả về chuỗi lỗi hoặc None."""
    if mt5.terminal_info() is not None:
        return None
    started = mt5.initialize(path=MT5_PATH) if MT5_PATH else mt5.initialize()
    if not started:
        return "Không mở được MT5 (" + mt5_error() + ")"
    return None


def need_account():
    """Dùng cho các cổng cần đã đăng nhập. Trả về (None, info) hoặc (response lỗi, None)."""
    e = ensure_mt5()
    if e:
        return err("MT5 chưa sẵn sàng", 503, detail=e), None
    info = mt5.account_info()
    if info is None or not info.login:
        return err("Chưa đăng nhập tài khoản MT5", 503, detail="Vào app, mục Đăng nhập MT5"), None
    term = mt5.terminal_info()
    if term is not None and not term.connected:
        return err("MT5 mất kết nối tới server broker", 503, detail=info.server), None
    return None, info


def account_dict(a):
    return {
        "login": a.login, "name": a.name, "server": a.server, "currency": a.currency,
        "balance": a.balance, "equity": a.equity, "margin": a.margin,
        "margin_free": a.margin_free, "profit": a.profit, "leverage": a.leverage,
        "trade_allowed": bool(a.trade_allowed),
    }


@app.get("/ping")
def ping():
    """Canh gác (canh_gac.py) hỏi cầu nối còn trả lời không. Không đụng tới MT5, nên MT5 chậm không bị tưởng là cầu nối treo."""
    return ok({"ok": True})


@app.get("/health")
def health():
    if EXN:
        return exn_route("health")
    with LOCK:
        e = ensure_mt5()
        if e:
            return err("MT5 chưa sẵn sàng", 503, detail=e)
        ver = mt5.version() or (0, 0, "")
        term = mt5.terminal_info()
        acc = mt5.account_info()
        return ok({
            "ok": True, "build": ver[1],
            "connected": bool(term and term.connected),
            "trade_allowed": bool(term and term.trade_allowed),     # nút Algo Trading
            "trade_expert": bool(acc and getattr(acc, "trade_expert", True)),   # broker cho đặt lệnh tự động
            "login": acc.login if acc else 0,
            "server": acc.server if acc else "",
        })


@app.post("/login")
def login():
    if EXN:
        return exn_route("login", data=body())
    b = body()
    now = time.time()
    LOGIN_FAILS[:] = [t for t in LOGIN_FAILS if now - t < 600]
    if len(LOGIN_FAILS) >= 5:
        return err("Sai quá nhiều lần, thử lại sau 10 phút", 429)
    try:
        acc_no = int(str(b.get("login", "")).strip())
    except ValueError:
        return err("Số tài khoản phải là số")
    password = str(b.get("password", ""))
    server = str(b.get("server", "")).strip()
    if acc_no <= 0 or not password or not server:
        return err("Cần đủ số tài khoản, mật khẩu và server")
    with LOCK:
        e = ensure_mt5()
        if e:
            return err("MT5 chưa sẵn sàng", 503, detail=e)
        if not mt5.login(acc_no, password=password, server=server, timeout=20000):
            LOGIN_FAILS.append(now)
            return err("Đăng nhập thất bại: " + mt5_error() + ". Kiểm tra số tài khoản, mật khẩu, tên server", 400)
        a = mt5.account_info()
        term = mt5.terminal_info()
    if a is None:
        return err("Đã đăng nhập nhưng chưa đọc được tài khoản", 503, detail=mt5_error())
    out = account_dict(a)
    out.update({"ok": True, "algo_trading": bool(term and term.trade_allowed)})
    return ok(out)


@app.post("/logout")
def logout():
    if EXN:
        return exn_route("logout")
    with LOCK:
        mt5.shutdown()
    return ok({"ok": True})


@app.get("/account")
def account():
    if EXN:
        return exn_route("account")
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        return ok(account_dict(a))


@app.get("/positions")
def positions():
    if EXN:
        return exn_route("positions")
    with LOCK:
        bad, _ = need_account()
        if bad:
            return bad
        ps = mt5.positions_get() or ()
    return ok([{
        "ticket": p.ticket, "symbol": p.symbol,
        "type": "BUY" if p.type == mt5.POSITION_TYPE_BUY else "SELL",
        "volume": p.volume, "price_open": p.price_open, "price_current": p.price_current,
        "sl": p.sl, "tp": p.tp, "profit": p.profit, "swap": p.swap, "time": p.time,
        # phân tích của luồng cảnh báo: % đã đi tới TP, dấu hiệu quay đầu gần nhất
        "watch": ALERTS.watch_info(p.ticket) if ALERTS else None,
    } for p in ps])


OFF_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "gio_server.json")


_OFF_LIVE = [None]               # độ lệch đo được khi giá đang chạy (giây), None = chưa đo được từ lúc bật cầu nối
_OFF_TICK = {}                   # mã -> (mốc tick mới nhất, lúc VPS thấy tick đó, độ lệch của lần trước)


def off_sample(now=None):
    """Đo giờ server MT5 lệch UTC từ tick VỪA TỚI (gọi khi đang giữ LOCK, vài giây một lần).
    Chỉ tính khi thấy giá nhảy giữa hai lần xem gần nhau, và hai lần nhảy liền cho cùng một độ lệch. Lúc thị trường nghỉ
    (5–6h sáng, cuối tuần) tick đứng yên: không đo, vì tick cũ vài tiếng trông y như server lệch vài tiếng
    (cách đo cũ mắc lỗi này: cứ mỗi 30 phút lại ghi một độ lệch sai, làm lệnh bị tính sang ngày khác)."""
    now = time.time() if now is None else now
    for sym in sorted(ALLOWED):
        try:
            tk = mt5.symbol_info_tick(sym)
        except Exception:
            tk = None
        if not tk or not tk.time:
            continue
        ms = int(getattr(tk, "time_msc", 0) or 0) or int(tk.time) * 1000
        old = _OFF_TICK.get(sym)
        if old is None or ms == old[0] or now - old[1] > 60:
            if old is None or ms != old[0]:
                _OFF_TICK[sym] = (ms, now, None)         # lần đầu, hoặc lâu không xem: chưa biết tick này tới lúc nào
            else:
                _OFF_TICK[sym] = (ms, now, old[2])       # giá đứng yên: chỉ ghi lại lúc xem
            continue
        d = ms / 1000.0 - now
        off = int(round(d / 1800.0) * 1800)
        good = abs(off) <= 14 * 3600 and abs(d - off) < 120
        _OFF_TICK[sym] = (ms, now, off if good else None)
        if good and old[2] == off:
            if _OFF_LIVE[0] != off:
                _OFF_LIVE[0] = off
                try:
                    tmp = OFF_FILE + ".tmp"
                    with open(tmp, "w", encoding="utf-8") as f:
                        json.dump({"offset": off, "at": int(now), "v": 2}, f)
                    os.replace(tmp, OFF_FILE)
                except OSError:
                    pass
            return off
    return None


def off_loop():
    """Luồng nền đo độ lệch giờ: nhanh trong 2 phút đầu (tới khi đo được), rồi 5 giây một lần."""
    t0 = time.time()
    while True:
        try:
            with LOCK:
                if mt5.terminal_info() is not None:
                    off_sample()
        except Exception:
            pass
        time.sleep(0.5 if _OFF_LIVE[0] is None and time.time() - t0 < 120 else 5)


def srv_offset():
    """Giờ MT5 trả về là giờ của server broker: độ lệch so với UTC (giây). Dùng số đo lúc giá đang chạy (off_sample);
    chưa đo được thì dùng số lưu lần trước. None = chưa biết."""
    if _OFF_LIVE[0] is not None:
        return _OFF_LIVE[0]
    try:
        with open(OFF_FILE, encoding="utf-8") as f:
            d = json.load(f)
        off = int(d["offset"])
    except Exception:
        return None
    # Tệp của bản cũ có thể đã lưu số đo sai lúc thị trường nghỉ: chỉ tin múi giờ thật của sàn (UTC+0 tới UTC+3)
    if d.get("v") == 2 or (0 <= off <= 3 * 3600 and off % 3600 == 0):
        return off
    return None


@app.get("/balance_days")
def balance_days():
    """📈 Đường vốn cho Nhật Ký: số dư cuối mỗi ngày (giờ VN) trong ?days= ngày gần nhất (1–365, mặc định 90)."""
    if EXN:
        return err("Đường vốn chỉ có ở chế độ MT5", 501)
    import bao_cao
    try:
        days = max(1, min(365, int(request.args.get("days", "90"))))
    except ValueError:
        days = 90
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        off = srv_offset_cached() or 0
        bal, cur = float(a.balance), a.currency
    return ok({"ok": True, "currency": cur, "balance": bal, "days": bao_cao.balance_days(mt5, LOCK, days, off, bal)})


@app.get("/history")
def history():
    if EXN:
        return exn_route("history", args=request.args)
    try:
        days = max(1, min(90, int(request.args.get("days", "7"))))
    except ValueError:
        days = 7
    try:   # app cần đủ lệnh để làm thống kê; mặc định vẫn 100 lệnh gần nhất
        limit = max(1, min(2000, int(request.args.get("limit", str(HIST_LIMIT)))))
    except ValueError:
        limit = HIST_LIMIT
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        off = srv_offset()
        end = datetime.now(timezone.utc) + timedelta(days=1)
        deals = mt5.history_deals_get(end - timedelta(days=days + 1), end) or ()
        # Lệnh (order) mở vị thế: lấy SL/TP lúc vào lệnh
        try:
            horders = mt5.history_orders_get(end - timedelta(days=days + 2), end) or ()
        except Exception:
            horders = ()
    first_order = {}
    for o in horders:
        pid = getattr(o, "position_id", 0)
        if pid and (pid not in first_order or o.time_setup < first_order[pid].time_setup):
            first_order[pid] = o
    opens, closes = {}, []
    for d in deals:
        if d.type not in (mt5.DEAL_TYPE_BUY, mt5.DEAL_TYPE_SELL):
            continue                                   # bỏ nạp/rút tiền
        if d.entry == mt5.DEAL_ENTRY_IN:
            opens[d.position_id] = d
        elif d.entry in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY, mt5.DEAL_ENTRY_INOUT):
            closes.append(d)
    trades, net_all = [], 0.0
    for d in closes:
        o = opens.get(d.position_id)
        net = d.profit + d.commission + d.swap + getattr(d, "fee", 0.0)
        if o is not None:
            net += o.commission + getattr(o, "fee", 0.0)
        net_all += net
        fo = first_order.get(d.position_id)
        trades.append({
            "ticket": d.position_id, "symbol": d.symbol,
            # deal đóng ngược chiều lệnh: deal SELL đóng lệnh BUY
            "side": "BUY" if d.type == mt5.DEAL_TYPE_SELL else "SELL",
            "volume": d.volume, "price_in": o.price if o else 0, "price_out": d.price,
            "net": round(net, 2), "time_out": d.time, "time_in": o.time if o else 0,
            # chi tiết cho trang lệnh đã đóng trong app
            "profit": round(d.profit, 2), "swap": round(d.swap + (o.swap if o else 0), 2),
            "commission": round(d.commission + getattr(d, "fee", 0.0) + ((o.commission + getattr(o, "fee", 0.0)) if o else 0), 2),
            "reason": int(getattr(d, "reason", -1)), "comment": str(getattr(o, "comment", "") or getattr(d, "comment", "") or "")[:40],
            "sl": float(getattr(fo, "sl", 0) or 0), "tp": float(getattr(fo, "tp", 0) or 0),
        })
        if SHOTS is not None:
            fl = SHOTS.flags(d.position_id)
            if fl:
                trades[-1]["img"] = fl
    trades.sort(key=lambda t: t["time_out"], reverse=True)
    out = {"count": len(trades), "net": round(net_all, 2), "currency": a.currency, "trades": trades[:limit]}
    if off is not None:
        out["srv_offset"] = off      # giờ trong trades = giờ UTC thật + srv_offset
    return ok(out)


TF_MT5 = {"M1": "TIMEFRAME_M1", "M5": "TIMEFRAME_M5", "M15": "TIMEFRAME_M15", "M30": "TIMEFRAME_M30",
          "H1": "TIMEFRAME_H1", "H4": "TIMEFRAME_H4", "D1": "TIMEFRAME_D1"}


@app.get("/candles")
def candles():
    """Nến cho biểu đồ XIKE: [{t, o, h, l, c, v}] cũ → mới, t là giây UTC.
    Chuyển khung nhanh: ?since=t chỉ trả nến từ thời điểm t (app đã có nến cũ, chỉ ghép phần mới);
    ?fmt=a trả dạng mảng gọn "a": [[t, o, h, l, c, v], ...]; app hỗ trợ nén thì gửi nén gzip (nhẹ ~6 lần)."""
    if EXN:
        return exn_route("candles", args=request.args)
    asked = str(request.args.get("symbol", "")).strip()
    sym = ALLOWED_BY_KEY.get(asked.lower(), "") if asked else next(iter(ALLOWED), "")
    if not sym:
        return err("Mã " + asked + " không được phép trên VPS (XIKE_SYMBOLS)")
    tf = str(request.args.get("tf", "M15")).upper()
    if tf not in TF_MT5:
        return err("Khung thời gian không hỗ trợ: " + tf)
    try:
        count = max(1, min(5000, int(request.args.get("count", "500"))))
    except ValueError:
        count = 500
    try:
        since = int(float(request.args.get("since", "0") or 0))
    except ValueError:
        since = 0
    compact = request.args.get("fmt") == "a"
    digits = 5
    with LOCK:
        bad, _ = need_account()
        if bad:
            return bad
        mt5.symbol_select(sym, True)
        mtf = getattr(mt5, TF_MT5[tf])
        rates = None
        if since > 0:
            # thử lấy ít nến trước: đủ phủ tới since thì khỏi đọc cả 5000 nến
            for n in (16, 300):
                if n >= count:
                    break
                r = mt5.copy_rates_from_pos(sym, mtf, 0, n)
                if r is not None and len(r) and int(r[0]["time"]) <= since:
                    rates = r
                    break
        if rates is None:
            rates = mt5.copy_rates_from_pos(sym, mtf, 0, count)
        if compact:
            info = mt5.symbol_info(sym)
            digits = int(getattr(info, "digits", 5) or 5) if info else 5
    if rates is None:
        return err("Không lấy được nến " + sym, 503, detail=mt5_error())
    if since > 0:
        rates = [r for r in rates if int(r["time"]) >= since]
    if compact:
        q = lambda x: round(float(x), digits)
        body = {"ok": True, "symbol": sym, "tf": tf, "source": "MT5", "since": since or None,
                "a": [[int(r["time"]), q(r["open"]), q(r["high"]), q(r["low"]), q(r["close"]), int(r["tick_volume"])] for r in rates]}
    else:
        body = {"ok": True, "symbol": sym, "tf": tf, "source": "MT5",
                "bars": [{"t": int(r["time"]), "o": float(r["open"]), "h": float(r["high"]), "l": float(r["low"]),
                          "c": float(r["close"]), "v": float(r["tick_volume"])} for r in rates]}
    return json_gz(body)


def json_gz(body, code=200):
    """JSON, nén gzip khi app báo nhận được nén (trình duyệt tự giải nén) và dữ liệu đủ lớn."""
    raw = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    resp = Response(raw, status=code, mimetype="application/json")
    if len(raw) > 2048 and "gzip" in request.headers.get("Accept-Encoding", "").lower():
        resp.set_data(gzip.compress(raw, 5))
        resp.headers["Content-Encoding"] = "gzip"
    resp.headers["Vary"] = "Accept-Encoding"
    return resp


STREAM_POLL = 0.05        # đọc tick MT5 mỗi 50 ms
STREAM_LIFE = 600         # mỗi kết nối sống 10 phút rồi app tự nối lại (giải phóng luồng)
STREAM_PING = 5           # giá đứng yên thì 5 giây gửi một dòng ping, để app biết ngay khi kết nối chết
STREAM_MAX = 5
STREAMS = {}              # số thứ tự -> mã trang (cid) của các kết nối đang mở, cũ trước mới sau
STREAM_LK = threading.Lock()
STREAM_SEQ = [0]


def stream_join(cid):
    """Nhận kết nối tick mới. Cùng một trang nối lại (cid giống) thì bỏ kết nối cũ của trang đó; đủ chỗ thì bỏ kết nối cũ nhất.
    Trước đây đủ chỗ là từ chối: điện thoại đổi mạng để lại vài kết nối ma là app hết chỗ, giá bị ngắt mấy phút."""
    with STREAM_LK:
        for k in [k for k, c in STREAMS.items() if cid and c == cid]:
            STREAMS.pop(k, None)
        while len(STREAMS) >= STREAM_MAX:
            STREAMS.pop(next(iter(STREAMS)), None)
        STREAM_SEQ[0] += 1
        STREAMS[STREAM_SEQ[0]] = cid
        return STREAM_SEQ[0]


@app.get("/stream")
def stream():
    """Đẩy tick mới nhất về app ngay khi MT5 nhận được: data: {"t": mili giây, "b": bid, "a": ask}."""
    if EXN:
        return err("Chế độ Exness API chưa có tick trực tiếp, app sẽ tự hỏi giá định kỳ", 501)
    asked = str(request.args.get("symbol", "")).strip()
    sym = ALLOWED_BY_KEY.get(asked.lower(), "") if asked else next(iter(ALLOWED), "")
    if not sym:
        return err("Mã " + asked + " không được phép trên VPS (XIKE_SYMBOLS)")
    with LOCK:
        bad, _ = need_account()
        if bad:
            return bad
        mt5.symbol_select(sym, True)
    me = stream_join(str(request.args.get("cid", ""))[:24])

    def gen():
        try:
            yield f": xike {STREAM_PING}\n\n"
            last, quiet, end = 0, time.time(), time.time() + STREAM_LIFE
            while time.time() < end and me in STREAMS:
                tk = None
                if LOCK.acquire(timeout=2):             # MT5 đang bận việc dài: vẫn gửi ping, app khỏi tưởng mất kết nối
                    try:
                        tk = mt5.symbol_info_tick(sym)
                    finally:
                        LOCK.release()
                if tk is not None and tk.time_msc != last and tk.bid > 0:
                    last = tk.time_msc
                    yield "data: " + json.dumps({"t": int(tk.time_msc), "b": tk.bid, "a": tk.ask}) + "\n\n"
                    quiet = time.time()
                elif time.time() - quiet > STREAM_PING:
                    yield ": ping\n\n"                  # giữ kết nối khi thị trường đứng yên
                    quiet = time.time()
                time.sleep(STREAM_POLL)
        finally:
            with STREAM_LK:
                STREAMS.pop(me, None)

    return Response(gen(), mimetype="text/event-stream",
                    headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


def filling_for(sym_info):
    # Chọn kiểu khớp lệnh broker cho phép (bit 1 = FOK, bit 2 = IOC)
    fm = getattr(sym_info, "filling_mode", 0)
    if fm & 2:
        return mt5.ORDER_FILLING_IOC
    if fm & 1:
        return mt5.ORDER_FILLING_FOK
    return mt5.ORDER_FILLING_RETURN


def remember(cid, result):
    if cid:
        SEEN[cid] = result
        if len(SEEN) > 500:
            for k in list(SEEN)[:250]:
                SEEN.pop(k, None)


# Mã lỗi MT5 hay gặp: giải thích tiếng Việt và cách sửa
RETCODE_VI = {
    10026: "Exness/broker không cho tài khoản này đặt lệnh tự động (AutoTrading disabled by server). "
           "Đặt lệnh bằng tay trong MT5 vẫn được, nhưng lệnh từ app bị chặn. Cách sửa: dùng tài khoản demo, "
           "hỏi hỗ trợ Exness bật giao dịch thuật toán, hoặc chạy cầu nối chế độ Exness API (chay_exness.bat)",
    10027: "MT5 trên VPS đang tắt Algo Trading: bấm nút Algo Trading cho xanh",
    10018: "Thị trường đang đóng cửa",
    10019: "Không đủ tiền ký quỹ cho khối lượng này",
    10014: "Khối lượng (lot) không hợp lệ với mã này",
    10016: "SL hoặc TP không hợp lệ (quá gần giá hoặc sai phía)",
    10017: "Tài khoản đang bị cấm giao dịch (chỉ xem)",
    10044: "Mã này chỉ cho đóng lệnh, không cho mở lệnh mới",
    10030: "Sàn không nhận kiểu khớp lệnh (filling) nào cho mã này",
    10015: "Giá không hợp lệ: giá đặt lệnh chờ quá gần hoặc sai phía giá hiện tại",
    10022: "Sàn không nhận thời hạn của lệnh chờ",
    10029: "Lệnh đang bị khoá sửa vì giá quá gần SL/TP (vùng đóng băng của sàn): đợi giá đi xa hơn rồi thử lại",
    10021: "Chưa có giá: thị trường đang đóng hoặc MT5 mất kết nối",
    10004: "Giá vừa đổi (requote): bấm lại",
    10006: "Sàn từ chối lệnh",
    10013: "Yêu cầu không hợp lệ với sàn",
    10024: "Gửi quá nhiều yêu cầu cùng lúc: đợi vài giây rồi thử lại",
    10031: "MT5 trên VPS mất kết nối tới máy chủ sàn",
    10036: "Lệnh này đã đóng rồi",
}

FILL_NAMES = ("ORDER_FILLING_FOK", "ORDER_FILLING_IOC", "ORDER_FILLING_RETURN")


def send_trade(req, what):
    """Gửi yêu cầu giao dịch tới MT5 (gọi trong LOCK).
    Sàn không nhận kiểu khớp lệnh (mã 10030) thì thử lần lượt kiểu khác: lệnh bị từ chối hẳn nên gửi lại không bị trùng.
    Mỗi lần gửi ghi một dòng vào cửa sổ XIKE Bridge để dễ xem lý do khi lệnh không được."""
    r = mt5.order_send(req)
    if r is not None and r.retcode == 10030 and "type_filling" in req:
        tried = {req["type_filling"]}
        for name in FILL_NAMES:
            f = getattr(mt5, name, None)
            if f is None or f in tried:
                continue
            tried.add(f)
            r = mt5.order_send(dict(req, type_filling=f))
            if r is None or r.retcode != 10030:
                break
    try:
        res = "MT5 không phản hồi " + str(mt5_error()) if r is None else f"{r.retcode} {r.comment or ''}".strip()
        print(time.strftime("%H:%M:%S"), "[lệnh]", what, "→", res, flush=True)
    except Exception:
        pass
    return r


def norm_price(info, x):
    """Làm tròn giá theo bước giá của sàn (tick size) và số chữ số của mã."""
    x = float(x or 0)
    if x <= 0:
        return 0.0
    ts = float(getattr(info, "trade_tick_size", 0) or 0)
    if ts > 0:
        x = round(x / ts) * ts
    return round(x, int(getattr(info, "digits", 2)))


def stops_min(info):
    """Khoảng cách tối thiểu sàn yêu cầu giữa giá và SL/TP / giá lệnh chờ (0 = không yêu cầu)."""
    return float(getattr(info, "trade_stops_level", 0) or 0) * float(getattr(info, "point", 0) or 0)


def trade_block(a):
    """Câu giải thích nếu MT5/broker không cho giao dịch tự động, ngược lại None (không cần yêu cầu HTTP)."""
    term = mt5.terminal_info()
    if not (term and term.trade_allowed):
        return "MT5 đang tắt Algo Trading. Bật nút Algo Trading trên VPS."
    if not getattr(a, "trade_expert", True):
        return RETCODE_VI[10026]
    if not getattr(a, "trade_allowed", True):
        return RETCODE_VI[10017]
    return None


def trade_guard(a):
    """Trả response lỗi nếu MT5/broker không cho giao dịch tự động, ngược lại None."""
    term = mt5.terminal_info()
    if not (term and term.trade_allowed):
        return err("MT5 đang tắt Algo Trading. Bật nút Algo Trading trên VPS.", 503)
    if not getattr(a, "trade_expert", True):
        return err(RETCODE_VI[10026], 403, retcode=10026)
    if not getattr(a, "trade_allowed", True):
        return err(RETCODE_VI[10017], 403, retcode=10017)
    return None


def send_fail(r, default):
    if r is None:
        return err("MT5 không phản hồi", 503, detail=mt5_error())
    vi = RETCODE_VI.get(r.retcode)
    return err(vi + " (" + (r.comment or "") + ")" if vi else (r.comment or default), 400, retcode=r.retcode)


def snap_volume(info, vol):
    step = getattr(info, "volume_step", 0.01) or 0.01
    return round(math.floor(vol / step + 1e-9) * step, 8)


@app.get("/symbol")
def symbol_spec():
    if EXN:
        return err("Chế độ Exness API chưa có thông số mã", 501)
    asked = str(request.args.get("symbol", "")).strip()
    sym = ALLOWED_BY_KEY.get(asked.lower(), "") if asked else next(iter(ALLOWED), "")
    if not sym:
        return err("Mã " + asked + " không được phép trên VPS (XIKE_SYMBOLS)")
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        mt5.symbol_select(sym, True)
        i = mt5.symbol_info(sym)
        tk = mt5.symbol_info_tick(sym)
    if i is None:
        return err("Không có thông tin mã " + sym, 503)
    return ok({
        "ok": True, "symbol": sym, "digits": i.digits, "point": i.point,
        "contract_size": i.trade_contract_size, "tick_size": i.trade_tick_size,
        "tick_value": i.trade_tick_value, "tick_value_loss": getattr(i, "trade_tick_value_loss", i.trade_tick_value),
        "volume_min": i.volume_min, "volume_step": i.volume_step, "volume_max": i.volume_max,
        "stops_level": i.trade_stops_level, "max_lot": MAX_LOT or None,
        "bid": tk.bid if tk else 0, "ask": tk.ask if tk else 0,
        "balance": a.balance, "equity": a.equity, "currency": a.currency,
    })


@app.post("/order")
def order():
    if EXN:
        return exn_route("order", data=body())
    b = body()
    cid = str(b.get("client_id", ""))[:40]
    if cid and cid in SEEN:
        return ok(SEEN[cid])
    asked = str(b.get("symbol", "")).strip()
    sym = ALLOWED_BY_KEY.get(asked.lower(), "")
    side = b.get("side")
    try:
        vol = round(float(b.get("volume", 0)), 2)
        sl = float(b.get("sl", 0))
        tp = float(b.get("tp", 0) or 0)
        if not finite(vol, sl, tp):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return err("Số liệu lệnh không hợp lệ")
    if not sym:
        return err("Mã " + asked + " không được phép trên VPS (XIKE_SYMBOLS: " + ", ".join(sorted(ALLOWED)) + ")")
    if side not in ("BUY", "SELL"):
        return err("Hướng lệnh phải là BUY hoặc SELL")
    if vol <= 0:
        return err("Lot phải lớn hơn 0")
    if MAX_LOT > 0 and vol > MAX_LOT:
        return err(f"Lot phải trong khoảng 0.01 – {MAX_LOT:g} (giới hạn VPS, XIKE_MAX_LOT trong chay.bat)")
    if sl <= 0:
        return err("Thiếu SL")
    kind = str(b.get("kind", "market")).lower()
    if kind not in ("market", "limit", "stop"):
        return err("Loại lệnh phải là market, limit hoặc stop")
    try:
        entry = float(b.get("price", 0) or 0)
        if not finite(entry):
            raise ValueError
    except (TypeError, ValueError):
        return err("Giá đặt lệnh chờ không hợp lệ")
    if kind != "market" and entry <= 0:
        return err("Lệnh chờ cần giá đặt")
    # 🧠 đề xuất của Agent: SL / TP VPS tự đặt (20 / 20 giá) thì tính lại theo giá lúc bấm ✅ (hỏi trước khi giữ LOCK)
    gaps = AGENT.order_gaps(cid, sym, side) if AGENT is not None and kind == "market" else {}
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        bad = trade_guard(a)
        if bad:
            return bad
        if not mt5.symbol_select(sym, True):
            return err("Không chọn được mã " + sym, 503, detail=mt5_error())
        info = mt5.symbol_info(sym)
        tick = mt5.symbol_info_tick(sym)
        if info is None or tick is None:
            return err("Không có giá cho " + sym, 503)
        buy = side == "BUY"
        mkt = tick.ask if buy else tick.bid
        sl, tp = norm_price(info, sl), norm_price(info, tp)
        if kind == "market":
            price = mkt
        else:
            price = norm_price(info, entry)
            # Limit: mua dưới / bán trên giá hiện tại. Stop: mua trên / bán dưới giá hiện tại.
            below = (kind == "limit") == buy
            if below and price >= mkt:
                return err(f"Giá {kind.upper()} {side} phải thấp hơn giá hiện tại {mkt}")
            if not below and price <= mkt:
                return err(f"Giá {kind.upper()} {side} phải cao hơn giá hiện tại {mkt}")
        if gaps.get("sl") or gaps.get("tp"):
            # giá đã chạy qua SL hoặc TP lúc soạn: nhận định cũ không còn đúng, không đuổi theo giá
            if (sl - price if buy else price - sl) >= 0 or (tp and (price - tp if buy else tp - price) >= 0):
                return err(f"Giá đã chạy từ {gaps.get('price')} tới {price}, qua mức SL / TP của đề xuất: không gửi. Hỏi Agent soạn lại")
            if gaps.get("sl"):
                sl = norm_price(info, price - gaps["sl"] if buy else price + gaps["sl"])
            if gaps.get("tp"):
                tp = norm_price(info, price + gaps["tp"] if buy else price - gaps["tp"])
        if (buy and sl >= price) or (not buy and sl <= price):
            return err(f"SL sai phía giá vào {price}")
        if tp and ((buy and tp <= price) or (not buy and tp >= price)):
            return err(f"TP sai phía giá vào {price}")
        gap = stops_min(info)
        if gap > 0:
            if kind != "market" and abs(price - mkt) < gap:
                return err(f"Giá đặt lệnh chờ phải cách giá hiện tại {mkt} ít nhất {gap:g} (mức tối thiểu của sàn)")
            if abs(price - sl) < gap or (tp and abs(tp - price) < gap):
                return err(f"SL/TP phải cách giá vào ít nhất {gap:g} (mức tối thiểu của sàn)")
        if GUARD is not None:                     # 🛡️ luật bảo vệ tài khoản (lỗ ngày, thua liên tiếp, rủi ro mỗi lệnh)
            why = GUARD.check_order_locked(sym, buy, vol, price, sl, info)
            if why:
                return err(why, 403, guard=True)
        if kind == "market":
            req = {
                "action": mt5.TRADE_ACTION_DEAL, "symbol": sym, "volume": vol,
                "type": mt5.ORDER_TYPE_BUY if buy else mt5.ORDER_TYPE_SELL,
                "price": price, "sl": sl, "tp": tp, "deviation": 30, "magic": MAGIC,
                "comment": str(b.get("comment", "XIKE"))[:20],
                "type_time": mt5.ORDER_TIME_GTC, "type_filling": filling_for(info),
            }
        else:
            otype = {("limit", True): mt5.ORDER_TYPE_BUY_LIMIT, ("limit", False): mt5.ORDER_TYPE_SELL_LIMIT,
                     ("stop", True): mt5.ORDER_TYPE_BUY_STOP, ("stop", False): mt5.ORDER_TYPE_SELL_STOP}[(kind, buy)]
            em = int(getattr(info, "expiration_mode", 1) or 1)      # bit 1: sàn nhận lệnh chờ không thời hạn (GTC)
            req = {
                "action": mt5.TRADE_ACTION_PENDING, "symbol": sym, "volume": vol, "type": otype,
                "price": price, "sl": sl, "tp": tp, "magic": MAGIC,
                "comment": str(b.get("comment", "XIKE"))[:20],
                "type_time": mt5.ORDER_TIME_GTC if em & 1 else mt5.ORDER_TIME_DAY, "type_filling": mt5.ORDER_FILLING_RETURN,
            }
        r = send_trade(req, f"/order {kind} {side} {vol} {sym} @ {price} SL {sl} TP {tp}")
    ok_codes = (mt5.TRADE_RETCODE_DONE, getattr(mt5, "TRADE_RETCODE_PLACED", 10008))
    if r is None or r.retcode not in ok_codes:
        return send_fail(r, "Lệnh bị từ chối")
    out = {"ok": True, "ticket": r.order, "price": r.price or price, "retcode": r.retcode, "kind": kind, "sl": sl, "tp": tp}
    remember(cid, out)
    if gaps.get("sl") or gaps.get("tp"):
        try:
            AGENT.order_sent(cid, price, sl, tp)
        except Exception:
            pass                                 # chỉ là chữ trên thẻ, lệnh đã vào rồi
    return ok(out)


@app.post("/close")
def close():
    if EXN:
        return exn_route("close", data=body())
    b = body()
    cid = str(b.get("client_id", ""))[:40]
    if cid and cid in SEEN:
        return ok(SEEN[cid])
    try:
        ticket = int(b.get("ticket", 0))
    except (TypeError, ValueError):
        return err("Ticket không hợp lệ")
    with LOCK:
        bad, _ = need_account()
        if bad:
            return bad
        ps = mt5.positions_get(ticket=ticket)
        if not ps:
            return err("Không tìm thấy lệnh #" + str(ticket), 404)
        p = ps[0]
        info = mt5.symbol_info(p.symbol)
        tick = mt5.symbol_info_tick(p.symbol)
        is_buy = p.type == mt5.POSITION_TYPE_BUY
        vol = full = p.volume
        if b.get("volume"):
            try:
                want = snap_volume(info, float(b["volume"]))
            except (TypeError, ValueError, OverflowError):
                return err("Khối lượng đóng không hợp lệ")
            vmin = info.volume_min
            if want < vmin:
                return err(f"Khối lượng đóng nhỏ nhất là {vmin} lot")
            if want < p.volume and p.volume - want < vmin - 1e-9:
                return err(f"Phần còn lại phải từ {vmin} lot trở lên")
            vol = min(want, p.volume)
        req = {
            "action": mt5.TRADE_ACTION_DEAL, "symbol": p.symbol, "volume": vol, "position": p.ticket,
            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
            "price": tick.bid if is_buy else tick.ask, "deviation": 30, "magic": MAGIC,
            "comment": "XIKE close", "type_time": mt5.ORDER_TIME_GTC, "type_filling": filling_for(info),
        }
        r = send_trade(req, f"/close #{p.ticket} {vol} lot")
    if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
        return send_fail(r, "Không đóng được lệnh")
    out = {"ok": True, "price": r.price, "volume": vol, "partial": vol < full - 1e-9}
    remember(cid, out)
    return ok(out)


@app.post("/modify")
def modify():
    """Sửa SL/TP của lệnh đang mở. Hoà vốn: gửi sl = giá vào lệnh."""
    if EXN:
        return err("Chế độ Exness API chưa hỗ trợ sửa SL/TP", 501)
    b = body()
    try:
        ticket = int(b.get("ticket", 0))
        sl = float(b.get("sl", 0) or 0)
        tp = float(b.get("tp", 0) or 0)
        if not finite(sl, tp):
            raise ValueError
    except (TypeError, ValueError, OverflowError):
        return err("Số liệu không hợp lệ")
    if sl <= 0:
        return err("SL là bắt buộc")
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        bad = trade_guard(a)
        if bad:
            return bad
        ps = mt5.positions_get(ticket=ticket)
        if not ps:
            return err("Không tìm thấy lệnh #" + str(ticket), 404)
        p = ps[0]
        info = mt5.symbol_info(p.symbol)
        tick = mt5.symbol_info_tick(p.symbol)
        is_buy = p.type == mt5.POSITION_TYPE_BUY
        now = tick.bid if is_buy else tick.ask          # giá đóng lệnh hiện tại
        sl, tp = norm_price(info, sl), norm_price(info, tp)
        if abs(sl - (p.sl or 0)) < 1e-9 and abs(tp - (p.tp or 0)) < 1e-9:
            return ok({"ok": True, "ticket": ticket, "sl": sl, "tp": tp, "same": True})
        if (is_buy and sl >= now) or (not is_buy and sl <= now):
            return err(f"SL sai phía giá hiện tại {now}")
        if tp and ((is_buy and tp <= now) or (not is_buy and tp >= now)):
            return err(f"TP sai phía giá hiện tại {now}")
        gap = stops_min(info)
        if gap > 0 and (abs(now - sl) < gap or (tp and abs(tp - now) < gap)):
            return err(f"SL/TP phải cách giá hiện tại {now} ít nhất {gap:g} (mức tối thiểu của sàn)")
        if GUARD is not None:
            why = GUARD.check_modify_locked(p, sl, info)
            if why:
                return err(why, 403, guard=True)
        r = send_trade({"action": mt5.TRADE_ACTION_SLTP, "symbol": p.symbol, "position": p.ticket,
                        "sl": sl, "tp": tp, "magic": MAGIC}, f"/modify #{p.ticket} SL {sl} TP {tp}")
    if r is not None and r.retcode == 10025:            # không có gì thay đổi: coi như xong
        return ok({"ok": True, "ticket": ticket, "sl": sl, "tp": tp, "same": True})
    if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
        return send_fail(r, "Không sửa được SL/TP")
    return ok({"ok": True, "ticket": ticket, "sl": sl, "tp": tp})


@app.get("/orders")
def orders():
    """Lệnh chờ (Limit/Stop) đang đặt."""
    if EXN:
        return ok([])
    with LOCK:
        bad, _ = need_account()
        if bad:
            return bad
        os_ = mt5.orders_get() or ()
    names = {mt5.ORDER_TYPE_BUY_LIMIT: ("BUY", "LIMIT"), mt5.ORDER_TYPE_SELL_LIMIT: ("SELL", "LIMIT"),
             mt5.ORDER_TYPE_BUY_STOP: ("BUY", "STOP"), mt5.ORDER_TYPE_SELL_STOP: ("SELL", "STOP")}
    out = []
    for o in os_:
        side, kind = names.get(o.type, ("?", "?"))
        out.append({"ticket": o.ticket, "symbol": o.symbol, "type": side, "kind": kind,
                    "volume": o.volume_current, "price": o.price_open, "sl": o.sl, "tp": o.tp, "time": o.time_setup})
    return ok(out)


@app.post("/cancel")
def cancel():
    if EXN:
        return err("Chế độ Exness API chưa hỗ trợ lệnh chờ", 501)
    try:
        ticket = int(body().get("ticket", 0))
    except (TypeError, ValueError):
        return err("Ticket không hợp lệ")
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        bad = trade_guard(a)
        if bad:
            return bad
        r = send_trade({"action": mt5.TRADE_ACTION_REMOVE, "order": ticket}, f"/cancel #{ticket}")
    if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
        return send_fail(r, "Không huỷ được lệnh chờ")
    return ok({"ok": True, "ticket": ticket})


ALERTS = None                    # canh_bao.Alerts, tạo trong main (chế độ MT5)
SHOTS = None                     # anh_lenh.TradeShots: ảnh biểu đồ lúc vào / đóng lệnh (chế độ MT5)


def vps_close(ticket, comment="XIKE cuoi tuan"):
    """VPS tự đóng cả lệnh (tự đóng trước cuối tuần). Trả (thành công, chữ)."""
    with LOCK:
        if ensure_mt5():
            return False, "MT5 chưa sẵn sàng"
        a = mt5.account_info()
        if not (a and a.login):
            return False, "MT5 chưa đăng nhập tài khoản"
        why = trade_block(a)
        if why:
            return False, why
        ps = mt5.positions_get(ticket=ticket)
        if not ps:
            return True, "lệnh đã đóng"
        p = ps[0]
        mt5.symbol_select(p.symbol, True)                # lệnh mở ngoài app có thể ở mã chưa có trong Market Watch
        info = mt5.symbol_info(p.symbol)
        tick = mt5.symbol_info_tick(p.symbol)
        if info is None or tick is None or not (tick.bid and tick.ask):
            return False, "chưa có giá " + p.symbol
        is_buy = p.type == mt5.POSITION_TYPE_BUY
        r = send_trade({
            "action": mt5.TRADE_ACTION_DEAL, "symbol": p.symbol, "volume": p.volume, "position": p.ticket,
            "type": mt5.ORDER_TYPE_SELL if is_buy else mt5.ORDER_TYPE_BUY,
            "price": tick.bid if is_buy else tick.ask, "deviation": 50, "magic": getattr(p, "magic", 0) or MAGIC,
            "comment": str(comment)[:20], "type_time": mt5.ORDER_TIME_GTC, "type_filling": filling_for(info),
        }, f"tự đóng #{p.ticket}")
    if r is None:
        return False, "MT5 không phản hồi"
    if r.retcode != mt5.TRADE_RETCODE_DONE:
        return False, RETCODE_VI.get(r.retcode) or (r.comment or "lỗi " + str(r.retcode))
    return True, "đã đóng giá " + format(r.price, ".2f")


def vps_cancel(ticket):
    with LOCK:
        if ensure_mt5():
            return False, "MT5 chưa sẵn sàng"
        a = mt5.account_info()
        if not (a and a.login):
            return False, "MT5 chưa đăng nhập tài khoản"
        why = trade_block(a)
        if why:
            return False, why
        if not mt5.orders_get(ticket=ticket):
            return True, "lệnh chờ không còn"
        r = send_trade({"action": mt5.TRADE_ACTION_REMOVE, "order": ticket}, f"/cancel #{ticket}")
    if r is None or r.retcode != mt5.TRADE_RETCODE_DONE:
        return False, ((RETCODE_VI.get(r.retcode) or r.comment or "lỗi " + str(r.retcode)) if r is not None else "MT5 không phản hồi")
    return True, "đã huỷ"


@app.route("/alerts", methods=["GET", "POST"])
def alerts():
    if ALERTS is None:
        return err("Cảnh báo chỉ có ở chế độ MT5", 501)
    if request.method == "GET":
        return ok(ALERTS.public())

    def bid_of(sym):
        with LOCK:
            tk = mt5.symbol_info_tick(sym)
        return tk.bid if tk and tk.bid else None
    try:
        return ok(ALERTS.update(body(), bid_of))
    except (TypeError, ValueError) as e:
        return err(str(e) or "Dữ liệu cảnh báo không hợp lệ")


@app.route("/shots", methods=["GET", "POST"])
def shots_cfg():
    """📸 Ảnh lệnh: GET trạng thái, POST {on, tf} (khung nến của ảnh lúc vào lệnh)."""
    if SHOTS is None:
        return err("Ảnh lệnh chỉ có ở chế độ MT5", 501)
    if request.method == "GET":
        return ok(SHOTS.public())
    try:
        return ok(SHOTS.update(body()))
    except (TypeError, ValueError) as e:
        return err(str(e) or "Dữ liệu không hợp lệ")


def closed_trade(ticket):
    """Số liệu một lệnh đã đóng từ lịch sử MT5 (để vẽ lại ảnh). Không đủ thì None."""
    try:
        with LOCK:
            bad, _ = need_account()
            if bad:
                return None
            deals = mt5.history_deals_get(position=ticket) or ()
            orders = mt5.history_orders_get(position=ticket) or ()
    except Exception:
        return None
    ins = [d for d in deals if d.entry == mt5.DEAL_ENTRY_IN]
    outs = [d for d in deals if d.entry in (mt5.DEAL_ENTRY_OUT, mt5.DEAL_ENTRY_OUT_BY, mt5.DEAL_ENTRY_INOUT)]
    if not ins or not outs:
        return None
    a, z = min(ins, key=lambda d: d.time), max(outs, key=lambda d: d.time)
    o = min(orders, key=lambda x: x.time_setup) if orders else None            # SL / TP lúc đặt lệnh
    return {"symbol": a.symbol, "side": "BUY" if a.type == mt5.DEAL_TYPE_BUY else "SELL", "time_in": a.time, "price_in": a.price,
            "volume": round(sum(d.volume for d in ins), 3),
            "net": round(sum(d.profit + d.swap + d.commission + getattr(d, "fee", 0.0) for d in deals), 2), "time_out": z.time, "price_out": z.price, "sl": float(getattr(o, "sl", 0) or 0), "tp": float(getattr(o, "tp", 0) or 0)}


@app.get("/trade_img")
def trade_img():
    """Ảnh biểu đồ của một lệnh: ?ticket=...&kind=in (lúc vào) | out (lúc đóng)."""
    if SHOTS is None:
        return err("Ảnh lệnh chỉ có ở chế độ MT5", 501)
    try:
        ticket = int(request.args.get("ticket", "0"))
    except ValueError:
        return err("Ticket không hợp lệ")
    kind = str(request.args.get("kind", "out"))
    if SHOTS.image_path(ticket, kind) and SHOTS.is_old(ticket, kind):      # ảnh chụp kiểu cũ: vẽ lại theo kiểu mới
        t = closed_trade(ticket)
        if t:
            SHOTS.redraw(ticket, kind, t)
    path = SHOTS.image_path(ticket, kind)
    if not path:
        return err("Lệnh này chưa có ảnh", 404)
    return send_file(path, mimetype="image/jpeg")


WIDGET_D1 = {}                   # mã -> (lúc đọc, giá mở cửa nến ngày D1)


@app.get("/widget")
def widget():
    """📱 Số liệu gọn cho widget màn hình chính (điện thoại hỏi mỗi giây khi màn hình đang sáng):
    giá MT5, giá mở cửa ngày, Kết quả XIKE trên nến vừa đóng, số lệnh mở và tổng lãi/lỗ, bậc Nhật Ký (nk)."""
    if EXN:
        return err("Widget cần chế độ MT5", 501)
    asked = str(request.args.get("symbol", "")).strip()
    sym = ALLOWED_BY_KEY.get(asked.lower(), "") if asked else next(iter(sorted(ALLOWED)), "")
    if not sym:
        return err("Mã " + asked + " không được phép trên VPS (XIKE_SYMBOLS)")
    now = time.time()
    with LOCK:
        bad, a = need_account()
        if bad:
            return bad
        tk = mt5.symbol_info_tick(sym)
        info = mt5.symbol_info(sym)
        ps = mt5.positions_get() or ()
        d1 = WIDGET_D1.get(sym)
        if d1 is None or now - d1[0] > 60:
            r = mt5.copy_rates_from_pos(sym, mt5.TIMEFRAME_D1, 0, 1)
            if r is not None and len(r):
                d1 = WIDGET_D1[sym] = (now, float(r[0]["open"]))
    if tk is None or not tk.bid:
        return err("Chưa có giá " + sym, 503)
    vd = None
    if ALERTS is not None:
        try:
            vd = ALERTS.verdict_for(sym)
        except Exception:
            vd = None
    nk = None
    if AGENT is not None:                       # 📓 bậc Nhật Ký gấp thếp (app gửi Nhật Ký lên VPS qua tab 🧠 Agent)
        try:
            nk = AGENT.tier_info(float(a.balance), a.currency)
        except Exception:
            nk = None
    import canh_bao
    return ok({
        "ok": True, "sym": sym, "t": int(getattr(tk, "time_msc", 0) or tk.time * 1000), "now": int(now * 1000),
        "b": tk.bid, "a": tk.ask, "dg": int(getattr(info, "digits", 2) or 2), "o": d1[1] if d1 else None,
        "n": len(ps), "pl": round(sum(p.profit + p.swap for p in ps), 2), "cur": a.currency,
        "mk": canh_bao.gold_open(now), "vd": vd, "nk": nk,
    })


GUARD = None                     # bao_ve.Guard: luật bảo vệ tài khoản (chế độ MT5)


def srv_offset_cached():
    """Giờ server lệch UTC (giây), chưa đo được thì 0. Luồng off_loop đo liên tục nên không phải hỏi MT5."""
    return srv_offset() or 0


@app.route("/guard", methods=["GET", "POST"])
def guard():
    """🛡️ Bảo vệ tài khoản. GET: luật + tình hình hôm nay. POST: on, day_pct, streak, risk_pct, max_orders (0 = tắt mức đó),
    goal_lock (khoá gốc khi đạt mục tiêu ngày), ext_close (đóng ngay lệnh mở ngoài app), rsi_side (không vào lệnh ngược Stoch RSI M30).
    Sửa luật phải chờ đủ 30 ngày mới có hiệu lực (pending: các luật đã hẹn); gửi đúng mức đang chạy là huỷ hẹn."""
    if GUARD is None:
        return err("Bảo vệ tài khoản chỉ có ở chế độ MT5", 501)
    with LOCK:
        bad, _ = need_account()
    if bad:
        return bad
    if request.method == "GET":
        return ok(GUARD.status())
    try:
        st, msg = GUARD.update(body())
    except (TypeError, ValueError) as e:
        return err(str(e) or "Dữ liệu không hợp lệ")
    return ok(dict(st, msg=msg))


AI = None                        # ai_vps.VpsAI: AI tự phân tích trên VPS (chế độ MT5)


@app.route("/ai", methods=["GET", "POST"])
def ai_cfg():
    """Cấu hình và trạng thái AI trên VPS. POST: on, tf, macd, trix (phân tích khi cắt đường tín hiệu), srsi (khi Stoch RSI đổi trạng thái), force (khi lực MACD đổi trạng thái), day_max,
    model, fallback, key (khoá Gemini, chỉ ghi), rules ([{title, text}] từ app), run (phân tích ngay)."""
    if AI is None:
        return err("AI trên VPS chỉ có ở chế độ MT5", 501)
    if request.method == "GET":
        return ok(AI.public())
    try:
        return ok(AI.update(body()))
    except (TypeError, ValueError) as e:
        return err(str(e) or "Dữ liệu không hợp lệ")


@app.get("/ai/feed")
def ai_feed():
    if AI is None:
        return err("AI trên VPS chỉ có ở chế độ MT5", 501)
    return ok(AI.feed(str(request.args.get("after", ""))[:40]))


@app.get("/ai/img/<item_id>")
def ai_img(item_id):
    if AI is None:
        return err("AI trên VPS chỉ có ở chế độ MT5", 501)
    path = AI.image_path(item_id)
    if not path:
        return err("Không có ảnh này", 404)
    return send_file(path, mimetype="image/jpeg")


AGENT = None                     # agent_vps.Agent: 🧠 AI Agent có bộ công cụ chỉ đọc (chế độ MT5)


@app.route("/agent", methods=["GET", "POST"])
def agent_cfg():
    """🧠 AI Agent. GET: cài đặt, trí nhớ, cuộc trò chuyện, lượt đang chạy (?after=<mã tin>: chỉ tin mới hơn).
    POST: brain (gemini | claude), g_model, c_model, effort, day_max, steps, claude_key (chỉ ghi), mem_del, mem_clear, clear_chat,
    props, risk_pct, prop_ttl, prop_reject, prop_result, usd_day_max, journal, review_now, brief_now,
    watch {on, combo, combo_min, verdict, news, pos, closed, only_agent, brief1, brief2, review, week, per_hour, per_day}."""
    if AGENT is None:
        return err("AI Agent chỉ có ở chế độ MT5", 501)
    if request.method == "GET":
        return ok(AGENT.public(str(request.args.get("after", ""))[:40]))
    try:
        return ok(AGENT.update(body()))
    except (TypeError, ValueError) as e:
        return err(str(e) or "Dữ liệu không hợp lệ")


@app.post("/agent/ask")
def agent_ask():
    """Hỏi Agent: {text, image (ảnh data URL, tuỳ chọn), thumb (ảnh nhỏ để hiện trong Chat), voice (true: hỏi bằng giọng nói, trả lời ngắn để đọc to)}. Trả mã tin câu hỏi; app hỏi GET /agent?after=... để xem các bước và câu trả lời."""
    if AGENT is None:
        return err("AI Agent chỉ có ở chế độ MT5", 501)
    try:
        b = body()
        qid = AGENT.ask(str(b.get("text", "")), "app", image=b.get("image") or None, thumb=b.get("thumb") or None, voice=b.get("voice") is True)
        return ok({"ok": True, "id": qid, "run": AGENT.public()["run"]})
    except (TypeError, ValueError) as e:
        return err(str(e) or "Dữ liệu không hợp lệ", 409 if "đang trả lời" in str(e) else 400)


VOICE = None                     # giong_doc.Speaker: giọng đọc AI của Google cho phần 🗣️ Giọng nói


@app.get("/voice")
def voice_info():
    """Giọng đọc AI: danh sách giọng, đã có khoá Gemini chưa, số lượt đã dùng hôm nay."""
    if VOICE is None:
        return err("Giọng đọc AI chỉ có ở chế độ MT5", 501)
    return ok(VOICE.public())


@app.post("/voice/tts")
def voice_tts():
    """Đọc một đoạn: {text, voice} hoặc {voice, sample: true} (câu mẫu). Trả file WAV; lỗi thì JSON {error, code} để app dùng giọng trong máy."""
    if VOICE is None:
        return err("Giọng đọc AI chỉ có ở chế độ MT5", 501)
    from giong_doc import VoiceError
    b = body()
    try:
        return Response(VOICE.say(b.get("text"), str(b.get("voice") or ""), b.get("sample") is True), mimetype="audio/wav")
    except VoiceError as e:
        return ok({"ok": False, "error": str(e), "code": e.code}, 503)
    except ValueError as e:
        return err(str(e))


@app.route("/agent/chat", methods=["GET", "POST"])
def agent_chat():
    """💬 Chat AI của app khi chọn bộ não Claude. POST {history, image, mime, extra} -> {id}; GET ?id= -> {done, text, model | error}."""
    if AGENT is None:
        return err("AI Agent chỉ có ở chế độ MT5", 501)
    if request.method == "GET":
        c = AGENT.chat_get(str(request.args.get("id", ""))[:20])
        if c is None:
            return err("Không thấy câu hỏi này (VPS vừa chạy lại?): gửi lại", 404)
        return ok(dict(c, ok=True))
    try:
        return ok({"ok": True, "id": AGENT.chat_start(body())})
    except (TypeError, ValueError) as e:
        return err(str(e) or "Dữ liệu không hợp lệ", 400)


# ===== 💾 Sao lưu / khôi phục cài đặt: chuyển sang VPS mới =====
HERE = os.path.dirname(os.path.abspath(__file__))
MAY_PATH = os.path.join(HERE, "may_vps.json")     # mã riêng của máy này + máy mới cài chưa có cài đặt
MAY = {"id": "", "fresh": False}
MAY_LK = threading.Lock()
CFG_FILES = ("canh_bao.json", "bao_ve.json", "ai_vps.json", "ai_khoa.json", "email_khoa.json", "anh_lenh.json", "agent.json", "agent_khoa.json")


def may_write():
    tmp = MAY_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(MAY, f)
    os.replace(tmp, MAY_PATH)


def may_load():
    """Gọi trong main trước khi tạo ALERTS (vì canh_bao tự ghi canh_bao.json ngay khi chạy)."""
    try:
        with open(MAY_PATH, encoding="utf-8") as f:
            d = json.load(f)
        if isinstance(d, dict) and isinstance(d.get("id"), str) and len(d["id"]) >= 8:
            MAY.update(id=d["id"], fresh=bool(d.get("fresh")))
            return
    except (OSError, ValueError):
        pass
    MAY.update(id=secrets.token_hex(8), fresh=not any(os.path.exists(os.path.join(HERE, f)) for f in CFG_FILES))
    try:
        may_write()
    except OSError:
        pass


def may_used():
    """Đã có cài đặt (bạn sửa trong app hoặc vừa khôi phục): không còn là máy mới."""
    with MAY_LK:
        if MAY["fresh"]:
            MAY["fresh"] = False
            try:
                may_write()
            except OSError:
                pass


@app.after_request
def mark_used(resp):
    if request.method == "POST" and resp.status_code == 200 and request.path in ("/alerts", "/guard", "/ai", "/shots", "/agent", "/restore"):
        may_used()
    return resp


@app.get("/backup")
def backup():
    """Cài đặt trên VPS để app cất (mã hoá) trên điện thoại. ?info=1: chỉ mã máy và máy mới hay chưa.
    Có khoá Gemini và mật khẩu ứng dụng Gmail: cổng này cần token như mọi cổng khác."""
    if ALERTS is None:
        return err("Sao lưu chỉ có ở chế độ MT5", 501)
    out = {"ok": True, "ver": 1, "vps_id": MAY["id"], "fresh": MAY["fresh"], "at": int(time.time())}
    if request.args.get("info"):
        return ok(out)
    al, mail_pass = ALERTS.backup()
    data = {"alerts": al, "mail_pass": mail_pass}
    if GUARD is not None:
        with GUARD.lk:
            data["guard"] = dict(GUARD.cfg)
            data["guard_pend"] = {k: dict(x) for k, x in GUARD.pending.items()}
            data["guard_days"] = GUARD.wait
    if AI is not None:
        with AI.cfg_lock:
            data["ai"] = {"cfg": dict(AI.cfg), "rules": list(AI.rules)}
        data["ai_key"] = AI.key
    if SHOTS is not None:
        data["shots"] = {k: SHOTS.cfg[k] for k in ("on", "tf") if k in SHOTS.cfg}
    if AGENT is not None:
        data["agent"], data["agent_key"] = AGENT.backup()
    out["data"] = data
    return ok(out)


@app.post("/restore")
def restore():
    """Khôi phục cài đặt từ bản sao lưu app gửi lên. Phần nào lỗi thì bỏ qua phần đó, báo lại trong errors.
    Bảo vệ tài khoản: VPS mới thì có hiệu lực ngay, VPS đang dùng thì chờ 30 ngày như sửa trong app. MT5 chưa đăng nhập thì để sau (guard_wait)."""
    if ALERTS is None:
        return err("Khôi phục chỉ có ở chế độ MT5", 501)
    b = body()
    d = b.get("data")
    if not isinstance(d, dict):
        return err("Bản sao lưu không hợp lệ")
    done, errs, guard_wait, guard_msg = [], [], False, ""
    if isinstance(d.get("alerts"), dict):
        e = ALERTS.restore(d["alerts"], str(d.get("mail_pass") or ""))
        errs += ["Cảnh báo · " + x for x in e]
        done.append("alerts")
    if AI is not None and (isinstance(d.get("ai"), dict) or d.get("ai_key")):
        src = d.get("ai") if isinstance(d.get("ai"), dict) else {}
        cfg = src.get("cfg") if isinstance(src.get("cfg"), dict) else {}
        a = {k: cfg[k] for k in ("on", "tf", "macd", "trix", "srsi", "force", "day_max", "model", "fallback") if k in cfg}
        if isinstance(src.get("rules"), list) and src["rules"]:
            a["rules"] = src["rules"]
        if d.get("ai_key"):
            a["key"] = str(d["ai_key"])
        try:
            AI.update(a)
            done.append("ai")
        except (TypeError, ValueError) as e:
            errs.append("AI trên VPS · " + (str(e) or "không hợp lệ"))
    if AGENT is not None and (isinstance(d.get("agent"), dict) or d.get("agent_key")):
        try:
            AGENT.restore(d.get("agent") if isinstance(d.get("agent"), dict) else {}, d.get("agent_key") or None)
            done.append("agent")
        except (TypeError, ValueError, OSError) as e:
            errs.append("AI Agent · " + (str(e) or "không hợp lệ"))
    if SHOTS is not None and isinstance(d.get("shots"), dict):
        try:
            SHOTS.update({k: d["shots"][k] for k in ("on", "tf") if k in d["shots"]})
            done.append("shots")
        except (TypeError, ValueError) as e:
            errs.append("Ảnh lệnh · " + (str(e) or "không hợp lệ"))
    if GUARD is not None and isinstance(d.get("guard"), dict):
        with LOCK:
            bad, _ = need_account()
        if bad:
            guard_wait = True
        else:
            try:
                guard_msg = GUARD.restore(d["guard"], d.get("guard_pend"), d.get("guard_days"))
                done.append("guard")
            except (TypeError, ValueError) as e:
                errs.append("Bảo vệ tài khoản · " + (str(e) or "không hợp lệ"))
            except Exception as e:                       # MT5 trục trặc giữa chừng: để app thử lại sau
                guard_wait = True
                guard_msg = str(e)[:160]
    try:
        tmp = os.path.join(HERE, "khoi_phuc.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"at": int(time.time()), "from": str(b.get("from") or "")[:32], "done": done}, f)
        os.replace(tmp, os.path.join(HERE, "khoi_phuc.json"))
    except OSError:
        pass
    return ok({"ok": True, "done": done, "errors": errs, "guard_wait": guard_wait, "guard_msg": guard_msg})


def main():
    global EXN, ALERTS, AI, GUARD, SHOTS, AGENT, VOICE
    if len(TOKEN) < 24:
        raise SystemExit("Đặt biến XIKE_TOKEN dài ít nhất 24 ký tự trước khi chạy.")
    if MODE == "exness":
        from exness_bridge import ExnessBridge
        EXN = ExnessBridge()
        try:
            acc = EXN.details()
            print("Exness API: đã kết nối tài khoản", acc.get("account_id"), acc.get("account_name", ""))
        except Exception as e:   # vẫn chạy để app thấy lỗi rõ ràng
            print("Exness API: chưa kết nối được:", e)
    else:
        with LOCK:
            e = ensure_mt5()
        print("MT5:", e or "đã kết nối terminal")
        may_load()
        threading.Thread(target=off_loop, name="xike-offset", daemon=True).start()      # đo giờ server lệch UTC
        import canh_bao
        ALERTS = canh_bao.Alerts(mt5, LOCK, sorted(ALLOWED), os.path.join(os.path.dirname(os.path.abspath(__file__)), "canh_bao.json"))
        ALERTS.reconnect, ALERTS.closer, ALERTS.canceller = ensure_mt5, vps_close, vps_cancel
        ALERTS.offset = srv_offset_cached
        import anh_lenh
        SHOTS = anh_lenh.TradeShots(mt5, LOCK, os.path.dirname(os.path.abspath(__file__)))
        ALERTS.on_open, ALERTS.on_close = SHOTS.on_open, SHOTS.on_close
        SHOTS.start()
        ALERTS.start()
        print("Cảnh báo ntfy: đã bật (tên kênh xem trong app: Cài đặt → Cảnh báo)")
        print("Ảnh lệnh lúc vào / đóng:", "đang bật" if SHOTS.cfg["on"] else "đang tắt")
        import bao_ve
        GUARD = bao_ve.Guard(mt5, LOCK, os.path.join(os.path.dirname(os.path.abspath(__file__)), "bao_ve.json"),
                             push=ALERTS.push, offset=srv_offset_cached)
        GUARD.closer, GUARD.canceller = vps_close, vps_cancel      # 🚫 đóng ngay lệnh mở ngoài app · 🧭 huỷ lệnh chờ ngược RSI
        GUARD.symbols = sorted(ALLOWED)
        GUARD.start()
        g = GUARD.cfg
        print("Bảo vệ tài khoản:", ("đang bật · lỗ ngày tối đa %g%% · thua liên tiếp %d · rủi ro mỗi lệnh %g%%" % (g["day_pct"], g["streak"], g["risk_pct"])) if g["on"] else "đang tắt")
        for f in ("bot_xike.py", "bot_xike.json", "bot_xike.json.tmp",       # đã bỏ mọi bot giao dịch: xoá mã và dữ liệu bot cũ
                  "bot_m5.py", "bot_m5.json", "bot_m5.json.tmp",
                  "bot_mw.py", "bot_mw.json", "bot_mw.json.tmp",
                  "bot_dc.py", "bot_dc.json", "bot_dc.json.tmp",
                  "bot_mr.py", "bot_mr.json", "bot_mr.json.tmp"):
            try:
                os.remove(os.path.join(os.path.dirname(os.path.abspath(__file__)), f))
            except OSError:
                pass
        import ai_vps
        AI = ai_vps.VpsAI(mt5, LOCK, sorted(ALLOWED), os.path.dirname(os.path.abspath(__file__)), ALERTS)
        AI.start()
        print("AI trên VPS:", "đang bật" if AI.cfg["on"] else "đang tắt (bật trong app)", "· khoá Gemini:", "có" if AI.key else "chưa có")
        import agent_vps
        AGENT = agent_vps.Agent(mt5, LOCK, sorted(ALLOWED), os.path.dirname(os.path.abspath(__file__)), ALERTS, AI, GUARD, srv_offset_cached)
        import giong_doc
        VOICE = giong_doc.Speaker(lambda: AI.key, os.path.dirname(os.path.abspath(__file__)), AGENT.on_usage, AI._spent)
        ALERTS.on_push = AGENT.on_alert
        ALERTS.report_extra = AGENT.journal_week
        if GUARD is not None:
            AI.side_fn = GUARD.rsi_why                    # 🧭 AI trên VPS: ghi rõ khi kế hoạch ngược RSI M30
            GUARD.goal_fn = AGENT.day_goal                # 🔒 khoá gốc khi đạt mục tiêu ngày (% / ngày × vốn bậc Nhật Ký)
        AI.brain_fn = lambda: AGENT.cfg.get("brain")      # 🤖 AI trên VPS dùng chung bộ não chọn ở 🧠 AI Agent
        AI.claude_fn = AGENT.claude_analyze
        AGENT.start()
        print("🧠 AI Agent: bộ não", "Claude (" + AGENT.cfg["c_model"] + ")" if AGENT.cfg["brain"] == "claude" else "Gemini",
              "· khoá Claude:", "có" if AGENT.claude_key else "chưa có", "· trực 24/7:", "bật" if (AGENT.cfg.get("watch") or {}).get("on") else "tắt")
    print(f"XIKE Bridge ({MODE}) chạy ở http://{HOST}:{PORT}  (mã cho phép: {', '.join(sorted(ALLOWED))}, {('lot tối đa %g' % MAX_LOT) if MAX_LOT > 0 else 'không giới hạn lot'})")
    from waitress import serve
    serve(app, host=HOST, port=PORT, threads=16, send_bytes=1)      # tối đa 5 luồng giữ kết nối tick, còn lại cho các cổng khác


if __name__ == "__main__":
    main()
