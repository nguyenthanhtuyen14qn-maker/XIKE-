// Cá voi lưng gù dựng từ hạt sáng — dáng theo tỉ lệ thật (nhìn nghiêng).
// Toạ độ thân: s = 0 (mõm) .. 1 (khía đuôi), y dương = phía lưng.
const W2 = (() => {
  // Bề dày lưng / bụng so với trục thân (theo chiều dài L), lấy theo tỉ lệ cá voi lưng gù
  const S   = [0,    .02,  .05,  .09,  .14,  .20,  .28,  .36,  .45,  .55,  .64,  .72,  .79,  .85,  .90,  .94,  1];
  const TOP = [.000, .028, .045, .058, .068, .078, .088, .093, .093, .086, .074, .058, .042, .028, .018, .012, .008];
  const BOT = [.000, .030, .052, .068, .082, .094, .104, .108, .104, .092, .074, .054, .036, .022, .014, .010, .008];
  function lerp(arr, s) {
    if (s <= 0) return arr[0];
    for (let i = 1; i < S.length; i++) if (s <= S[i]) {
      const f = (s - S[i - 1]) / (S[i] - S[i - 1]);
      const g = f * f * (3 - 2 * f);
      return arr[i - 1] + (arr[i] - arr[i - 1]) * g;
    }
    return arr[arr.length - 1];
  }
  const top = s => lerp(TOP, s), bot = s => lerp(BOT, s);
  // đường miệng: từ mõm cong xuống rồi lên tới khoé miệng (s ≈ 0.2)
  const mouthY = s => -0.006 - 0.022 * Math.sin(Math.min(s / 0.2, 1) * Math.PI * 0.85);
  return { top, bot, mouthY };
})();

function makeWhale2(seed) {
  let r = seed || 9;
  const rnd = () => { r = (r * 16807) % 2147483647; return (r - 1) / 2147483646; };
  const P = [];   // {k, s, v, b}
  // 1) Thân: hạt rải trong thân, dày hơn ở viền và phía lưng (được chiếu sáng)
  for (let i = 0; i < 1500; i++) {
    const s = Math.pow(rnd(), 1.05) * 0.93;
    let v;
    const m = rnd();
    if (m < 0.34) v = 0.9 + rnd() * 0.1;          // viền lưng
    else if (m < 0.56) v = -(0.9 + rnd() * 0.1);  // viền bụng
    else v = Math.pow(rnd(), 0.8) * 2 - 1;         // trong thân, nghiêng về phía lưng
    const b = rnd() < 0.045 ? 3 : (Math.abs(v) > 0.88 ? 2 : (v > 0.2 ? 1 : 0));
    P.push({ k: 0, s, v, b });
  }
  // 2) Đường miệng
  for (let i = 0; i < 70; i++) P.push({ k: 4, s: rnd() * 0.2, v: 0, b: 2 });
  // 3) Nếp gấp dưới họng: 7 đường từ cằm chạy về bụng
  for (let j = 0; j < 7; j++) for (let i = 0; i < 26; i++) P.push({ k: 5, s: 0.04 + rnd() * 0.4, v: j / 6, b: rnd() < 0.5 ? 1 : 0 });
  // 4) Vây lưng nhỏ
  for (let i = 0; i < 40; i++) P.push({ k: 6, s: rnd(), v: rnd(), b: rnd() < 0.3 ? 2 : 1 });
  // 5) Vây ngực dài (gần / xa)
  for (let side = 0; side < 2; side++) for (let i = 0; i < 150; i++) {
    const a = Math.pow(rnd(), 0.85), c = rnd() * 2 - 1;
    P.push({ k: 1 + side, s: a, v: c, b: rnd() < 0.05 ? 3 : (Math.abs(c) > 0.78 ? 2 : 0) });
  }
  // 6) Đuôi hai thuỳ
  for (let lobe = -1; lobe <= 1; lobe += 2) for (let i = 0; i < 170; i++) {
    const a = rnd(), c = rnd() * 2 - 1;
    P.push({ k: 3, lobe, s: a, v: c, b: rnd() < 0.05 ? 3 : (Math.abs(c) > 0.75 ? 2 : 0) });
  }
  return P;
}

