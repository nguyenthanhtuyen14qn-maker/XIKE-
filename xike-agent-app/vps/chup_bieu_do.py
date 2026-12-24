"""Chụp biểu đồ XIKE trên VPS bằng trình duyệt chạy ngầm (Playwright + Chrome).

Mở chính trang AI XIKE (xike_chart.html = bản sao web/ai_1.html, cai_dat.ps1 chép sang), nạp nến MT5
và lệnh đang mở, rồi gọi aiSnapshot() của biểu đồ: được ảnh biểu đồ, bảng số liệu chỉ báo và thang giá
giống hệt lúc bấm nút 🤖 AI trong app. App dùng thang giá đó để vẽ entry/SL/TP lên ảnh.

Cần: pip install playwright, và Chrome đã cài (hoặc python -m playwright install chromium).
"""
import os
import pathlib
import re
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
PAGE = os.environ.get("XIKE_CHART_PAGE", os.path.join(HERE, "xike_chart.html"))
CHROME = os.environ.get("XIKE_CHROME", "")          # đường dẫn chrome.exe nếu muốn chỉ định

# Trang AI XIKE gọi app Android qua window.AndroidBridge; trên VPS không có app nên giả lập trả rỗng
FAKE_BRIDGE = """
window.AndroidBridge = { call(m, a, id) {
  const data = m === 'getSettings' ? { hasGemini: true } : m === 'listRules' ? { rules: [], imageCount: 0 } : '';
  setTimeout(() => { if (window.__resolve) window.__resolve(id, JSON.stringify({ ok: true, data })); }, 5);
} };
"""

SNAP_JS = """
({ bars, tf, name, positions, htf, news }) => {
  setBase(bars, name);
  S.tf = tf;
  // Nến khung lớn và lịch tin VPS đưa sẵn: bảng tín hiệu trong dữ liệu gửi AI có đủ khung lớn và tin mạnh
  for (const id of Object.keys(htf || {})) VPS_TF_CACHE[id] = { bars: htf[id], at: Date.now(), feed: true };
  alCfg = Object.assign({}, alCfg || {}, { news_list: news || [] });
  fitView();
  S.anchor = series(S.tf).bars.length - 1 + 6;
  clampAnchor();
  acctLast.positions = positions;
  acctLast.at = Date.now();
  resize();
  const s = aiSnapshot();
  if (s.error) return { error: s.error };
  // Kết quả XIKE và gợi ý SL / TP của bảng (quy tắc J: Gann Fan hoặc ATR) (cho AI trên VPS)
  let vd = null;
  try { const r = xikeReadout(); const v = r && r.verdict; if (v) vd = { final: v.final, strong: !!v.strong, flip: !!v.flip, plan: v.plan || null }; } catch (e) { vd = null; }
  return { text: s.text, image: s.image, axis: s.axis, last_x: s.last_x, pane: s.pane, now: s.now, tf: s.tf, vd };
}
"""


