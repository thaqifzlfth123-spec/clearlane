// store.js — the only place state changes. A single state object plus small update functions.
// views.js reads state and draws; nothing else mutates it.

const nowClock = () => new Date().toTimeString().slice(0, 5);
const fmt = (s) => `${Math.floor(s / 60)}:${String(Math.max(0, Math.floor(s % 60))).padStart(2, "0")}`;
export { fmt };

export const state = {
  sid: null,
  onDuty: false,
  audio: null,
  live: null,            // latest guard_live message
  lastLiveAt: 0,         // performance.now() of last guard_live
  ageS: null,            // seconds since last live message
  lastMsgAt: 0,          // performance.now() of last message of ANY type from server
  speeds: [],            // last 30 approach_kmh
  // dispatch / escalation (copy of marshal.html logic)
  current: null,         // current dispatch object
  esc: null,             // escalation alert
  autoStatus: null,      // latest auto_status message {alert_id, steps:[{label,status}]}
  log: [],               // {icon,cls,title,sub,ts}
};

// ---- log helpers (state mutation only; views reads state.log) ----
function pushLog(icon, cls, title, sub) {
  state.log.unshift({ icon, cls, title, sub, ts: nowClock() });
}

export function logShift() {
  pushLog("✓", "g", "Shift started", "On duty at Main entrance");
}

export function logReceived(d) {
  pushLog("!", "r", "Alert received", d?.title || "Car blocking the emergency lane");
}

export function logOnWay() {
  pushLog("→", "a", "On my way", "You acknowledged the alert");
}

export function logCleared(tookS) {
  pushLog("✓", "g", "Lane cleared", `${fmt(tookS)} after alert`);
}

export function logNothing() {
  pushLog("–", "a", "Nothing found", "No problem on site");
}

// ---- live ----
export function setLive(msg) {
  state.live = msg;
  state.lastLiveAt = performance.now();
  if (msg.approach_kmh != null) {
    state.speeds.push(msg.approach_kmh);
    if (state.speeds.length > 30) state.speeds.shift();
  }
}

// Called on EVERY message from the server (including pong), so the
// "Connection lost" badge resets on any traffic, not just guard_live.
export function markMessage() {
  state.lastMsgAt = performance.now();
}

export function tickAge() {
  if (state.lastLiveAt) {
    state.ageS = (performance.now() - state.lastLiveAt) / 1000;
  }
}

// ---- dispatch / escalation: copied from marshal.html ----
export function onDispatch(d, send) {
  const isNew = !state.current || state.current.id !== d.id;
  if (isNew && d.state === "sent") {
    send({ type: "received", dispatch_id: d.id });
    state.audio && buzz();
    logReceived(d);
  }
  // The server's copy of a dispatch may not carry the ambulance priority that arrived later in its own
  // "priority" message; keep it, or the "Ambulance arriving in" countdown disappears after "I'm on my way".
  if (!d.priority && state.current && state.current.id === d.id && state.current.priority) d.priority = state.current.priority;
  state.current = d;
}

export function onEscalation(alert) {
  state.esc = alert;
  state.audio && buzz();
}

export function onPriority(alertId, priority) {
  if (state.current && state.current.alert_id === alertId) {
    state.current.priority = priority;
  }
}

export function onAutoStatus(msg) {
  if (msg && msg.alert_id && Array.isArray(msg.steps)) {
    state.autoStatus = msg;
  }
}

export function onState(dispatches) {
  const open = (dispatches || []).filter((d) => d.state !== "cleared").pop();
  state.current = open || null;
  state.esc = null;
  state.autoStatus = null;
}

// ---- alert actions ----
export function ack(send) {
  if (state.current) {
    send({ type: "ack", dispatch_id: state.current.id });
    logOnWay();
  }
}

export function cleared(send) {
  if (state.current) {
    const sentWall = state.current.sent_wall;
    send({ type: "cleared", dispatch_id: state.current.id });
    const tookS = sentWall ? Math.round((Date.now() - sentWall * 1000) / 1000) : 0;
    logCleared(tookS);
  }
}

export function siteConfirm(send) {
  if (state.esc) send({ type: "site_confirm", id: state.esc.id });
}

export function siteReject(send) {
  if (state.esc) {
    send({ type: "site_reject", id: state.esc.id });
    state.esc = null;
    logNothing();
  }
}

// ---- alert-open flag for the Alerts badge ----
export function alertOpen() {
  if (state.esc) return true;
  if (state.current && state.current.state !== "cleared") return true;
  return false;
}

// ---- buzz / beep (copied from marshal.html) ----
function buzz() {
  try { navigator.vibrate && navigator.vibrate([300, 120, 300, 120, 500]); } catch (e) {}
  alarm();
  document.body.classList.add("flash");
  setTimeout(() => document.body.classList.remove("flash"), 2100);
}

function alarm() {
  if (!state.audio) return;
  [0, 0.25, 0.5].forEach((t) => {
    const o = state.audio.createOscillator(), g = state.audio.createGain();
    o.frequency.value = 988; g.gain.value = 0.12;
    o.connect(g); g.connect(state.audio.destination);
    o.start(state.audio.currentTime + t); o.stop(state.audio.currentTime + t + 0.16);
  });
}

export function enableAudio() {
  try { state.audio = new (window.AudioContext || window.webkitAudioContext)(); } catch (e) {}
}

export function goOnDuty() {
  enableAudio();
  state.onDuty = true;
  logShift();
}
