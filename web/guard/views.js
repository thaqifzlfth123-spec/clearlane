// views.js — entry point (loaded as a module by index.html).
// Reads state and draws. Handles the join/duty overlay, tabs, the live tick,
// and wires socket messages into the store.

import { makeSocket } from "./socket.js";
import { state, fmt, setLive, markMessage, tickAge, onDispatch, onEscalation, onPriority, onState, onAutoStatus,
         ack, cleared, siteConfirm, siteReject, goOnDuty, alertOpen,
         logReceived, logOnWay, logCleared, logNothing } from "./store.js";

const $ = (id) => document.getElementById(id);
const esc_ = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));

// -------------------------------------------------------------- join / duty overlay
const embed = location.search.includes("embed");
const SID = (new URLSearchParams(location.search).get("s") || "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();

function showJoin() {
  const o = $("overlay");
  o.classList.remove("hidden");
  $("overlayInner").innerHTML = `<div class="join">
    <div class="lbl">Enter the demo code shown at the top of the operator console</div>
    <input id="code" maxlength="12" autocapitalize="characters" autocomplete="off">
    <button class="b" id="go">Join</button></div>`;
  $("go").onclick = () => { const v = $("code").value.trim(); if (v) location.search = "?s=" + encodeURIComponent(v); };
}

function showDuty() {
  const o = $("overlay");
  o.classList.remove("hidden");
  $("overlayInner").innerHTML = `<div class="idle">
    <div class="ring"><svg viewBox="0 0 24 24"><path d="M12 3l7 3v5c0 4.5-3 8.2-7 10-4-1.8-7-5.5-7-10V6z"/></svg></div>
    <div class="h1">Off duty</div>
    <div>Go on duty so alerts can buzz and sound.</div>
    <button class="b" id="duty" style="margin-top:22px">Go on duty</button></div>`;
  $("duty").onclick = () => { goOnDuty(); o.classList.add("hidden"); render(); };
}

function hideOverlay() { $("overlay").classList.add("hidden"); }

// -------------------------------------------------------------- tabs
function setTab(name) {
  document.querySelectorAll(".tabs button").forEach((b) => b.classList.toggle("on", b.dataset.tab === name));
  ["live", "alerts", "log"].forEach((t) => ($("tab-" + t).hidden = t !== name));
}
document.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => setTab(b.dataset.tab)));

// -------------------------------------------------------------- sparkline
const sp = $("spark"), ctx = sp.getContext("2d");
function spark() {
  const w = (sp.width = sp.clientWidth * 2), h = (sp.height = sp.clientHeight * 2);
  ctx.clearRect(0, 0, w, h);
  const data = state.speeds;
  if (data.length < 2) return;
  ctx.lineWidth = 3;
  const laneBlocked = state.live && state.live.lane === "blocked";
  ctx.strokeStyle = laneBlocked ? "#dc2626" : "#111114";
  ctx.beginPath();
  const max = 45;
  data.forEach((v, i) => {
    const x = (i / (data.length - 1)) * w, y = h - (v / max) * h;
    i ? ctx.lineTo(x, y) : ctx.moveTo(x, y);
  });
  ctx.stroke();
}

// -------------------------------------------------------------- LIVE tab
function renderLive() {
  const m = state.live;
  const hero = $("hero");
  // hero colour by lane status
  const lane = m ? m.lane : "idle";
  hero.className = "hero " + (lane === "clear" ? "clear" : lane === "blocked" ? "blocked" : lane === "unverified" ? "unverified" : "idle");

  const label = lane === "clear" ? "Clear" : lane === "blocked" ? "Blocked" : lane === "unverified" ? "Checking" : "Waiting for camera";
  $("heroV").textContent = label;
  $("heroS").textContent = lane === "clear" ? "Nothing needs you right now."
    : lane === "blocked" ? "A car has stopped in the lane. Control room is checking."
    : lane === "unverified" ? "Something may be in the lane — control room is checking."
    : "Connecting to the lane camera…";

  // camera image
  if (m && m.camera_still) $("camImg").src = m.camera_still;

  // freshness / connection badge
  const fresh = $("fresh");
  const dot = $("connDot");
  const idle = lane === "idle";
  const msgAgeS = state.lastMsgAt ? (performance.now() - state.lastMsgAt) / 1000 : null;
  if (msgAgeS == null) {
    fresh.textContent = "Waiting"; dot.className = "dot"; dot.style.background = "";
  } else if (msgAgeS > 5) {
    fresh.textContent = "Connection lost"; fresh.style.color = "var(--amber)"; dot.className = "dot"; dot.style.background = "var(--amber)";
  } else if (idle) {
    fresh.textContent = "Connected"; fresh.style.color = ""; dot.className = "dot live"; dot.style.background = "";
  } else {
    fresh.textContent = `Live · ${state.ageS != null ? state.ageS.toFixed(1) : "0.0"} s ago`; fresh.style.color = ""; dot.className = "dot live"; dot.style.background = "";
  }

  // tiles
  const stopS = m && m.stopped_s != null ? m.stopped_s : 0;
  const blocked = lane === "blocked";
  $("vStop").textContent = blocked ? `${Math.round(stopS)} s` : "None";
  $("tStop").classList.toggle("warn", blocked);

  const sig = m && m.signal ? (m.signal.charAt(0).toUpperCase() + m.signal.slice(1)) : "—";
  $("vSig").textContent = sig;

  const kmh = m && m.approach_kmh != null ? Math.round(m.approach_kmh) : null;
  $("vSpeed").innerHTML = kmh != null ? `${kmh} <small>km/h</small>` : `— <small>km/h</small>`;

  const amb = m && m.ambulance;
  const eta = amb && amb.eta_s != null ? amb.eta_s : null;
  $("vAmb").textContent = eta != null ? fmt(eta) : "None due";
  $("tAmb").classList.toggle("warn", eta != null);

  spark();
  renderAutoCard();
}