# Ảnh lệnh (anh_lenh.py): chỉ có nến, dấu mũi tên tròn chỗ vào / chỗ ra, vạch OP (giá vào), CL (giá đóng), SL, TP
# và giá ở ô bên phải; cạnh chữ TP / SL có số tiền lời / lỗ nếu chạm, cạnh chữ OP có số lot,
# cạnh chữ CL có số tiền thật sự lời / lỗ. Vẽ thẳng ở cỡ 8K (7680 × 4320) nên phóng to vẫn nét. Đơn vị u = 1/1440 bề ngang ảnh.
TRADE_JS = """
({ bars, pos, mk, W, digits }) => {
  const H = Math.round(W * 9 / 16), u = W / 1440, VH = H / u, VW = 1440;
  const c = document.createElement('canvas'); c.width = W; c.height = H;
  const g = c.getContext('2d');
  if (!g) return { error: 'Trình duyệt không tạo được ảnh ' + W };
  g.setTransform(u, 0, 0, u, 0, 0);
  const UP = '#0ea47a', DN = '#ff4459', GRID = '#24262b', DIM = '#7d7f85', TPC = '#8fae9b', SLC = '#d08a92', BG = '#000000';
  const FONT = 'Consolas, "Roboto Mono", "DejaVu Sans Mono", monospace';
  const f = p => Number(p).toFixed(digits).replace('.', ',');
  const has = v => v !== null && v !== undefined && Number.isFinite(Number(v));
  const money = v => has(v) ? (Number(v) > 0 ? '+' : Number(v) < 0 ? '-' : '') + Math.abs(Number(v)).toFixed(2).replace('.', ',') + ' ' + (pos.cur || '$') : '';
  const lot = Number(pos.volume) > 0 ? Number(pos.volume).toFixed(3).replace(/0$/, '').replace('.', ',') + ' lot' : '';
  const N = bars.length, buy = pos.type === 'BUY', pIn = Number(pos.price_open), out = mk.out;
  const idxAt = t => { let k = -1; for (let i = 0; i < N; i++) { if (bars[i].t <= t) k = i; else break; } return k; };
  const iIn = idxAt(mk.in.t), iOut = out ? idxAt(out.t) : -1;

  // ----- thang giá: nến, giá vào, giá đóng; SL / TP quá xa thì ghim ô giá ở mép, không ép nhỏ nến -----
  const PT = 74, PB = 74, padL = 14, tagW = 206, plotR = VW - tagW - 30;
  let lo = Infinity, hi = -Infinity, iHi = 0, iLo = 0;
  bars.forEach((b, i) => { if (b.h > hi) { hi = b.h; iHi = i; } if (b.l < lo) { lo = b.l; iLo = i; } });
  const maxB = hi, minB = lo;
  for (const p of [pIn, out ? Number(out.price) : pIn]) { lo = Math.min(lo, p); hi = Math.max(hi, p); }
  const span0 = Math.max(hi - lo, hi * 1e-5);
  for (const p of [Number(pos.sl), Number(pos.tp)]) if (p > 0 && Math.max(hi, p) - Math.min(lo, p) <= span0 * 3) { lo = Math.min(lo, p); hi = Math.max(hi, p); }
  if (hi - lo < hi * 1e-5) { hi += hi * 1e-5; lo -= hi * 1e-5; }
  const y = p => PT + (hi - p) / (hi - lo) * (VH - PT - PB), step = (plotR - padL) / N, x = i => padL + (i + 0.5) * step;

  g.fillStyle = BG; g.fillRect(0, 0, VW, VH);
  g.textBaseline = 'middle';
  // ----- lưới và giá mờ bên phải -----
  g.strokeStyle = GRID; g.lineWidth = 1;
  for (let k = 1; k <= 3; k++) { const gx = VW * k / 4; g.beginPath(); g.moveTo(gx, 0); g.lineTo(gx, VH); g.stroke(); }
  const rows = []; for (let k = 0; k < 5; k++) rows.push(PT + (VH - PT - PB) * k / 4);
  for (const gy of rows) { g.beginPath(); g.moveTo(0, gy); g.lineTo(VW, gy); g.stroke(); }

  // ----- vạch và ô giá -----
  const cIn = buy ? UP : DN, cOut = buy ? DN : UP, tagH = 62;
  const tags = [];
  if (Number(pos.tp) > 0) tags.push({ n: 'TP', p: Number(pos.tp), c: TPC, dash: true, s: money(pos.tp_money) });
  if (Number(pos.sl) > 0) tags.push({ n: 'SL', p: Number(pos.sl), c: SLC, dash: true, s: money(pos.sl_money) });
  tags.push({ n: 'OP', p: pIn, c: cIn, main: true, s: lot });
  if (out) tags.push({ n: 'CL', p: Number(out.price), c: cOut, main: true, s: money(out.net) });
  for (const t of tags) { t.y0 = y(t.p); t.off = t.y0 < 0 || t.y0 > VH; t.y = Math.max(tagH / 2 + 4, Math.min(VH - tagH / 2 - 4, t.y0)); }
  // Ô bên trái: chữ TP / SL / OP / CL, kèm số tiền hoặc số lot
  const F1 = '40px ' + FONT, F2 = '34px ' + FONT;
  for (const t of tags) { g.font = F1; t.w1 = g.measureText(t.n).width; g.font = F2; t.w2 = t.s ? g.measureText(t.s).width : 0; t.w = t.s ? t.w1 + t.w2 + 44 : 84; }
  const wS = Math.max(...tags.map(t => t.w)); for (const t of tags) if (t.s) t.w = wS;          // các ô có số rộng bằng nhau cho thẳng hàng
  // Ô giá không đè nhau: xếp theo giá từ trên xuống rồi đẩy ra, vạch vẫn ở đúng giá
  tags.sort((a, b) => b.p - a.p || (a.main ? 1 : 0) - (b.main ? 1 : 0));
  const gap = tagH + 6;
  for (let r = 0; r < 60; r++) for (let i = 1; i < tags.length; i++) {
    const a = tags[i - 1], b = tags[i], d = gap - (b.y - a.y);
    if (d > 0.01) { a.y -= d / 2; b.y += d / 2; }
    a.y = Math.max(tagH / 2 + 4, a.y); b.y = Math.min(VH - tagH / 2 - 4, b.y);
  }
  g.font = '34px ' + FONT; g.fillStyle = DIM; g.textAlign = 'right';
  for (const gy of rows) if (!tags.some(t => Math.abs(t.y - gy) < tagH / 2 + 18)) g.fillText(f(hi - (gy - PT) / (VH - PT - PB) * (hi - lo)), VW - 34, gy);
  for (const t of tags) if (!t.off) {
    g.strokeStyle = t.c; g.lineWidth = t.dash ? 2.5 : 3; g.setLineDash(t.dash ? [16, 12] : []);
    g.beginPath(); g.moveTo(0, t.y0); g.lineTo(VW, t.y0); g.stroke(); g.setLineDash([]);
  }

  // ----- nến -----
  const bw = Math.max(3, step * 0.58), ww = Math.max(2, Math.min(6, step * 0.15));
  bars.forEach((b, i) => {
    g.fillStyle = b.c >= b.o ? UP : DN;
    const X = x(i), t = y(Math.max(b.o, b.c)), d = Math.max(2, y(Math.min(b.o, b.c)) - t);
    g.fillRect(X - ww / 2, y(b.h), ww, Math.max(1, y(b.l) - y(b.h)));
    g.fillRect(X - bw / 2, t, bw, d);
  });

  // ----- dấu vào / ra: MUA là mũi tên lên màu xanh dưới nến, BÁN là mũi tên xuống màu đỏ trên nến -----
  const R0 = 27, marks = [];
  const mark = (i, up) => {
    if (i < 0) return;
    const b = bars[i], X = Math.max(R0 + 4, x(i)), Y = up ? Math.min(VH - R0 - 6, y(b.l) + R0 + 14) : Math.max(R0 + 6, y(b.h) - R0 - 14);
    marks.push({ X, Y });
    g.beginPath(); g.arc(X, Y, R0 + 4, 0, Math.PI * 2); g.fillStyle = BG; g.fill();
    g.beginPath(); g.arc(X, Y, R0, 0, Math.PI * 2); g.fillStyle = up ? UP : DN; g.fill();
    const s = up ? 1 : -1;
    g.strokeStyle = BG; g.lineWidth = 6; g.lineCap = 'butt'; g.lineJoin = 'miter';
    g.beginPath(); g.moveTo(X, Y + 14 * s); g.lineTo(X, Y - 11 * s); g.stroke();
    g.beginPath(); g.moveTo(X - 12, Y + 1 * s); g.lineTo(X, Y - 12 * s); g.lineTo(X + 12, Y + 1 * s); g.stroke();
  };
  // ----- giá cao nhất / thấp nhất của các nến -----
  const ext = (i, p) => {
    const X = x(i), Y = y(p), right = X < VW / 2, w = 44;
    g.font = '34px ' + FONT;
    const tw = g.measureText(f(p)).width, x0 = right ? X + w + 8 : X - w - 8 - tw;
    if (tags.some(t => !t.off && Math.abs(t.y0 - Y) < 20) || x0 < 10 || x0 + tw > plotR + 10) return;       // đè lên vạch giá: bỏ
    if (tags.some(t => Math.abs(t.y - Y) < tagH / 2 + 20 && x0 < 22 + t.w + 8)) return;                        // đè lên ô bên trái: bỏ
    if (marks.some(m => Math.abs(m.Y - Y) < R0 + 20 && m.X > x0 - R0 - 8 && m.X < x0 + tw + R0 + 8)) return;     // đè lên dấu vào / ra: bỏ
    g.strokeStyle = DIM; g.lineWidth = 2; g.beginPath(); g.moveTo(X, Y); g.lineTo(right ? X + w : X - w, Y); g.stroke();
    g.fillStyle = DIM; g.textAlign = 'left'; g.fillText(f(p), x0, Y);
  };
  mark(iIn, buy);
  if (out) mark(iOut, !buy);
  ext(iHi, maxB); ext(iLo, minB);

  const tag = (X, w, t, text, sub) => {
    const r = 14, Y = t.y - tagH / 2;
    g.beginPath(); g.moveTo(X + r, Y); g.arcTo(X + w, Y, X + w, Y + tagH, r); g.arcTo(X + w, Y + tagH, X, Y + tagH, r); g.arcTo(X, Y + tagH, X, Y, r); g.arcTo(X, Y, X + w, Y, r); g.closePath();
    g.fillStyle = BG; g.fill(); g.strokeStyle = t.c; g.lineWidth = 3; g.stroke();
    g.fillStyle = t.c; g.font = F1;
    if (sub) { g.textAlign = 'left'; g.fillText(text, X + 16, t.y + 2); g.font = F2; g.fillText(sub, X + 16 + t.w1 + 12, t.y + 2); return; }
    g.textAlign = 'center'; g.fillText(text, X + w / 2, t.y + 2, w - 14);
  };
  for (const t of tags) { tag(22, t.w, t, t.n, t.s); tag(VW - tagW - 14, tagW, t, f(t.p)); }
  const image = c.toDataURL('image/jpeg', 0.9);
  if (image.length < 5000) return { error: 'Không xuất được ảnh cỡ ' + W };
  return { image, w: W, h: H, at: { in: iIn, out: iOut, n: N }, tags: tags.map(t => ({ n: t.n, p: t.p, s: t.s || '', r: (22 + t.w) / VW, y: t.y / VH, y0: t.y0 / VH })), marks: marks.map(m => ({ x: m.X / VW, y: m.Y / VH })) };
}
"""
SHOT_W = (7680, 3840)                               # bề ngang ảnh lệnh: 8K; máy yếu không vẽ nổi 8K thì 4K

