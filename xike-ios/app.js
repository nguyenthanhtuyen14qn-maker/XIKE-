// =====================================================================
// XI KE (iPhone) - giao diện HUD viễn tưởng chạy như app trên màn hình chính
// Đồng hồ, lõi AI XI KE, cá voi ánh sao, rồng đôi, dòng hội thoại, dock, danh sách ứng dụng,
// ra lệnh giọng nói, trợ lý AI (Gemini / Claude) và trợ lý Gemini tên SOPHIA.
// iPhone không cho thay màn hình chính, nên XI KE là một web app thêm vào màn hình chính.
// =====================================================================
"use strict";

// ---------------- Cài đặt (lưu trong máy) ----------------
const DEF = {
  name: "chỉ huy", theme: 0, whale: true, dragons: true, showOrb: true, hudIcons: true, anim: true,
  aiProvider: "off", aiKeyGemini: "", aiKeyClaude: "",
  aiModelGemini: XikeAgent.DEFAULT_GEMINI, aiModelClaude: XikeAgent.DEFAULT_CLAUDE, aiSpeak: true,
  geminiName: "SOPHIA", holdGemini: false,
  dock: ["zalo", "youtube", "facebook", "messenger", "claude"], custom: [],
};
const prefs = new Proxy({}, {
  get: (_, k) => { const v = localStorage.getItem("xike." + k); return v === null ? DEF[k] : JSON.parse(v); },
  set: (_, k, v) => { localStorage.setItem("xike." + k, JSON.stringify(v)); return true; },
});

const THEMES = [
  ["Xanh lượng tử", "#00E5FF", "#FF2BD6"], ["Tím plasma", "#C86BFF", "#00E5FF"], ["Lục ma trận", "#39FF88", "#E8FF3A"],
  ["Cam hồng ngoại", "#FF8A1F", "#FF2B4E"], ["Đỏ báo động", "#FF3B4E", "#FFB13B"],
];
let A = "#00E5FF", B = "#FF2BD6";
function applyTheme() {
  [, A, B] = THEMES[prefs.theme] || THEMES[0];
  document.documentElement.style.setProperty("--a", A);
  document.documentElement.style.setProperty("--b", B);
}
const rgba = (hex, a) => { const n = parseInt(hex.slice(1), 16); return `rgba(${n >> 16},${(n >> 8) & 255},${n & 255},${a / 255})`; };

// ---------------- Danh sách ứng dụng (mở bằng liên kết của iPhone) ----------------
// iPhone không cho web app xem các app đã cài, nên XI KE mở app qua liên kết riêng của từng app.
const APPS = [
  ["zalo", "Zalo", "zalo://", "Z", "#0068FF"], ["youtube", "YouTube", "youtube://", "▶", "#FF0000"],
  ["facebook", "Facebook", "fb://", "f", "#1877F2"], ["messenger", "Messenger", "fb-messenger://", "m", "#A033FF"],
  ["tiktok", "TikTok", "snssdk1233://", "♪", "#111111"], ["instagram", "Instagram", "instagram://", "◎", "#D62976"],
  ["telegram", "Telegram", "tg://", "✈", "#229ED9"], ["x", "X", "twitter://", "𝕏", "#000000"],
  ["gmail", "Gmail", "googlegmail://", "M", "#EA4335"], ["ggmaps", "Google Maps", "comgooglemaps://", "⌖", "#34A853"],
  ["maps", "Bản đồ", "maps://", "⌖", "#3DBE5A"], ["chrome", "Chrome", "googlechrome://", "◉", "#4285F4"],
  ["spotify", "Spotify", "spotify://", "≋", "#1DB954"], ["netflix", "Netflix", "nflx://", "N", "#E50914"],
  ["grab", "Grab", "grab://", "G", "#00B14F"], ["momo", "MoMo", "momo://", "mo", "#A50064"],
  ["claude", "Claude", "https://claude.ai/new", "✳", "#D97757"], ["gemini", "Gemini", "https://gemini.google.com/app", "✦", "#4C7BF4"],
  ["chatgpt", "ChatGPT", "https://chatgpt.com/", "◍", "#10A37F"], ["google", "Google", "https://www.google.com/", "G", "#4285F4"],
  ["phone", "Điện thoại", "tel:", "✆", "#34C759"], ["sms", "Tin nhắn", "sms:", "✉", "#34C759"],
  ["photos", "Ảnh", "photos-redirect://", "✿", "#FF9500"], ["notes", "Ghi chú", "mobilenotes://", "✎", "#FFCC00"],
  ["calendar", "Lịch", "calshow://", "▦", "#FF3B30"], ["music", "Nhạc", "music://", "♫", "#FA2D48"],
  ["shortcuts", "Phím tắt", "shortcuts://", "⌘", "#5E5CE6"], ["appstore", "App Store", "itms-apps://", "A", "#0A84FF"],
  ["mail", "Mail", "message://", "✉", "#0A84FF"], ["tradingview", "TradingView", "https://www.tradingview.com/", "TV", "#131722"],
];
function allApps() {
  return APPS.map(([id, label, url, glyph, color]) => ({ id, label, url, glyph, color }))
    .concat(prefs.custom.map((c, i) => ({ id: "c" + i, label: c.name, url: c.url, glyph: c.name.slice(0, 1).toUpperCase(), color: "#1a4a5a", custom: i })))
    .sort((a, b) => a.label.localeCompare(b.label, "vi"));
}
const fold = s => s.normalize("NFD").replace(/\p{Mn}+/gu, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
const norm = s => fold(s).replace(/[^a-z0-9]+/g, " ").trim();
function similar(a, b) {
  if (!a || !b) return 0;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (a[i - 1] === b[j - 1] ? 0 : 1));
    prev = cur;
  }
  return 1 - prev[b.length] / Math.max(a.length, b.length);
}
function bestApp(q0) {
  const q = norm(q0); if (!q) return null;
  const nq = q.replace(/ /g, ""), apps = allApps();
  const flat = a => norm(a.label).replace(/ /g, "");
  return apps.find(a => flat(a) === nq) || apps.find(a => flat(a).startsWith(nq)) ||
    apps.find(a => norm(a.label).split(" ").some(w => w === nq || w.startsWith(q))) ||
    apps.find(a => nq.length >= 3 && flat(a).includes(nq)) ||
    (() => { let best = null, sc = 0; for (const a of apps) { const s = similar(nq, flat(a)); if (s > sc) { sc = s; best = a; } }
      return sc >= (nq.length <= 4 ? 0.74 : 0.6) ? best : null; })();
}
function openUrl(url) {
  if (/^https?:/.test(url)) window.open(url, "_blank"); else location.href = url;
}
function launch(app) { say(`Đã mở ${app.label}.`); openUrl(app.url); }

