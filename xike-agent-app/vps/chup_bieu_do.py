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


# Ảnh lệnh (anh_lenh.py): vẽ giá vào, SL, TP của lệnh; ảnh lúc đóng thêm điểm vào, điểm ra và lãi/lỗ
TRADE_JS = """
async ({ bars, tf, name, pos, mk, maxW }) => {
  setBase(bars, name);
  S.tf = tf;
  fitView();
  acctLast.positions = [pos];
  acctLast.at = Date.now();
  resize();
  const ser = series(S.tf).bars, N = ser.length;
  const lv = [pos.price_open, pos.sl, pos.tp, mk.out ? mk.out.price : 0].map(Number).filter(x => x > 0);
  const shot = takeShot({ lo: Math.min(...lv), hi: Math.max(...lv) });
  if (!shot) return { error: 'Không chụp được biểu đồ' };
  const r = cv.getBoundingClientRect();
  const idxAt = t => { let k = -1; for (let i = 0; i < N; i++) { if (ser[i].t <= t) k = i; else break; } return k; };
  const xs = { in: idxAt(mk.in.t), out: mk.out ? idxAt(mk.out.t) : -1 };
  const vis = i => { if (i < 0) return null; const x = xOf(i); return x >= 0 && x <= LAY.plotW ? x / r.width : null; };   // ngoài khung nhìn: không vẽ
  const xIn = vis(xs.in), xOut = vis(xs.out);
  const img = new Image();
  await new Promise((ok, bad) => { img.onload = ok; img.onerror = bad; img.src = shot.image; });
  const k = Math.min(1, maxW / img.width), W = Math.round(img.width * k), H = Math.round(img.height * k), u = W / r.width;
  const band = Math.round(26 * u), HT = H + band;                 // dải chú thích phía trên, không đè lên biểu đồ
  const c2 = document.createElement('canvas'); c2.width = W; c2.height = HT;
  const g = c2.getContext('2d');
  g.fillStyle = '#101218'; g.fillRect(0, 0, W, band);
  g.drawImage(img, 0, band, W, H);
  const ax = shot.axis, yOfP = p => band + (ax[0].y + (p - ax[0].price) * (ax[1].y - ax[0].y) / (ax[1].price - ax[0].price)) / 1000 * H;
  const buy = pos.type === 'BUY', cIn = buy ? COL.up : COL.down;
  const yIn = yOfP(Number(pos.price_open));
  const box = (x, y, text, bg, fg) => {
    g.font = '600 ' + Math.round(11 * u) + 'px sans-serif';
    const w = g.measureText(text).width + 10 * u, h = 17 * u;
    const x0 = Math.max(2 * u, Math.min(W - w - 2 * u, x - w / 2)), y0 = Math.max(band + 2 * u, Math.min(HT - h - 2 * u, y));
    g.fillStyle = bg; g.fillRect(x0, y0, w, h);
    g.fillStyle = fg; g.textBaseline = 'middle'; g.fillText(text, x0 + 5 * u, y0 + h / 2);
  };
  if (xOut !== null && xIn !== null) {
    const yOut = yOfP(Number(mk.out.price));
    g.setLineDash([5 * u, 4 * u]); g.lineWidth = 1.5 * u; g.strokeStyle = mk.out.net >= 0 ? COL.up : COL.down;
    g.beginPath(); g.moveTo(xIn * W, yIn); g.lineTo(xOut * W, yOut); g.stroke(); g.setLineDash([]);
    g.fillStyle = '#ffffff'; g.strokeStyle = mk.out.net >= 0 ? COL.up : COL.down; g.lineWidth = 2.5 * u;
    g.beginPath(); g.arc(xOut * W, yOut, 5 * u, 0, Math.PI * 2); g.fill(); g.stroke();
    box(xOut * W, yOut + (Number(mk.out.price) > Number(pos.price_open) ? -26 : 9) * u, 'Ra ' + Number(mk.out.price).toFixed(2) + ' · ' + mk.out.label,
      mk.out.net >= 0 ? COL.up : COL.down, '#ffffff');
  }
  if (xIn !== null) {
    // dấu vào lệnh nằm phía ngược với điểm ra (ảnh lúc vào: Mua ở dưới, Bán ở trên) để nhãn không đè nhau
    const x = xIn * W, s = 7 * u;
    const below = mk.out ? Number(mk.out.price) > Number(pos.price_open) : buy;
    const top = below ? yIn + 4 * u : yIn - 4 * u - 1.5 * s;
    const apex = buy ? top : top + 1.5 * s, base = buy ? top + 1.5 * s : top;
    g.fillStyle = cIn; g.strokeStyle = '#ffffff'; g.lineWidth = 1.2 * u;
    g.beginPath(); g.moveTo(x, apex); g.lineTo(x - s, base); g.lineTo(x + s, base); g.closePath(); g.fill(); g.stroke();
    box(x, below ? top + 1.5 * s + 4 * u : top - 21 * u, (buy ? 'Mua ' : 'Bán ') + Number(pos.price_open).toFixed(2), cIn, '#ffffff');
  }
  // dòng chú thích trong dải trên cùng
  g.font = '600 ' + Math.round(12 * u) + 'px sans-serif';
  g.fillStyle = mk.out ? (mk.out.net >= 0 ? COL.up : COL.down) : '#e8e8ea';
  g.textBaseline = 'middle'; g.textAlign = 'left';
  g.fillText(mk.caption, 8 * u, band / 2, W - 16 * u);
  return { image: c2.toDataURL('image/jpeg', 0.85), w: W, h: HT };
}
"""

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


def trade_shot(bars, tf, symbol, pos, mk, timeout_ms=45000):
    """Ảnh lệnh. pos: {ticket, symbol, type BUY/SELL, volume, price_open, sl, tp, profit}.
    mk: {in: {t}, out: {t, price, net, label} hoặc None, caption}. Trả bytes JPEG."""
    import base64
    if not os.path.exists(PAGE):
        raise ChartError("Thiếu trang biểu đồ " + PAGE + " (chạy lại cai_dat.ps1)")
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        raise ChartError("Chưa cài playwright (chạy lại cai_dat.ps1)")
    with _SHOT_LOCK, sync_playwright() as p:
        browser, page, frame = _open(p, 860, timeout_ms)
        try:
            out = frame.evaluate(TRADE_JS, {"bars": bars, "tf": tf, "name": "Live Exness/MT5 qua VPS " + symbol,
                                            "pos": pos, "mk": mk, "maxW": 900})
        finally:
            browser.close()
    if not out or out.get("error"):
        raise ChartError((out or {}).get("error") or "Biểu đồ không trả ảnh")
    return base64.b64decode(out["image"].split(",", 1)[1])