// -------------------------------------------------------------- auto-response card
function renderAutoCard() {
  const el = $("autoCard");
  const s = state.autoStatus;
  if (!s || !Array.isArray(s.steps) || !s.steps.length) { el.hidden = true; return; }
  const done = s.steps.filter((st) => st.status === "done").length;
  const total = s.steps.length;
  el.hidden = false;
  el.innerHTML = `<div class="ac-h">Automatic response in progress: ${done} of ${total} steps done</div>` +
    s.steps.map((st) => `<div class="ac-s ${st.status === "done" ? "ok" : ""}">`
      + `<span class="ac-d">${st.status === "done" ? "✓" : "○"}</span>`
      + `<span>${esc_(st.label)}</span></div>`).join("");
}

// -------------------------------------------------------------- ALERT sheet
function showPlate(vehicle) {
  const box = $("plateBox"), txt = $("plateTxt");
  if (vehicle && vehicle.plate) {
    txt.textContent = vehicle.plate;
    box.style.display = "";
  } else {
    txt.textContent = "Plate not read";
    box.style.display = vehicle ? "" : "none";
  }
}
// Live ambulance countdown for the alert sheet. The priority message only carries the ETA at the
// moment the alert became urgent, so follow the live ambulance (same unit) when we have it, and
// otherwise count down locally from when we first saw it.
function sheetEta(p) {
  if (!p) return undefined;
  const amb = state.live && state.live.ambulance;
  if (amb && (!p.unit || amb.id === p.unit) && amb.status !== "arrived") return amb.eta_s;   // null = held in traffic
  if (p.eta_s == null) return null;
  if (p._seenAt == null) p._seenAt = performance.now();
  return Math.max(0, p.eta_s - (performance.now() - p._seenAt) / 1000);
}
function paintEta(p) {
  const etaBox = $("etaBox"), eta = sheetEta(p);
  if (eta === undefined) { etaBox.style.display = "none"; return; }
  $("etaLabel").textContent = eta != null ? "Ambulance arriving in" : "Ambulance";
  $("eta").textContent = eta != null ? fmt(eta) : "Held in traffic";
  etaBox.style.display = "";
}

