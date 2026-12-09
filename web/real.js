/* ClearLane · real video test. Plays a public traffic clip with the detections and the
   ClearLane verdict that tools/realvideo.py computed offline (YOLO + ByteTrack + the same
   Isolation Forest as the live demo). Nothing heavy runs in the browser or on the server. */
(() => {
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
const fmtT = (s) => `${String(Math.floor(s/60)).padStart(2,"0")}:${(s%60).toFixed(1).padStart(4,"0")}`;
const CLIP = new URLSearchParams(location.search).get("clip") || "detrac-junction";

// ------------------------------------------------------------------ themes (same keys as the console)
const PAL = {
  dark:  {box:"rgba(255,255,255,.85)", boxTx:"#000", boxDim:"rgba(255,255,255,.45)", stop:"#ff453a", stopTx:"#fff", watch:"#ffd60a", watchTx:"#000",
          zone:"rgba(255,69,58,.10)", zoneLine:"rgba(255,69,58,.85)", zoneOn:"rgba(255,69,58,.26)", zoneTx:"#fff",
          appr:"rgba(255,255,255,.35)", alertSpan:"#ff453a", naiveTick:"#8e8e93", track:"rgba(255,255,255,.12)", sp:"#ff9f0a", thr:"rgba(255,69,58,.6)"},
  light: {box:"rgba(255,255,255,.9)", boxTx:"#000", boxDim:"rgba(255,255,255,.5)", stop:"#ff3b30", stopTx:"#fff", watch:"#ffcc00", watchTx:"#000",
          zone:"rgba(255,59,48,.10)", zoneLine:"rgba(255,59,48,.9)", zoneOn:"rgba(255,59,48,.26)", zoneTx:"#fff",
          appr:"rgba(255,255,255,.4)", alertSpan:"#ff3b30", naiveTick:"#aeaeb2", track:"rgba(0,0,0,.08)", sp:"#ff9500", thr:"rgba(255,59,48,.6)"},
  mono:  {box:"rgba(255,255,255,.95)", boxTx:"#000", boxDim:"rgba(255,255,255,.55)", stop:"#000000", stopTx:"#fff", watch:"#ffffff", watchTx:"#000",
          zone:"rgba(255,255,255,.10)", zoneLine:"#ffffff", zoneOn:"rgba(0,0,0,.35)", zoneTx:"#fff",
          appr:"rgba(255,255,255,.4)", alertSpan:"#000000", naiveTick:"#9a9a9a", track:"rgba(0,0,0,.08)", sp:"#000000", thr:"rgba(0,0,0,.45)"},
};
const THEMES = [["dark","Dark"],["light","Light"],["mono","B&W"]];
let theme = (() => { const q = new URLSearchParams(location.search).get("theme"); const t = q || localStorage.getItem("cl-theme") || "dark"; return PAL[t] ? t : "dark"; })();
let C = PAL[theme];
function setTheme(t){
  theme = PAL[t] ? t : "dark"; C = PAL[theme];
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("cl-theme", theme); } catch (e) {}
  document.querySelectorAll("#themeSeg button").forEach(b => b.classList.toggle("on", b.dataset.t === theme));
  if (D) { drawLanes(); render(true); }
}
$("themeSeg").innerHTML = THEMES.map(([k,l]) => `<button data-t="${k}" title="${l} theme">${l}</button>`).join("");
$("themeSeg").onclick = (e) => { const b = e.target.closest("[data-t]"); if (b) setTheme(b.dataset.t); };
const back = new URLSearchParams(location.search).get("s");
if (back) $("backBtn").href = `/?s=${encodeURIComponent(back)}`;

// ------------------------------------------------------------------ data
let D = null;
const vid = $("vid"), ov = $("ov");
fetch(`/static/real/${CLIP}.json`).then(r => r.json()).then(d => {
  D = d;
  vid.src = d.video;
  $("clipTitle").textContent = d.title;
  $("tEnd").textContent = fmtT(d.duration);
  renderSource();
  setTheme(theme);
  requestAnimationFrame(loop);
}).catch(() => { $("verdict").innerHTML = `<div class="big">Clip not found</div><div class="sub">Run tools/realvideo.py to make it.</div>`; });

const KIND = {c:"car", m:"motorbike", b:"bus", t:"truck"};
function framesAt(t){
  const F = D.frames; let lo = 0, hi = F.length - 1;
  while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (F[mid][0] <= t) lo = mid; else hi = mid - 1; }
  const a = F[lo], b = F[Math.min(F.length - 1, lo + 1)];
  if (b === a || b[0] <= a[0]) return a[1];
  const k = Math.min(1, Math.max(0, (t - a[0]) / (b[0] - a[0])));
  const nb = new Map(b[1].map(x => [x[0], x]));
  return a[1].map(x => { const y = nb.get(x[0]); if (!y) return x;
    return [x[0], x[1], ...[2,3,4,5].map(i => x[i] + (y[i] - x[i]) * k), x[6], x[7], x[8]]; });
}
const secAt = (t) => D.seconds[Math.max(0, Math.min(D.seconds.length - 1, Math.floor(t) - 1))] || null;