// ---------------- Dòng hội thoại (gõ từng chữ) ----------------
const consoleEl = document.getElementById("console");
const lines = [], queue = []; let cur = "", idx = 0, typing = false;
function say(s) { queue.push(s); if (!typing) tick(); }
function tick() {
  typing = true;
  if (idx < cur.length) { idx++; render(); return setTimeout(tick, cur[idx - 1] === "." ? 120 : 28); }
  if (queue.length) { if (cur) { lines.push(cur); while (lines.length > 2) lines.shift(); } cur = queue.shift(); idx = 0; return setTimeout(tick, 200); }
  typing = false; render();
}
function render() { consoleEl.textContent = lines.map(l => "> " + l + "\n").join("") + "> " + cur.slice(0, idx) + "▌"; }

// ---------------- Đồng hồ ----------------
const DAYS = ["Chủ nhật", "Thứ hai", "Thứ ba", "Thứ tư", "Thứ năm", "Thứ sáu", "Thứ bảy"];
const pad = n => String(n).padStart(2, "0");
function clock() {
  const d = new Date();
  document.getElementById("clock").textContent = pad(d.getHours()) + ":" + pad(d.getMinutes());
  document.getElementById("date").textContent = `${DAYS[d.getDay()]}  •  ${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}`;
}

// ---------------- Nền HUD + cá voi ----------------
const bg = document.getElementById("bg"), fx = document.getElementById("fx"), whaleImg = document.getElementById("whale");
const bgc = bg.getContext("2d"), fxc = fx.getContext("2d");
let W = 0, H = 0, DPR = 1;
const particles = Array.from({ length: 46 }, () => [Math.random(), Math.random(), 0.2 + Math.random(), Math.random() * 6.28]);
function resize() {
  DPR = Math.min(window.devicePixelRatio || 1, 3); W = innerWidth; H = innerHeight;
  for (const c of [bg, fx]) { c.width = W * DPR; c.height = H * DPR; c.style.width = W + "px"; c.style.height = H + "px"; }
  layoutOrb();
}
function drawBg(t) {
  const c = bgc; c.setTransform(DPR, 0, 0, DPR, 0, 0);
  const g = c.createRadialGradient(W / 2, H * 0.42, 0, W / 2, H * 0.42, Math.max(W, H) * 0.75);
  g.addColorStop(0, "#0A1A2A"); g.addColorStop(0.55, "#050C16"); g.addColorStop(1, "#02060C");
  c.fillStyle = g; c.fillRect(0, 0, W, H);
  c.strokeStyle = rgba(A, 22); c.lineWidth = 1; c.beginPath();
  const step = 34, drift = (t * 6) % step;
  for (let x = (W / 2) % step; x < W; x += step) { c.moveTo(x, 0); c.lineTo(x, H); }
  for (let y = drift; y < H; y += step) { c.moveTo(0, y); c.lineTo(W, y); }
  c.stroke();
  for (const p of particles) {
    const py = (((p[1] - t * 0.012 * p[2]) % 1) + 1) % 1, tw = 0.5 + 0.5 * Math.sin(t * 1.7 * p[2] + p[3]);
    c.fillStyle = rgba(A, 40 + 150 * tw); c.beginPath(); c.arc(p[0] * W, py * H, 0.8 + 1.4 * p[2], 0, 6.283); c.fill();
  }
}

// Cá voi: ảnh động cắt từ video, dời qua lại khắp màn hình theo hướng mặt cá voi
const LOOP = 144 * 0.067, SW = 1120, SH = 580;
const whale = { start: -1, cx: 0, cy: 0, sw: 0, sh: 0, baseX: 0, baseY: 0, head: 0, offX: 0, offY: 0, tgtX: 0, tgtY: 0, spout: -1, lastT: -1 };
const spray = Array.from({ length: 200 }, () => ({ x: 0, y: 0, vx: 0, vy: 0, l: 0 })); let sprayN = 0;
function whaleOn() { return prefs.whale; }
function drawWhale(t, dt) {
  if (!whaleOn() || whale.start < 0) { whaleImg.style.display = "none"; return; }
  whaleImg.style.display = "block";
  const ph = ((t - whale.start) % LOOP) / LOOP, ang = 2 * Math.PI * (ph + 0.025);
  whale.sw = W * 0.78; whale.sh = whale.sw * SH / SW;
  whale.baseX = W * 0.5 - W * 0.25 * Math.sin(ang);
  whale.baseY = H * (0.5 + 0.30 * Math.sin(t * 2 * Math.PI / (LOOP * 3.7) + 0.9));
  whale.head = -Math.cos(ang);
  const k = 1 - Math.exp(-1.2 * dt);
  whale.offX += (whale.tgtX - whale.offX) * k; whale.offY += (whale.tgtY - whale.offY) * k;
  const back = Math.exp(-dt / 7); whale.tgtX *= back; whale.tgtY *= back;
  whale.cx = Math.min(Math.max(whale.baseX + whale.offX, W * 0.1), W * 0.9);
  whale.cy = Math.min(Math.max(whale.baseY + whale.offY, H * 0.08), H * 0.92);
  whaleImg.style.width = whale.sw + "px";
  whaleImg.style.transform = `translate3d(${whale.cx - whale.sw / 2}px, ${whale.cy - whale.sh / 2}px, 0)`;
  whale.lastT = t;
}
function whaleTap(x, y) {
  if (!whaleOn() || whale.lastT < 0) return false;
  const dx = (x - whale.cx) / (whale.sw * 0.36), dy = (y - whale.cy) / (whale.sh * 0.30);
  if (dx * dx + dy * dy <= 1) { whale.spout = whale.lastT + 1.6; whale.tgtY = whale.offY - H * 0.04; return true; }
  whale.tgtX = Math.max(-W * 0.3, Math.min(W * 0.3, (x - whale.baseX) * 0.5));
  whale.tgtY = Math.max(-H * 0.45, Math.min(H * 0.45, y - whale.baseY));
  return false;
}
// Rồng đôi bay đuổi nhau (dragons.js)
const dragons = XikeDragons.make();
let dragonsOn = prefs.dragons;
function drawFx(t, dt) {
  const c = fxc; c.setTransform(DPR, 0, 0, DPR, 0, 0); c.clearRect(0, 0, W, H);
  if (dragonsOn) XikeDragons.draw(dragons, c, t, W, H, A);
  // Tia nước khi chạm cá voi
  const q = whale.sw / 400;
  if (t < whale.spout) {
    const hx = whale.cx + whale.head * whale.sw * 0.2, hy = whale.cy - whale.sh * 0.13, left = whale.spout - t;
    const strength = left > 1.3 ? (1.6 - left) / 0.3 : 0.4 + 0.6 * left / 1.3;
    for (let n = 0; n < Math.floor(dt * 80) + 1; n++) {
      const s = spray[sprayN], plume = Math.random() < 0.5 ? 1 : -1;
      s.x = hx + (Math.random() - 0.5) * 2 * q; s.y = hy;
      s.vx = (plume * (7 + Math.random() * 12) + (Math.random() - 0.5) * 6) * q;
      s.vy = -(55 + Math.random() * 45) * strength * q; s.l = 1; sprayN = (sprayN + 1) % spray.length;
    }
  }
  const drag = Math.exp(-1.6 * dt);
  for (const s of spray) {
    if (s.l <= 0) continue;
    s.l -= dt / 2.2; if (s.l <= 0) continue;
    s.vx *= drag; s.vy = s.vy * drag + 16 * q * dt; s.x += s.vx * dt; s.y += s.vy * dt;
    c.fillStyle = `rgba(191,239,255,${s.l * s.l * 0.31})`; c.beginPath(); c.arc(s.x, s.y, (1 + (1 - s.l) * 5) * q, 0, 6.283); c.fill();
    c.fillStyle = `rgba(255,255,255,${s.l * 0.78})`; c.beginPath(); c.arc(s.x, s.y, 0.8 * q, 0, 6.283); c.fill();
  }
  // Tia quét từ trên xuống + viền tối
  const sh = 120, sy = ((t % 7) / 7) * (H + sh) - sh;
  const g = c.createLinearGradient(0, sy, 0, sy + sh);
  g.addColorStop(0, "rgba(0,0,0,0)"); g.addColorStop(0.85, rgba(A, 28)); g.addColorStop(1, rgba(A, 70));
  c.fillStyle = g; c.fillRect(0, sy, W, sh);
  const v = c.createRadialGradient(W / 2, H / 2, Math.max(W, H) * 0.44, W / 2, H / 2, Math.max(W, H) * 0.8);
  v.addColorStop(0, "rgba(0,0,0,0)"); v.addColorStop(1, "rgba(0,0,0,0.6)");
  c.fillStyle = v; c.fillRect(0, 0, W, H);
}

