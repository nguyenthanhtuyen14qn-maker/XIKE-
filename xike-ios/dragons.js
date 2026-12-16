// =====================================================================
// XI KE - RỒNG ĐÔI
// Hai con rồng vẽ bằng code bay đuổi theo nhau khắp màn hình:
// Bạch Long (màu kem ngà) bay trước, Hắc Long (đen tuyền, viền kem ngược sáng) đuổi theo — màu theo ảnh mẫu.
// Thân uốn theo đường bay, cánh dơi vỗ (lúc vỗ lúc lượn), nghiêng cánh khi rẽ, đầu tia sáng ở đầu cánh.
// Chạm vào một con: nó phun lửa và lao lên. Chạm chỗ trống: cả hai bay về phía đó.
// Bản Android dùng cùng thuật toán: Dragons.kt
// =====================================================================
"use strict";
const XikeDragons = (() => {
  const N = 44;                                    // số điểm sống lưng từ đầu (0) tới chóp đuôi (1)
  const WIDTH = [[0, 0.03], [0.05, 0.03], [0.13, 0.036], [0.24, 0.066], [0.34, 0.068], [0.44, 0.054],
                 [0.52, 0.04], [0.7, 0.021], [0.9, 0.009], [1, 0.002]];
  const HEAD = [[0.115, 0], [0.11, 0.016], [0.086, 0.024], [0.056, 0.03], [0.03, 0.043], [0.004, 0.046], [-0.022, 0.04], [-0.045, 0.03]];
  const WING = [[0.07, 0.25], [0.0, 0.53], [-0.15, 0.46], [-0.25, 0.33], [-0.3, 0.19]];   // cổ tay, 4 đầu ngón
  const S_SHOULDER = 0.24, S_REAR = 0.41, S_LEG = 0.47, S_FIN = 0.88;

  function prof(s) {
    for (let i = 1; i < WIDTH.length; i++) if (s <= WIDTH[i][0]) {
      const [s0, w0] = WIDTH[i - 1], [s1, w1] = WIDTH[i];
      let f = (s - s0) / (s1 - s0); f = f * f * (3 - 2 * f);
      return w0 + (w1 - w0) * f;
    }
    return WIDTH[WIDTH.length - 1][1];
  }
  // Mỗi con rồng bay như một con chim thật: có hướng bay, tốc độ, và không quẹo gắt hơn bán kính R_MIN
  // (để thân không bị cuộn lại). Con trước bay qua các điểm ngẫu nhiên trên màn hình,
  // con sau bám theo đúng vệt bay của con trước. Thân rồng đi theo vệt bay của chính nó.
  const HN = 160, R_MIN = 0.42, SPEED = 0.6, FOLLOW = 0.9, GAP = 0.35;

  // Màu giữ đúng theo ảnh mẫu: rồng đen tuyền viền kem (ngược sáng), rồng trắng màu kem ngà
  const STYLES = [
    { // Bạch Long
      fill: "#EADFC8", hi: "rgba(255,250,238,0.5)", mem: "rgba(217,199,163,0.85)", rim: "#F6ECD6", rib: "rgba(160,138,102,0.85)",
      spike: "#9C8664", eye: "#2B2118", fire: ["255,246,225", "236,214,170"], spark: "246,236,214", scale: 1,
    },
    { // Hắc Long
      fill: "#0B0B0D", hi: null, mem: "rgba(14,13,15,0.94)", rim: "#E6D6B4", rib: "rgba(74,66,56,0.9)",
      spike: "#1A1816", eye: "#F2E6CC", fire: ["255,244,220", "233,214,176"], spark: "230,214,180", scale: 0.94,
    },
  ];

  function hexRgb(hex) { const n = parseInt(hex.slice(1), 16); return `${n >> 16},${(n >> 8) & 255},${n & 255}`; }

  function make() {
    const mk = () => ({
      px: 0, py: 0, h: 0, boost: 0, flap: Math.random() * 6, fire: -1, lb: 1, seg: 1,
      hx: new Float32Array(HN), hy: new Float32Array(HN), hi: 0,
      x: new Float32Array(N), y: new Float32Array(N), tx: new Float32Array(N), ty: new Float32Array(N),
    });
    return {
      d: [mk(), mk()], wx: 0, wy: 0, wUntil: 0, lastT: -1, W: 0, H: 0, ready: false,
      parts: Array.from({ length: 260 }, () => ({ x: 0, y: 0, vx: 0, vy: 0, l: 0, k: 0, r: 0, c: "", kind: 0 })), pn: 0,
    };
  }
  // Đặt hai con thẳng hàng, bay chéo lên
  function place(st, W, H, lb) {
    const h = -1.0, cx = Math.cos(h), cy = Math.sin(h);
    st.d.forEach((d, i) => {
      d.lb = lb * STYLES[i].scale; d.seg = d.lb / (N - 1) / 2; d.h = h;
      const back = i * lb * (FOLLOW + GAP);
      d.px = W * 0.45 - cx * back; d.py = H * 0.55 - cy * back;
      for (let k = 0; k < HN; k++) { d.hx[k] = d.px - cx * d.seg * (HN - 1 - k); d.hy[k] = d.py - cy * d.seg * (HN - 1 - k); }
      d.hi = HN - 1;
    });
    st.wx = W * 0.7; st.wy = H * 0.2; st.ready = true;
  }
  function record(d) {
    for (let guard = 0; guard < 40; guard++) {
      const lx = d.hx[d.hi], ly = d.hy[d.hi], dist = Math.hypot(d.px - lx, d.py - ly);
      if (dist < d.seg) break;
      const f = d.seg / dist; d.hi = (d.hi + 1) % HN;
      d.hx[d.hi] = lx + (d.px - lx) * f; d.hy[d.hi] = ly + (d.py - ly) * f;
    }
  }
  function steer(d, tx, ty, v, dt) {
    let diff = Math.atan2(ty - d.py, tx - d.px) - d.h; diff = Math.atan2(Math.sin(diff), Math.cos(diff));
    const wmax = v / (R_MIN * d.lb);
    d.h += Math.max(-wmax, Math.min(wmax, diff * 2.2)) * dt;
    d.px += Math.cos(d.h) * v * dt; d.py += Math.sin(d.h) * v * dt;
    record(d);
  }
  // Điểm trên vệt bay cách đầu một quãng dist (đi ngược theo vệt)
  function trail(d, dist, o) {
    let px = d.px, py = d.py, acc = 0, k = d.hi;
    for (let n = 0; n < HN - 1; n++) {
      const qx = d.hx[k], qy = d.hy[k], seg = Math.hypot(qx - px, qy - py);
      if (acc + seg >= dist && seg > 0) { const f = (dist - acc) / seg; o[0] = px + (qx - px) * f; o[1] = py + (qy - py) * f; return o; }
      acc += seg; px = qx; py = qy; k = (k - 1 + HN) % HN;
    }
    o[0] = px; o[1] = py; return o;
  }
  const P0 = [0, 0];
  function buildSpine(d, t, seed) {
    const lb = d.lb, step = lb / (N - 1);
    let px = d.px, py = d.py, acc = 0, j = 1, k = d.hi;
    d.x[0] = px; d.y[0] = py;
    for (let n = 0; n < HN - 1 && j < N; n++) {
      const qx = d.hx[k], qy = d.hy[k], seg = Math.hypot(qx - px, qy - py);
      while (j < N && acc + seg >= j * step) {
        const f = seg > 0 ? (j * step - acc) / seg : 0;
        d.x[j] = px + (qx - px) * f; d.y[j] = py + (qy - py) * f; j++;
      }
      acc += seg; px = qx; py = qy; k = (k - 1 + HN) % HN;
    }
    for (; j < N; j++) { d.x[j] = px; d.y[j] = py; }
    tangents(d);
    // thân uốn lượn nhẹ như rắn, mạnh dần về đuôi
    for (let i = 0; i < N; i++) {
      const s = i / (N - 1), a = lb * 0.022 * Math.sin(7 * s - 3.2 * t + seed) * Math.min(1, s * 2.2);
      d.x[i] += -d.ty[i] * a; d.y[i] += d.tx[i] * a;
    }
    tangents(d);
  }
  function tangents(d) {
    for (let i = 0; i < N; i++) {
      const a = Math.max(i - 1, 0), b = Math.min(i + 1, N - 1);
      let dx = d.x[a] - d.x[b], dy = d.y[a] - d.y[b]; const l = Math.hypot(dx, dy) || 1;
      d.tx[i] = dx / l; d.ty[i] = dy / l;
    }
  }
  const idx = s => Math.round(s * (N - 1));

  // Đường cong mượt qua dãy điểm
  function smooth(c, pts, close) {
    c.moveTo(pts[0], pts[1]);
    const n = pts.length / 2;
    for (let i = 1; i < n - 1; i++) {
      c.quadraticCurveTo(pts[2 * i], pts[2 * i + 1], (pts[2 * i] + pts[2 * i + 2]) / 2, (pts[2 * i + 1] + pts[2 * i + 3]) / 2);
    }
    c.lineTo(pts[2 * n - 2], pts[2 * n - 1]);
    if (close) c.closePath();
  }
  function local(d, i, a, b, lb, out) {     // điểm (a tới trước, b sang trái) quanh điểm sống lưng i
    out[0] = d.x[i] + d.tx[i] * a * lb - d.ty[i] * b * lb;
    out[1] = d.y[i] + d.ty[i] * a * lb + d.tx[i] * b * lb;
    return out;
  }

  function rim(c, col, q, glow) {
    c.lineJoin = "round"; c.lineCap = "round";
    c.strokeStyle = `rgba(${col},${0.16 * glow})`; c.lineWidth = 7 * q; c.stroke();
    c.strokeStyle = `rgba(${col},${0.35 * glow})`; c.lineWidth = 3 * q; c.stroke();
    c.strokeStyle = `rgba(${col},${0.95})`; c.lineWidth = 1.2 * q; c.stroke();
  }

  function drawDragon(st, c, d, sty, accent, t) {
    const lb = d.lb, q = lb / 215;
    const rimC = sty.rim ? hexRgb(sty.rim) : hexRgb(accent);
    const ribC = sty.rib || `rgba(${hexRgb(accent)},0.55)`;
    const P = [0, 0];

    // Rẽ: so hướng cổ với hướng hông
    const iN = idx(0.1), iH = idx(0.4);
    let turn = d.tx[iN] * d.ty[iH] - d.ty[iN] * d.tx[iH];
    turn = Math.max(-1, Math.min(1, turn * 4));

    // Cánh
    const glide = 0.5 + 0.5 * Math.sin(t * 0.21 + d.flap * 3);
    const amp = (0.25 + 0.75 * Math.min(1, glide * 1.6)) * (0.9 + 0.5 * Math.min(d.boost, 1));
    const ph = d.flap, theta = amp * 1.05 * Math.sin(ph);
    const iS = idx(S_SHOULDER), iR = idx(S_REAR);
    for (const side of [1, -1]) {
      const bank = 1 - 0.28 * side * turn;
      const pts = [];
      const wS = prof(S_SHOULDER) * 0.6;
      const sh = local(d, iS, 0.0, side * wS, lb, [0, 0]);
      const wp = WING.map(([a, b], k) => {
        const span = Math.cos(theta * (0.55 + 0.45 * b / 0.53)) * bank;
        const aa = a + 0.05 * Math.cos(ph) * (b / 0.53) - (k > 0 ? 0.02 * Math.sin(ph) : 0);
        return local(d, iS, aa, side * (wS + (b - wS) * span), lb, [0, 0]);
      });
      const rear = local(d, iR, 0, side * prof(S_REAR) * 0.7, lb, [0, 0]);
      const wr = wp[0];
      // Màng cánh
      c.beginPath();
      c.moveTo(sh[0], sh[1]);
      const mid = (p1, p2, pull) => [(p1[0] + p2[0]) / 2 + (wr[0] - (p1[0] + p2[0]) / 2) * pull, (p1[1] + p2[1]) / 2 + (wr[1] - (p1[1] + p2[1]) / 2) * pull];
      const lead = local(d, iS, 0.1, side * 0.12, lb, [0, 0]);
      c.quadraticCurveTo(lead[0], lead[1], wr[0], wr[1]);
      const lt = local(d, iS, 0.08, side * 0.42 * Math.cos(theta) * bank, lb, [0, 0]);
      c.quadraticCurveTo((lt[0] + wr[0] + wp[1][0]) / 3 + (lt[0] - wr[0]) * 0.2, (lt[1] + wr[1] + wp[1][1]) / 3 + (lt[1] - wr[1]) * 0.2, wp[1][0], wp[1][1]);
      for (let k = 2; k < wp.length; k++) { const m = mid(wp[k - 1], wp[k], 0.3); c.quadraticCurveTo(m[0], m[1], wp[k][0], wp[k][1]); }
      const m = mid(wp[wp.length - 1], rear, 0.32); c.quadraticCurveTo(m[0], m[1], rear[0], rear[1]);
      c.closePath();
      c.fillStyle = sty.mem; c.fill();
      rim(c, rimC, q * 0.8, 0.8);
      // Xương cánh
      c.strokeStyle = ribC; c.lineCap = "round";
      c.lineWidth = 3.2 * q; c.beginPath(); c.moveTo(sh[0], sh[1]); c.quadraticCurveTo(lead[0], lead[1], wr[0], wr[1]); c.stroke();
      c.lineWidth = 1.5 * q; c.beginPath();
      for (let k = 1; k < wp.length; k++) { c.moveTo(wr[0], wr[1]); c.lineTo(wp[k][0], wp[k][1]); }
      c.stroke();
      c.fillStyle = `rgba(${rimC},0.9)`; c.beginPath(); c.arc(wr[0], wr[1], 1.8 * q, 0, 6.283); c.fill();
      pts.length = 0;
      // Tia sáng đầu cánh
      if (Math.random() < 0.5) emit(st, wp[1][0], wp[1][1], (Math.random() - 0.5) * 8 * q, (Math.random() - 0.5) * 8 * q, 0.9, 1.6 * q, sty.spark || hexRgb(accent), 0);
    }

    // Chân sau thu gọn
    const iL = idx(S_LEG);
    c.strokeStyle = sty.fill; c.lineCap = "round"; c.lineJoin = "round";
    for (const side of [1, -1]) {
      const w = prof(S_LEG);
      const a = local(d, iL, 0.01, side * w * 0.8, lb, [0, 0]), b = local(d, iL, -0.015, side * (w + 0.028), lb, [0, 0]), e = local(d, iL, -0.07, side * (w + 0.018), lb, [0, 0]);
      c.beginPath(); c.moveTo(a[0], a[1]); c.lineTo(b[0], b[1]); c.lineTo(e[0], e[1]);
      c.lineWidth = 6 * q; c.strokeStyle = `rgba(${rimC},0.5)`; c.stroke();
      c.lineWidth = 4 * q; c.strokeStyle = sty.fill; c.stroke();
    }

    // Vây đuôi
    const iF = idx(S_FIN), iE = idx(0.98);
    for (const side of [1, -1]) {
      const b0 = local(d, iF, 0.01, side * prof(S_FIN), lb, [0, 0]);
      const c1 = local(d, iF, -0.0, side * 0.07, lb, [0, 0]);
      const tip = local(d, iF, -0.075, side * 0.065, lb, [0, 0]);
      const c2 = local(d, iF, -0.07, side * 0.022, lb, [0, 0]);
      const e = [d.x[iE], d.y[iE]];
      c.beginPath(); c.moveTo(b0[0], b0[1]); c.quadraticCurveTo(c1[0], c1[1], tip[0], tip[1]); c.quadraticCurveTo(c2[0], c2[1], e[0], e[1]); c.closePath();
      c.fillStyle = sty.mem; c.fill(); rim(c, rimC, q * 0.8, 0.8);
    }

    // Thân + đầu thành một hình liền
    const outline = [];
    for (let k = 0; k < HEAD.length; k++) { local(d, 0, HEAD[k][0], HEAD[k][1], lb, P); outline.push(P[0], P[1]); }
    for (let i = idx(0.05); i < N; i++) { local(d, i, 0, prof(i / (N - 1)), lb, P); outline.push(P[0], P[1]); }
    for (let i = N - 2; i >= idx(0.05); i--) { local(d, i, 0, -prof(i / (N - 1)), lb, P); outline.push(P[0], P[1]); }
    for (let k = HEAD.length - 1; k >= 0; k--) { local(d, 0, HEAD[k][0], -HEAD[k][1], lb, P); outline.push(P[0], P[1]); }
    c.beginPath(); smooth(c, outline, true);
    c.fillStyle = sty.fill; c.fill();
    rim(c, rimC, q, 1);

    // Vệt sáng dọc lưng (khối thân)
    if (sty.hi) {
      const hl = [];
      for (let i = idx(0.06); i < idx(0.8); i++) { const w = prof(i / (N - 1)) * 0.4; local(d, i, 0, w, lb, P); hl.push(P[0], P[1]); }
      for (let i = idx(0.8) - 1; i >= idx(0.06); i--) { const w = prof(i / (N - 1)) * 0.1; local(d, i, 0, -w, lb, P); hl.push(P[0], P[1]); }
      c.beginPath(); smooth(c, hl, true); c.fillStyle = sty.hi; c.fill();
    }

    // Gai lưng
    c.fillStyle = sty.spike || `rgba(${rimC},0.85)`;
    c.beginPath();
    for (let i = idx(0.07); i < idx(0.86); i += 2) {
      const s = i / (N - 1), z = 0.013 * (1 - 0.55 * s);
      const a = local(d, i, 0, z * 0.55, lb, [0, 0]), b = local(d, i, 0, -z * 0.55, lb, [0, 0]), e = local(d, i, -z * 1.9, 0, lb, [0, 0]);
      c.moveTo(a[0], a[1]); c.lineTo(e[0], e[1]); c.lineTo(b[0], b[1]); c.closePath();
    }
    c.fill();

    // Sừng
    for (const side of [1, -1]) {
      const a = local(d, 0, -0.006, side * 0.036, lb, [0, 0]), b = local(d, 0, -0.03, side * 0.038, lb, [0, 0]);
      const cc = local(d, 0, -0.06, side * 0.066, lb, [0, 0]), tip = local(d, 0, -0.11, side * 0.07, lb, [0, 0]);
      c.beginPath(); c.moveTo(a[0], a[1]); c.quadraticCurveTo(cc[0], cc[1], tip[0], tip[1]); c.quadraticCurveTo(cc[0] - (a[0] - b[0]), cc[1] - (a[1] - b[1]), b[0], b[1]); c.closePath();
      c.fillStyle = sty.fill; c.fill(); rim(c, rimC, q * 0.7, 0.7);
    }
    // Mắt
    for (const side of [1, -1]) {
      const e = local(d, 0, 0.042, side * 0.026, lb, [0, 0]);
      c.fillStyle = `rgba(${hexRgb(sty.eye)},0.25)`; c.beginPath(); c.arc(e[0], e[1], 5 * q, 0, 6.283); c.fill();
      c.fillStyle = sty.eye; c.beginPath(); c.arc(e[0], e[1], 1.9 * q, 0, 6.283); c.fill();
    }

    // Phun lửa
    if (t < d.fire) {
      const sn = local(d, 0, 0.12, 0, lb, [0, 0]);
      const fc = sty.fire || ["235,255,255", hexRgb(accent)];
      for (let n = 0; n < 4; n++) {
        const sp = (2.4 + Math.random() * 1.4) * lb, side = (Math.random() - 0.5) * 0.5;
        emit(st, sn[0], sn[1], (d.tx[0] - d.ty[0] * side) * sp, (d.ty[0] + d.tx[0] * side) * sp, 0.75, (2 + Math.random() * 2) * q, fc[n % 2], 1);
      }
    }
  }

  function emit(st, x, y, vx, vy, life, r, col, kind) {
    const p = st.parts[st.pn]; st.pn = (st.pn + 1) % st.parts.length;
    p.x = x; p.y = y; p.vx = vx; p.vy = vy; p.l = 1; p.k = 1 / life; p.r = r; p.c = col; p.kind = kind;
  }
  function drawParts(st, c, dt) {
    const prev = c.globalCompositeOperation; c.globalCompositeOperation = "lighter";
    const drag = Math.exp(-2.2 * dt);
    for (const p of st.parts) {
      if (p.l <= 0) continue;
      p.l -= dt * p.k; if (p.l <= 0) continue;
      p.vx *= drag; p.vy *= drag; p.x += p.vx * dt; p.y += p.vy * dt;
      const g = p.kind ? 1 + (1 - p.l) * 4 : 1;
      c.fillStyle = `rgba(${p.c},${p.l * (p.kind ? 0.35 : 0.8)})`;
      c.beginPath(); c.arc(p.x, p.y, p.r * g, 0, 6.283); c.fill();
    }
    c.globalCompositeOperation = prev;
  }

  function newWaypoint(st, t) {
    const W = st.W, H = st.H, a = st.d[0];
    for (let n = 0; n < 12; n++) {
      st.wx = W * (0.25 + 0.5 * Math.random()); st.wy = H * (0.16 + 0.62 * Math.random());
      if (Math.hypot(st.wx - a.px, st.wy - a.py) > Math.hypot(W, H) * 0.35) break;
    }
    st.wUntil = t + 9;
  }

  function draw(st, c, t, W, H, accent) {
    const dt = st.lastT < 0 ? 0 : Math.min(Math.max(t - st.lastT, 0), 0.1);
    st.lastT = t;
    const lb = Math.min(W * 0.6, H * 0.32);
    if (!st.ready || W !== st.W || H !== st.H) { st.W = W; st.H = H; place(st, W, H, lb); }
    const [a, b] = st.d;
    for (const d of st.d) { d.boost *= Math.exp(-dt / 0.9); d.flap += dt * 2 * Math.PI * 0.85 * (1 + 0.8 * d.boost); }
    // Con trước: bay tới điểm hẹn, tới nơi (hoặc hết giờ) thì chọn điểm mới
    if (Math.hypot(st.wx - a.px, st.wy - a.py) < lb * 0.7 || t > st.wUntil) newWaypoint(st, t);
    const v = lb * SPEED;
    steer(a, st.wx, st.wy, v * (1 + a.boost), dt);
    // Con sau: nhắm vào vệt bay ngay sau đuôi con trước, tăng tốc khi bị bỏ xa
    const aim = trail(a, a.lb * FOLLOW, P0);
    const gap = Math.hypot(aim[0] - b.px, aim[1] - b.py);
    const catchUp = Math.max(-0.5, Math.min(0.9, (gap - lb * GAP) / lb * 1.5));
    steer(b, aim[0], aim[1], v * (1 + b.boost + catchUp), dt);

    buildSpine(a, t, 0); buildSpine(b, t, 2.1);
    drawParts(st, c, dt);
    drawDragon(st, c, b, STYLES[1], accent, t);     // con đuổi theo vẽ trước (ở dưới)
    drawDragon(st, c, a, STYLES[0], accent, t);
  }

  /** Chạm tại (x, y). Trả về true nếu chạm trúng một con rồng. */
  function tap(st, x, y) {
    if (st.lastT < 0) return false;
    for (const d of st.d) {
      for (let i = 0; i < N; i += 2) {
        const r = (prof(i / (N - 1)) + 0.05) * d.lb;
        if ((x - d.x[i]) ** 2 + (y - d.y[i]) ** 2 <= r * r) {
          d.fire = st.lastT + 1.1; d.boost = 1.4;
          return true;
        }
      }
    }
    st.wx = Math.max(st.W * 0.1, Math.min(st.W * 0.9, x)); st.wy = Math.max(st.H * 0.08, Math.min(st.H * 0.9, y));
    st.wUntil = st.lastT + 6;
    return false;
  }

  return { make, draw, tap };
})();