function renderAlert(send) {
  const sheet = $("sheet");
  const esc = state.esc;
  const cur = state.current;

  // escalation = amber sheet
  if (esc && (!cur || cur.state === "cleared")) {
    sheet.classList.add("open", "amber");
    $("sheetK").textContent = `Please check on site · ${esc.id}`;
    $("sheetTitle").textContent = esc_(esc.title);
    $("sheetLoc").textContent = esc_(esc.location);
    paintEta(esc.priority);
    if (esc.snapshot) $("snapImg").src = esc.snapshot;
    showPlate(esc.vehicle);
    $("sheetDo").textContent = "Look at the lane and confirm whether a vehicle is really blocking it.";
    $("sheetWhy").textContent = `The operator has not answered in ${esc.after_s} s. Your check decides.`;
    $("actions").innerHTML =
      `<button class="btn ok" id="sc">Confirmed on site</button>
       <button class="btn ghost" id="sr">Nothing there</button>`;
    $("sc").onclick = () => { siteConfirm(send); };
    $("sr").onclick = () => { siteReject(send); sheet.classList.remove("open"); render(send); };
    $("badge").style.display = "block";
    return;
  }

  // dispatch sheet
  if (cur && cur.state !== "cleared") {
    sheet.classList.add("open");
    sheet.classList.toggle("amber", false);
    $("sheetK").textContent = `Confirmed by control room · ${cur.id}`;
    $("sheetTitle").textContent = esc_(cur.title);
    $("sheetLoc").textContent = esc_(cur.location);
    paintEta(cur.priority);
    if (cur.snapshot) $("snapImg").src = cur.snapshot;
    showPlate(cur.vehicle);
    $("sheetDo").textContent = cur.car_left ? "The car has driven away. Check the lane is empty, then tap “Lane is clear”."
                                            : esc_(cur.instruction);
    $("sheetWhy").textContent = esc_(cur.brief);
    const acked = cur.state === "acknowledged";
    $("actions").innerHTML =
      `<button class="btn main" id="ack" ${acked ? "disabled" : ""}>${acked ? "On my way" : "I'm on my way"}</button>
       <button class="btn ok ${cur.car_left ? "pulse" : ""}" id="clr" ${acked ? "" : "disabled"}>Lane is clear</button>`;
    $("ack").onclick = () => { ack(send); render(send); };
    $("clr").onclick = () => { cleared(send); render(send); };
    $("badge").style.display = "block";
    return;
  }

  // nothing open
  sheet.classList.remove("open");
  $("plateBox").style.display = "none";
  $("badge").style.display = alertOpen() ? "block" : "none";
  $("alertsList").innerHTML = `<div class="list"><div class="empty">No open alerts. You'll feel a buzz if anything comes in.</div></div>`;
}

// -------------------------------------------------------------- LOG tab
function renderLog() {
  const el = $("log");
  if (!state.log.length) {
    el.innerHTML = `<div class="empty">Nothing yet today.</div>`;
    return;
  }
  el.innerHTML = state.log.map((it) =>
    `<div class="item"><div class="ic ${it.cls}">${it.icon}</div><div><b>${esc_(it.title)}</b><span>${esc_(it.sub)}</span></div><time>${esc_(it.ts)}</time></div>`
  ).join("");
}

// -------------------------------------------------------------- master render
function render(send) {
  renderLive();
  renderAlert(send || noopSend);
  renderLog();
}
function noopSend() {}

// expose renderAck/renderClear names as required
export { render as renderLiveView };
const renderAlertView = render;

// -------------------------------------------------------------- live tick (1 s)
setInterval(() => {
  tickAge();
  // ambulance countdown: decrement eta_s locally each second for display
  if (state.live && state.live.ambulance && state.live.ambulance.eta_s != null) {
    state.live.ambulance.eta_s = Math.max(0, state.live.ambulance.eta_s - 1);
  }
  renderLive();
  // keep the alert sheet's ambulance countdown running (only the number, so buttons are not redrawn)
  if ($("sheet").classList.contains("open")) {
    const p = state.esc && (!state.current || state.current.state === "cleared") ? state.esc.priority
            : state.current && state.current.state !== "cleared" ? state.current.priority : null;
    if (p) paintEta(p);
  }
}, 1000);

// -------------------------------------------------------------- boot
if (!SID) {
  showJoin();
} else {
  state.sid = SID;
  if (embed) {
    state.onDuty = true;
    goOnDuty();
    hideOverlay();
  } else {
    showDuty();
  }

  const sock = makeSocket(SID, {
    onOpen: () => { $("fresh").textContent = "Live · 0.0 s ago"; },
    onClose: () => { /* renderLive shows "Connection lost" after 5 s */ },
    onMessage: (m, send) => {
      try {
        markMessage();
        if (m.type === "pong") return;
        if (m.type === "guard_live") { setLive(m); renderLive(); }
        else if (m.type === "dispatch") {
          // if a new escalation referred to the same alert, clear it (like marshal.html)
          if (state.esc && state.esc.id === m.dispatch.alert_id) state.esc = null;
          onDispatch(m.dispatch, send);
          render(send);
        }
        else if (m.type === "escalation") { onEscalation(m.alert); render(send); }
        else if (m.type === "priority") { onPriority(m.alert_id, m.priority); render(send); }
        else if (m.type === "state") { onState(m.dispatches); render(send); }
        else if (m.type === "auto_status") { onAutoStatus(m); renderLive(); }
        // Unknown message types are ignored.
      } catch (e) {
        // One bad message must never blank the screen.
        console.error("Guard message error (ignored):", e);
      }
    },
  });

  // initial paint
  render(sock.send);
}