// ------------------------------------------------------------------ drawing
function poly(g, pts, sx, sy){ g.beginPath(); pts.forEach(([x,y],i) => i ? g.lineTo(x*sx, y*sy) : g.moveTo(x*sx, y*sy)); g.closePath(); }
function chip(g, txt, x, y, bg, fg){
  g.font = `600 11px -apple-system, BlinkMacSystemFont, "Helvetica Neue", "Segoe UI", sans-serif`;
  const w = g.measureText(txt).width + 10, h = 17;
  y = Math.max(0, y - h);
  g.fillStyle = bg; g.beginPath(); g.roundRect ? g.roundRect(x, y, w, h, 4) : g.rect(x, y, w, h); g.fill();
  g.fillStyle = fg; g.fillText(txt, x + 5, y + 12.5);
}
function brackets(g, x1, y1, x2, y2, col){
  const L = Math.min(14, (x2-x1)/3, (y2-y1)/3);
  g.strokeStyle = col; g.lineWidth = 3; g.beginPath();
  [[x1,y1,1,1],[x2,y1,-1,1],[x1,y2,1,-1],[x2,y2,-1,-1]].forEach(([x,y,dx,dy]) => { g.moveTo(x+dx*L, y); g.lineTo(x, y); g.lineTo(x, y+dy*L); });
  g.stroke();
}
let lastT = -1;
function render(force){
  const t = vid.currentTime || 0;
  if (!force && Math.abs(t - lastT) < 1e-3) return;
  lastT = t;
  const dpr = devicePixelRatio || 1, W = ov.clientWidth, H = ov.clientHeight;
  if (ov.width !== Math.round(W*dpr)) { ov.width = Math.round(W*dpr); ov.height = Math.round(H*dpr); }
  const g = ov.getContext("2d"); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,W,H);
  const sx = W / D.w, sy = H / D.h;
  const s = secAt(t), alert = s && s.alert;
  // watched lane
  poly(g, D.zone, sx, sy);
  g.fillStyle = alert ? C.zoneOn : C.zone; g.fill();
  g.setLineDash(alert ? [] : [7,5]); g.lineWidth = 2; g.strokeStyle = C.zoneLine; g.stroke(); g.setLineDash([]);
  const zx = Math.min(...D.zone.map(p => p[0])) * sx, zy = Math.min(...D.zone.map(p => p[1])) * sy;
  chip(g, D.zone_label.toUpperCase(), zx + 4, zy - 2, C.zoneLine, theme === "mono" ? "#000" : C.zoneTx);
  if (!$("boxesChk").checked) return;
  for (const [id, k, x1, y1, x2, y2, kmh, inZone, stopS] of framesAt(t)) {
    const X1 = x1*sx, Y1 = y1*sy, X2 = x2*sx, Y2 = y2*sy;
    if (inZone && stopS >= 4) {
      g.fillStyle = theme === "mono" ? "rgba(0,0,0,.18)" : C.zoneOn; g.fillRect(X1, Y1, X2-X1, Y2-Y1);
      brackets(g, X1, Y1, X2, Y2, theme === "mono" ? "#fff" : C.stop);
      chip(g, `${alert ? "BLOCKING LANE" : "STOPPED"} · ${Math.round(stopS)} s`, X1, Y1 - 3, C.stop, C.stopTx);
    } else if (inZone) {
      g.strokeStyle = C.watch; g.lineWidth = 2; g.strokeRect(X1, Y1, X2-X1, Y2-Y1);
      chip(g, stopS > 0 ? `STOPPED · ${stopS.toFixed(0)} s` : `${KIND[k] || "car"} · ${kmh} km/h`, X1, Y1 - 3, C.watch, C.watchTx);
    } else {
      const small = (X2 - X1) < 34;
      g.strokeStyle = small ? C.boxDim : C.box; g.lineWidth = 1.2; g.strokeRect(X1, Y1, X2-X1, Y2-Y1);
      if (!small && kmh < 90) chip(g, `${kmh} km/h`, X1, Y1 - 2, C.box, C.boxTx);
    }
  }
  updateSide(t, s);
}

