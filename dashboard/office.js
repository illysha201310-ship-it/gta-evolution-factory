/* Живой офис. Состояния берутся из /api/empire; коробки по конвейеру едут только при настоящих событиях. */
const $ = (s, r = document) => r.querySelector(s), cv = $('#room'), g = cv.getContext('2d');
const still = matchMedia('(prefers-reduced-motion: reduce)').matches;
const TW = 42, TH = 21;                         // половина плитки пола
const SPOT = {                                  // место на полу, цвет корпуса, предмет на столе
  'owner-assistant': [2.2, 2.2, '#ffbe5c', 'cup'], 'market-analyst': [6.2, 1.6, '#7fb4ff', 'dish'], 'radar-keeper': [2.2, 6.2, '#ff7a66', 'phone'],
  'stream-watcher': [10.2, 1.6, '#c58bff', 'ears'], 'archivist': [14.2, 1.6, '#e0a374', 'boxes'],
  'clip-editor': [14.2, 6.2, '#78e0b0', 'reel'], 'mixer': [10.2, 6.2, '#ff9ecb', 'knobs'], 'mgr-obscura': [6.2, 6.2, '#93a0c9', 'lamp'],
  'tiktok-head': [6.2, 10.8, '#ffd98a', 'papers'], 'clip-qa': [10.2, 10.8, '#8fd3f4', 'lens'], 'youtube-agent': [14.2, 10.8, '#ff6b6b', 'rocket'],
  'pipeline-optimizer': [2.2, 10.8, '#b7c77a', 'broom']};
const W = 17, D = 13.4;
const FLOWS = [['stream-watcher', 'mixer'], ['archivist', 'clip-editor'], ['mixer', 'clip-editor'], ['mgr-obscura', 'tiktok-head'], ['clip-editor', 'tiktok-head'], ['tiktok-head', 'clip-qa'], ['clip-qa', 'youtube-agent']];
// куда едет результат агента (последовательность столов по конвейеру)
const ROUTE = {'stream-watcher': ['mixer'], 'archivist': ['clip-editor'], 'mixer': ['clip-editor'], 'mgr-obscura': ['tiktok-head'],
  'clip-editor': ['tiktok-head'], 'tiktok-head': ['clip-qa'], 'clip-qa': ['youtube-agent']};
let data = null, sel = null, cam = {x: 0, y: 0, z: 1}, seen = 0, boxes = [], says = [], tags = {}, dpr = 1, vw = 0, vh = 0, moved = false;