_SHOT_LOCK = threading.Lock()                       # mỗi lúc chỉ mở một Chrome (AI và ảnh lệnh dùng chung)


class ChartError(Exception):
    pass


def _open(p, height, timeout_ms):
    """Mở Chrome chạy ngầm và trang biểu đồ, chờ khung biểu đồ sẵn sàng. Trả (browser, page, frame).
    Không chờ sự kiện "load" của cả trang (có lúc trên VPS treo quá 45 giây dù trang đã chạy được), chỉ chờ HTML đọc xong
    rồi chờ hàm aiSnapshot của khung biểu đồ. Không mở được lần đầu thì đóng Chrome, mở lại thêm một lần."""
    last = None
    for attempt in range(2):
        browser = _launch(p)
        try:
            ctx = browser.new_context(viewport={"width": 540, "height": height}, device_scale_factor=2)
            ctx.set_default_timeout(timeout_ms)
            # Không tải gì từ Internet (font, ảnh cá voi...), chỉ đọc trang trên máy
            ctx.route(re.compile(r"^https?://"), lambda route: route.abort())
            ctx.add_init_script(FAKE_BRIDGE)
            page = ctx.new_page()
            page.goto(pathlib.Path(PAGE).resolve().as_uri(), wait_until="domcontentloaded")
            page.wait_for_function("() => { const f = document.getElementById('xauFrame');"
                                   " return f && f.contentWindow && typeof f.contentWindow.aiSnapshot === 'function'; }")
            page.evaluate("() => show('chart')")
            page.wait_for_timeout(600)
            frame = page.frame(name="xauFrame")              # khung biểu đồ (trang còn khung Nhật Ký nkFrame)
            if frame is None:
                raise ChartError("Không mở được khung biểu đồ")
            return browser, page, frame
        except Exception as e:
            last = e
            try:
                browser.close()
            except Exception:
                pass
    raise ChartError("Không mở được trang biểu đồ sau 2 lần thử: " + str(last).split("\n")[0][:200])


