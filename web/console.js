/* ClearLane operator console. Plain JS + Canvas, no build step. */
(() => {
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
const fmtT = (t) => { if (t == null) return "--"; const s = Math.max(0, t); return `${String(Math.floor(s/60)).padStart(2,"0")}:${(s%60).toFixed(1).padStart(4,"0")}`; };
const fmtDur = (s) => s == null ? "--" : (Math.abs(s) < 1 ? `${Math.round(s*1000)} ms` : `${s.toFixed(1)} s`);
const fmtBytes = (b) => b < 1e6 ? `${(b/1024).toFixed(0)} KB` : `${(b/1e6).toFixed(1)} MB`;

const STEPS = [
  {n:1, name:"Normal traffic", line:"“This is a hospital entrance on a normal afternoon. ClearLane watches the emergency lane through existing cameras.”",
   chips:[{sid:"S0", p:"5g", label:"S0 Normal flow"}]},
  {n:2, name:"A car blocks the lane", line:"“Over 5G the evidence arrives while the car is still at the entrance. On batch Wi-Fi, it's already in the ambulance's path.”",
   chips:[{sid:"S2", p:"5g", label:"S2 Wrong-way", sub:"5G"}, {sid:"S2", p:"wifi", label:"S2 Wrong-way", sub:"Batch Wi-Fi"}, {sid:"S2", p:"4g", label:"S2 Wrong-way", sub:"4G"}, {sid:"S1", p:"5g", label:"S1 Blocked lane"}], tab:"net"},
  {n:3, name:"A person checks, the guard clears it", line:"“The AI suggests. A person decides. Nothing reaches the ground team until the operator confirms.”",
   chips:[{sid:"S6", p:"5g", label:"S6 Blocked lane", sub:"busy crossing"}, {sid:"S1", p:"5g", label:"S1 Blocked lane", sub:"quiet crossing"}, {sid:"S6", p:"5g", label:"S6 No guard answers", sub:"wait 30 s"}], phone:true},
  {n:4, name:"No false alarms", line:"“A dumb rule would have called security three times in that minute. We called them zero times, and asked a human when the data didn't agree.”",
   chips:[{sid:"S7", p:"5g", label:"S7 Quick drop-off in the lane"}, {sid:"S3", p:"5g", label:"S3 Red-light queue"}, {sid:"S4", p:"5g", label:"S4 Drop-off 45 s"}, {sid:"S5", p:"5g", label:"S5 Stale loop"}], tab:"metrics"},
];

// ------------------------------------------------------------------ themes
const FONT = '-apple-system, BlinkMacSystemFont, "SF Pro Text", "Helvetica Neue", "Segoe UI", Inter, sans-serif';
const PAL = {
  dark: {guard:"#30d158", guardLine:"#0c0c0d", guardChipText:"#000", flash:"#ffffff", beam:"rgba(255,255,255,.55)", bg:"#0c0c0d", grid:"rgba(255,255,255,.028)", bld:"#1c1c1e", bldLine:"#2c2c2e", bldText:"#636366", road:"#202023", roadText:"#48484a",
    ed:"rgba(255,69,58,.10)", edLine:"rgba(255,69,58,.40)", edText:"#ff6961", centre:"#48484a", laneDash:"#3a3a3c",
    emRGB:"255,69,58", emClear:"rgba(255,69,58,.07)", emClearLine:"rgba(255,69,58,.35)", emUnv:"rgba(255,214,10,.16)", emUnvLine:"#ffd60a",
    chevron:"rgba(255,255,255,.16)", emText:"rgba(255,105,97,.55)", bay:"rgba(255,214,10,.55)", bayFill:"rgba(255,214,10,.04)",
    zebra:"rgba(255,255,255,.30)", label:"#8e8e93", crit:"#ff453a", critText:"#ff6961", high:"#ff9f0a", review:"#ffd60a",
    stop:"#d1d1d6", sigOff:"#48484a", sig:{green:"#30d158", amber:"#ff9f0a", red:"#ff453a"}, sigRing:"#0c0c0d",
    fov:"rgba(255,255,255,.035)", cam:"#e5e5ea", camText:"#aeaeb2", loop:"#636366",
    route:{recommended:"#30d158", rejected:"#ff453a", blocked:"rgba(255,69,58,.45)", ok:"#636366"}, ambText:"#30d158",
    signOff:"#141416", signOffLine:"#3a3a3c", signOn:"#000", signOnLine:"#ff9f0a", signText:"#ffd60a", signText2:"#7a6500", signIdle:"#48484a",
    badge:"rgba(255,69,58,.16)", badgeHeld:"rgba(255,69,58,.32)", badgeLine:"rgba(255,69,58,.7)", badgeText:"#ffd6d3",
    hint:"#636366", ghost:"rgba(255,214,10,.8)", ghostText:"#ffd60a", ghostSub:"rgba(255,214,10,.7)", ped:"#f2f2f7", trail:"#ffd60a",
    footer:"rgba(142,142,147,.6)", vAmb:"#ffffff", vVan:"#8e8e93", vCar:"#aeaeb2", vLine:null, glass:"rgba(0,0,0,.55)", glow:12,
    spSpeed:"#f5f5f7", spQueue:"#8e8e93", spScore:"#ff9f0a", spThr:"rgba(255,69,58,.6)"},
  light: {guard:"#248a3d", guardLine:"#ffffff", guardChipText:"#fff", flash:"#ffffff", beam:"rgba(0,0,0,.45)", bg:"#fbfbfd", grid:"rgba(0,0,0,.035)", bld:"#ececf0", bldLine:"#d2d2d7", bldText:"#86868b", road:"#dfdfe4", roadText:"#a1a1a6",
    ed:"rgba(255,59,48,.08)", edLine:"rgba(255,59,48,.45)", edText:"#d70015", centre:"#ffffff", laneDash:"#c7c7cc",
    emRGB:"255,59,48", emClear:"rgba(255,59,48,.06)", emClearLine:"rgba(255,59,48,.4)", emUnv:"rgba(255,204,0,.2)", emUnvLine:"#c98a00",
    chevron:"rgba(0,0,0,.14)", emText:"rgba(215,0,21,.5)", bay:"#b07800", bayFill:"rgba(255,204,0,.07)",
    zebra:"#ffffff", label:"#6e6e73", crit:"#ff3b30", critText:"#d70015", high:"#ff9500", review:"#c98a00",
    stop:"#ffffff", sigOff:"#c7c7cc", sig:{green:"#34c759", amber:"#ff9500", red:"#ff3b30"}, sigRing:"#fbfbfd",
    fov:"rgba(0,0,0,.03)", cam:"#1d1d1f", camText:"#3a3a3c", loop:"#8e8e93",
    route:{recommended:"#248a3d", rejected:"#d70015", blocked:"rgba(215,0,21,.35)", ok:"#aeaeb2"}, ambText:"#248a3d",
    signOff:"#ffffff", signOffLine:"#c7c7cc", signOn:"#1d1d1f", signOnLine:"#ff9500", signText:"#ffcc00", signText2:"#7a5c00", signIdle:"#a1a1a6",
    badge:"#fff1f0", badgeHeld:"#ffd9d6", badgeLine:"#ff3b30", badgeText:"#a50011",
    hint:"#86868b", ghost:"rgba(201,138,0,.9)", ghostText:"#a86f00", ghostSub:"rgba(168,111,0,.8)", ped:"#1d1d1f", trail:"#ff9500",
    footer:"rgba(0,0,0,.38)", vAmb:"#ffffff", vVan:"#636366", vCar:"#8e8e93", vLine:"rgba(0,0,0,.28)", glass:"rgba(255,255,255,.55)", glow:6,
    spSpeed:"#1d1d1f", spQueue:"#8e8e93", spScore:"#ff9500", spThr:"rgba(255,59,48,.6)"},
  mono: {guard:"#ffffff", guardLine:"#000000", guardChipText:"#fff", flash:"#ffffff", beam:"rgba(0,0,0,.6)", bg:"#ffffff", grid:"rgba(0,0,0,.04)", bld:"#f2f2f2", bldLine:"#000000", bldText:"#000000", road:"#e4e4e4", roadText:"#8a8a8a",
    ed:"rgba(0,0,0,.06)", edLine:"#000000", edText:"#000000", centre:"#ffffff", laneDash:"#a6a6a6",
    emRGB:"0,0,0", emClear:"rgba(0,0,0,.04)", emClearLine:"#000000", emUnv:"rgba(0,0,0,.12)", emUnvLine:"#555555",
    chevron:"rgba(0,0,0,.25)", emText:"rgba(0,0,0,.55)", bay:"#000000", bayFill:"rgba(0,0,0,.02)",
    zebra:"#ffffff", label:"#444444", crit:"#000000", critText:"#000000", high:"#000000", review:"#555555",
    stop:"#000000", sigOff:"#cccccc", sig:{green:"#ffffff", amber:"#9a9a9a", red:"#000000"}, sigRing:"#000000",
    fov:"rgba(0,0,0,.035)", cam:"#000000", camText:"#000000", loop:"#555555",
    route:{recommended:"#000000", rejected:"#000000", blocked:"#9a9a9a", ok:"#bbbbbb"}, ambText:"#000000",
    signOff:"#ffffff", signOffLine:"#9a9a9a", signOn:"#000000", signOnLine:"#000000", signText:"#ffffff", signText2:"#8a8a8a", signIdle:"#9a9a9a",
    badge:"#000000", badgeHeld:"#000000", badgeLine:"#000000", badgeText:"#ffffff",
    hint:"#8a8a8a", ghost:"rgba(0,0,0,.75)", ghostText:"#000000", ghostSub:"rgba(0,0,0,.6)", ped:"#000000", trail:"#000000",
    footer:"rgba(0,0,0,.45)", vAmb:"#ffffff", vVan:"#6a6a6a", vCar:"#a0a0a0", vLine:"#000000", glass:"rgba(255,255,255,.6)", glow:0,
    spSpeed:"#000000", spQueue:"#8a8a8a", spScore:"#000000", spThr:"rgba(0,0,0,.45)"},
};
const THEMES = [["dark","Dark"],["light","Light"],["mono","B&W"]];
let theme = (() => { const q = new URLSearchParams(location.search).get("theme"); const t = q || localStorage.getItem("cl-theme") || "dark"; return PAL[t] ? t : "dark"; })();
let C = PAL[theme];
function setTheme(t){
  theme = PAL[t] ? t : "dark"; C = PAL[theme];
  document.documentElement.dataset.theme = theme;
  try { localStorage.setItem("cl-theme", theme); } catch (e) {}
  document.querySelectorAll("#themeSeg button").forEach(b => b.classList.toggle("on", b.dataset.t === theme));
  if (edge) updateKpis();
}
function buildTheme(){
  $("themeSeg").innerHTML = THEMES.map(([k,l]) => `<button data-t="${k}" title="${l} theme">${l}</button>`).join("");
  $("themeSeg").onclick = (e) => { const b = e.target.closest("[data-t]"); if (b) setTheme(b.dataset.t); };
  setTheme(theme);
}

let B = null, ws = null;
const SID = (() => { const q = new URLSearchParams(location.search); let s = (q.get("s") || "").replace(/[^A-Za-z0-9]/g, "").toUpperCase().slice(0, 12);
  if (!s) { s = Array.from({length: 4}, () => "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"[Math.floor(Math.random()*32)]).join(""); q.set("s", s); history.replaceState(null, "", "?" + q.toString()); }
  return s; })();
let cur = null, prev = null, edge = null, lane = {state:"clear"}, net = null, run = null;
const hist = [];
let alerts = new Map(), selected = null, timeline = [], dispatches = new Map();
let crew = [], sign = {on:false};
const series = {speed: [], queue: [], score: []};
let profile = "5g", step = 1, tab = "timeline", playingChip = null;
const session = [];          // wrong-way results per network profile this session
let audio = null;

// ------------------------------------------------------------------ boot
fetch("/api/bootstrap").then(r => r.json()).then(d => {
  B = d;
  $("siteName").textContent = d.site.name + " · synthetic data"; $("siteName").title = $("siteName").textContent;
  $("sess").innerHTML = `Demo code <b>${SID}</b>`;
  $("sess").title = `Open ${location.origin}/marshal?s=${SID} (guard) or ${location.origin}/crew?s=${SID} (ambulance) on a phone, or enter code ${SID} there.`;
  buildTheme(); buildHeader(); buildPresenter(); connect(); renderCard(); renderTab(); showPhone(true);
  requestAnimationFrame(draw);
  if (!d.metrics) pollMetrics();
});
function pollMetrics(){ setTimeout(() => fetch("/api/metrics").then(r=>r.json()).then(m => { if (m.pending) pollMetrics(); else { B.metrics = m; if (tab==="metrics") renderTab(); } }), 4000); }

let lostT = null;
function connect(){
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?role=console&s=${SID}`);
  ws.onmessage = (e) => onMsg(JSON.parse(e.data));
  ws.onopen = () => { clearTimeout(lostT); lostT = null; toast(""); };
  ws.onclose = () => { if (!lostT) lostT = setTimeout(() => toast("Reconnecting to the server…", true), 2500); setTimeout(connect, 1500); };
}
const send = (m) => ws && ws.readyState === 1 && ws.send(JSON.stringify(m));

function onMsg(m){
  switch (m.type) {
    case "state":
      fx.seen.clear(); fx.departing.length = 0; fx.lastInc.clear(); fx.G = null;
      alerts = new Map((m.alerts||[]).map(a => [a.id, a])); timeline = m.timeline || [];
      dispatches = new Map((m.dispatches||[]).map(d => [d.id, d])); lane = m.lane || lane;
      crew = m.crew || []; sign = m.sign || {on:false};
      selected = m.alerts && m.alerts.length ? m.alerts[m.alerts.length-1].id : null;
      series.speed.length = series.queue.length = series.score.length = 0; hist.length = 0;
      if (m.profile) { profile = m.profile; markNet(); }
      if (m.frame) { cur = {f: m.frame, at: performance.now()}; prev = null; }
      renderCard(); renderTab(); updateCounters();
      break;
    case "frame": onFrame(m); break;
    case "alert": {
      if (!m.alert) { send({type:"ping", t0: performance.now()}); break; }
      const isNew = !alerts.has(m.alert.id);
      alerts.set(m.alert.id, m.alert); selected = m.alert.id;
      if (isNew) {
        beep(m.alert.urgency);
        if (m.alert.type === "wrong_way") session.push({profile: m.alert.network, total: (m.alert.latency||{}).total_s,
          travelled: (m.alert.latency||{}).travelled_at_alert_m, scenario: run && run.id});
      }
      renderCard(); updateCounters(); if (tab === "net") renderTab();
      break; }
    case "alert_patch": {
      const a = alerts.get(m.id); if (!a) return; Object.assign(a, m.patch);
      if (m.id === selected) renderCard(); renderQueue(); break; }
    case "timeline": timeline.push(m.entry); if (tab === "timeline") renderTab(); updateNow(); break;
    case "dispatch": dispatches.set(m.dispatch.id, m.dispatch); renderCard(); break;
    case "status": if (run) run.status = m.status; break;
    case "crew": crew.push(m.advisory); if (m.advisory.alert_id === selected) renderCard(); break;
    case "live_status": break;  // camera status relayed; alerts arrive via "alert"
  }
  if (m.type !== "frame") storyTick();
}

function onFrame(m){
  prev = cur; cur = {f: m.frame, at: performance.now()};
  edge = m.edge; lane = m.lane; net = m.net; run = m.run; sign = m.sign || sign;
  const fc = $("fbCount"), A0 = selected && alerts.get(selected);
  if (fc && A0) fc.textContent = Math.max(0, Math.ceil(B.policy.fallback_s - (run.t - (A0.verified_t ?? A0.created_t))));
  hist.push(m.frame); if (hist.length > 400) hist.shift();
  const f = edge.features;
  if (f && (series.t !== edge.clock)) {
    series.t = edge.clock;
    series.speed.push(f.approach_kmh); series.queue.push(f.queue_len); series.score.push(edge.score);
    for (const k of ["speed","queue","score"]) if (series[k].length > 150) series[k].shift();
  }
  updateKpis(); updateSensors(); updateLanePill(); updateNow();
  $("runName").textContent = run ? `${run.id} · ${run.name} · t=${fmtT(run.t)}` : "";
  if (tab === "net") renderNetLive();
  storyTick();
}

// ------------------------------------------------------------------ header + presenter
function buildHeader(){
  renderSteps();
  $("steps").onclick = (e) => { const b = e.target.closest("[data-step]"); if (b) storyGo(+b.dataset.step); };
  $("netSeg").innerHTML = Object.entries(B.profiles).filter(([k]) => !k.startsWith("_")).map(([k,p]) =>
    `<button data-p="${k}" title="${esc(p.label)}">${esc(p.label.replace(" (simulated)",""))}</button>`).join("");
  $("netSeg").onclick = (e) => { const b = e.target.closest("[data-p]"); if (!b) return; profile = b.dataset.p; markNet(); send({type:"profile", profile}); };
  markNet();
  setInterval(() => { $("clock").textContent = new Date().toLocaleTimeString([], {hour12:false}); }, 500);
}
function markNet(){ document.querySelectorAll("#netSeg button").forEach(b => b.classList.toggle("on", b.dataset.p === profile)); }
function buildPresenter(){
  renderStoryCtl();
  $("chips").onclick = (e) => { const b = e.target.closest("[data-act]"); if (!b) return;
    if (b.dataset.act === "play") storyGo(1); else if (b.dataset.act === "next") storyGo(story.n + 1); };
  setLine(STORY[0].line, "");
  $("scenarioSel").innerHTML = `<option value="">Any scenario…</option>` + B.scenarios.map(x => `<option value="${x.id}">${x.id} ${esc(x.name)}</option>`).join("");
  $("scenarioSel").onchange = (e) => { if (e.target.value) { storyOff(); play(e.target.value, profile); } e.target.value = ""; };
  $("speedSel").onchange = (e) => send({type:"speed", speed: +e.target.value});
  $("stopBtn").onclick = () => { storyOff(); send({type:"stop"}); };
  $("phoneBtn").onclick = () => showPhone(!document.body.classList.contains("phone"));
  // "More options" closes after a choice or a click elsewhere
  document.addEventListener("click", (e) => { const m = $("moreMenu"); if (m.open && !m.contains(e.target)) m.open = false; });
  $("moreMenu").addEventListener("toggle", () => { const m = $("moreMenu"); if (!m.open) return;
    m.classList.remove("leftopen"); if (m.querySelector(".menu").getBoundingClientRect().left < 8) m.classList.add("leftopen"); });
  ["scenarioSel","speedSel"].forEach(id => $(id).addEventListener("change", () => { $("moreMenu").open = false; }));
  $("realBtn").href = `/real?s=${SID}`;
  $("camBtn").href = `/camera?s=${SID}`;
  $("tmpBtn").href = `/tmp-plan?s=${SID}`;
}
function play(sid, p){
  ensureAudio();
  profile = p || profile; markNet();
  send({type:"play", scenario: sid, profile, speed: +$("speedSel").value});
}
// ------------------------------------------------------------------ full demo story (all 4 steps in one run)
const STORY = [
  {n:1, sid:"S0", tab:"timeline", line: STEPS[0].line},
  {n:2, sid:"S1", tab:"timeline", line:"“Now a car stops in the emergency lane. ClearLane spots it from the existing cameras and checks it against the lane sensor.”"},
  {n:3, sid:null, tab:"timeline", line: STEPS[2].line},
  {n:4, sid:"S7", tab:"metrics",  line: STEPS[3].line},
];
const story = {on:false, n:0, t0:0, sub:"", doneAt:0};
let nowCue = "";
function setLine(txt, cue){
  $("line").innerHTML = (cue ? `<b class="cue">${esc(cue)}</b> ` : "") + esc(txt || "");
  $("line").title = $("line").textContent;
  nowCue = cue || "";
  updateNow(true);
}
// ------------------------------------------------------------------ "Right now" bar: plain words for first-time users
const NOW = {
  clear:      {w:"All clear", m:"The ambulance lane is free. Nothing needs you right now."},
  blocked:    {w:"Lane blocked", m:"A car is in the ambulance lane. Check the photo in the Alert box, then decide."},
  unverified: {w:"Checking", m:"Something may be in the ambulance lane, but the sensors don't agree yet. A person should look."},
};
let nowKey = "";
function updateNow(force){
  const st = (lane && lane.state) || "clear";
  const last = timeline.length ? timeline[timeline.length-1] : null;
  const latest = last ? (last.simple || last.text) : "";
  const key = st + "|" + latest + "|" + nowCue;
  if (!force && key === nowKey) return; nowKey = key;
  const n = NOW[st] || NOW.clear;
  $("nowbar").className = "nowbar lane-" + (NOW[st] ? st : "clear");
  $("nowWord").textContent = n.w;
  $("nowMain").textContent = n.m;
  const cue = nowCue ? `<b>${esc(nowCue)}</b>` : (story.on ? "" : `New here? <button class="nowplay" type="button">▶ Play full demo</button> Watch a one-minute story of how ClearLane works.`);
  $("nowCue").innerHTML = [cue, latest && !nowCue ? `<span class="nowlast">Latest: ${esc(latest)}</span>` : ""].filter(Boolean).join(" ");
}
function renderSteps(){
  const live = story.on || story.n > STORY.length;
  $("steps").innerHTML = STEPS.map(s => `<button class="step ${story.on && s.n===story.n ? "on" : ""} ${live && s.n<story.n ? "done" : ""}" data-step="${s.n}" title="Jump to step ${s.n}"><i>${live && s.n<story.n ? "✓" : s.n}</i><span>${s.name}</span></button>`).join("");
}
function renderStoryCtl(){
  const last = story.n >= STORY.length;
  $("chips").innerHTML = `<button class="chip ${story.on ? "playing" : ""}" data-act="play">${story.on ? "↻ Restart demo" : "▶ Play full demo"}</button>` +
    (story.on && !last ? `<button class="chip" data-act="next">Next step ›</button>` : "");
}
function storyGo(n){
  if (n > STORY.length) { storyFinish(); return; }
  const ch = STORY[n-1];
  story.on = true; story.n = n; story.t0 = performance.now(); story.sub = ""; story.doneAt = 0; story.cueSet = false; story.oldTl = timeline;
  tab = ch.tab; renderTabs();
  if (n >= 2) showPhone(true);
  // Step 3 continues the step-2 blockage; jumping straight to it replays S1 first.
  const sid = ch.sid || "S1";
  if (n !== 3 || !(run && run.id === "S1" && [...alerts.values()].length)) play(sid, "5g");
  storyCue();
  renderSteps(); renderStoryCtl();
}
function storyOff(){ if (!story.on && story.n <= STORY.length) return; story.on = false; story.n = 0; renderSteps(); renderStoryCtl(); setLine(STORY[0].line, ""); }
function storyFinish(){
  story.on = false; story.n = STORY.length + 1; renderSteps(); renderStoryCtl();
  setLine("", "Demo complete! Use “More options” to replay any single situation.");
}
function storyAlert(){ const a = [...alerts.values()]; return a.length ? a[a.length-1] : null; }
function storyCue(){
  const ch = STORY[story.n-1]; if (!ch) return;
  let cue = "", sub = "";
  if (story.n === 3) {
    const a = storyAlert(), st = a && a.state, d = a && a.dispatch && dispatches.get(a.dispatch);
    if (!a || st === "open") { sub = "confirm"; cue = "Your turn: look at the photo in the Alert box, then press “Yes, send the guard”."; }
    else if (st === "dispatched" && !(d && d.state === "acknowledged")) { sub = "ack"; cue = "Now play the guard: on the phone, tap “I'm on my way”."; }
    else if (st === "dispatched" && !(d && d.car_left)) { sub = "walk"; cue = "The guard is running to the car. Wait a few seconds: the driver will see them and move."; }
    else if (st === "dispatched") { sub = "clear"; cue = "The car drove away! On the phone, tap “Lane is clear”."; }
    else { sub = "done"; cue = "Done! Next: proof that normal traffic doesn't set off false alarms."; }
  } else if (story.n === 1) cue = "A normal afternoon: cars come and go, and ClearLane stays quiet.";
  else if (story.n === 2) cue = "Watch the ambulance lane… a car is about to stop in it.";
  else if (story.n === 4) {
    const w = timeline === story.oldTl ? [] : timeline.filter(e => e.kind === "watch");   // ignore the previous run's log
    if (w.some(e => e.level === "ok")) { sub = "left"; cue = "The car drove off after a few seconds. No alarm, no guard called out: ClearLane knows a quick drop-off isn't a blockage."; }
    else if (w.length) { sub = "stopped"; cue = "The car stopped in the ambulance lane to let a patient out. A simple “slow car” rule would ring the alarm now. ClearLane watches and waits."; }
    else { sub = "wait"; cue = "Watch the ambulance lane: a car is pulling in to drop a patient off."; }
  }
  if (sub !== story.sub || !story.cueSet) { story.sub = sub; story.cueSet = true; setLine(ch.line, cue); }
}
setInterval(() => storyTick(), 500);   // keeps the story moving even after a replay has stopped sending frames
function storyTick(){
  if (!story.on || performance.now() - story.t0 < 1500 || !run) return;
  const ch = STORY[story.n-1]; if (!ch) return;
  if (story.n === 1 && run.id === "S0" && run.t >= 20) return storyGo(2);
  if (story.n === 2 && run.id === "S1" && storyAlert()) return storyGo(3);
  if (story.n === 3) {
    storyCue();
    const a = storyAlert();
    if (a && ["cleared","dismissed"].includes(a.state)) {
      if (!story.doneAt) story.doneAt = performance.now();
      else if (performance.now() - story.doneAt > 5000) return storyGo(4);
    }
  }
  if (story.n === 4) storyCue();
  if (story.n === 4 && run.id === "S7" && run.t >= run.duration) return storyFinish();
}
function showPhone(on){
  if (on && !$("phoneFrame").src) { $("phoneFrame").src = `/marshal?embed=1&s=${SID}`; $("crewFrame").src = `/crew?embed=1&s=${SID}`; }
  $("phoneTabs").onclick = (e) => { const b = e.target.closest("[data-ph]"); if (!b) return;
    document.querySelectorAll("#phoneTabs button").forEach(x => x.classList.toggle("on", x === b));
    $("phoneFrame").style.display = b.dataset.ph === "marshal" ? "" : "none"; $("crewFrame").style.display = b.dataset.ph === "crew" ? "" : "none"; };
  document.body.classList.toggle("phone", on);
  $("phoneBtn").textContent = on ? "Hide phones" : "Show phones";
}

// ------------------------------------------------------------------ KPIs
function updateKpis(){
  const f = edge && edge.features; if (!f) return;
  $("kSpeed").innerHTML = `${f.approach_kmh.toFixed(0)}<small> km/h</small>`;
  $("kQueue").innerHTML = `${f.queue_len}<small> ${f.is_green ? "on green" : "on red/amber"}</small>`;
  const thr = edge.threshold ?? 0.6;
  $("kScore").innerHTML = `${edge.score.toFixed(2)}<small> / alert ≥ ${thr.toFixed(2)} held 4 s</small>`;
  $("kScore").style.color = edge.score >= thr ? "var(--crit-tx)" : "";
  spark($("spSpeed"), series.speed, 45, null, C.spSpeed);
  spark($("spQueue"), series.queue, 12, null, C.spQueue);
  spark($("spScore"), series.score, 1, thr, C.spScore);
  updateCounters();
}
function updateCounters(){
  $("kNaive").textContent = edge ? edge.naive_count : 0;
  $("kCl").textContent = [...alerts.values()].length;
}
function spark(cv, arr, max, thr, col){
  const dpr = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== w*dpr) { cv.width = w*dpr; cv.height = h*dpr; }
  const g = cv.getContext("2d"); g.setTransform(dpr,0,0,dpr,0,0); g.clearRect(0,0,w,h);
  if (thr != null) { g.strokeStyle = C.spThr; g.setLineDash([3,3]); g.beginPath(); g.moveTo(0, h - thr/max*h); g.lineTo(w, h - thr/max*h); g.stroke(); g.setLineDash([]); }
  if (arr.length < 2) return;
  const n = 120, dx = w / (n-1), off = Math.max(0, n - arr.length);
  g.beginPath();
  arr.slice(-n).forEach((v,i) => { const x = (i+off)*dx, y = h - Math.min(1, v/max)*(h-2) - 1; i ? g.lineTo(x,y) : g.moveTo(x,y); });
  g.strokeStyle = col; g.lineWidth = 1.6; g.stroke();
  g.lineTo((arr.slice(-n).length-1+off)*dx, h); g.lineTo(off*dx, h); g.closePath(); g.fillStyle = col + "22"; g.fill();
}
function updateSensors(){
  if (!edge) return;
  const order = ["CAM-01","CAM-02","LOOP-E1","LOOP-A1","SIG-J1"];
  $("sensors").innerHTML = `<span class="muted lbl">Input age</span>` +
    order.filter(s => edge.sensors[s]).map(s => {
      const a = edge.sensors[s].age_s, cls = a >= 2 ? "stale" : a >= 0.6 ? "lag" : "fresh";
      return `<span class="sensor ${cls}"><span class="dot"></span>${s}<span class="age">${a >= 2 ? `STALE ${a.toFixed(0)} s` : `${Math.round(a*1000)} ms`}</span></span>`;
    }).join("");
}
function updateLanePill(){
  const p = $("lanePill"), st = lane.state;
  p.className = "pill lane-" + st;
  p.innerHTML = `<span class="dot" style="background:currentColor"></span>` + ({clear:"Emergency lane clear", blocked:"Emergency lane BLOCKED", unverified:"Emergency lane: unverified report"}[st]);
  const sig = cur && cur.f.signal;
  if (sig) $("sigPill").innerHTML = `<span class="sig-${sig.phase}">●</span> SIG-J1 ${sig.phase} <span class="muted mono">${sig.remaining.toFixed(0)} s</span>`;
}

// ------------------------------------------------------------------ map
const cv = $("map"), g = cv.getContext("2d");
let T = null;
function fit(){
  const dpr = devicePixelRatio || 1, w = cv.clientWidth, h = cv.clientHeight;
  if (cv.width !== Math.round(w*dpr) || cv.height !== Math.round(h*dpr)) { cv.width = Math.round(w*dpr); cv.height = Math.round(h*dpr); }
  const [x0,y0,x1,y1] = B.site.extent, s = Math.min(w/(x1-x0), h/(y1-y0));
  T = {s, ox: (w - (x1-x0)*s)/2 - x0*s, oy: (h - (y1-y0)*s)/2 - y0*s, dpr, w, h};
  g.setTransform(dpr,0,0,dpr,0,0);
}
const X = (x) => T.ox + x*T.s, Y = (y) => T.oy + y*T.s;
function poly(pts, fill, stroke, lw=1, dash=null){
  g.beginPath(); pts.forEach((p,i) => i ? g.lineTo(X(p[0]),Y(p[1])) : g.moveTo(X(p[0]),Y(p[1]))); g.closePath();
  if (fill) { g.fillStyle = fill; g.fill(); }
  if (stroke) { g.strokeStyle = stroke; g.lineWidth = lw; g.setLineDash(dash||[]); g.stroke(); g.setLineDash([]); }
}
function line(a, b, col, lw=1, dash=null){ g.beginPath(); g.moveTo(X(a[0]),Y(a[1])); g.lineTo(X(b[0]),Y(b[1])); g.strokeStyle=col; g.lineWidth=lw; g.setLineDash(dash||[]); g.stroke(); g.setLineDash([]); }
function text(t, x, y, col, size=10, align="center", weight=600, rot=0){
  g.save(); g.translate(X(x), Y(y)); if (rot) g.rotate(rot); g.fillStyle = col; g.font = `${weight} ${size}px ${FONT}`; g.textAlign = align; g.textBaseline = "middle"; g.fillText(t, 0, 0); g.restore();
}
const bbox = (p) => { const xs = p.map(q=>q[0]), ys = p.map(q=>q[1]); return [Math.min(...xs), Math.min(...ys), Math.max(...xs), Math.max(...ys)]; };

function draw(){
  requestAnimationFrame(draw);
  if (!B) return;
  fit();
  const S = B.site, now = performance.now();
  g.fillStyle = C.bg; g.fillRect(0,0,T.w,T.h);
  // grid
    for (let x = Math.ceil(S.extent[0]/10)*10; x <= S.extent[2]; x += 10) line([x,S.extent[1]],[x,S.extent[3]],C.grid);
  for (let y = Math.ceil(S.extent[1]/10)*10; y <= S.extent[3]; y += 10) line([S.extent[0],y],[S.extent[2],y],C.grid);
  // areas
  poly(S.areas.building.poly, C.bld, C.bldLine);
  text(S.areas.building.label, 96, -8, C.bldText, 11, "center", 700);
  for (const k of ["main_road","access_road","forecourt","service_road","service_lane"]) poly(S.areas[k].poly, C.road);
  text("SERVICE RD", 20.5, 30, C.roadText, 9, "center", 700, -Math.PI/2);
  poly(S.areas.ed_bay.poly, C.ed, C.edLine);
  text("ED", 63, 4, C.edText, 10, "center", 800);
  // markings
  const mr = bbox(S.areas.main_road.poly), cy = (mr[1]+mr[3])/2;
  line([mr[0], cy], [56, cy], C.centre, 1, [6,6]); line([88, cy], [mr[2], cy], C.centre, 1, [6,6]);
  for (const [k, ln] of Object.entries(S.lanes)) if (k !== "approach") poly(ln.poly, null, C.laneDash, 1, [4,4]);
  // emergency lane
  const el = S.lanes.emergency_lane, eb = bbox(el.poly);
  const lcol = {clear:[C.emClear, C.emClearLine], blocked:[`rgba(${C.emRGB},${0.26+0.12*Math.sin(now/180)})`, C.crit], unverified:[C.emUnv, C.emUnvLine]}[lane.state] || [C.emClear, C.emClearLine];
  poly(el.poly, lcol[0], lcol[1], lane.state === "clear" ? 1 : 2);
  for (let y = eb[1]+6; y < eb[3]-2; y += 8) { const mx = (eb[0]+eb[2])/2; g.beginPath(); g.moveTo(X(eb[0]+1.2),Y(y+2)); g.lineTo(X(mx),Y(y)); g.lineTo(X(eb[2]-1.2),Y(y+2)); g.strokeStyle = C.chevron; g.lineWidth = 1.5; g.stroke(); }
  text("EMERGENCY ACCESS ONLY", (eb[0]+eb[2])/2, (eb[1]+eb[3])/2, C.emText, 9, "center", 700, -Math.PI/2);
  // approach lane hint
  const ab = bbox(S.lanes.approach.poly);
  text("APPROACH →", ab[0]+9, (ab[1]+ab[3])/2, C.roadText, 9, "center", 700);
  // drop-off bay
  poly(S.dropoff_bay.poly, C.bayFill, C.bay, 1.2, [4,3]);
  const db = bbox(S.dropoff_bay.poly); text("DROP-OFF", db[2]+1, db[1]-2, C.bay, 8.5, "left", 700);
  // crossings
  const peds = (edge && edge.peds) || {};
  for (const [id, c] of Object.entries(S.crossings)) {
    const b = bbox(c.poly);
    g.fillStyle = C.zebra;
    if (c.axis === "x") for (let x = b[0]; x < b[2]; x += 1.2) g.fillRect(X(x), Y(b[1]), 0.6*T.s, (b[3]-b[1])*T.s);
    else for (let y = b[1]; y < b[3]; y += 1.2) g.fillRect(X(b[0]), Y(y), (b[2]-b[0])*T.s, 0.6*T.s);
    const n = peds[id], busy = n != null && n >= (c.busy_threshold || 99);
    const lx = c.axis === "x" ? b[2] + 1.5 : (b[0]+b[2])/2, ly = c.axis === "x" ? (b[1]+b[3])/2 : b[1] - 2.5;
    text(`${id}${n != null ? ` · ${n} ped` : ""}`, lx, ly, busy ? C.critText : C.label, 9, c.axis === "x" ? "left" : "center", 700);
  }
  // stop lines + signal
  const sig = cur && cur.f.signal;
  for (const sl of S.signal.stop_lines) {
    line(sl.a, sl.b, C.stop, 2);
    const col = !sig ? C.sigOff : C.sig[sig.phase];
    const px = sl.a[0] - sl.dir[0]*2.2, py = (sl.dir[0] > 0 ? sl.b[1] + 2 : sl.a[1] - 2);
    g.beginPath(); g.arc(X(px), Y(py), 4, 0, 7); g.fillStyle = col; g.fill(); g.strokeStyle = C.sigRing; g.lineWidth = 1.5; g.stroke();
  }
  // cameras
  for (const [id, c] of Object.entries(S.cameras)) {
    const p = c.pose, ang = Math.atan2(p.look_at[1]-p.y, p.look_at[0]-p.x), half = (c.fov_deg||60)/2*Math.PI/180, R = 34;
    g.beginPath(); g.moveTo(X(p.x),Y(p.y)); g.arc(X(p.x),Y(p.y), R*T.s, ang-half, ang+half); g.closePath();
    g.fillStyle = C.fov; g.fill();
    g.fillStyle = C.cam; g.fillRect(X(p.x)-4, Y(p.y)-3, 8, 6);
    const st = edge && edge.sensors[id]; const stale = st && st.age_s >= 2;
    text(id, p.x + (p.y < 0 ? 0 : -1), p.y + (p.y < 0 ? 3.5 : 3.2), stale ? C.critText : C.camText, 8.5, "center", 700);
  }
  // loops
  for (const [id, lp] of Object.entries(S.loops)) {
    const r = lp.rect, st = edge && edge.sensors[id], stale = st && st.age_s >= 2;
    poly([[r[0],r[1]],[r[2],r[1]],[r[2],r[3]],[r[0],r[3]]], stale ? `rgba(${C.emRGB},.14)` : null, stale ? C.crit : C.loop, 1, [2,2]);
    text(stale ? `${id} · ${st.age_s.toFixed(0)} s old` : id, r[2] + 1, (r[1]+r[3])/2, stale ? C.critText : C.loop, 8, "left", 700);
  }
  // diversion routes of the selected alert
  const A = selected && alerts.get(selected);
  if (A && A.diversion && ["open","dispatched"].includes(A.state)) {
    for (const r of [...A.diversion.routes].sort((a,b) => (a.status==="recommended") - (b.status==="recommended"))) {
      const col = C.route[r.status];
      g.beginPath(); r.polyline.forEach((p,i) => i ? g.lineTo(X(p[0]),Y(p[1])) : g.moveTo(X(p[0]),Y(p[1])));
      g.strokeStyle = col; g.lineWidth = r.status === "recommended" ? 3.5 : 2; g.globalAlpha = r.status === "recommended" ? 0.9 : 0.6;
      g.setLineDash(r.status === "recommended" ? [] : [6,5]); g.lineDashOffset = r.status === "recommended" ? -now/40 : 0; g.stroke();
      g.setLineDash([]); g.globalAlpha = 1;
      if (r.status === "rejected") for (const c of r.crossings.filter(c => c.busy)) { const b = bbox(S.crossings[c.id].poly); text("✕", (b[0]+b[2])/2, (b[1]+b[3])/2, C.crit, 18, "center", 900); }
    }
    text("AMBULANCE", 2, 72.5, C.ambText, 8.5, "left", 800);
  }
  // entrance sign VMS-1 (automatic)
  { const sx = 27, sy = 42, w = 29, h = 6;
    poly([[sx,sy],[sx+w,sy],[sx+w,sy+h],[sx,sy+h]], sign.on ? C.signOn : C.signOff, sign.on ? C.signOnLine : C.signOffLine, 1.2);
    if (sign.on) { const t = sign.text, half = Math.ceil(t.length/2), cut = t.lastIndexOf(" ", half + 4);
      text(t.slice(0, cut), sx + w/2, sy + 2, now % 1000 < 650 ? C.signText : C.signText2, 9, "center", 800);
      text(t.slice(cut + 1), sx + w/2, sy + 4.2, now % 1000 < 650 ? C.signText : C.signText2, 9, "center", 800); }
    else text("VMS-1", sx + w/2, sy + h/2, C.signIdle, 8, "center", 700); }
  // inbound ambulances (dispatch feed)
  const ambs = (edge && edge.ambulances) || [];
  ambs.forEach((u, i) => { if (u.status === "on_site") return;
    const lbl = `${u.id} ${u.status === "held" ? "held in traffic" : `ETA ${Math.round(u.eta_s)} s`}`;
    g.font = `600 11px ${FONT}`; const w = g.measureText(lbl).width + 14, px = X(0) + 4, py = Y(75.5) + i*20;
    g.fillStyle = u.status === "held" ? C.badgeHeld : C.badge; g.strokeStyle = C.badgeLine; g.lineWidth = 1;
    g.beginPath(); g.roundRect ? g.roundRect(px, py, w, 17, 8) : g.rect(px, py, w, 17); g.fill(); g.stroke();
    g.fillStyle = C.badgeText; g.textAlign = "left"; g.textBaseline = "middle"; g.fillText(lbl, px + 7, py + 9); });
  if (!cur) { text("Press ▶ Play full demo to start", 72, 34, C.hint, 14, "center", 600); return; }
  // interpolate frames
  const f = cur.f, pf = prev && prev.f, spd = (run && run.speed) || 1;
  const a = pf ? Math.min(1, (now - cur.at) / (200/spd)) : 1;
  const pm = new Map(pf ? pf.vehicles.map(v => [v.id, v]) : []);
  const incidentIds = new Map();
  for (const al of alerts.values()) if (al.track && ["open","dispatched"].includes(al.state)) incidentIds.set("V" + al.track.id.split("-")[1], al);
  // edge view ghost when the edge is behind (batch upload)
  if (edge && edge.clock != null && f.t - edge.clock > 1.0 && hist.length) {
    let gh = hist[0]; for (const h of hist) if (Math.abs(h.t - edge.clock) < Math.abs(gh.t - edge.clock)) gh = h;
    for (const v of gh.vehicles) drawVehicle(v, null, true);
    g.fillStyle = C.ghostText; g.font = `600 12px ${FONT}`; g.textAlign = "left";
    g.fillText(`EDGE VIEW ${(f.t - edge.clock).toFixed(1)} s BEHIND${net && net.next_upload_in_s != null ? ` · next batch upload in ${net.next_upload_in_s.toFixed(0)} s` : ""}`, 12, 20);
    g.font = `500 10.5px ${FONT}`; g.fillStyle = C.ghostSub; g.fillText("dashed = last positions the edge has received", 12, 35);
  }
  if (edge && edge.clock == null && net && net.mode === "batch") {
    g.fillStyle = C.ghostText; g.font = `600 12px ${FONT}`; g.textAlign = "left";
    g.fillText(`EDGE HAS RECEIVED NOTHING YET · first batch upload in ${net.next_upload_in_s.toFixed(0)} s`, 12, 20);
  }
  const drawn = new Map();
  for (const v of f.vehicles) {
    const p = pm.get(v.id);
    const iv = p ? {...v, x: p.x + (v.x-p.x)*a, y: p.y + (v.y-p.y)*a, h: p.h + angd(v.h, p.h)*a} : v;
    drawVehicle(iv, null, false, now); drawn.set(v.id, iv);
  }
  drawDeparting(now);
  g.fillStyle = C.ped;
  const ppm = pf ? pf.peds : null;
  f.peds.forEach((p, i) => { g.beginPath(); g.arc(X(p[0]), Y(p[1]), Math.max(1.6, 0.45*T.s), 0, 7); g.fill(); });
  // wrong-way trail
  if (A && A.type === "wrong_way" && A.track && A.track.trail && A.state !== "cleared") {
    g.beginPath(); A.track.trail.forEach((p,i) => i ? g.lineTo(X(p[0]),Y(p[1])) : g.moveTo(X(p[0]),Y(p[1])));
    g.strokeStyle = C.trail; g.lineWidth = 2.5; g.stroke();
  }
  drawFx(now, drawn, incidentIds, S);
  g.fillStyle = C.footer; g.font = `500 10px ${FONT}`; g.textAlign = "right";
  g.fillText("Synthetic site · simulated ground truth", T.w - 10, T.h - 10);
}
const angd = (a, b) => { let d = a - b; while (d > Math.PI) d -= 2*Math.PI; while (d < -Math.PI) d += 2*Math.PI; return d; };
function drawVehicle(v, al, ghost, now){
  g.save(); g.translate(X(v.x), Y(v.y)); g.rotate(v.h);
  const L = v.L*T.s, W = v.W*T.s;
  const col = v.kind === "ambulance" ? C.vAmb : v.kind === "van" ? C.vVan : C.vCar;
  g.beginPath(); g.roundRect ? g.roundRect(-L/2, -W/2, L, W, Math.min(3, W/3)) : g.rect(-L/2, -W/2, L, W);
  if (ghost) { g.setLineDash([3,2]); g.strokeStyle = C.ghost; g.lineWidth = 1.2; g.stroke(); g.setLineDash([]); g.restore(); return; }
  g.fillStyle = col; g.fill(); if (C.vLine) { g.strokeStyle = C.vLine; g.lineWidth = 1; g.stroke(); }
  g.fillStyle = C.glass; g.fillRect(L*0.12, -W/2+1.5, L*0.16, W-3);
  if (v.kind === "ambulance") { g.fillStyle = C.crit; g.fillRect(-L*0.18, -1, L*0.22, 2); g.fillRect(-L*0.07-1, -W*0.3, 2, W*0.6);
    const on = Math.floor((now || 0) / 260) % 2, bw = Math.max(1.6, W*0.22);   // light bar
    g.fillStyle = on ? C.crit : C.flash; g.fillRect(L*0.3, -W/2+1, bw, W/2-1);
    g.fillStyle = on ? C.flash : C.crit; g.fillRect(L*0.3, 0, bw, W/2-1); }
  g.restore();
}

// ------------------------------------------------------------------ map animation: detection, marshal, departing car
const fx = {seen: new Map(), departing: [], lastInc: new Map(), G: null};
const POST = [88, 4];                     // guard post by the ED doors
const ease = (k) => 1 - Math.pow(1 - Math.max(0, Math.min(1, k)), 3);
function chip(txt, px, py, bg, fg, dashed){
  g.font = `600 10.5px ${FONT}`; const w = g.measureText(txt).width + 12, h = 17;
  g.beginPath(); g.roundRect ? g.roundRect(px, py, w, h, 8.5) : g.rect(px, py, w, h);
  if (dashed) { g.fillStyle = C.bg; g.fill(); g.setLineDash([3,2]); g.strokeStyle = bg; g.lineWidth = 1.2; g.stroke(); g.setLineDash([]); g.fillStyle = bg; }
  else { g.fillStyle = bg; g.fill(); g.fillStyle = fg; }
  g.textAlign = "left"; g.textBaseline = "middle"; g.fillText(txt, px + 6, py + h/2 + 0.5);
  return w;
}
function nearestCam(S, x, y){
  let best = null, bd = 1e9;
  for (const [id, c] of Object.entries(S.cameras)) { const d = Math.hypot(c.pose.x - x, c.pose.y - y); if (d < bd) { bd = d; best = c.pose; } }
  return best;
}
function drawDetect(v, al, now, S){
  if (!fx.seen.has(al.id)) fx.seen.set(al.id, now);
  const age = now - fx.seen.get(al.id), e = ease(age / 650);
  const unv = al.status !== "VERIFIED";
  const col = al.urgency === "CRITICAL" ? C.crit : unv ? C.review : C.high;
  const cx = X(v.x), cy = Y(v.y);
  // camera ray: which camera saw it
  const cam = nearestCam(S, v.x, v.y);
  if (cam) { g.save(); g.globalAlpha = age < 2500 ? 1 : 0.35; g.strokeStyle = C.beam; g.lineWidth = 1; g.setLineDash([2,4]); g.lineDashOffset = -now/30;
    g.beginPath(); g.moveTo(X(cam.x), Y(cam.y)); g.lineTo(cx, cy); g.stroke(); g.restore(); }
  // ping rings on first detection, then a slow heartbeat while critical
  const rings = age < 2200 ? [age, age - 450] : (al.urgency === "CRITICAL" && al.state === "open" ? [(age % 1800)] : []);
  for (const r0 of rings) { if (r0 < 0) continue; const k = (r0 % 1800) / 1800, rr = (6 + k * 34) * (T.s/6);
    g.beginPath(); g.arc(cx, cy, rr, 0, 7); g.strokeStyle = col; g.globalAlpha = (1 - k) * 0.7; g.lineWidth = 1.5; g.stroke(); g.globalAlpha = 1; }
  // lock-on corner brackets
  const half = (Math.max(v.L, v.W)/2 + 1.4) * T.s, s2 = half * (1 + 1.8*(1-e)), cl = Math.max(5, s2*0.42);
  g.save(); g.strokeStyle = col; g.lineWidth = 2; g.globalAlpha = 0.35 + 0.65*e;
  if (unv) g.setLineDash([3,2]);
  for (const [sx, sy] of [[-1,-1],[1,-1],[1,1],[-1,1]]) {
    const x0 = cx + sx*s2, y0 = cy + sy*s2;
    g.beginPath(); g.moveTo(x0 - sx*cl, y0); g.lineTo(x0, y0); g.lineTo(x0, y0 - sy*cl); g.stroke(); }
  g.restore();
  // label
  const conf = Math.round((al.confidence || 0) * 100);
  const d = al.dispatch && dispatches.get(al.dispatch);
  let txt = age < 650 ? "DETECTING…" : unv ? "CHECKING · inputs disagree" : `${al.type === "wrong_way" ? "WRONG WAY" : "BLOCKING LANE"} · ${conf}%`;
  if (age >= 650 && d) txt += d.state === "acknowledged" ? " · marshal on the way" : " · marshal alerted";
  else if (age >= 650 && al.escalated && al.state === "open") txt += " · marshal checking";
  chip(txt, cx + s2 + 4, cy - s2 - 8, col, "#fff", unv);
}
function guardWanted(){
  let ga = null;
  for (const a of alerts.values()) if ((a.dispatch && dispatches.get(a.dispatch)) || a.escalated) ga = a;
  if (!ga) return {mode: "idle"};
  const d = ga.dispatch && dispatches.get(ga.dispatch);
  if (ga.state === "cleared" || (d && d.state === "cleared")) return {mode: "back", a: ga, label: "Marshal · lane clear"};
  if (ga.state === "dismissed") return {mode: "back", a: ga};
  if (d && d.state === "acknowledged") return {mode: "go", a: ga, label: d.car_left ? "Marshal · car moved" : "Marshal · clearing"};
  if (d) return {mode: "alerted", a: ga, label: "Marshal · phone buzzing"};
  if (ga.escalated && ga.state === "open") return {mode: "go", a: ga, label: "Marshal · checking"};
  return {mode: "idle"};
}
function pathLen(pts){ let L = 0; for (let i = 1; i < pts.length; i++) L += Math.hypot(pts[i][0]-pts[i-1][0], pts[i][1]-pts[i-1][1]); return L; }
function pointAt(pts, dist){
  for (let i = 1; i < pts.length; i++) { const l = Math.hypot(pts[i][0]-pts[i-1][0], pts[i][1]-pts[i-1][1]);
    if (dist <= l) { const k = l ? dist / l : 1; return [pts[i-1][0] + (pts[i][0]-pts[i-1][0])*k, pts[i-1][1] + (pts[i][1]-pts[i-1][1])*k, true]; } dist -= l; }
  const q = pts[pts.length-1]; return [q[0], q[1], false];
}
function drawFx(now, drawn, incidentIds, S){
  // detection overlays on incident vehicles
  for (const [vid, al] of incidentIds) { const v = drawn.get(vid); if (v) drawDetect(v, al, now, S); }
  // incident car vanished (marshal cleared it): let it drive away instead of popping out
  const inc = new Map();
  for (const [vid, v] of drawn) if (v.incident && v.kind !== "ambulance") inc.set(vid, v);
  for (const [vid, v] of fx.lastInc) if (!drawn.has(vid)) fx.departing.push({v: {...v}, t0: now, back: v.v_ww || Math.sin(v.h) > 0.5});
  fx.lastInc = inc;
  // marshal
  const want = guardWanted(), spd = (run && run.speed) || 1;
  if (!fx.G) fx.G = {x: POST[0], y: POST[1], mode: "idle", path: null, t0: 0};
  const G = fx.G;
  let target = null;
  if (want.mode === "go") {
    const tr = want.a.track || {}, vid = tr.id ? "V" + String(tr.id).split("-")[1] : null, v = vid && drawn.get(vid);
    const ty = v ? v.y : (tr.y ?? 30); target = [69.2, Math.max(13, Math.min(55, ty))];
  }
  const key = want.mode + (target ? Math.round(target[1]/4) : "");
  if (G.key !== key) {
    G.key = key; G.mode = want.mode; G.label = want.label; G.t0 = now;
    if (want.mode === "go") G.path = [[G.x, G.y], [70.5, 10.5], [70.5, target[1]], target];
    else if (want.mode === "back") { G.path = [[G.x, G.y], [70.5, Math.min(G.y, 50)], [70.5, 10.5], POST]; G.t0 = now + 2500/spd; }
    else G.path = null;
    if (G.path) G.len = pathLen(G.path);
  }
  if (want.label && G.mode === want.mode) G.label = want.label;
  let walking = false;
  if (G.path) { const dist = Math.max(0, (now - G.t0) * 0.009 * spd);   // about 9 m/s on screen: a brisk run
    const p = pointAt(G.path, dist); G.x = p[0]; G.y = p[1]; walking = p[2] && dist > 0;
    if (walking) { g.save(); g.setLineDash([1.5,3]); g.strokeStyle = C.guard; g.globalAlpha = .7; g.lineWidth = 1.5; g.beginPath();
      const rest = [[G.x, G.y], ...G.path.filter((q, i) => i > 0 && pathLen(G.path.slice(0, i+1)) > dist)];
      rest.forEach((q, i) => i ? g.lineTo(X(q[0]), Y(q[1])) : g.moveTo(X(q[0]), Y(q[1]))); g.stroke(); g.restore(); }
    if (G.mode === "back" && !walking && dist > 0) { G.path = null; G.mode = "idle"; G.label = null; } }
  drawGuard(G, now, walking);
  // a car stopped briefly in the ambulance lane (drop-off): show that ClearLane sees it but stays calm
  const ws = timeline.filter(e => e.kind === "watch");
  const lastW = ws[ws.length - 1];
  if (lastW && lastW.level !== "ok") { const vid = String(lastW.text).split(" ")[0], v = drawn.get(vid);
    if (v) chip("Quick drop-off · watching, no alarm", X(v.x) + 12, Y(v.y) - 8, theme === "mono" ? "#000" : "#ffd60a", "#000", false); }
}
function drawGuard(G, now, walking){
  const px = X(G.x), py = Y(G.y) + (walking ? Math.sin(now/70) * 0.8 : 0), r = Math.max(5, 0.7*T.s);
  if (G.mode === "alerted") for (const off of [0, 600]) { const k = ((now + off) % 1200) / 1200;
    g.beginPath(); g.arc(px, py, r + k*18, 0, 7); g.strokeStyle = C.guard; g.globalAlpha = 1 - k; g.lineWidth = 1.5; g.stroke(); g.globalAlpha = 1; }
  const atSite = G.mode === "go" && !walking;
  if (atSite) { const w = Math.sin(now/120) * 0.9;   // waving arm
    g.strokeStyle = C.guard; g.lineWidth = 2; g.lineCap = "round"; g.beginPath(); g.moveTo(px - r*0.6, py); g.lineTo(px - r*0.6 - r*1.3*Math.cos(w), py - r*1.3*Math.abs(Math.sin(w)+1)/1.4); g.stroke(); g.lineCap = "butt"; }
  g.beginPath(); g.ellipse(px, py, r*1.15, r*0.8, 0, 0, 7); g.fillStyle = C.guard; g.fill(); g.strokeStyle = C.guardLine; g.lineWidth = 1.5; g.stroke();
  g.beginPath(); g.arc(px, py, r*0.48, 0, 7); g.fillStyle = C.guardLine; g.fill();
  const lbl = G.label || (G.mode === "idle" ? "Marshal" : null);
  if (lbl) { const idle = G.mode === "idle";
    if (idle) { g.font = `600 9.5px ${FONT}`; g.fillStyle = C.label; g.textAlign = "left"; g.textBaseline = "middle"; g.fillText(lbl, px + r + 4, py); }
    else chip(lbl, px + r + 5, py + 2, theme === "mono" ? "#000" : C.guard, C.guardChipText, false); }
}
function drawDeparting(now){
  fx.departing = fx.departing.filter(d => now - d.t0 < 3200);
  for (const d of fx.departing) {
    const k = (now - d.t0) / 3200, dist = 14 * ease(k) * (d.back ? -1 : 1);
    const v = {...d.v, x: d.v.x + Math.cos(d.v.h)*dist, y: d.v.y + Math.sin(d.v.h)*dist};
    g.save(); g.globalAlpha = 1 - k; drawVehicle(v, null, false, now); g.restore();
  }
}

// ------------------------------------------------------------------ alert card
function vehLine(a){
  const v = a.vehicle;
  if (!v) return "";
  if (!v.plate) return `<div class="veh">Vehicle: <b>Plate not read</b></div>`;
  const cat = v.category ? v.category.charAt(0).toUpperCase() + v.category.slice(1) : "Unknown";
  return `<div class="veh">Vehicle: <b>${esc(v.plate)}</b> · ${esc(cat)} · ${esc(v.plate_source || "")}</div>`;
}
function renderQueue(){
  const list = [...alerts.values()];
  $("alertq").innerHTML = list.length > 1 ? list.map(a => `<button class="aq ${a.id===selected?"sel":""} ${["cleared","dismissed"].includes(a.state)?"closed":""}" data-id="${a.id}">${a.id} · ${a.state}</button>`).join("") : "";
  $("alertq").onclick = (e) => { const b = e.target.closest("[data-id]"); if (b) { selected = b.dataset.id; renderCard(); } };
}
let cardTechOpen = false;
function renderCard(){
  renderQueue();
  const a = selected && alerts.get(selected), el = $("card");
  if (!a) {
    el.innerHTML = `<div class="empty"><div class="big"><span class="okdot"></span>All clear</div><div>ClearLane is watching the ambulance lane for you.<br>If a car blocks it, a photo and a yes / no choice will appear here.</div></div>`;
    return;
  }
  const tr = a.track || {}, lat = a.latency || {}, trust = a.trust || {};
  const d = a.dispatch && dispatches.get(a.dispatch);
  const ago = a.latency && (lat.event_start != null || a.evidence_ts != null) ? `event at ${fmtT(lat.event_start ?? a.evidence_ts)}` : "";
  const conf = Math.round((a.confidence || 0)*100);
  const tri = a.triage || {};
  const routes = (a.diversion && a.diversion.routes) || [];
  const inputs = (trust.inputs || []).map(i => `<div class="inp ${i.fresh ? "" : "stale"}"><span class="s">${i.sensor}</span><span class="tag ${!i.fresh ? "st" : i.claim ? "yes" : "no"}">${!i.fresh ? "STALE" : i.claim ? "YES" : "NO"}</span><span>${esc(i.says)}</span><span class="a">${i.age_s == null ? "" : i.age_s >= 2 ? `${i.age_s.toFixed(0)} s old` : `${Math.round(i.age_s*1000)} ms`}</span></div>`).join("");
  const ex = (a.explain || []).map(e => `<div class="ex">${esc(e.text)}</div>`).join("");
  const rt = routes.map(r => `<div class="route ${r.status}"><span class="ic">${{recommended:"✓",rejected:"✕",blocked:"✕",ok:"·"}[r.status]}</span><span>${r.status==="recommended"?"<b>":""}${esc(r.name)}${r.status==="recommended"?"</b>":""}${r.reason?`<span class="why">${esc(r.reason)}</span>`:""}</span><span class="eta">${r.eta_s.toFixed(0)} s${r.delta_s?` (+${r.delta_s.toFixed(0)})`:""}</span></div>`).join("");
  const latBoxes = [];
  if (lat.detect_window_s != null) latBoxes.push(["Event → evidence", fmtDur(lat.detect_window_s), a.type==="wrong_way"?"rule window":"model persistence"]);
  if (lat.network_s != null) latBoxes.push(["Network", fmtDur(lat.network_s), esc((a.network||"").replace(" (simulated)","")), lat.network_s > 2 ? "bad" : "good"]);
  if (lat.edge_proc_ms != null) latBoxes.push(["Edge compute", `${lat.edge_proc_ms.toFixed(1)} ms`, "measured"]);
  if (lat.total_s != null) latBoxes.push(["Event → console", fmtDur(lat.total_s), "", lat.total_s > 5 && a.type==="wrong_way" ? "bad" : "good"]);
  if (lat.travelled_at_alert_m != null) latBoxes.push(["Car travelled", `${lat.travelled_at_alert_m.toFixed(1)} m`, "into lane at alert", lat.travelled_at_alert_m > 8 ? "bad" : "good"]);
  if (a.operator_s != null) latBoxes.push(["Operator", `${a.operator_s.toFixed(1)} s`, "to confirm"]);
  // ---- plain-language summary for first-time users
  const what = a.type === "wrong_way" ? "A car is driving the wrong way into the ambulance lane."
    : a.status === "VERIFIED" ? "A car has stopped in the ambulance lane and isn't moving."
    : "Something may be stuck in the ambulance lane, but the sensors don't agree yet.";
  const urgWord = {CRITICAL:"Very urgent", HIGH:"Urgent"}[a.urgency] || "Please check";
  const rec = routes.find(r => r.status === "recommended");
  let banner = "";
  if (a.status === "UNVERIFIED" && a.state === "open") banner = `<div class="banner unv"><b>Not sure yet.</b> The sensors disagree, so ClearLane won't send the guard until a person checks. Press “Take another photo” to look again.</div>`;
  if (a.evidence_check) banner += `<div class="banner ${a.evidence_check.verdict==="VERIFIED"?"disp":"dis"}">New photo: ${a.evidence_check.verdict==="VERIFIED" ? "<b>the car is still there.</b>" : "<b>the lane looks empty now.</b>"}</div>`;
  if (a.state === "dispatched" && d) banner += `<div class="banner disp">${({sent:"Message sent to the guard's phone…", received:"<b>The guard's phone got the message.</b> Waiting for them to answer.", acknowledged:"<b>The guard is on the way</b> to move the car."})[d.state] || esc(d.state)}</div>`;
  if (a.status === "VERIFIED" && a.state === "open" && !a.escalated) banner += `<div class="banner cnt">If nobody answers in <b id="fbCount">${B.policy.fallback_s}</b> seconds, ClearLane warns the ambulance and asks the guard outside to check.</div>`;
  if (a.escalated && a.state === "open") banner += `<div class="banner esc"><b>Nobody answered in ${a.escalated.after_s} seconds.</b> ClearLane warned the ambulance and asked the guard outside to check. You can still say yes or no.</div>`;
  const cr = crew.filter(c => c.alert_id === a.id);
  if (cr.length) banner += `<div class="banner crew">Ambulance told: ${esc(cr[cr.length-1].title)}</div>`;
  if (a.state === "cleared") banner += `<div class="banner clr"><b>Done.</b> The guard moved the car and the ambulance lane is free again.</div>`;
  if (a.state === "dismissed") banner += `<div class="banner dis">Marked as a false alarm.</div>`;
  const heroTwo = !!a.fresh_snapshot;
  el.innerHTML = `
    <div class="chead">
      <span class="urg ${a.urgency}">${urgWord}</span>
      <div><div class="ctitle">${esc(what)}</div>
        ${a.priority ? `<span class="prio">An ambulance is ${a.priority.eta_s != null ? `coming in ${Math.round(a.priority.eta_s)} seconds` : "waiting to get in"}</span>` : ""}</div>
    </div>
    ${vehLine(a)}
    <div class="ask">${a.state === "open" ? "Is this real? Look at the photo, then choose:" : ""}</div>
    <div class="actions">
      <button class="act primary" id="bConfirm" ${a.status==="VERIFIED" && a.state==="open" ? "" : "disabled"}>Yes, send the guard</button>
      <button class="act ev" id="bMore" ${["open"].includes(a.state) ? "" : "disabled"}>Take another photo</button>
      <button class="act" id="bDismiss" ${a.state==="open" ? "" : "disabled"}>No, false alarm</button>
    </div>
    ${banner}
    <div class="top2 ${heroTwo?"wide":""}">
    <div class="hero ${heroTwo?"two":""}">
      <figure><img src="${a.snapshot.url}" alt="Camera photo"><figcaption>${heroTwo ? "When the alert started" : "Camera photo"}</figcaption></figure>
      ${heroTwo ? `<figure><img src="${a.fresh_snapshot.url}" alt="New photo"><figcaption>New photo, just now</figcaption></figure>` : ""}
    </div>
    <div class="brief ${tri.pending?"loading":""}">
      <div class="h">What the AI suggests</div>
      <p>${esc(tri.brief || "")}</p>
      ${rec ? `<p class="why">Ambulance route: <b>${esc(rec.name)}</b> (about ${rec.eta_s.toFixed(0)} s).</p>` : ""}
    </div>
    </div>
    <details class="techdet" id="cardTech" ${cardTechOpen ? "open" : ""}>
      <summary>Technical details (for judges)</summary>
      <div class="csub">${esc(a.id)} · ${esc(a.title)} · ${esc(a.location)} · ${ago} · via ${esc(a.network || "")} · ${a.status} · confidence ${conf}%${a.late ? ` · <span class="bad">evidence ${a.age_at_alert_s.toFixed(1)} s old on arrival</span>` : ""}</div>
      ${d ? `<div class="csub">Dispatch ${esc(d.id)} · ${esc(d.state)}${d.rtt_ms!=null?` · phone round trip ${d.rtt_ms} ms (measured)`:""}</div>` : ""}
      <div class="lat">${latBoxes.map(b => `<div><div class="k">${b[0]}</div><div class="v ${b[3]||""}">${b[1]}</div><div class="k" style="text-transform:none">${b[2]||""}</div></div>`).join("")}</div>
      <div class="grid2">
        <div class="box"><h4>Trust layer · inputs</h4>${inputs}</div>
        <div class="box"><h4>${a.type==="wrong_way" ? "Wrong-way rule (geometry, not AI)" : a.source==="loop" ? "What the anomaly model says" : "Why the model flagged it"}</h4>
          ${a.type==="wrong_way" ? `<div class="ex">Heading ${tr.heading_deg}° vs lane direction ${tr.lane_dir_deg}°</div><div class="ex">${tr.samples} consecutive samples against the flow at ${tr.kmh} km/h</div><div class="ex">${tr.travelled_in_lane_m} m into the lane when the rule fired</div>`
            : a.source==="loop" ? `<div class="ex">Raised by a LOOP-E1 claim, not by the model</div><div class="ex">Model score ${(a.score||0).toFixed(2)}: ${(a.score||0) >= 0.6 ? "anomalous" : "traffic looks normal"}</div>`
            : (ex || (a.score != null ? `<div class="ex">Anomaly score ${a.score} (alert at 0.60, held 4 s)</div>` : `<div class="ex">${esc(a.source || "On-device detection")}</div>`))}
          ${a.type!=="wrong_way" && a.score!=null ? `<div class="note" style="margin-top:4px">Isolation Forest score ${a.score.toFixed(2)} · source: ${esc(a.source)}</div>` : ""}
        </div>
      </div>
      ${routes.length ? `<div class="box" style="margin-top:10px"><h4>Ambulance diversion check</h4>${rt}</div>` : ""}
      ${a.diversion && tri.diversion_rationale ? `<p class="note">${esc(tri.diversion_rationale)}</p>` : ""}
      <div class="note">AI brief: ${esc(tri.source || "")}${tri.ms!=null?` · ${tri.ms} ms`:""}</div>
    </details>
  `;
  $("cardTech").addEventListener("toggle", (e) => { cardTechOpen = e.target.open; });
  $("bConfirm").onclick = () => send({type:"confirm", id: a.id});
  $("bMore").onclick = () => send({type:"more_evidence", id: a.id});
  $("bDismiss").onclick = () => send({type:"dismiss", id: a.id});
}

// ------------------------------------------------------------------ tabs
function renderTabs(){ document.querySelectorAll("#tabs button").forEach(b => b.classList.toggle("on", b.dataset.tab === tab)); renderTab(); }
$("tabs").onclick = (e) => { const b = e.target.closest("[data-tab]"); if (!b) return; tab = b.dataset.tab; renderTabs(); };
function renderTab(){
  const el = $("tabbody");
  if (tab === "timeline") {
    el.innerHTML = timeline.length ? [...timeline].reverse().map(e => `<div class="tl ${e.level}"><span class="t">${e.t!=null?fmtT(e.t):""}</span><span class="txt">${esc(e.simple || e.text)}${e.simple ? `<span class="tech">${esc(e.text)}</span>` : ""}</span></div>`).join("")
      : `<div class="muted">The story of what happens shows up here as a replay runs. Grey lines show where a simple “slow car means trouble” rule would have rung the alarm.</div>`;
  } else if (tab === "net") {
    el.innerHTML = `<div id="netLive"></div>
      <h4 class="muted" style="margin:14px 0 4px;font-size:12px;font-weight:600">Wrong-way alert by network, this session</h4>
      <table class="m"><tr><th>Network (simulated)</th><th style="text-align:right">Event → console</th><th style="text-align:right">Car travelled at alert</th></tr>
      ${session.length ? session.map(s => `<tr><td>${esc(s.profile)}</td><td class="n">${fmtDur(s.total)}</td><td class="n">${s.travelled!=null?s.travelled.toFixed(1)+" m":"--"}</td></tr>`).join("") : `<tr><td colspan="3" class="muted">Play S2 on 5G, Batch Wi-Fi and 4G (step 2) to fill this table.</td></tr>`}</table>
      <p class="note" style="margin-top:8px">Be honest on stage: 5G vs 4G differs by fractions of a second on a small event. The 5G case is consistent low latency, evidence-grade frames on demand, and slicing for peak hours. Batch Wi-Fi is where the gap is dramatic. Profiles are simulated and live in <span class="mono">config/network_profiles.json</span>; replace them with U Mobile figures.</p>`;
    renderNetLive();
  } else if (tab === "metrics") {
    const m = B.metrics;
    if (!m) { el.innerHTML = `<div class="muted">Metrics are being computed from 50 noisy normal runs and 20 incident runs (about a minute on first start)…</div>`; return; }
    const fa = m.false_alarms, maxFa = Math.max(1, fa.naive_rule);
    const ops = [...alerts.values()].filter(a => a.operator_s != null).map(a => a.operator_s);
    el.innerHTML = `
      <div class="big3">
        <div class="box"><div class="k">False alarms, ${fa.runs} noisy normal runs</div><div class="v"><span class="ok">${fa.clearlane}</span> <span class="muted" style="font-size:13px">vs ${fa.naive_rule} naive</span></div></div>
        <div class="box"><div class="k">Caught: blocked lane / wrong-way</div><div class="v">${m.recall.obstruction.caught}/${m.recall.obstruction.of} · ${m.recall.wrong_way.caught}/${m.recall.wrong_way.of}</div></div>
        <div class="box"><div class="k">Median event → alert (5G)</div><div class="v">${fmtDur(m.latency_s.wrong_way?.median)} <span class="muted" style="font-size:12px">wrong-way</span><br>${fmtDur(m.latency_s.obstruction?.median)} <span class="muted" style="font-size:12px">blocked lane</span></div></div>
      </div>
      <div class="bars">
        <div class="bar"><span class="lbl">Naive rule (&lt;10 km/h, 5 s)</span><span class="track"><span class="fill" style="display:block;width:${fa.naive_rule/maxFa*100}%;background:var(--naive)"></span></span><span class="num">${fa.naive_rule}</span></div>
        <div class="bar"><span class="lbl">ClearLane</span><span class="track"><span class="fill" style="display:block;width:${Math.max(0.6, fa.clearlane/maxFa*100)}%;background:var(--ok)"></span></span><span class="num">${fa.clearlane}</span></div>
      </div>
      <table class="m"><tr><th>Scenario</th><th>Expected</th><th>Got</th><th style="text-align:right">Naive rule</th></tr>
      ${Object.entries(m.named_scenarios).map(([k,v]) => `<tr><td>${k} ${esc((B.scenarios.find(s=>s.id===k)||{}).name||"")}</td><td>${v.expect}</td><td class="${v.ok?"ok":"bad"}">${v.got} ${v.ok?"✓":"✗"}</td><td class="n">${v.naive_alerts}</td></tr>`).join("")}</table>
      <p class="note">Precision ${m.precision ?? "--"} over all alerts in the evaluation. Operator decision times this session: ${ops.length ? ops.map(s=>s.toFixed(1)+" s").join(", ") : "none yet"}. Operator clarity (mentor test, 1 to 5): record it at Wednesday's mentor rounds.</p>
      <p class="note">Model: Isolation Forest, ${esc(m.model)}. Generated ${esc(m.generated)} by <span class="mono">python -m clearlane.evaluate</span>.</p>`;
  }
}
function renderNetLive(){
  const el = $("netLive"); if (!el || !net) { if (el) el.innerHTML = `<div class="muted">Start a replay to see live network numbers.</div>`; return; }
  const ratio = net.bytes_up ? net.hd_equiv_bytes / net.bytes_up : 0;
  el.innerHTML = `<div class="big3">
    <div class="box"><div class="k">${esc(net.label)}</div><div class="v">${net.mode === "batch" ? `batch` : `${net.avg_latency_ms ?? "--"} ms`}</div><div class="k">${net.mode === "batch" ? `next upload in ${net.next_upload_in_s?.toFixed(0)} s` : "avg sensor → edge"}</div></div>
    <div class="box"><div class="k">Uplink used: events + snapshots</div><div class="v">${fmtBytes(net.bytes_up)}</div><div class="k">vs ${fmtBytes(net.hd_equiv_bytes)} for continuous HD video${ratio ? ` (${ratio.toFixed(0)}× less)` : ""}</div></div>
    <div class="box"><div class="k">Marshal phone round trip</div><div class="v">${net.marshal_rtt_ms != null ? net.marshal_rtt_ms + " ms" : "--"}</div><div class="k">${net.marshal_rtt_ms != null ? "measured, live" : "open /marshal on a phone"}</div></div>
  </div>`;
}

// ------------------------------------------------------------------ misc
function toast(t, sticky){ const el = $("toast"); clearTimeout(el._t); if (!t) { el.style.display = "none"; return; }
  el.textContent = t; el.style.display = "block"; if (!sticky) el._t = setTimeout(() => el.style.display = "none", 2500); }
function ensureAudio(){ try { audio = audio || new (window.AudioContext || window.webkitAudioContext)(); } catch (e) {} }
function beep(urg){
  if (!audio) return;
  const o = audio.createOscillator(), gn = audio.createGain();
  o.frequency.value = urg === "CRITICAL" ? 880 : 660; gn.gain.value = 0.06;
  o.connect(gn); gn.connect(audio.destination); o.start(); o.stop(audio.currentTime + (urg === "CRITICAL" ? 0.35 : 0.2));
}
window.addEventListener("resize", () => { cur && updateKpis(); });
})();

// Opening "Technical details (for judges)" also reveals the technical notes in the timeline.
(() => {
  const tc = document.getElementById("techCard");
  if (tc) tc.addEventListener("toggle", () => document.body.classList.toggle("showtech", tc.open));
})();

// The big "▶ Play full demo" button inside the status bar starts the same demo as the one in the step bar.
document.getElementById("nowCue").addEventListener("click", (e) => {
  if (!e.target.closest(".nowplay")) return;
  const b = document.querySelector('#chips [data-act="play"]'); if (b) b.click();
});