// ------------------------------------------------------------------ side panel
let lastSide = "";
function updateSide(t, s){
  const past = D.events.filter(e => e.t <= t);
  const nNaive = past.filter(e => e.kind === "naive").length, nCl = past.filter(e => e.kind === "alert").length;
  const es = s ? s.f.emerg_stationary_s : 0, score = s ? s.score : 0;
  const key = [Math.floor(t*2), nNaive, nCl, theme].join("|");
  $("tNow").textContent = fmtT(t);
  if (!seeking) $("seek").value = Math.round(t / D.duration * 1000);
  if (key === lastSide) return;
  lastSide = key;
  const v = $("verdict"), pill = $("lanePill");
  const lastAlert = [...past].reverse().find(e => e.kind === "alert");
  if (s && s.alert) {
    v.className = "rv-verdict alert";
    v.innerHTML = `<div class="big">Lane blocked. Ask a person to check.</div>
      <div class="sub">A car has not moved in the lane for ${Math.round(es)} s. ClearLane holds the alert until the lane is free again.</div>
      <div class="why"><b>Why:</b> on the normal days the AI learned from, no car ever stands still in the ambulance lane. Here one has, for ${Math.round(es)} s.
      ${lastAlert && lastAlert.explain && lastAlert.explain.length ? `<span class="tech">${lastAlert.explain.map(esc).join(" · ")}</span>` : ""}</div>`;
    pill.className = "pill lane-blocked"; pill.lastChild.textContent = "Lane blocked";
  } else if (es > 0) {
    v.className = "rv-verdict watch";
    v.innerHTML = `<div class="big">A car stopped in the lane. Watching…</div>
      <div class="sub">ClearLane waits until the car has stood still for 4 s and the AI agrees for 4 s in a row, so a quick stop is not an alarm.</div>`;
    pill.className = "pill lane-unverified"; pill.lastChild.textContent = "Checking";
  } else {
    v.className = "rv-verdict";
    v.innerHTML = `<div class="big">Lane clear.</div><div class="sub">${s && s.f.queue_len >= 3 ? "Cars are queuing on the left. A simple “slow car” rule shouts at that. ClearLane stays calm, because the lane itself is free." : "Cars are moving normally. Nothing to do."}</div>`;
    pill.className = "pill lane-clear"; pill.lastChild.textContent = "Lane clear";
  }
  $("kStop").innerHTML = `${Math.round(es)}<small> s</small>`;
  $("kScore").innerHTML = `${score.toFixed(2)}<small> / alert ≥ ${D.summary.threshold.toFixed(2)}</small>`;
  $("kScore").classList.toggle("hot", score >= D.summary.threshold);
  $("kNaive").textContent = nNaive; $("kCl").textContent = nCl;
  spark(t);
  const lvl = {alert:"critical", naive:"naive", clear:"ok"};
  $("tl").innerHTML = [...D.events].map(e => `<div class="tl ${lvl[e.kind] || ""} ${e.t > t ? "future" : ""}"><span class="t">${fmtT(e.t)}</span><span class="txt">${esc(e.text)}</span></div>`).join("")
    || `<div class="muted">Nothing happened in this clip.</div>`;
}
function spark(t){
  const cv = $("spScore"), dpr = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== w*dpr) { cv.width = w*dpr; cv.height = h*dpr; }
  const g = cv.getContext("2d"); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,w,h);
  const thr = D.summary.threshold, n = D.seconds.length, dx = w / Math.max(1, n - 1);
  g.strokeStyle = C.thr; g.setLineDash([3,3]); g.beginPath(); g.moveTo(0, h - thr*h); g.lineTo(w, h - thr*h); g.stroke(); g.setLineDash([]);
  const pts = D.seconds.filter(s => s.t <= t + 1e-6);
  if (pts.length < 2) return;
  g.beginPath(); pts.forEach((s,i) => { const x = i*dx, y = h - Math.min(1, s.score)*(h-2) - 1; i ? g.lineTo(x,y) : g.moveTo(x,y); });
  g.strokeStyle = C.sp; g.lineWidth = 1.6; g.stroke();
}
function drawLanes(){
  const cv = $("lanes"), dpr = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  cv.width = w*dpr; cv.height = h*dpr;
  const g = cv.getContext("2d"); g.setTransform(dpr,0,0,dpr,0,0);
  g.fillStyle = C.track; g.fillRect(0,0,w,h);
  const X = (t) => t / D.duration * w;
  g.fillStyle = C.alertSpan;
  D.seconds.forEach(s => { if (s.alert) g.fillRect(X(s.t - 1), 0, Math.max(1, X(1)), h); });
  g.fillStyle = C.naiveTick;
  D.events.filter(e => e.kind === "naive").forEach(e => g.fillRect(X(e.t) - 1, 0, 3, h));
}
function renderSource(){
  const s = D.source;
  $("src").innerHTML = `<p><b>${esc(s.dataset)}.</b> ${esc(s.where)}</p>
    <ul>${D.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>
    <p><b>How:</b> ${esc(D.detector)}. Every second the same six numbers as the live demo go into the same Isolation Forest. The browser only plays the saved result.</p>
    <p><b>Licence:</b> ${esc(s.licence)} ${esc(s.cite)}. <a href="${esc(s.url)}" target="_blank" rel="noopener">Dataset page</a></p>`;
}

