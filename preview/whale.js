// Cá voi ánh sao: thuật toán giống hệt bản Kotlin (WhaleLayer) để xem trước.
function makeWhale(seed) {
  let s0 = seed || 7;
  const rnd = () => { s0 = (s0 * 16807) % 2147483647; return (s0 - 1) / 2147483646; };
  const pts = [];
  // Thân: s 0 (đầu) .. 1 (cuống đuôi), v -1 (bụng) .. 1 (lưng)
  for (let i = 0; i < 1100; i++) {
    const s = Math.pow(rnd(), 0.9) * 0.92;
    const edge = rnd() < 0.5;
    let v = edge ? (0.85 + rnd() * 0.15) * (rnd() < 0.5 ? -1 : 1) : (rnd() * 2 - 1) * 0.95;
    const b = rnd() < 0.05 ? 3 : (edge ? 2 : (rnd() < 0.4 ? 1 : 0));
    pts.push({ k: 0, s, v, b });
  }
  // Vây ngực (gần và xa)
  for (let side = 0; side < 2; side++) for (let i = 0; i < 110; i++) {
    const a = Math.sqrt(rnd()), c = rnd() * 2 - 1;
    pts.push({ k: 1 + side, s: a, v: c, b: rnd() < 0.05 ? 3 : (Math.abs(c) > 0.75 ? 2 : 0) });
  }
  // Đuôi (2 thuỳ)
  for (let lobe = -1; lobe <= 1; lobe += 2) for (let i = 0; i < 190; i++) {
    const a = rnd(), c = rnd() * 2 - 1;
    pts.push({ k: 3, lobe, s: a, v: c, b: rnd() < 0.05 ? 3 : (Math.abs(c) > 0.7 ? 2 : 0) });
  }
  return pts;
}

function whaleWidth(s) {
  // nửa bề ngang thân (tính theo chiều dài L)
  const head = s < 0.26 ? Math.pow(Math.sin(s / 0.26 * Math.PI / 2), 0.75) : 1;
  const tail = s > 0.3 ? 1 - 0.9 * Math.pow((s - 0.3) / 0.62, 1.1) : 1;
  return 0.115 * Math.max(head, 0.12) * Math.max(tail, 0.08);
}

// Trả về mảng [x, y, b] trong toạ độ màn hình
function whalePoints(pts, t, cx, cy, L, heading) {
  const out = [];
  const bend = s => 0.07 * L * Math.sin(Math.PI * 2 * 0.75 * s - t * 1.9) * s * s;
  const ch = Math.cos(heading), sh = Math.sin(heading);
  const toScreen = (lx, ly) => [cx + lx * ch - ly * sh, cy + lx * sh + ly * ch];
  // trục thân: đầu ở +x, đuôi ở -x
  const spine = s => [L * (0.42 - s), bend(s)];
  const sTail = 0.92, ds = 0.01;
  const pT = spine(sTail), pT2 = spine(sTail - ds);
  const tailAng = Math.atan2(pT[1] - pT2[1], pT[0] - pT2[0]);   // hướng ra sau ở cuống đuôi
  const flap = Math.sin(-t * 1.9 + Math.PI * 2 * 0.75 * sTail) * 0.25;
  for (const p of pts) {
    let lx, ly;
    if (p.k === 0) {
      const sp = spine(p.s);
      const w = whaleWidth(p.s) * L * (p.v < 0 ? 0.82 : 1);
      lx = sp[0]; ly = sp[1] - p.v * w;            // lưng hướng lên (−y)
    } else if (p.k === 1 || p.k === 2) {
      // vây ngực: gốc ở s=0.27 phía bụng, xoè ra sau-xuống
      const far = p.k === 2;
      const base = spine(0.27);
      const bw = whaleWidth(0.27) * L * 0.82;
      const ang = (far ? 2.35 : 2.05) + Math.sin(t * 1.3 + (far ? 1 : 0)) * 0.12;
      const len = L * (far ? 0.2 : 0.27);
      const along = p.s * len, width = (1 - p.s) * L * 0.045 + L * 0.006;
      const bx = base[0] - (far ? L * 0.03 : 0), by = base[1] + bw * (far ? 0.4 : 0.9);
      const dx = Math.cos(ang), dy = Math.sin(ang);
      const curve = Math.sin(p.s * Math.PI) * L * 0.02;
      lx = bx + dx * along - dy * (p.v * width + curve);
      ly = by + dy * along + dx * (p.v * width + curve);
    } else {
      // đuôi: mỗi thuỳ là hình lưỡi liềm toả ra từ cuống đuôi
      const root = spine(sTail);
      const back = tailAng + Math.PI;                 // hướng ra sau
      const spread = p.lobe * (1.0 + flap * p.lobe);
      const dir = back - spread;                       // thuỳ toả gần vuông góc với thân
      const len = L * 0.25;
      const along = p.s * len;
      const sweep = -p.s * p.s * L * 0.11;            // đầu thuỳ cong ra sau
      const width = Math.pow(Math.sin(Math.min(p.s, 0.999) * Math.PI), 0.7) * L * 0.062 * (1 - p.s * 0.6) + L * 0.004;
      const ux = Math.cos(dir), uy = Math.sin(dir);
      const bx = Math.cos(back), by = Math.sin(back);
      lx = root[0] + ux * along + bx * -sweep - uy * p.v * width;
      ly = root[1] + uy * along + by * -sweep + ux * p.v * width;
    }
    const q = toScreen(lx, ly);
    out.push([q[0], q[1], p.b, p.k === 2]);
  }
  // mắt
  const eyeL = spine(0.09); const e = toScreen(eyeL[0], eyeL[1] - whaleWidth(0.09) * L * 0.25);
  out.push([e[0], e[1], 4, false]);
  return out;
}
