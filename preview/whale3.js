// Cá voi xanh phát sáng: thuật toán giống hệt bản Kotlin (WhaleLayer) để xem trước.
function makeWhale3() {
  const PS  = [0, .02, .05, .09, .14, .20, .28, .36, .45, .55, .64, .72, .79, .85, .90, .94, 1];
  const TOP = [0, .028, .045, .058, .068, .078, .088, .093, .093, .086, .074, .058, .042, .028, .018, .012, .008];
  const BOT = [0, .030, .052, .068, .082, .094, .104, .108, .104, .092, .074, .054, .036, .022, .014, .010, .008];
  const DORSAL = [0.585, 0, 0.615, 0.006, 0.64, 0.015, 0.66, 0.025, 0.672, 0.031, 0.678, 0.029, 0.675, 0.02, 0.68, 0.01, 0.695, 0.003, 0.71, 0];
  const lerp = (arr, s) => {
    if (s <= 0) return arr[0];
    for (let i = 1; i < PS.length; i++) if (s <= PS[i]) {
      const f = (s - PS[i - 1]) / (PS[i] - PS[i - 1]), g = f * f * (3 - 2 * f);
      return arr[i - 1] + (arr[i] - arr[i - 1]) * g;
    }
    return arr[arr.length - 1];
  };
  const top = s => lerp(TOP, s), bot = s => lerp(BOT, s);
  const mouthY = s => -0.004 - 0.024 * Math.sin(Math.min(s / 0.22, 1) * Math.PI * 0.85);
  const PI = Math.PI;
  let seed = 21; const r = () => { seed = (seed * 16807) % 2147483647; return (seed - 1) / 2147483646; };
  const SPECKS = 110, FIN_SPECKS = 12, GROOVES = 15;
  const spS = [], spV = [], spB = [], fsS = [], fsV = [];
  for (let i = 0; i < SPECKS; i++) { spS.push(0.05 + r() * 0.82); spV.push(Math.pow(r(), 0.6) * 1.7 - 0.8); spB.push(r()); }
  for (let i = 0; i < FIN_SPECKS; i++) { fsS.push(0.1 + r() * 0.8); fsV.push(r() * 1.4 - 0.7); }
  const spray = [];
  let lastT = -1;
  const RIM = a => `rgba(143,227,255,${a / 255})`, GLOW = a => `rgba(47,168,255,${a / 255})`;

  return function draw(c, t, w, h) {
    const u = 1, L = Math.min(w, h) * 0.5, tb = t;
    const X = s => L * (0.45 - s);
    const bend = s => 0.045 * L * Math.sin(2 * PI * 0.55 * s - tb * 1.25) * Math.pow(Math.max(s - 0.35, 0) / 0.65, 2);
    // ---- dựng hình ----
    const body = [], back = [], n = 56;
    for (let i = 0; i <= n; i++) { const s = 0.93 * i / n; const q = [X(s), bend(s) - top(s) * L]; body.push(q); back.push(q); }
    for (let i = n; i >= 0; i--) { const s = 0.93 * i / n; body.push([X(s), bend(s) + bot(s) * L]); }
    const dorsal = [];
    for (let j = 0; j < DORSAL.length; j += 2) { const s = DORSAL[j]; dorsal.push([X(s), bend(s) - (top(s) + DORSAL[j + 1]) * L + 0.003 * L]); }
    let finB = [0, 0]; const finSp = [];
    const pectoral = far => {
      const p = [], s0 = 0.26;
      const bx = X(s0) - (far ? L * 0.02 : 0), by = bend(s0) + bot(s0) * L * (far ? 0.35 : 0.7);
      const ang = (far ? 2.25 : 2.45) + Math.sin(tb * 0.9 + (far ? 1.4 : 0)) * 0.08;
      const len = L * (far ? 0.22 : 0.3);
      const ux = Math.cos(ang), uy = Math.sin(ang), nx = -uy, ny = ux, m = 20;
      const wid = (s, v) => L * (0.04 * Math.pow(1 - s, 0.8) + 0.006) * (1 + (v > 0 ? 0.16 : 0.08) * Math.max(0, Math.sin(s * 36 + (v > 0 ? 0 : 1.5))));
      for (let k = 0; k <= 2 * m + 1; k++) {
        const lead = k <= m, s = lead ? k / m : (2 * m + 1 - k) / m, v = lead ? 1 : -1;
        const off = v * wid(s, v) + Math.sin(s * PI) * L * 0.02;
        p.push([bx + ux * s * len + nx * off, by + uy * s * len + ny * off]);
      }
      if (!far) {
        finB = [bx, by];
        for (let i = 0; i < FIN_SPECKS; i++) {
          const s = fsS[i], off = fsV[i] * wid(s, 1) + Math.sin(s * PI) * L * 0.02;
          finSp.push([bx + ux * s * len + nx * off, by + uy * s * len + ny * off]);
        }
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
    const grooves = [];
    for (let j = 0; j < GROOVES; j++) {
      const f = (j + 1) / GROOVES, sStart = 0.015 + 0.025 * f, sEnd = 0.27 + 0.3 * Math.pow(f, 0.7), p = [];
      for (let i = 0; i <= 24; i++) {
        const s = sStart + (sEnd - sStart) * i / 24;
        const lo = -bot(s) * 0.94;
        const hi = s < 0.22 ? mouthY(s) - 0.006 : mouthY(0.22) - 0.006 + (-bot(s) * 0.22 - mouthY(0.22) + 0.006) * Math.min((s - 0.22) / 0.12, 1);
        p.push([X(s), bend(s) - (hi + (lo - hi) * f) * L]);
      }
      grooves.push(p);
    }
    const mouth = []; for (let i = 0; i <= 18; i++) { const s = 0.22 * i / 18; mouth.push([X(s), bend(s) - mouthY(s) * L]); }

    // ---- vị trí trên màn hình ----
    const k = t * 0.075;
    const cx = w * (0.5 + 0.34 * Math.sin(k)), cy = h * (0.5 + 0.36 * Math.sin(1.83 * k + 0.7));
    const dxv = w * 0.34 * Math.cos(k), dyv = h * 0.36 * 1.83 * Math.cos(1.83 * k + 0.7);
    const sx = Math.tanh(3.5 * Math.cos(k)), sgn = sx >= 0 ? 1 : -1;
    const tilt = Math.max(-0.5, Math.min(0.5, Math.atan2(dyv * sgn, Math.abs(dxv)))) * Math.abs(sx);

    const poly = (pts, closed) => { pts.forEach((q, i) => i ? c.lineTo(q[0], q[1]) : c.moveTo(q[0], q[1])); if (closed) c.closePath(); };
    const P = (pts, closed) => () => { c.beginPath(); poly(pts, closed); };
    const tailP = () => { c.beginPath(); for (const p of tail) poly(p, true); };
    const groovesP = () => { c.beginPath(); for (const p of grooves) poly(p, false); };
    c.lineJoin = c.lineCap = 'round';
    const glow = (mk, kk = 1) => [[0.06 * L, 16], [0.028 * L, 28], [0.011 * L, 60]].forEach(([wd, a]) => { mk(); c.strokeStyle = GLOW(a * kk); c.lineWidth = wd; c.stroke(); });
    const rim = (mk, a, wd = 1.1) => { mk(); c.strokeStyle = RIM(a); c.lineWidth = wd * u; c.stroke(); };
    const bodyG = c.createLinearGradient(0, -0.095 * L, 0, 0.11 * L);
    [[0, '#3E92F2'], [0.3, '#1C5CC8'], [0.62, '#0C2F80'], [1, '#081C50']].forEach(([o, col]) => bodyG.addColorStop(o, col));
    const fbx = X(0.26), fby = bot(0.26) * L * 0.7;
    const finG = c.createLinearGradient(fbx, fby, fbx + Math.cos(2.45) * 0.3 * L, fby + Math.sin(2.45) * 0.3 * L);
    finG.addColorStop(0, '#2F8EF0'); finG.addColorStop(0.5, '#5CC0FF'); finG.addColorStop(1, '#9AE6FF');
    const tailG = c.createLinearGradient(X(0.9), 0, X(1.05), 0); tailG.addColorStop(0, '#2A78DC'); tailG.addColorStop(1, '#6CCBFF');
    const fillP = (mk, g, a) => { mk(); c.fillStyle = g; c.globalAlpha = a / 255; c.fill(); c.globalAlpha = 1; };

    c.save();
    c.translate(cx, cy); c.rotate(tilt); c.scale(sx, 1);
    const farP = P(farFin, true), bodyP = P(body, true), dorsalP = P(dorsal, true), backP = P(back, false), finP = P(fin, true), mouthP = P(mouth, false);
    glow(farP, 0.6); fillP(farP, finG, 110);
    glow(tailP); glow(bodyP);
    fillP(tailP, tailG, 235); fillP(bodyP, bodyG, 245); fillP(dorsalP, bodyG, 245);
    rim(tailP, 210); rim(bodyP, 150); rim(dorsalP, 200);
    backP(); c.strokeStyle = RIM(60); c.lineWidth = 3.2 * u; c.stroke(); rim(backP, 235, 1.5);
    groovesP(); c.strokeStyle = RIM(105); c.lineWidth = 0.7 * u; c.stroke();
    mouthP(); c.strokeStyle = RIM(50); c.lineWidth = 2.6 * u; c.stroke(); rim(mouthP, 230, 1.2);
    for (let i = 0; i < SPECKS; i++) {
      const s = spS[i], v = spV[i], hh = v >= 0 ? top(s) : bot(s), b = spB[i];
      const x = X(s), y = bend(s) - v * hh * L * 0.9;
      const tw = 0.5 + 0.5 * (0.5 + 0.5 * Math.sin(t * (0.8 + b) + i * 1.7));
      if (b > 0.88) { c.fillStyle = `rgba(191,239,255,${tw * 60 / 255})`; c.beginPath(); c.arc(x, y, 2.25 * u, 0, 7); c.fill(); }
      c.fillStyle = `rgba(255,255,255,${tw * (110 + b * 145) / 255})`; c.beginPath(); c.arc(x, y, (0.9 + b * 1.4) * u / 2, 0, 7); c.fill();
    }
    const ex = X(0.226), ey = bend(0.226) - (mouthY(0.22) + 0.016) * L;
    c.fillStyle = '#06143A'; c.beginPath(); c.arc(ex, ey, 0.0085 * L, 0, 7); c.fill();
    const eyeArc = () => { c.beginPath(); c.ellipse(ex, ey, 0.0085 * L, 0.0065 * L, 0, 200 * PI / 180, 450 * PI / 180); };
    eyeArc(); c.strokeStyle = RIM(70); c.lineWidth = 3 * u; c.stroke();
    eyeArc(); c.strokeStyle = 'rgba(191,243,255,0.98)'; c.lineWidth = 1.3 * u; c.stroke();
    for (let i = 0; i <= 2; i++) {
      c.beginPath(); c.ellipse(finB[0], finB[1] - 0.01 * L, 0.026 * L * (1 + 0.4 * i), 0.02 * L * (1 + 0.4 * i), 0, 0, 7);
      c.strokeStyle = RIM(120 - i * 35); c.lineWidth = 0.8 * u; c.stroke();
    }
    glow(finP, 1.3); fillP(finP, finG, 245); rim(finP, 240, 1.3);
    finSp.forEach(([x, y], i) => { c.fillStyle = `rgba(255,255,255,${(150 + (i * 37) % 100) / 255})`; c.beginPath(); c.arc(x, y, (1 + (i % 3) * 0.5) * u / 2, 0, 7); c.fill(); });
    c.restore();

    // ---- phun nước ----
    const dt = lastT < 0 ? 0 : Math.min(Math.max(t - lastT, 0), 0.1); lastT = t;
    const q = L / 200, ph = t % 14;
    if (ph < 1.7 && Math.abs(sx) > 0.5) {
      const lx = X(0.25) * sx, ly = bend(0.25) - top(0.25) * L, ct = Math.cos(tilt), st = Math.sin(tilt);
      const hx = cx + lx * ct - ly * st, hy = cy + lx * st + ly * ct;
      const strength = ph < 0.3 ? ph / 0.3 : 1 - (ph - 0.3) / 1.4 * 0.6;
      const emit = Math.floor(dt * 70) + 1;
      for (let i = 0; i < emit; i++) {
        const plume = Math.random() < 0.5 ? 1 : -1;
        spray.push({ x: hx + (Math.random() - 0.5) * 2 * q, y: hy, vx: (plume * (7 + Math.random() * 12) + (Math.random() - 0.5) * 6) * q, vy: -(50 + Math.random() * 40) * strength * q, life: 1 });
      }
    }
    const drag = Math.exp(-1.6 * dt);
    for (let i = spray.length - 1; i >= 0; i--) {
      const p = spray[i]; p.life -= dt / 2.4;
      if (p.life <= 0) { spray.splice(i, 1); continue; }
      p.vx *= drag; p.vy = p.vy * drag + 16 * q * dt; p.x += p.vx * dt; p.y += p.vy * dt;
      const a = p.life;
      c.fillStyle = `rgba(191,239,255,${a * a * 70 / 255})`; c.beginPath(); c.arc(p.x, p.y, (1 + (1 - a) * 5) * q, 0, 7); c.fill();
      c.fillStyle = `rgba(255,255,255,${a * 200 / 255})`; c.beginPath(); c.arc(p.x, p.y, 0.6 * u, 0, 7); c.fill();
    }
  };
}