const esc = s => String(s ?? '').replace(/[&<>"]/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;'}[c]));
const num = n => Math.round(n).toLocaleString('ru-RU');
const word = (n, a, b, c) => n % 10 == 1 && n % 100 != 11 ? a : n % 10 > 1 && n % 10 < 5 && (n % 100 < 10 || n % 100 > 20) ? b : c;
const views = n => num(n) + ' ' + word(n, 'просмотр', 'просмотра', 'просмотров');
const day = ts => {
  const d = new Date(ts * 1000), k = Math.round((new Date(d).setHours(0, 0, 0, 0) - new Date().setHours(0, 0, 0, 0)) / 864e5);
  return ({0: 'сегодня', 1: 'завтра', '-1': 'вчера'}[k] || d.toLocaleDateString('ru-RU', {day: 'numeric', month: 'short'})) + ' ' + d.toLocaleTimeString('ru-RU', {hour: '2-digit', minute: '2-digit'});
};
const STATE = {work: 'работает', ready: 'на месте', sleep: 'спит, идёт игра', down: 'не вышел на работу'};

/* ---------- проекция ---------- */
const iso = (x, y, h = 0) => [(x - y) * TW, (x + y) * TH - h];
function fit() {
  dpr = Math.min(devicePixelRatio || 1, 2); vw = innerWidth; vh = innerHeight;
  cv.width = vw * dpr; cv.height = vh * dpr;
  const right = !$('#panel').hidden && vw > 760 ? 380 : 0, free = vh - 100;
  cam.z = Math.max(.42, Math.min(1.8, (vw - right - 24) / ((W + D) * TW), (free - 24) / ((W + D) * TH + 182)));
  cam.x = (vw - right) / 2 - (W - D) * TW / 2 * cam.z;
  cam.y = (free - ((W + D) * TH + 182) * cam.z) / 2 + 170 * cam.z;
}
const scr = (x, y, h = 0) => { const p = iso(x, y, h); return [p[0] * cam.z + cam.x, p[1] * cam.z + cam.y]; };
function poly(pts, fill, stroke) {
  g.beginPath(); pts.forEach((p, i) => i ? g.lineTo(p[0], p[1]) : g.moveTo(p[0], p[1])); g.closePath();
  if (fill) { g.fillStyle = fill; g.fill(); }
  if (stroke) { g.strokeStyle = stroke; g.lineWidth = 1; g.stroke(); }
}
function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16), f = v => Math.max(0, Math.min(255, Math.round(k < 0 ? v * (1 + k) : v + (255 - v) * k)));
  return `rgb(${f(n >> 16)},${f(n >> 8 & 255)},${f(n & 255)})`;
}
function box(x, y, h, w, d, t, col) {           // прямоугольный блок: угол x,y; низ h; высота t
  poly([iso(x, y + d, h + t), iso(x + w, y + d, h + t), iso(x + w, y + d, h), iso(x, y + d, h)], shade(col, -.18));
  poly([iso(x + w, y, h + t), iso(x + w, y + d, h + t), iso(x + w, y + d, h), iso(x + w, y, h)], shade(col, -.38));
  poly([iso(x, y, h + t), iso(x + w, y, h + t), iso(x + w, y + d, h + t), iso(x, y + d, h + t)], col);
}
function rr(x, y, w, h, r, c) { g.fillStyle = c; g.beginPath(); g.roundRect(x, y, w, h, r); g.fill(); }
function dot(x, y, r, c) { g.fillStyle = c; g.beginPath(); g.arc(x, y, r, 0, 7); g.fill(); }