def _launch(p):
    if CHROME:
        return p.chromium.launch(executable_path=CHROME, headless=True)
    try:
        return p.chromium.launch(channel="chrome", headless=True)   # Chrome đã cài trên VPS
    except Exception:
        return p.chromium.launch(headless=True)                     # bản chromium của playwright


def snapshot(bars, tf, symbol, positions, timeout_ms=45000, htf=None, news=None):
    """bars: [{t,o,h,l,c,v}] cũ -> mới (t giây UTC). htf: {khung: bars} khung lớn, news: lịch tin (Alerts.public()["news_list"]).
    Trả {text, image (data URL jpeg), axis, last_x, pane, now, tf}."""
    if not os.path.exists(PAGE):
        raise ChartError("Thiếu trang biểu đồ " + PAGE + " (chạy lại cai_dat.ps1)")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ChartError("Chưa cài playwright (chạy lại cai_dat.ps1)")
    with _SHOT_LOCK, sync_playwright() as p:
        browser, page, frame = _open(p, 980, timeout_ms)
        try:
            out = frame.evaluate(SNAP_JS, {"bars": bars, "tf": tf, "name": "Live Exness/MT5 qua VPS " + symbol,
                                           "positions": positions, "htf": htf or {}, "news": news or []})
        finally:
            browser.close()
    if not out or out.get("error"):
        raise ChartError((out or {}).get("error") or "Biểu đồ không trả ảnh")
    return out