// ---------------- Lõi AI XI KE ----------------
const orbEl = document.getElementById("orb"), oc = orbEl.getContext("2d");
const orb = { size: 0, r: 1, ph: 0, energy: 0, spinE: 0, active: false, spin: false, voice: 0, voiceE: 0, battery: null, charging: false, lowE: 0, chargeE: 0 };
function layoutOrb() {
  const box = document.getElementById("orbBox"), bw = box.clientWidth, bh = box.clientHeight;
  const s = Math.min(bw, bh, 300); orb.size = s;
  orbEl.width = s * DPR; orbEl.height = s * DPR; orbEl.style.width = s + "px"; orbEl.style.height = s + "px";
  orbEl.style.left = (bw - s) / 2 + "px"; orbEl.style.top = (bh - s) / 2 + "px";
  orb.r = s / 2 * 0.92;
}
function mix(x, y, k) {
  if (k <= 0) return x;
  const a = parseInt(x.slice(1), 16), b = parseInt(y.slice(1), 16), ch = sh => Math.round(((a >> sh) & 255) + (((b >> sh) & 255) - ((a >> sh) & 255)) * Math.min(k, 1));
  return "#" + ((1 << 24) | (ch(16) << 16) | (ch(8) << 8) | ch(0)).toString(16).slice(1);
}
function arc(c, rad, start, sweep, color, stroke, glow) {
  const s = start * Math.PI / 180, e = (start + sweep) * Math.PI / 180;
  if (glow) { c.save(); c.shadowColor = color; c.shadowBlur = 10; }
  c.strokeStyle = color; c.lineWidth = stroke; c.beginPath(); c.arc(0, 0, rad, s, e); c.stroke();
  if (glow) c.restore();
}
function drawOrb(t, dt) {
  const c = oc, s = orb.size, r = orb.r; if (!s) return;
  // Làm mượt theo thời gian thật: ở 60 Hz hay 120 Hz (ProMotion) hiệu ứng nhanh chậm như nhau
  const ez = r => 1 - Math.pow(1 - r, (dt || 1 / 60) * 60);
  orb.energy += ((orb.active || orb.spin ? 1 : 0) - orb.energy) * ez(0.06);
  orb.spinE += ((orb.spin ? 1 : 0) - orb.spinE) * ez(orb.spin ? 0.07 : 0.08);
  orb.voiceE += (orb.voice - orb.voiceE) * ez(0.25);
  const low = orb.battery !== null && orb.battery <= 15 && !orb.charging;
  orb.lowE += ((low ? 1 : 0) - orb.lowE) * ez(0.05); orb.chargeE += ((orb.charging ? 1 : 0) - orb.chargeE) * ez(0.05);
  const alarm = orb.lowE > 0.01 ? orb.lowE * (0.75 + 0.25 * Math.sin(t * 3.2)) : 0;
  const a = mix(A, "#FF3B4E", alarm), b = mix(B, "#FF8A3B", alarm);
  orb.ph += dt * (1 + orb.energy * 2.5 + orb.spinE * 26);
  const ph = orb.ph;
  c.setTransform(DPR, 0, 0, DPR, 0, 0); c.clearRect(0, 0, s, s); c.save(); c.translate(s / 2, s / 2);
  // Vòng chia vạch ngoài cùng
  c.save(); c.rotate(ph * 6 * Math.PI / 180);
  c.strokeStyle = rgba(a, 90); c.lineWidth = 1; c.beginPath(); c.arc(0, 0, r, 0, 6.283); c.stroke();
  for (let i = 0; i < 72; i++) {
    const g = i * 5 * Math.PI / 180, len = i % 6 === 0 ? r * 0.07 : r * 0.03;
    c.strokeStyle = rgba(a, i % 6 === 0 ? 220 : 110); c.beginPath();
    c.moveTo(Math.cos(g) * r, Math.sin(g) * r); c.lineTo(Math.cos(g) * (r - len), Math.sin(g) * (r - len)); c.stroke();
  }
  c.restore();
  // Các cung xoay ngược chiều nhau
  arc(c, r * 0.86, ph * 40, 70, a, 3, true); arc(c, r * 0.86, ph * 40 + 180, 40, a, 3, true);
  arc(c, r * 0.78, -ph * 65, 110, rgba(b, 230), 2, true); arc(c, r * 0.78, -ph * 65 + 200, 25, rgba(b, 230), 2, false);
  arc(c, r * 0.70, ph * 25 + 90, 200, rgba(a, 70), 6, false);
  // Sóng âm vòng tròn
  c.lineWidth = r * 0.018; c.lineCap = "round";
  for (let i = 0; i < 64; i++) {
    const g = i / 64 * 6.283, amp = 0.5 + 0.5 * Math.sin(ph * 3.1 + i * 0.55) * Math.sin(t * 1.3 + i * 0.21);
    const inner = r * 0.48, outer = inner + r * (0.04 + 0.11 * amp * (0.4 + orb.energy * 0.9 + orb.voiceE * 1.6));
    c.strokeStyle = rgba(i % 8 === 0 ? b : a, 110 + 130 * amp); c.beginPath();
    c.moveTo(Math.cos(g) * inner, Math.sin(g) * inner); c.lineTo(Math.cos(g) * outer, Math.sin(g) * outer); c.stroke();
  }
  // Đang sạc: tia năng lượng chạy vào lõi
  if (orb.chargeE > 0.01) {
    for (let i = 0; i < 14; i++) {
      const cyc = t * 0.55 + i * 0.618, p = cyc - Math.floor(cyc), k = Math.floor(cyc);
      const g = ((i * 360 / 14) + ((k * 37 + i * 11) % 23) - 11) * Math.PI / 180, e = p * p;
      const head = r * (1.08 - 0.62 * e), tail = head + r * (0.06 + 0.16 * e), fade = Math.sin(p * Math.PI) * orb.chargeE;
      c.strokeStyle = `rgba(255,255,255,${0.9 * fade})`; c.lineWidth = r * 0.011; c.beginPath();
      c.moveTo(Math.cos(g) * tail, Math.sin(g) * tail); c.lineTo(Math.cos(g) * head, Math.sin(g) * head); c.stroke();
    }
  }
  // Lõi phát sáng đập như nhịp tim
  const pulse = 1 + 0.06 * Math.sin(ph * 2.4) + orb.energy * 0.08;
  const cg = c.createRadialGradient(0, 0, 0, 0, 0, r * 0.42 * pulse);
  cg.addColorStop(0, "#fff"); cg.addColorStop(0.25, rgba(a, 230)); cg.addColorStop(0.7, rgba(a, 60)); cg.addColorStop(1, "rgba(0,0,0,0)");
  c.fillStyle = cg; c.beginPath(); c.arc(0, 0, r * 0.42 * pulse, 0, 6.283); c.fill();
  // Chữ ở tâm
  c.textAlign = "center"; c.fillStyle = "#fff"; c.shadowColor = a; c.shadowBlur = 10;
  c.font = `700 ${r * 0.2}px ui-monospace, Menlo, monospace`; c.fillText("XI KE", 0, r * 0.2 * 0.35);
  c.shadowBlur = 0; c.fillStyle = "rgba(255,255,255,.82)"; c.font = `${r * 0.075}px ui-monospace, Menlo, monospace`;
  const status = orb.active ? "ĐANG NGHE LỆNH" : orb.charging ? `ĐANG SẠC • ${orb.battery}%` : low ? `PIN YẾU • ${orb.battery}%` : "AI CORE • ONLINE";
  c.fillText(status, 0, r * 0.2 * 0.35 + r * 0.15);
  c.restore();
}
function inCore(x, y) { const dx = x - orb.size / 2, dy = y - orb.size / 2; return dx * dx + dy * dy <= (orb.r * 0.5) ** 2; }