/* ---------- комната ---------- */
function room(t) {
  for (let x = 0; x < W; x++) for (let y = 0; y < D; y++) {
    const y2 = Math.min(y + 1, D);
    poly([iso(x, y), iso(x + 1, y), iso(x + 1, y2), iso(x, y2)], (x + y) % 2 ? '#2b2549' : '#2f2950');
  }
  poly([iso(0, 0, 170), iso(W, 0, 170), iso(W, 0), iso(0, 0)], '#241f3d');
  poly([iso(0, 0, 170), iso(0, D, 170), iso(0, D), iso(0, 0)], '#1d1933');
  poly([iso(0, 0, 10), iso(W, 0, 10), iso(W, 0), iso(0, 0)], '#3d3560');
  poly([iso(0, 0, 10), iso(0, D, 10), iso(0, D), iso(0, 0)], '#332c52');
  poly([iso(0, D), iso(W, D), iso(W, D, -12), iso(0, D, -12)], '#100e1d');
  poly([iso(W, 0), iso(W, D), iso(W, D, -12), iso(W, 0, -12)], '#0c0a17');
  // окна на левой стене: настоящее время суток
  const h = new Date().getHours(), sun = h > 7 && h < 16, dusk = h == 7 || h == 16 || h == 17;
  for (const a of [3.2, 8]) {
    const q = [iso(0, a, 140), iso(0, a + 3.6, 140), iso(0, a + 3.6, 62), iso(0, a, 62)], c = sun ? ['#8fc6f2', '#dfeefa'] : dusk ? ['#4b3a7c', '#ff9d6c'] : ['#0e1030', '#3a2f6b'];
    const s = g.createLinearGradient(0, q[0][1], 0, q[2][1]); s.addColorStop(0, c[0]); s.addColorStop(1, c[1]); poly(q, s, '#4a4174');
    for (let i = 0; i < 9; i++) {
      const b = a + i * .4, hh = 14 + (i * 37 % 29);
      poly([iso(0, b, 62 + hh), iso(0, b + .4, 62 + hh), iso(0, b + .4, 62), iso(0, b, 62)], sun ? '#6d86a8' : '#191537');
      if (!sun && i % 2) { const p = iso(0, b + .2, 62 + hh * .6); g.fillStyle = '#ffd98a'; g.fillRect(p[0] - 1, p[1] - 1, 2.4, 2.4); }
    }
    poly([iso(0, a + 1.75, 140), iso(0, a + 1.85, 140), iso(0, a + 1.85, 62), iso(0, a + 1.75, 62)], '#4a4174');
  }
  if (data) data.channels.forEach((c, i) => screen(c, i, t));
}
function screen(c, i, t) {                      // 7 каналов на правой стене, столбики = последние ролики
  const x = .7 + i * 2.32, w = 2.1, on = c.next.length;
  poly([iso(x, 0, 148), iso(x + w, 0, 148), iso(x + w, 0, 66), iso(x, 0, 66)], '#0f0d1c', sel == 'ch:' + c.slot ? '#ffbe5c' : '#4a4174');
  const o = iso(x, 0, 148); g.save(); g.transform(1, TH / TW, 0, 1, o[0], o[1]);
  g.fillStyle = '#f3ecdf'; g.font = '600 10px "Segoe UI"'; g.fillText(c.name, 5, 14, w * TW - 10);
  const m = Math.max(1, ...c.last), bw = (w * TW - 12) / 12;
  c.last.forEach((v, k) => { const hh = Math.max(1.5, 34 * v / m); g.fillStyle = '#7fb4ff'; g.fillRect(6 + k * bw, 56 - hh, bw - 1.6, hh); });
  g.fillStyle = on ? '#78e0b0' : '#ff7a66'; g.fillText(on ? 'ждут: ' + on : 'пусто', 6, 73);
  if (!on && (still || Math.sin(t / 400) > 0)) dot(w * TW - 9, 70, 3, '#ff7a66');
  g.restore();
}
const mid = id => [SPOT[id][0] + .9, SPOT[id][1] + 1.75];
function path(a, b) {                           // лента идёт проходами между рядами столов
  const A = mid(a), B = mid(b);
  if (A[1] == B[1]) return [A, B];
  const y = A[1] + .7, x = B[0] + (B[0] > 14 ? 1.6 : -1.75);
  return [A, [A[0], y], [x, y], [x, B[1]], B];
}
function belts(t) {
  g.lineJoin = 'round';
  for (const [a, b] of FLOWS) {
    const line = new Path2D(); path(a, b).forEach((q, i) => i ? line.lineTo(...iso(...q)) : line.moveTo(...iso(...q)));
    for (const [c, w] of [['#1b1730', 13], ['#463d6d', 9]]) { g.strokeStyle = c; g.lineWidth = w; g.stroke(line); }
    g.setLineDash([3, 9]); g.lineDashOffset = still ? 0 : -t / 60; g.strokeStyle = '#6b5f9c'; g.lineWidth = 7; g.stroke(line); g.setLineDash([]);
  }
}
function cans(now) {
  boxes = boxes.filter(b => now - b.t0 < b.ms);
  for (const b of boxes) {
    const p = path(b.a, b.b), L = p.slice(1).map((q, i) => Math.hypot(q[0] - p[i][0], q[1] - p[i][1]));
    let d = Math.max(0, (now - b.t0) / b.ms) * L.reduce((x, y) => x + y, 0), i = 0;
    while (i < L.length - 1 && d > L[i]) d -= L[i++];
    const k = L[i] ? d / L[i] : 0, x = p[i][0] + (p[i + 1][0] - p[i][0]) * k, y = p[i][1] + (p[i + 1][1] - p[i][1]) * k;
    box(x - .2, y - .2, 3, .4, .4, 17, b.c);
  }
}