def trade_shot(bars, pos, mk, digits=2, timeout_ms=60000, info=None):
    """Ảnh lệnh. bars: các nến hiện trong ảnh, cũ -> mới. pos: {type BUY/SELL, price_open, sl, tp,
    volume, sl_money, tp_money (tiền tài khoản, None thì không ghi), cur}.
    mk: {in: {t}, out: {t, price, net} hoặc None}. info (dict): nhận thêm cỡ ảnh, vị trí các ô giá. Trả bytes JPEG.
    Tự vẽ trên trang trống, không cần mở trang XIKE."""
    import base64
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ChartError("Chưa cài playwright (chạy lại cai_dat.ps1)")
    last = "Biểu đồ không trả ảnh"
    with _SHOT_LOCK, sync_playwright() as p:
        for w in SHOT_W:
            browser = None
            try:
                browser = _launch(p)
                page = browser.new_page()
                page.set_default_timeout(timeout_ms)
                out = page.evaluate(TRADE_JS, {"bars": bars, "pos": pos, "mk": mk, "W": w, "digits": digits})
                if out and out.get("image"):
                    if info is not None:
                        info.update({k: v for k, v in out.items() if k != "image"})
                    return base64.b64decode(out["image"].split(",", 1)[1])
                last = (out or {}).get("error") or last
            except Exception as e:
                last = str(e).split("\n")[0][:200]
            finally:
                try:
                    if browser:
                        browser.close()
                except Exception:
                    pass
    raise ChartError(last)