// ------------------------------------------------------------------ playback
let seeking = false;
function playPause(){ if (vid.paused) vid.play(); else vid.pause(); }
$("playBtn").onclick = playPause; $("bigPlay").onclick = playPause; ov.onclick = playPause;
vid.onplay = () => { $("playBtn").textContent = "❚❚ Pause"; $("bigPlay").classList.add("hide"); };
vid.onpause = () => { $("playBtn").textContent = "▶ Play"; $("bigPlay").classList.remove("hide"); };
vid.onended = () => { $("line").innerHTML = `<b class="cue">Clip finished.</b> ClearLane raised ${D.summary.clearlane_alerts} alert, the simple rule raised ${D.summary.naive_alerts}. Press play to watch again.`; };
$("seek").oninput = (e) => { seeking = true; vid.currentTime = (+e.target.value / 1000) * D.duration; };
$("seek").onchange = () => { seeking = false; };
$("boxesChk").onchange = () => render(true);
vid.onseeked = () => render(true);
document.addEventListener("keydown", (e) => { if (e.code === "Space" && e.target.tagName !== "INPUT") { e.preventDefault(); playPause(); } });
window.addEventListener("resize", () => { if (D) { drawLanes(); lastSide = ""; render(true); } });
function loop(){ render(false); requestAnimationFrame(loop); }
// "Technical details (for judges)": also reveals the model's signal notes; redraw the sparkline once it is visible.
$("rvTech").addEventListener("toggle", () => { document.body.classList.toggle("showtech", $("rvTech").open); if (D) { lastSide = ""; render(true); } });
})();