/* ---------- робот за столом ---------- */
function robot(a, t, i) {
  const [x, y, col, prop] = SPOT[a.id], s = a.status, work = s == 'work', zz = s == 'sleep' || s == 'down';
  const tt = still ? 0 : t, bob = work ? Math.sin(tt / 170 + i) * 1.4 : Math.sin(tt / 900 + i * 2);
  poly([iso(x - .5, y - .4), iso(x + 2.4, y - .4), iso(x + 2.4, y + 1.55), iso(x - .5, y + 1.55)], sel == a.id ? '#5a4b92' : shade(col, -.68));
  const [cx, cy] = iso(x + .7, y + .1);
  g.save(); g.translate(cx, cy - 12 + (zz ? 9 : bob));
  rr(-13, -24, 26, 30, 9, shade(col, -.22)); rr(-13, -24, 20, 30, 9, col); rr(-7, -14, 12, 9, 3, shade(col, -.45));
  const lamp = work ? '#78e0b0' : s == 'down' ? '#ff7a66' : '#ffbe5c'; dot(-3.5, -9.5, 2, lamp); dot(1.7, -9.5, 2, lamp);
  const look = work ? Math.sin(tt / 700 + i) * 1.5 : Math.sin(tt / 2300 + i * 1.7) * 4;
  g.save(); g.translate(look * .4, -26); if (zz) g.rotate(.32);
  g.strokeStyle = shade(col, -.3); g.lineWidth = 2; g.beginPath(); g.moveTo(0, -22); g.lineTo(0, -30); g.stroke();
  dot(0, -31, 3, work && Math.sin(tt / 260) > 0 ? '#fff3c4' : shade(col, .25));
  rr(-18, -23, 36, 25, 10, shade(col, -.2)); rr(-18, -23, 30, 25, 10, shade(col, .12)); rr(-13.5, -18, 27, 14, 6, '#15122a');
  const e = zz || (!still && (tt + i * 730) % 3600 < 130) ? 1.4 : 5.4;
  g.fillStyle = s == 'down' ? '#ff7a66' : work ? '#78e0b0' : '#bfe0ff';
  g.fillRect(-8 + look, -11 - e / 2, 4.6, e); g.fillRect(3.4 + look, -11 - e / 2, 4.6, e);
  if (prop == 'ears') {
    g.strokeStyle = '#f3ecdf'; g.lineWidth = 2.6; g.beginPath(); g.arc(0, -13, 19, Math.PI * 1.1, Math.PI * 1.9); g.stroke();
    rr(-22, -17, 6, 12, 3, '#f3ecdf'); rr(16, -17, 6, 12, 3, '#f3ecdf');
  }
  g.restore();
  const ar = work ? Math.sin(tt / 85 + i) * 3 : 0;
  rr(-18, -13 + ar, 7, 18, 3.5, shade(col, -.1)); rr(11, -13 - ar, 7, 18, 3.5, shade(col, -.32));
  g.restore();
  // стол, монитор, предмет
  box(x - .1, y + .55, 0, .14, .7, 19, '#4a3a5c'); box(x + 1.86, y + .55, 0, .14, .7, 19, '#4a3a5c'); box(x - .2, y + .45, 19, 2.3, .9, 5, '#8a6d7c');
  const M = [iso(x + 1.15, y + .62, 56), iso(x + 1.95, y + .62, 56), iso(x + 1.95, y + .62, 29), iso(x + 1.15, y + .62, 29)];
  box(x + 1.45, y + .6, 24, .2, .14, 6, '#15122a'); poly(M, '#100e1d', '#6b5f9c');
  g.save(); g.transform(1, TH / TW, 0, 1, M[0][0], M[0][1]);
  if (work) for (let k = 0; k < 4; k++) { g.fillStyle = k % 2 ? '#78e0b0' : shade(col, .2); g.fillRect(4, 4 + k * 5.4, 8 + 17 * Math.abs(Math.sin(tt / 600 + k * 1.9 + i)), 2.8); }
  else { g.fillStyle = s == 'down' ? '#ff7a66' : '#4a4174'; g.fillRect(4, 13, 10, 2.4); }
  g.restore();
  thing(prop, x + .12, y + .75, tt, work);
  if (zz) {
    g.fillStyle = '#7fb4ff';
    for (let k = 0; k < 3; k++) { const f = (tt / 2200 + k / 3) % 1; g.globalAlpha = 1 - f; g.font = `600 ${9 + f * 8}px Bahnschrift`; g.fillText('z', cx + 20 + f * 14, cy - 60 - f * 26); }
    g.globalAlpha = 1;
  }
}
function thing(p, x, y, t, on) {                // предмет профессии на столе
  const [a, b] = iso(x + .25, y + .2, 24); g.save(); g.translate(a, b);
  if (p == 'dish') { g.fillStyle = '#f3ecdf'; g.fillRect(-1, -12, 2, 12); g.translate(0, -14); g.scale(Math.cos(t / (on ? 400 : 1600)), 1); g.beginPath(); g.arc(0, 0, 9, .2, Math.PI - .2); g.fill(); }
  else if (p == 'phone') { rr(-9, -7, 18, 7, 3, '#ff7a66'); rr(-11, -12, 22, 5, 2.5, '#c9513f'); }
  else if (p == 'boxes') { rr(-10, -9, 11, 9, 1, '#c98f5d'); rr(1, -9, 10, 9, 1, '#a87444'); rr(-5, -18, 11, 9, 1, '#e0a374'); }
  else if (p == 'reel') { g.translate(0, -10); g.rotate(on ? t / 500 : 0); dot(0, 0, 10, '#f3ecdf'); for (let k = 0; k < 5; k++) dot(Math.cos(k * 1.257) * 6, Math.sin(k * 1.257) * 6, 2.2, '#241f3d'); }
  else if (p == 'knobs') { rr(-12, -9, 24, 9, 2, '#15122a'); g.fillStyle = '#ff9ecb'; for (let k = 0; k < 4; k++) g.fillRect(-9 + k * 5.6, -7.5 + (on ? 2 + 2 * Math.sin(t / 300 + k) : 2), 3, 2.6); }
  else if (p == 'lamp') {
    g.globalAlpha = .18; g.fillStyle = '#ffd98a'; g.beginPath(); g.moveTo(5, -17); g.lineTo(-8, 2); g.lineTo(18, 2); g.fill(); g.globalAlpha = 1;
    g.strokeStyle = '#f3ecdf'; g.lineWidth = 2; g.beginPath(); g.moveTo(-7, 0); g.lineTo(-4, -16); g.lineTo(4, -18); g.stroke(); rr(0, -21, 10, 6, 3, '#ffbe5c');
  }
  else if (p == 'papers') { for (let k = 0; k < 4; k++) rr(-10 + k, -3 - k * 2.6, 17, 2.2, 1, k % 2 ? '#f3ecdf' : '#cfc6e6'); }
  else if (p == 'lens') { g.strokeStyle = '#f3ecdf'; g.lineWidth = 2.6; g.beginPath(); g.arc(-1, -13, 7, 0, 7); g.moveTo(4, -8); g.lineTo(10, -1); g.stroke(); }
  else if (p == 'rocket') {
    g.fillStyle = '#f3ecdf'; g.beginPath(); g.moveTo(0, -23); g.quadraticCurveTo(7, -14, 5, -3); g.lineTo(-5, -3); g.quadraticCurveTo(-7, -14, 0, -23); g.fill();
    g.fillStyle = '#ff6b6b'; g.fillRect(-7, -6, 3, 6); g.fillRect(4, -6, 3, 6);
    if (on) { g.fillStyle = '#ffbe5c'; g.beginPath(); g.moveTo(-3, -3); g.lineTo(3, -3); g.lineTo(0, 3 + 3 * Math.abs(Math.sin(t / 90))); g.fill(); }
  }
  else if (p == 'broom') { g.strokeStyle = '#e0a374'; g.lineWidth = 2.4; g.beginPath(); g.moveTo(-6, -28); g.lineTo(2, -8); g.stroke(); g.fillStyle = '#ffd98a'; g.beginPath(); g.moveTo(0, -10); g.lineTo(5, -11); g.lineTo(10, 0); g.lineTo(-2, 1); g.fill(); }
  else if (p == 'cup') {
    rr(-9, -11, 14, 11, 3, '#f3ecdf'); g.strokeStyle = '#f3ecdf'; g.lineWidth = 2; g.beginPath(); g.arc(6, -5, 4, -1.4, 1.4); g.stroke();
    g.strokeStyle = 'rgba(243,236,223,.5)'; g.beginPath(); g.moveTo(-3, -14); g.quadraticCurveTo(-6 + 3 * Math.sin(t / 600), -19, -2, -24); g.stroke();
  }
  g.restore();
}

