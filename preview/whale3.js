// Cá voi xanh phát sáng: thuật toán giống hệt bản Kotlin (WhaleLayer) để xem trước.
function makeWhale3() {
  const PS  = [0, .02, .05, .09, .14, .20, .28, .36, .45, .55, .64, .72, .79, .85, .90, .94, 1];
  const TOP = [0, .028, .045, .058, .068, .078, .088, .093, .093, .086, .074, .058, .042, .028, .018, .012, .008];
  const BOT = [0, .030, .052, .068, .082, .094, .104, .108, .104, .092, .074, .054, .036, .022, .014, .010, .008];
  const lerp = (arr, s) => {
    if (s <= 0) return arr[0];
    for (let i = 1; i < PS.length; i++) if (s <= PS[i]) {
      const f = (s - PS[i - 1]) / (PS[i] - PS[i - 1]), g = f * f * (3 - 2 * f);
      return arr[i - 1] + (arr[i] - arr[i - 1]) * g;
    }
    return arr[arr.length - 1];
  };
  const top = s => lerp(TOP, s), bot = s => lerp(BOT, s);
  const mouthY = s => -0.006 - 0.022 * Math.sin(Math.min(s / 0.2, 1) * Math.PI * 0.85);
  const PI = Math.PI;
  let seed = 21; const r = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  const SPECKS = 70, spS = [], spV = [], spB = [];
  for (let i = 0; i < SPECKS; i++) { spS.push(0.06 + r() * 0.78); spV.push(Math.pow(r(), 0.7) * 1.6 - 0.75); spB.push(r()); }
  const spray = [];
  let lastT = -1;

  return function draw(c, t, w, h) {
    const u = 1, L = Math.min(w, h) * 0.78, tb = t;
    const X = s => L * (0.45 - s);
    const bend = s => 0.045 * L * Math.sin(2 * PI * 0.55 * s - tb * 1.25) * Math.pow(Math.max(s - 0.35, 0) / 0.65, 2);
    // ---- dựng hình ----
    const body = [], n = 48;
    for (let i = 0; i <= n; i++) { const s = 0.93 * i / n; body.push([X(s), bend(s) - top(s) * L]); }
    for (let i = n; i >= 0; i--) { const s = 0.93 * i / n; body.push([X(s), bend(s) + bot(s) * L]); }
    const dorsal = [];
    for (let i = 0; i <= 10; i++) {
      const f = i / 10, s = 0.6 + f * 0.1;
      const hump = Math.pow(Math.sin(f * PI), 0.8) * (1 - f * 0.45) * 0.024;
      dorsal.push([X(s), bend(s) - (top(s) + hump) * L + 0.004 * L]);
    }
    const pectoral = far => {
      const p = [], s0 = 0.26;
      const bx = X(s0) - (far ? L * 0.02 : 0), by = bend(s0) + bot(s0) * L * (far ? 0.35 : 0.7);
      const ang = (far ? 2.25 : 2.45) + Math.sin(tb * 0.9 + (far ? 1.4 : 0)) * 0.08;
      const len = L * (far ? 0.22 : 0.3);
      const ux = Math.cos(ang), uy = Math.sin(ang), nx = -uy, ny = ux, m = 16;
      for (let k = 0; k <= 2 * m + 1; k++) {
        const lead = k <= m, s = lead ? k / m : (2 * m + 1 - k) / m, v = lead ? 1 : -1;
        const wid = L * (0.038 * (1 - s) + 0.006) * (lead ? 1 + 0.16 * Math.max(0, Math.sin(s * 38)) : 1);
        const off = v * wid + Math.sin(s * PI) * L * 0.02;
        p.push([bx + ux * s * len + nx * off, by + uy * s * len + ny * off]);
      }
      return p;
    };
    const fin = pectoral(false), farFin = pectoral(true);
    const tail = [];
    const sT = 0.93, tang = Math.atan2(bend(sT) - bend(sT - 0.01), X(sT) - X(sT - 0.01));
    const flap = Math.cos(2 * PI * 0.55 * sT - tb * 1.25), rx = X(sT), ry = bend(sT);
    for (const lobe of [-1, 1]) {
      const dir = tang + lobe * (1.05 + 0.15 * flap * lobe) + flap * 0.14;
      const ux = Math.cos(dir), uy = Math.sin(dir), bx = Math.cos(tang), by = Math.sin(tang), m = 14, p = [];
      for (let k = 0; k <= 2 * m + 1; k++) {
        const lead = k <= m, s = lead ? k / m : (2 * m + 1 - k) / m, v = lead ? 1 : -1;
        const wid = L * (0.034 * Math.pow(Math.sin(Math.min(s, 0.999) * PI), 0.6) * (1 - 0.55 * s) + 0.004);
        const along = s * L * 0.16, sweep = s * s * L * 0.06;
        p.push([rx + ux * along + bx * sweep - uy * v * wid, ry + uy * along + by * sweep + ux * v * wid]);
      }
      tail.push(p);
    }
    const lines = [];
    for (let j = 0; j <= 8; j++) {
      const f = j / 8, sEnd = 0.30 + 0.16 * (1 - f), p = [];
      for (let i = 0; i <= 20; i++) {
        const s = 0.025 + (sEnd - 0.025) * i / 20;
        const lo = -bot(s) * 0.92;
        const hi = s < 0.2 ? mouthY(s) - 0.008 : -0.024 + (-bot(s) * 0.3 + 0.024) * Math.min((s - 0.2) / 0.1, 1);
        p.push([X(s), bend(s) - (lo + (hi - lo) * f) * L]);
      }
      lines.push(p);
    }
    const mouth = []; for (let i = 0; i <= 16; i++) { const s = 0.2 * i / 16; mouth.push([X(s), bend(s) - mouthY(s) * L]); }
    lines.push(mouth);

    // ---- vị trí trên màn hình ----
    const k = t * 0.075;
    const cx = w * (0.5 + 0.36 * Math.sin(k)), cy = h * (0.5 + 0.34 * Math.sin(1.83 * k + 0.7));
    const dxv = w * 0.36 * Math.cos(k), dyv = h * 0.34 * 1.83 * Math.cos(1.83 * k + 0.7);
    const sx = Math.tanh(3.5 * Math.cos(k)), sgn = sx >= 0 ? 1 : -1;
    const tilt = Math.max(-0.5, Math.min(0.5, Math.atan2(dyv * sgn, Math.abs(dxv)))) * Math.abs(sx);

    const pathOf = (pts, closed) => { c.beginPath(); pts.forEach((q, i) => i ? c.lineTo(q[0], q[1]) : c.moveTo(q[0], q[1])); if (closed) c.closePath(); };
    const tailPath = () => { c.beginPath(); for (const p of tail) { p.forEach((q, i) => i ? c.lineTo(q[0], q[1]) : c.moveTo(q[0], q[1])); c.closePath(); } };
    const GLOW = 'rgba(47,168,255,', RIM = 'rgba(143,227,255,';
    const glow = mk => { c.lineJoin = c.lineCap = 'round';
      [[16, 14], [8, 26], [3.5, 50]].forEach(([wd, a]) => { mk(); c.strokeStyle = GLOW + a / 255 + ')'; c.lineWidth = wd * u; c.stroke(); }); };
    const rim = (mk, a) => { mk(); c.strokeStyle = RIM + a / 255 + ')'; c.lineWidth = 1.3 * u; c.stroke(); };
    let g = c.createLinearGradient(0, -0.1 * L, 0, 0.11 * L);
    g.addColorStop(0, '#0A2259'); g.addColorStop(0.55, '#1A53B5'); g.addColorStop(1, '#3C92EC');
    const bodyG = g;
    const finG = c.createLinearGradient(0, 0, 0, 0.32 * L); finG.addColorStop(0, '#2A80DC'); finG.addColorStop(1, '#8EE0FF');

    c.save();
    c.translate(cx, cy); c.rotate(tilt); c.scale(sx, 1);
    const fb = () => pathOf(farFin, true), tp = tailPath, bp = () => pathOf(body, true), dp = () => pathOf(dorsal, true), np = () => pathOf(fin, true);
    glow(fb); fb(); c.fillStyle = finG; c.globalAlpha = 120 / 255; c.fill(); c.globalAlpha = 1;
    glow(tp); glow(bp);
    tp(); c.fillStyle = finG; c.globalAlpha = 225 / 255; c.fill();
    c.fillStyle = bodyG; c.globalAlpha = 235 / 255; bp(); c.fill(); dp(); c.fill(); c.globalAlpha = 1;
    rim(tp, 200); rim(bp, 210); rim(dp, 170);
    c.strokeStyle = RIM + 95 / 255 + ')'; c.lineWidth = 0.8 * u; for (const p of lines) { pathOf(p, false); c.stroke(); }
    for (let i = 0; i < SPECKS; i++) {
      const s = spS[i], v = spV[i], hh = v >= 0 ? top(s) : bot(s);
      const tw = 0.45 + 0.55 * (0.5 + 0.5 * Math.sin(t * (0.8 + spB[i]) + i * 1.7));
      c.fillStyle = `rgba(255,255,255,${tw * (90 + spB[i] * 150) / 255})`;
      c.beginPath(); c.arc(X(s), bend(s) - v * hh * L, (1 + spB[i] * 1.6) * u / 2, 0, 7); c.fill();
    }
    const ex = X(0.205), ey = bend(0.205) - (mouthY(0.2) + 0.013) * L;
    c.fillStyle = '#0A1E4C'; c.beginPath(); c.arc(ex, ey, 0.008 * L, 0, 7); c.fill();
    c.strokeStyle = RIM + 230 / 255 + ')'; c.lineWidth = 1.2 * u; c.stroke();
    glow(np); np(); c.fillStyle = finG; c.globalAlpha = 240 / 255; c.fill(); c.globalAlpha = 1; rim(np, 220);
    c.restore();

    // ---- phun nước ----
    const dt = lastT < 0 ? 0 : Math.min(Math.max(t - lastT, 0), 0.1); lastT = t;
    const ph = t % 14;
    if (ph < 1.7 && Math.abs(sx) > 0.5) {
      const lx = X(0.25) * sx, ly = bend(0.25) - top(0.25) * L, ct = Math.cos(tilt), st = Math.sin(tilt);
      const hx = cx + lx * ct - ly * st, hy = cy + lx * st + ly * ct;
      const strength = ph < 0.3 ? ph / 0.3 : 1 - (ph - 0.3) / 1.4 * 0.6;
      const emit = Math.floor(dt * 70) + 1;
      for (let i = 0; i < emit; i++) {
        const plume = Math.random() < 0.5 ? 1 : -1;
        spray.push({ x: hx + (Math.random() - 0.5) * 3 * u, y: hy, vx: (plume * (10 + Math.random() * 16) + (Math.random() - 0.5) * 8) * u, vy: -(70 + Math.random() * 55) * strength * u, life: 1 });
      }
    }
    const drag = Math.exp(-1.6 * dt);
    for (let i = spray.length - 1; i >= 0; i--) {
      const p = spray[i]; p.life -= dt / 2.4;
      if (p.life <= 0) { spray.splice(i, 1); continue; }
      p.vx *= drag; p.vy = p.vy * drag + 22 * u * dt; p.x += p.vx * dt; p.y += p.vy * dt;
      const a = p.life;
      c.fillStyle = `rgba(191,239,255,${a * a * 70 / 255})`; c.beginPath(); c.arc(p.x, p.y, (1.5 + (1 - a) * 7) * u, 0, 7); c.fill();
      c.fillStyle = `rgba(255,255,255,${a * 200 / 255})`; c.beginPath(); c.arc(p.x, p.y, 0.75 * u, 0, 7); c.fill();
    }
  };
}