// Pin (chỉ máy/ trình duyệt nào có cho đọc)
if (navigator.getBattery) navigator.getBattery().then(bt => {
  const up = () => { orb.battery = Math.round(bt.level * 100); orb.charging = bt.charging; };
  up(); bt.addEventListener("levelchange", up); bt.addEventListener("chargingchange", up);
}).catch(() => {});

// ---------------- Vòng vẽ ----------------
let lastFrame = 0, fps = 0, fpsN = 0, fpsT = 0;
const t0 = performance.now();
function frame(now) {
  const t = (now - t0) / 1000, dt = lastFrame ? Math.min((now - lastFrame) / 1000, 0.1) : 0; lastFrame = now;
  // Đo số hình mỗi giây thật
  fpsN++; if (now - fpsT > 3000) { fpsT = now; fpsN = 0; } else if (now - fpsT >= 1000) { fps = Math.round(fpsN * 1000 / (now - fpsT)); fpsT = now; fpsN = 0; }
  drawBg(t); drawWhale(t, dt); drawFx(t, dt); drawOrb(t, dt);
  requestAnimationFrame(frame);
}
whaleImg.onload = () => { whale.start = (performance.now() - t0) / 1000; };

// ---------------- Dock + danh sách ứng dụng ----------------
function tile(app, onLong) {
  const d = document.createElement("div"); d.className = "tile";
  d.innerHTML = `<div class="ring"><div class="ico" style="--c:${app.color}">${app.glyph}</div></div><div class="name"></div>`;
  d.querySelector(".name").textContent = app.label;
  let timer = null, long = false;
  d.addEventListener("touchstart", () => { long = false; timer = setTimeout(() => { long = true; onLong && onLong(app); }, 550); }, { passive: true });
  d.addEventListener("touchend", () => clearTimeout(timer));
  d.addEventListener("touchmove", () => clearTimeout(timer), { passive: true });
  d.addEventListener("click", () => { if (!long) launch(app); });
  return d;
}
function renderDock() {
  const dock = document.getElementById("dock"); dock.innerHTML = "";
  const byId = Object.fromEntries(allApps().map(a => [a.id, a]));
  for (const id of prefs.dock) if (byId[id]) dock.appendChild(tile(byId[id], appMenu));
}
function renderGrid() {
  const q = norm(document.getElementById("q").value.replace(/^\s*mở\s+/i, ""));
  const apps = allApps().filter(a => !q || norm(a.label).includes(q) || norm(a.label).replace(/ /g, "").includes(q.replace(/ /g, "")));
  const grid = document.getElementById("grid"); grid.innerHTML = "";
  for (const a of apps) grid.appendChild(tile(a, appMenu));
  document.getElementById("dtitle").textContent = q ? `// KẾT QUẢ: ${apps.length}${apps.length ? "  •  ENTER = MỞ" : "  •  ENTER = HỎI XI KE"}` : `// ỨNG DỤNG [${apps.length}]`;
  return apps;
}
function applyLook() {
  document.body.classList.toggle("plain", !prefs.hudIcons);
  whaleImg.src = prefs.whale ? "whale.webp" : "";
  if (!prefs.whale) whale.start = -1;
  dragonsOn = prefs.dragons;
  document.getElementById("orbBox").style.visibility = prefs.showOrb ? "" : "hidden";
}

let drawerOpen = false;
const drawer = document.getElementById("drawer"), home = document.getElementById("home");
function openDrawer(focus) {
  if (drawerOpen) return; drawerOpen = true; orb.active = true;
  renderGrid(); drawer.style.display = "flex";
  requestAnimationFrame(() => drawer.classList.add("open"));
  home.style.opacity = 0; home.style.transform = "scale(.94)";
  if (focus) document.getElementById("q").focus();
}
function closeDrawer() {
  if (!drawerOpen) return; drawerOpen = false; if (!listening) orb.active = false;
  document.getElementById("q").blur(); drawer.classList.remove("open");
  setTimeout(() => { if (!drawerOpen) { drawer.style.display = "none"; document.getElementById("q").value = ""; } }, 220);
  home.style.opacity = 1; home.style.transform = "none";
}