// Trả về [x, y, độ sáng, xa?] trên màn hình. Đầu hướng theo heading.
function whale2Points(P, t, cx, cy, L, heading) {
  const out = [];
  // cá voi bơi bằng cách quẫy đuôi lên xuống: chỉ phần sau thân uốn
  const bend = s => 0.045 * L * Math.sin(Math.PI * 2 * 0.55 * s - t * 1.25) * Math.pow(Math.max(s - 0.35, 0) / 0.65, 2);
  const ch = Math.cos(heading), sh = Math.sin(heading);
  const scr = (lx, ly) => [cx + lx * ch - ly * sh, cy + lx * sh + ly * ch];
  const X = s => L * (0.45 - s);
  const Y = s => bend(s);                                   // trục thân (y dương = bụng trên màn hình)
  const sT = 0.93;
  const tang = Math.atan2(Y(sT) - Y(sT - 0.01), X(sT) - X(sT - 0.01));
  const flap = Math.cos(Math.PI * 2 * 0.55 * sT - t * 1.25);
  for (const p of P) {
    let lx, ly;
    if (p.k === 0) {
      const h = p.v >= 0 ? W2.top(p.s) : W2.bot(p.s);
      lx = X(p.s); ly = Y(p.s) - p.v * h * L;
    } else if (p.k === 4) {
      lx = X(p.s); ly = Y(p.s) - W2.mouthY(p.s) * L;
    } else if (p.k === 5) {
      // nếp gấp: nằm giữa đường miệng/cằm và bụng, chạy song song
      const lo = -W2.bot(p.s) * 0.95, hi = p.s < 0.2 ? W2.mouthY(p.s) - 0.006 : -W2.bot(p.s) * 0.35;
      lx = X(p.s); ly = Y(p.s) - (lo + (hi - lo) * p.v) * L;
    } else if (p.k === 6) {
      // vây lưng: gò nhỏ ở s ≈ 0.66
      const s = 0.62 + p.s * 0.07;
      const hump = Math.sin(p.s * Math.PI) * (1 - p.s * 0.4) * 0.022 * p.v;
      lx = X(s); ly = Y(s) - (W2.top(s) + hump) * L;
    } else if (p.k === 1 || p.k === 2) {
      // vây ngực lưng gù: dài ~0.3L, gốc ở s ≈ 0.27 phía bụng, chĩa ra sau-xuống, mép trước gồ ghề
      const far = p.k === 2;
      const s0 = 0.26;
      const bx = X(s0) - (far ? L * 0.02 : 0), by = Y(s0) + W2.bot(s0) * L * (far ? 0.35 : 0.7);
      const ang = (far ? 2.25 : 2.45) + Math.sin(t * 0.9 + (far ? 1.4 : 0)) * 0.08;  // hướng ra sau-xuống
      const len = L * (far ? 0.22 : 0.3);
      const along = p.s * len;
      // mép trước (v>0) gồ ghề như vây lưng gù thật
      const wid = L * (0.038 * (1 - p.s) + 0.007) * (p.v > 0 ? 1 + 0.18 * Math.max(0, Math.sin(p.s * 38)) : 1);
      const bendF = Math.sin(p.s * Math.PI) * L * 0.02;
      const ux = Math.cos(ang), uy = Math.sin(ang), nx = -uy, ny = ux;
      lx = bx + ux * along + nx * (p.v * wid + bendF);
      ly = by + uy * along + ny * (p.v * wid + bendF);
    } else {
      // đuôi: hai thuỳ hình lưỡi liềm, có khía ở giữa, đập lên xuống theo nhịp bơi
      const root = [X(sT), Y(sT)];
      const back = tang;                                    // hướng ra sau dọc theo cuống đuôi
      const pitch = flap * 0.35;
      const dir = back + p.lobe * (1.05 + 0.15 * flap * p.lobe) + pitch * 0.4;
      const len = L * 0.16;
      const along = p.s * len;
      const sweep = p.s * p.s * L * 0.06;                   // đầu thuỳ vuốt ra sau
      const wid = L * (0.034 * Math.pow(Math.sin(Math.min(p.s, .999) * Math.PI), 0.6) * (1 - 0.55 * p.s) + 0.003);
      const ux = Math.cos(dir), uy = Math.sin(dir), bx2 = Math.cos(back), by2 = Math.sin(back);
      // mép sau có răng cưa nhẹ
      const jag = p.v < 0 ? 1 + 0.12 * Math.sin(p.s * 30) : 1;
      lx = root[0] + ux * along + bx2 * sweep - uy * p.v * wid * jag;
      ly = root[1] + uy * along + by2 * sweep + ux * p.v * wid * jag;
    }
    const q = scr(lx, ly);
    out.push([q[0], q[1], p.b, p.k === 2]);
  }
  // mắt: ngay trên khoé miệng
  const e = scr(X(0.205), Y(0.205) - (W2.mouthY(0.2) + 0.012) * L);
  out.push([e[0], e[1], 4, false]);
  return out;
}