/* ---------- кадр ---------- */
let lastF = 0;
function frame(t) {
  requestAnimationFrame(frame);
  if (t - lastF < 32) return;                   // 30 кадров хватает, ноутбук не греем
  lastF = t;
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, vw, vh); g.translate(cam.x, cam.y); g.scale(cam.z, cam.z);
  room(t); if (!data) return;
  belts(t); cans(performance.now());
  const deep = a => SPOT[a.id][0] + SPOT[a.id][1];
  data.crew.map((a, i) => [a, i]).sort((p, q) => deep(p[0]) - deep(q[0])).forEach(([a, i]) => robot(a, t, i));
  for (const a of data.crew) { const [x, y] = SPOT[a.id], p = scr(x + 1.1, y + 1.5, -2); tags[a.id].style.transform = `translate(${p[0]}px,${p[1]}px) translate(-50%,0)`; }
  const now = performance.now(); says = says.filter(s => now < s.end || (s.el.remove(), false));
  for (const s of says) { const [x, y] = SPOT[s.id], p = scr(x + .7, y + .1, 86); s.el.style.transform = `translate(${p[0]}px,${p[1]}px) translate(-50%,-100%)`; }
}

/* ---------- данные ---------- */
function say(id, text) {
  for (const s of says) if (s.id == id) s.end = 0;
  const el = document.createElement('div'); el.className = 'say'; el.textContent = text.length > 90 ? text.slice(0, 88) + '…' : text;
  $('#tags').append(el); says.push({id, el, end: performance.now() + 9000});
}
const NEWS = new Set(['clip_ready', 'clip_approved', 'published', 'report', 'qc', 'qc_reject', 'error', 'risk', 'research', 'copy']);
const MOVES = new Set(['clip_ready', 'clip_approved', 'copy']);
async function pull() {
  let d;
  try { d = await (await fetch('/api/empire')).json(); if (!d.crew) throw 0; }
  catch { $('#sum').textContent = 'Фабрика не отвечает. Запусти задачу Windows «GTA Evolution Factory».'; return; }
  const first = !data, top = Math.max(0, ...d.crew.flatMap(a => a.log.map(l => l.id))); data = d;
  if (first) for (const a of d.crew) { const b = document.createElement('button'); b.className = 'tag'; b.onclick = () => open(a.id); $('#tags').append(b); tags[a.id] = b; }
  else {
    const fresh = d.crew.flatMap(a => a.log.filter(l => l.id > seen && NEWS.has(l.kind)).map(l => ({...l, who: a.id}))).sort((a, b) => a.id - b.id).slice(-6);
    fresh.forEach((l, i) => setTimeout(() => {
      say(l.who, l.text);
      if (MOVES.has(l.kind)) for (const b of ROUTE[l.who] || []) boxes.push({a: l.who, b, t0: performance.now(), ms: 7000, c: SPOT[l.who][2]});
    }, i * 1500));
  }
  seen = Math.max(seen, top);
  for (const a of d.crew) { const b = tags[a.id]; b.dataset.s = a.status; b.classList.toggle('sel', sel == a.id); b.innerHTML = `<b>${esc(a.name)}</b><i>${STATE[a.status]}</i>`; b.title = a.title; }
  const w = d.crew.filter(a => a.status == 'work').length, nx = d.channels.flatMap(c => c.next.map(n => ({...n, c: c.name}))).sort((a, b) => a.ts - b.ts)[0];
  $('#sum').innerHTML = (d.paused ? 'Фабрика на паузе. ' : d.game ? 'Идёт игра, все спят. ' : `Работают <b>${w} из ${d.crew.length}</b>. `)
    + `Сегодня нарезано <b>${d.day.cut}</b>, загружено <b>${d.day.sent}</b>.<br>` + (nx ? `Следующий ролик: <b>${day(nx.ts)}</b>, ${esc(nx.c)}.` : 'В отложке пусто.');
  $('#pause').textContent = d.paused ? 'Снять с паузы' : 'Пауза';
  const f = document.activeElement?.dataset?.c;
  $('#chans').innerHTML = d.channels.map(c => `<button class="ch${c.next.length ? '' : ' empty'}${sel == 'ch:' + c.slot ? ' sel' : ''}" data-c="${c.slot}"><b>${esc(c.name)}</b><span class="q">${[0, 1, 2, 3].map(i => `<i class="${i < c.next.length ? 'f' : ''}"></i>`).join('')}</span><span>${c.next.length ? 'выйдет ' + day(c.next[0].ts) : 'отложка пуста'}</span></button>`).join('');
  if (f) $(`[data-c="${f}"]`)?.focus();
  if (sel && !$('#panel').contains(document.activeElement)) draw();
}
function open(id) {
  const was = $('#panel').hidden; sel = id; draw(); if (was) fit();
  for (const k in tags) tags[k].classList.toggle('sel', k == id);
  document.querySelectorAll('.ch').forEach(b => b.classList.toggle('sel', 'ch:' + b.dataset.c == id));
}
function shut() { sel = null; $('#panel').hidden = true; fit(); pull(); }
function show(html) { const p = $('#panel'), y = p.scrollTop; p.hidden = false; p.innerHTML = '<button class="x" aria-label="Закрыть">×</button>' + html; p.scrollTop = y; $('.x', p).onclick = shut; }
function draw() {
  if (!data || sel == 'ans') return;
  if (sel.startsWith('ch:')) {
    const c = data.channels.find(c => c.slot == sel.slice(3)), m = Math.max(1, ...c.last);
    return show(`<h2>${esc(c.name)}</h2><p>${c.videos} ${word(c.videos, 'ролик', 'ролика', 'роликов')}, ${views(c.views)}. Обычный ролик набирает ${num(c.median)}.</p>
      <h3>Последние ролики, просмотры</h3><div class="bars">${c.last.map(v => `<i style="height:${100 * v / m}%" title="${num(v)}"></i>`).join('')}</div>
      ${c.best ? `<h3>Лучший ролик</h3><p><a href="https://youtu.be/${esc(c.best.id)}" target="_blank" rel="noopener">${esc(c.best.title)}</a><br>${views(c.best.views)}</p>` : ''}
      <h3>Ждут выхода</h3>${c.next.length ? `<ol>${c.next.map(n => `<li><time>${day(n.ts)}</time>${esc(n.title || 'Без названия')}</li>`).join('')}</ol>` : '<p>Пусто. Диспетчер сам заказывает новые ролики.</p>'}`);
  }
  const a = data.crew.find(a => a.id == sel);
  show(`<h2>${esc(a.name)}</h2><p class="st" data-s="${a.status}">${a.running.length ? 'Сейчас: ' + esc(a.running.join(', ').toLowerCase()) : STATE[a.status]}${a.next ? (a.next < data.now ? ', вот-вот начнёт' : ', следующий запуск ' + day(a.next)) : ''}</p><p>${esc(a.what)}</p>
    ${a.jobs.map(j => `<button class="run" data-k="${j.key}" ${j.on ? 'disabled' : ''}>${esc(j.label)}${j.on ? ' (идёт)' : ''}</button>`).join('')}<p class="ans" id="ans"></p>
    <h3>Журнал: сегодня ${a.today}, за неделю ${a.week}</h3><ol>${a.log.map(l => `<li class="${l.kind == 'error' ? 'error' : ''}"><time>${day(l.ts)}</time>${esc(l.text)}</li>`).join('') || '<li>Пока записей нет.</li>'}</ol>`);
  document.querySelectorAll('.run').forEach(b => b.onclick = async () => { b.disabled = true; const r = await post('/api/chat', {text: 'run ' + b.dataset.k}); if ($('#ans')) $('#ans').textContent = r.answer; say(a.id, r.answer); });
}
async function post(u, body) {
  try { return await (await fetch(u, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(body)})).json(); }
  catch { return {answer: 'Фабрика не ответила. Попробуй ещё раз.'}; }
}
document.querySelectorAll('[data-ask]').forEach(b => b.onclick = async () => {
  const was = $('#panel').hidden, h = `<h2>${b.textContent}</h2>`; sel = 'ans'; show(h + '<p>Директор смотрит бумаги…</p>'); if (was) fit();
  const r = await post('/api/chat', {text: 'ask ' + b.dataset.ask}); if (sel == 'ans') show(h + `<p class="ans">${esc(r.answer)}</p>`);
});
$('#pause').onclick = async () => { await post('/api/kill', {on: !data?.paused}); pull(); };
$('#chans').onclick = e => { const b = e.target.closest('.ch'); if (b) open('ch:' + b.dataset.c); };