// ---------------- Lệnh gõ / nói ----------------
function isGeminiCmd(text) {
  const q = norm(text).replace(/^(xi ke |xike )/, "");
  if (/^(mo |goi |bat |hey |ok |noi chuyen (voi )?|chat (voi )?|tro ly )?(gemini|gem mi ni|gemi ni|je mi ni|ge mi ni)( live| di| oi)?$/.test(q)) return true;
  const rest = q.replace(/^(mo |goi |bat |hey |ok |e |noi chuyen (voi )?|chat (voi )?)+/, "").replace(/( oi| di| a| nhe)+$/, "").trim();
  return !!rest && rest.split(" ").length <= 3 && nameLike(rest);
}
const canon = s => norm(s).replace(/ /g, "").replace(/ph/g, "f").replace(/x/g, "s").replace(/y/g, "i").replace(/ia/g, "a");
function nameLike(t) { const n = canon(prefs.geminiName), c = canon(t); return n.length >= 2 && !!c && (c === n || similar(c, n) >= (n.length <= 4 ? 0.8 : 0.7)); }
function openGemini() { closeDrawer(); say(`Đang gọi ${prefs.geminiName}...`); openUrl("https://gemini.google.com/app"); }

let claudeTimer = null;
function openClaude() {
  if (listening) { stopVoice("Đã huỷ nghe lệnh."); return; }
  if (claudeTimer) return;
  orb.spin = true; say("Đang kết nối Claude...");
  claudeTimer = setTimeout(() => { claudeTimer = null; orb.spin = false; openUrl("https://claude.ai/new"); }, 3000);
}

function aiConfig() {
  const p = prefs.aiProvider;
  if (p === "gemini" && prefs.aiKeyGemini) return { provider: "gemini", key: prefs.aiKeyGemini, model: prefs.aiModelGemini, userName: prefs.name };
  if (p === "claude" && prefs.aiKeyClaude) return { provider: "claude", key: prefs.aiKeyClaude, model: prefs.aiModelClaude, userName: prefs.name };
  return null;
}
function webSearch(text) { if (!text) return; say(`Đang tìm trên mạng: "${text}"`); openUrl("https://www.google.com/search?q=" + encodeURIComponent(text)); closeDrawer(); }
function quickApp(text) {
  let q = norm(text).replace(/^(xi ke |xike )/, "");
  q = q.replace(/^(mo ung dung |mo app |mo giup |mo cho toi |mo |bat |chay |vao |open )/, "").trim();
  const nq = q.replace(/ /g, "");
  if (nq.length < 3 || ["claude", "caidat", "cauhinh", "ungdung"].includes(nq) || isGeminiCmd(text)) return null;
  const hits = allApps().filter(a => norm(a.label).replace(/ /g, "") === nq);
  return hits.length === 1 ? hits[0] : null;
}
function runCommand(text) {
  text = text.trim(); if (!text) return;
  const q = norm(text);
  if (isGeminiCmd(text)) return openGemini();
  if (["cai dat", "cau hinh", "settings"].includes(q)) { closeDrawer(); return showSettings(); }
  if (["claude", "mo claude", "tro ly"].includes(q) || q.startsWith("hoi claude")) { closeDrawer(); return openClaude(); }
  if (["ung dung", "kho ung dung", "mo kho ung dung"].includes(q)) return openDrawer(false);
  const qa = quickApp(text); if (qa) { closeDrawer(); return launch(qa); }
  if (aiConfig()) { closeDrawer(); return askAgent(text); }
  const app = bestApp(q.replace(/^(mo |bat |vao )/, "")); if (app) { closeDrawer(); return launch(app); }
  webSearch(text);
}

// ---------------- Trợ lý AI ----------------
let aiBusy = false;
function speak(text) {
  if (!prefs.aiSpeak || !window.speechSynthesis) return;
  speechSynthesis.cancel();
  const u = new SpeechSynthesisUtterance(text); u.lang = "vi-VN";
  const v = speechSynthesis.getVoices().find(v => v.lang && v.lang.startsWith("vi")); if (v) u.voice = v;
  speechSynthesis.speak(u);
}
const TOOL_NAMES = { open_app: "Đang mở ứng dụng...", list_apps: "Đang xem danh sách ứng dụng...", web_search: "Đang tìm trên mạng...",
  open_url: "Đang mở trang web...", set_timer: "Đang đặt hẹn giờ...", set_alarm: "Đang đặt báo thức...", dial: "Đang mở cuộc gọi...",
  compose_sms: "Đang soạn tin nhắn...", navigate: "Đang mở chỉ đường...", play_media: "Đang tìm nhạc/video...",
  run_shortcut: "Đang chạy phím tắt...", launcher_action: "Đang thao tác trên XI KE..." };
const shortcut = (name, input) => openUrl("shortcuts://run-shortcut?name=" + encodeURIComponent(name) +
  (input !== undefined && input !== "" ? "&input=text&text=" + encodeURIComponent(input) : ""));
async function doTool(tool, a) {
  const s = k => String(a[k] ?? "").trim();
  switch (tool) {
    case "open_app": { const app = quickApp(s("name")) || bestApp(s("name"));
      if (!app) return `Không có ứng dụng "${s("name")}" trong danh sách. Gọi list_apps để xem tên đúng.`;
      launch(app); return `Đã mở ${app.label}.`; }
    case "list_apps": return allApps().map(a => a.label).join(", ");
    case "web_search": webSearch(s("query")); return "Đã mở kết quả tìm kiếm.";
    case "open_url": { const u = /^https?:/.test(s("url")) ? s("url") : "https://" + s("url"); openUrl(u); return "Đã mở " + u; }
    case "set_timer": { const sec = parseInt(a.seconds) || 0; if (sec <= 0) return "Số giây không hợp lệ.";
      shortcut("XIKE Hẹn giờ", String(sec)); return `Đã gửi lệnh hẹn giờ ${Math.floor(sec / 60)} phút ${sec % 60} giây qua Phím tắt.`; }
    case "set_alarm": { const h = Math.min(23, Math.max(0, parseInt(a.hour) || 0)), m = Math.min(59, Math.max(0, parseInt(a.minute) || 0));
      shortcut("XIKE Báo thức", `${pad(h)}:${pad(m)}`); return `Đã gửi lệnh báo thức ${pad(h)}:${pad(m)} qua Phím tắt.`; }
    case "dial": openUrl("tel:" + s("number").replace(/[^0-9+]/g, "")); return "Đã mở cuộc gọi, người dùng xác nhận gọi.";
    case "compose_sms": openUrl("sms:" + s("number").replace(/[^0-9+]/g, "") + "&body=" + encodeURIComponent(s("text"))); return "Đã soạn sẵn tin nhắn, người dùng tự bấm gửi.";
    case "navigate": openUrl("maps://?daddr=" + encodeURIComponent(s("destination"))); return "Đã mở chỉ đường tới " + s("destination");
    case "play_media": openUrl("https://www.youtube.com/results?search_query=" + encodeURIComponent(s("query"))); return `Đã tìm "${s("query")}" trên YouTube.`;
    case "run_shortcut": shortcut(s("name"), s("input")); return `Đã chạy phím tắt "${s("name")}" (nếu có trong máy).`;
    case "launcher_action":
      if (s("action") === "open_drawer") { openDrawer(false); return "Đã mở danh sách ứng dụng."; }
      if (s("action") === "settings") { showSettings(); return "Đã mở cấu hình."; }
      if (s("action") === "open_claude") { openClaude(); return "Đang mở Claude."; }
      if (s("action") === "open_gemini") { openGemini(); return "Đã mở Gemini."; }
      return "Thao tác không hợp lệ.";
  }
  return "Công cụ không tồn tại.";
}
async function askAgent(text) {
  const cfg = aiConfig(); if (!cfg) return;
  if (aiBusy) return say("XI KE đang xử lý yêu cầu trước, chờ chút nhé.");
  aiBusy = true; if (window.speechSynthesis) speechSynthesis.cancel();
  say(`Bạn: "${text}"`); say("XI KE đang suy nghĩ..."); orb.active = true;
  const d = new Date(), now = `Bây giờ: ${pad(d.getHours())}:${pad(d.getMinutes())}, ${DAYS[d.getDay()]} ${pad(d.getDate())}/${pad(d.getMonth() + 1)}/${d.getFullYear()}`;
  let answer;
  try { answer = await XikeAgent.ask(cfg, text, now, doTool, tool => say(TOOL_NAMES[tool] || "Đang làm...")); }
  catch (e) { answer = e.message || "Lỗi trợ lý AI."; }
  aiBusy = false; if (!drawerOpen) orb.active = false;
  const clean = answer.replace(/[*#_`>]+/g, "").replace(/\s+/g, " ").trim();
  say(clean); speak(clean);
}

// ---------------- Giọng nói ----------------
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
let rec = null, listening = false, voiceDone = false;
function startVoice() {
  if (listening) return stopVoice("Đã huỷ nghe lệnh.");
  if (navigator.vibrate) navigator.vibrate(30);
  if (!SR) { say("Máy chưa cho nhận giọng nói ở đây. Mở ô lệnh rồi bấm nút micro trên bàn phím để nói."); return openDrawer(true); }
  rec = new SR(); rec.lang = "vi-VN"; rec.interimResults = true; rec.maxAlternatives = 5; rec.continuous = false;
  voiceDone = false; listening = true; orb.active = true; say("Đang nghe... hãy nói, vd: \"mở Zalo\"");
  rec.onresult = e => {
    if (voiceDone) return;
    const r = e.results[e.results.length - 1], alts = Array.from(r).map(x => x.transcript);
    orb.voice = 0.6 + Math.random() * 0.4;
    if (!r.isFinal) {
      // Vừa nghe ra đúng tên một ứng dụng là mở luôn
      for (const t of alts) {
        if (isGeminiCmd(t)) { voiceDone = true; stopVoice(null); return openGemini(); }
        const app = quickApp(t); if (app) { voiceDone = true; stopVoice(null); return launch(app); }
      }
      return;
    }
    voiceDone = true; stopVoice(null); runVoice(alts);
  };
  rec.onerror = e => { if (!voiceDone) { voiceDone = true; stopVoice(e.error === "not-allowed" ? "Chưa có quyền micro. Vào Cài đặt > Safari > Micrô để cho phép." : "Không nghe rõ. Nhấn giữ lõi rồi nói lại nhé."); } };
  rec.onend = () => { if (!voiceDone) { voiceDone = true; stopVoice("Không nghe rõ. Nhấn giữ lõi rồi nói lại nhé."); } };
  try { rec.start(); } catch (e) { stopVoice("Không bật được micro."); }
}
function stopVoice(msg) {
  if (rec) { try { rec.abort(); } catch {} rec = null; }
  const was = listening; listening = false; orb.voice = 0; if (!drawerOpen) orb.active = false;
  if (was && msg) say(msg);
}
function runVoice(heard) {
  if (heard.some(isGeminiCmd)) return openGemini();
  for (const h of heard) { const app = quickApp(h); if (app) return launch(app); }
  if (aiConfig()) return askAgent(heard[0]);
  say(`Bạn nói: "${heard[0]}"`); runCommand(heard[0]);
}

// ---------------- Chạm / vuốt ----------------
let touch = null;
document.addEventListener("touchstart", e => {
  const p = e.touches[0]; touch = { x: p.clientX, y: p.clientY, t: performance.now(), target: e.target };
}, { passive: true });
document.addEventListener("touchend", e => {
  if (!touch) return;
  const p = e.changedTouches[0], dx = p.clientX - touch.x, dy = p.clientY - touch.y;
  const inSheet = document.getElementById("sheet").style.display === "flex";
  if (!inSheet && Math.abs(dy) > 80 && Math.abs(dy) > Math.abs(dx)) {
    // Danh sách ứng dụng chỉ mở khi vuốt lên từ phần dưới màn hình
    if (!drawerOpen && dy < 0 && touch.y > H * 0.72) openDrawer(false);
    else if (drawerOpen && dy > 0 && document.getElementById("grid").scrollTop <= 0 && touch.target.closest("#grid,#dhead,#bar")) closeDrawer();
  } else if (!drawerOpen && !inSheet && Math.abs(dx) < 10 && Math.abs(dy) < 10 && touch.target.closest("#home") &&
             !touch.target.closest(".tile,#orb") && performance.now() - touch.t < 400) {
    if (!(dragonsOn && XikeDragons.tap(dragons, p.clientX, p.clientY))) whaleTap(p.clientX, p.clientY);
  }
  touch = null;
}, { passive: true });
// Nhấn giữ vùng trống: mở cấu hình
let homeHold = null;
home.addEventListener("touchstart", e => {
  if (e.target.closest(".tile,#orb")) return;
  const p = e.touches[0], x = p.clientX, y = p.clientY;
  homeHold = setTimeout(() => { homeHold = null; if (touch && Math.abs(touch.x - x) < 12 && Math.abs(touch.y - y) < 12) showSettings(); }, 650);
}, { passive: true });
home.addEventListener("touchmove", () => { clearTimeout(homeHold); }, { passive: true });
home.addEventListener("touchend", () => clearTimeout(homeHold));

// Lõi: chạm = mở Claude, nhấn giữ = nghe lệnh (hoặc mở SOPHIA)
let orbHold = null, orbLong = false, orbDown = false;
orbEl.addEventListener("touchstart", e => {
  const r = orbEl.getBoundingClientRect(), p = e.touches[0];
  if (!inCore(p.clientX - r.left, p.clientY - r.top)) { orbDown = false; return; }
  e.preventDefault(); orbDown = true; orbLong = false;
  orbHold = setTimeout(() => { orbLong = true; if (prefs.holdGemini) openGemini(); else startVoice(); }, 500);
}, { passive: false });
orbEl.addEventListener("touchmove", () => clearTimeout(orbHold), { passive: true });
orbEl.addEventListener("touchend", e => {
  clearTimeout(orbHold); if (!orbDown) return; orbDown = false; e.preventDefault();
  if (!orbLong) openClaude();
});

// Ô lệnh
const qEl = document.getElementById("q");
qEl.addEventListener("input", renderGrid);
qEl.addEventListener("keydown", e => {
  if (e.key !== "Enter") return;
  const text = qEl.value; const apps = renderGrid();
  const many = norm(text).split(" ").length >= 3;
  if (apps.length && !(aiConfig() && many) && !isGeminiCmd(text)) { closeDrawer(); launch(apps[0]); } else runCommand(text);
  qEl.value = ""; qEl.blur();
});
document.getElementById("clr").onclick = () => { if (qEl.value) { qEl.value = ""; renderGrid(); } else closeDrawer(); };
document.getElementById("mic").onclick = () => startVoice();
document.getElementById("lookBtn").onclick = () => showLook();

// ---------------- Bảng cấu hình ----------------
const sheet = document.getElementById("sheet"), sheetBox = document.getElementById("sheetBox");
sheet.addEventListener("click", e => { if (e.target === sheet) closeSheet(); });
function closeSheet() { sheet.style.display = "none"; }
function menu(title, items) {
  sheetBox.innerHTML = `<h3></h3>`; sheetBox.querySelector("h3").textContent = title;
  for (const [label, fn, hint] of items) {
    const d = document.createElement("div"); d.className = "item"; d.textContent = label;
    if (hint) { const s = document.createElement("small"); s.textContent = hint; d.appendChild(s); }
    d.onclick = fn; sheetBox.appendChild(d);
  }
  const c = document.createElement("div"); c.className = "btns";
  c.innerHTML = `<div class="btn ghost">Đóng</div>`; c.firstChild.onclick = closeSheet; sheetBox.appendChild(c);
  sheet.style.display = "flex";
}
function ask(title, value, onOk, { secret = false, hint = "" } = {}) {
  sheetBox.innerHTML = `<h3></h3><input class="field" autocomplete="off" autocapitalize="off"><div class="btns"><div class="btn ghost">Huỷ</div><div class="btn">Lưu</div></div>`;
  sheetBox.querySelector("h3").textContent = title;
  const f = sheetBox.querySelector("input"); f.value = value; f.placeholder = hint; if (secret) f.type = "password";
  const [cancel, ok] = sheetBox.querySelectorAll(".btn");
  cancel.onclick = closeSheet; ok.onclick = () => { onOk(f.value.trim()); };
  sheet.style.display = "flex"; setTimeout(() => f.focus(), 50);
}
const onOff = b => b ? "BẬT" : "TẮT";
function aiLabel() {
  return prefs.aiProvider === "gemini" ? (prefs.aiKeyGemini ? "Gemini" : "Gemini (chưa nhập key)")
    : prefs.aiProvider === "claude" ? (prefs.aiKeyClaude ? "Claude" : "Claude (chưa nhập key)") : "TẮT";
}
function showSettings() {
  menu("⚙  CẤU HÌNH XI KE", [
    ["🤖 Trợ lý AI: " + aiLabel(), showAi],
    ["◐ Giao diện", showLook],
    ["Tên gọi của bạn: " + prefs.name, () => ask("XI KE nên gọi bạn là gì?", prefs.name, v => { prefs.name = v || "chỉ huy"; say(`Đã ghi nhớ. Xin chào, ${prefs.name}.`); showSettings(); })],
    ["Ứng dụng trên dock", showDockEdit, "Chọn tối đa 5 ứng dụng hiện ở dưới màn hình chính"],
    ["＋ Thêm ứng dụng bằng liên kết", addCustom, "Cho app không có sẵn trong danh sách (vd: tên + liên kết như zalo://)"],
    ["Hướng dẫn Phím tắt hẹn giờ / báo thức", showShortcutHelp],
    ["🖥  Màn hình: " + screenLine(), showScreenInfo],
  ]);
}
function showLook() {
  menu("◐  GIAO DIỆN", [
    ["Khung HUD quanh biểu tượng: " + onOff(prefs.hudIcons), () => { prefs.hudIcons = !prefs.hudIcons; applyLook(); showLook(); }],
    ["Lõi XI KE hình tròn: " + onOff(prefs.showOrb), () => { prefs.showOrb = !prefs.showOrb; applyLook(); showLook(); }],
    ["Cá voi ánh sao: " + onOff(prefs.whale), () => { prefs.whale = !prefs.whale; applyLook(); showLook(); }],
    ["Rồng đôi bay đuổi nhau: " + onOff(prefs.dragons), () => { prefs.dragons = !prefs.dragons; applyLook(); showLook(); }],
    ["Màu giao diện: " + THEMES[prefs.theme][0], () => menu("Màu giao diện", THEMES.map((t, i) => [t[0], () => { prefs.theme = i; applyTheme(); showLook(); }]))],
  ]);
}
function showAi() {
  const mask = k => k ? "••••" + k.slice(-4) : "chưa nhập";
  menu("🤖  TRỢ LÝ AI XI KE", [
    ["Bộ não AI: " + aiLabel(), () => menu("Bộ não AI", [["Tắt (chỉ mở ứng dụng theo tên)", "off"], ["Gemini", "gemini"], ["Claude", "claude"]]
      .map(([l, v]) => [l, () => { prefs.aiProvider = v; XikeAgent.forget();
        if (v === "gemini" && !prefs.aiKeyGemini) askKey(true); else if (v === "claude" && !prefs.aiKeyClaude) askKey(false); else showAi(); }]))],
    ["Gemini API key: " + mask(prefs.aiKeyGemini), () => askKey(true)],
    ["Mô hình Gemini: " + prefs.aiModelGemini, () => ask("Mô hình Gemini", prefs.aiModelGemini, v => { prefs.aiModelGemini = v || XikeAgent.DEFAULT_GEMINI; XikeAgent.forget(); showAi(); })],
    ["Claude API key: " + mask(prefs.aiKeyClaude), () => askKey(false)],
    ["Mô hình Claude: " + prefs.aiModelClaude, () => ask("Mô hình Claude", prefs.aiModelClaude, v => { prefs.aiModelClaude = v || XikeAgent.DEFAULT_CLAUDE; XikeAgent.forget(); showAi(); })],
    ["Tên trợ lý Gemini: " + prefs.geminiName, () => ask("Tên gọi trợ lý Gemini", prefs.geminiName, v => { prefs.geminiName = (v || "SOPHIA").toUpperCase(); showAi(); })],
    ["Nhấn giữ lõi: " + (prefs.holdGemini ? `mở ${prefs.geminiName} (Gemini)` : "XI KE nghe lệnh"), () => { prefs.holdGemini = !prefs.holdGemini; showAi(); }],
    ["Đọc to câu trả lời: " + onOff(prefs.aiSpeak), () => { prefs.aiSpeak = !prefs.aiSpeak; showAi(); }],
    ["Xoá trí nhớ hội thoại", () => { XikeAgent.forget(); say("Đã xoá trí nhớ hội thoại."); closeSheet(); }],
  ]);
}
function askKey(gemini) {
  ask(gemini ? "Gemini API key" : "Claude API key", "", v => {
    if (v) { if (gemini) prefs.aiKeyGemini = v; else prefs.aiKeyClaude = v; XikeAgent.forget(); say(`Đã lưu ${gemini ? "Gemini" : "Claude"} API key. Nhấn giữ lõi XI KE rồi nói yêu cầu.`); }
    showAi();
  }, { secret: true, hint: gemini ? "Dán key từ aistudio.google.com" : "Dán key từ console.anthropic.com" });
}
function showDockEdit() {
  const apps = allApps();
  menu("Ứng dụng trên dock (chạm để thêm/bỏ)", apps.map(a => [(prefs.dock.includes(a.id) ? "✓ " : "   ") + a.label, () => {
    let d = prefs.dock;
    if (d.includes(a.id)) d = d.filter(x => x !== a.id); else if (d.length < 5) d = d.concat(a.id); else return say("Dock tối đa 5 ứng dụng.");
    prefs.dock = d; renderDock(); showDockEdit();
  }]));
}
function addCustom() {
  ask("Tên ứng dụng", "", name => {
    if (!name) return closeSheet();
    ask(`Liên kết mở ${name}`, "", url => {
      if (url) { prefs.custom = prefs.custom.concat({ name, url }); renderDock(); say(`Đã thêm ${name}.`); }
      showSettings();
    }, { hint: "vd: zalo://  hoặc  https://..." });
  });
}
function appMenu(app) {
  const inDock = prefs.dock.includes(app.id);
  const items = [
    ["Mở " + app.label, () => { closeSheet(); launch(app); }],
    [inDock ? "Bỏ khỏi dock" : "Ghim vào dock", () => {
      prefs.dock = inDock ? prefs.dock.filter(x => x !== app.id) : prefs.dock.concat(app.id).slice(-5); renderDock(); closeSheet(); }],
  ];
  if (app.custom !== undefined) items.push(["Xoá ứng dụng này", () => { const c = prefs.custom; c.splice(app.custom, 1); prefs.custom = c; renderDock(); renderGrid(); closeSheet(); }]);
  menu(app.label, items);
}
function showShortcutHelp() {
  sheetBox.innerHTML = `<h3>PHÍM TẮT CHO XI KE</h3><div class="item" style="line-height:1.6">
  iPhone không cho web app tự đặt hẹn giờ/báo thức, nên XI KE nhờ app <b>Phím tắt</b>. Tạo 1 lần là dùng mãi:<br><br>
  <b>1. "XIKE Hẹn giờ"</b>: Phím tắt → + → thêm tác vụ <b>Bắt đầu hẹn giờ</b> → bấm vào thời lượng, chọn <b>Đầu vào phím tắt</b>, đơn vị <b>giây</b>. Đặt tên đúng "XIKE Hẹn giờ".<br><br>
  <b>2. "XIKE Báo thức"</b>: + → thêm tác vụ <b>Tạo báo thức</b> → giờ chọn <b>Đầu vào phím tắt</b>. Đặt tên đúng "XIKE Báo thức".<br><br>
  Sau đó nói "hẹn giờ 10 phút" hay "báo thức 6 giờ sáng" (cần bật trợ lý AI).</div>
  <div class="btns"><div class="btn ghost">Đóng</div><div class="btn">Mở Phím tắt</div></div>`;
  const [c, o] = sheetBox.querySelectorAll(".btn"); c.onclick = closeSheet; o.onclick = () => openUrl("shortcuts://");
  sheet.style.display = "flex";
}

// ---------------- Màn hình: độ nét và số hình mỗi giây ----------------
function screenLine() {
  return `${Math.round(screen.width * DPR)}×${Math.round(screen.height * DPR)} • ${fps ? fps + " hình/giây" : "đang đo…"}`;
}
function showScreenInfo() {
  sheetBox.innerHTML = `<h3>🖥  MÀN HÌNH</h3><div class="item" style="line-height:1.6">
  Độ nét đang vẽ: <b>${Math.round(screen.width * DPR)} × ${Math.round(screen.height * DPR)}</b> điểm ảnh (×${DPR})<br>
  XI KE đang vẽ: <b>${fps ? fps + " hình/giây" : "đang đo…"}</b><br><br>
  Mọi hình vẽ (lõi, cá voi, rồng, lưới) vẽ đủ điểm ảnh của màn hình Retina, và hiệu ứng chạy cùng tốc độ dù máy ở 60 Hz hay 120 Hz.<br><br>
  iPhone có ProMotion 120 Hz: Safari giữ web app ở 60 hình/giây. Muốn thử mượt 120 Hz, vào <b>Cài đặt → Ứng dụng → Safari → Nâng cao → Cờ tính năng (Feature Flags)</b> và tắt <b>"Prefer Page Rendering Updates near 60fps"</b>.<br>
  Chế độ Nguồn điện thấp cũng giới hạn 60 hình/giây.</div>
  <div class="btns"><div class="btn ghost">Đóng</div></div>`;
  sheetBox.querySelector(".btn").onclick = closeSheet;
  sheet.style.display = "flex";
}

// ---------------- Hướng dẫn cài vào màn hình chính ----------------
function installHint() {
  const standalone = navigator.standalone || matchMedia("(display-mode: standalone)").matches;
  if (standalone || localStorage.getItem("xike.installHidden")) return;
  const el = document.getElementById("install");
  el.innerHTML = `<b>Cài XI KE như app:</b> bấm nút <b>Chia sẻ</b> ⬆ của Safari → <b>Thêm vào MH chính</b> → <b>Thêm</b>.
    Sau đó mở XI KE từ biểu tượng trên màn hình chính để chạy toàn màn hình.<div class="btns"><div class="btn ghost">Để sau</div></div>`;
  el.style.display = "block";
  el.querySelector(".btn").onclick = () => { el.style.display = "none"; localStorage.setItem("xike.installHidden", "1"); };
}

// ---------------- Khởi động ----------------
applyTheme(); resize(); applyLook(); renderDock(); clock(); setInterval(clock, 1000);
addEventListener("resize", resize);
requestAnimationFrame(frame);
const hr = new Date().getHours();
say(`${hr < 11 ? "Chào buổi sáng" : hr < 14 ? "Chào buổi trưa" : hr < 18 ? "Chào buổi chiều" : "Chào buổi tối"}, ${prefs.name}.`);
if (prefs.showOrb) say(aiConfig() ? "Nhấn giữ lõi XI KE rồi nói yêu cầu." : "Chạm lõi để mở Claude, nhấn giữ để ra lệnh.");
installHint();
document.addEventListener("visibilitychange", () => { if (document.hidden) { stopVoice(null); if (claudeTimer) { clearTimeout(claudeTimer); claudeTimer = null; orb.spin = false; } } });
if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