/* ---------- мышь: тянуть, крутить колесо, нажимать на робота или экран ---------- */
function hit(mx, my) {
  if (!data) return null;
  const x = (mx - cam.x) / cam.z, y = (my - cam.y) / cam.z; let best = null;
  for (const a of data.crew) {
    const p = iso(SPOT[a.id][0] + .9, SPOT[a.id][1] + .5, 22), d = Math.hypot(x - p[0], y - p[1]);
    if (Math.abs(x - p[0]) < 56 && Math.abs(y - p[1]) < 52 && (!best || d < best[0])) best = [d, a.id];
  }
  if (best) return best[1];
  const i = Math.floor((x / TW - .7) / 2.32), up = x / TW * TH - y;
  return x > 0 && i >= 0 && i < 7 && up > 66 && up < 148 ? 'ch:' + data.channels[i].slot : null;
}
let grab = null;
cv.onpointerdown = e => { grab = [e.clientX, e.clientY, cam.x, cam.y]; moved = false; cv.setPointerCapture(e.pointerId); };
cv.onpointermove = e => {
  if (!grab) { cv.style.cursor = hit(e.clientX, e.clientY) ? 'pointer' : ''; return; }
  const dx = e.clientX - grab[0], dy = e.clientY - grab[1];
  if (Math.hypot(dx, dy) > 5) { moved = true; cv.classList.add('drag'); }
  if (moved) { cam.x = grab[2] + dx; cam.y = grab[3] + dy; }
};
cv.onpointerup = e => { if (!moved) { const h = hit(e.clientX, e.clientY); h ? open(h) : sel && shut(); } grab = null; cv.classList.remove('drag'); };
cv.onwheel = e => {
  e.preventDefault(); const z = Math.max(.35, Math.min(2.6, cam.z * Math.exp(-e.deltaY / 900))), k = z / cam.z;
  cam.x = e.clientX - (e.clientX - cam.x) * k; cam.y = e.clientY - (e.clientY - cam.y) * k; cam.z = z;
};
addEventListener('keydown', e => { if (e.key == 'Escape' && sel) shut(); });
addEventListener('resize', fit); fit(); requestAnimationFrame(frame); pull(); setInterval(() => document.hidden || pull(), 5000);
