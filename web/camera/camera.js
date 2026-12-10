/* ClearLane live camera: on-device COCO-SSD detection, alerts over WebSocket. */
(() => {
const $ = (id) => document.getElementById(id);
const SID = (new URLSearchParams(location.search).get("s") || "").replace(/[^A-Za-z0-9]/g, "").toUpperCase();
const video = $("video"), overlay = $("overlay"), ox = overlay.getContext("2d");
const KEEP = ["car", "truck", "bus", "motorcycle"];
const SCORE_THR = 0.5;
const DETECT_MS = 400;
const STILL_FRAC = 0.03;     // < 3% frame width => "still"
const ALERT_S = 6;
const COOLDOWN_S = 5;

let model = null, stream = null, ws = null;
let laneBox = null, corners = [];
let prevDets = [], matched = [];
let occupied = false, stoppedS = 0, alertSent = false, emptySince = null;
let fps = 0, detCount = 0, detT0 = performance.now();
let rttMs = null;

// ---- lane box from localStorage ----
try { const s = localStorage.getItem("cl-lanebox-" + SID); if (s) laneBox = JSON.parse(s); } catch (e) {}

function saveLane() { try { localStorage.setItem("cl-lanebox-" + SID, JSON.stringify(laneBox)); } catch (e) {} }

// ---- overlay sizing ----
function fitOverlay() {
  const r = video.getBoundingClientRect();
  overlay.width = r.width; overlay.height = r.height;
}
video.addEventListener("loadedmetadata", fitOverlay);
addEventListener("resize", fitOverlay);

// ---- tap two corners ----
overlay.addEventListener("click", (e) => {
  const r = overlay.getBoundingClientRect();
  const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
  corners.push([x, y]);
  if (corners.length === 2) {
    laneBox = { x0: Math.min(corners[0][0], corners[1][0]), y0: Math.min(corners[0][1], corners[1][1]),
                x1: Math.max(corners[0][0], corners[1][0]), y1: Math.max(corners[0][1], corners[1][1]) };
    corners = []; saveLane();
    setStatus("Lane box set. Watching…");
  } else {
    setStatus("Tap the opposite corner.");
  }
});

function drawLane() {
  if (!laneBox) return;
  const w = overlay.width, h = overlay.height;
  ox.strokeStyle = "#ffd60a"; ox.lineWidth = 2; ox.setLineDash([6, 4]);
  ox.strokeRect(laneBox.x0 * w, laneBox.y0 * h, (laneBox.x1 - laneBox.x0) * w, (laneBox.y1 - laneBox.y0) * h);
  ox.setLineDash([]);
}

function inLane(cx, cy) {
  if (!laneBox) return false;
  return cx >= laneBox.x0 && cx <= laneBox.x1 && cy >= laneBox.y0 && cy <= laneBox.y1;
}

// ---- sources ----
$("btnPhone").onclick = async () => {
  try { stream = await navigator.mediaDevices.getUserMedia({ video: { facingMode: "environment" } }); video.srcObject = stream; await video.play(); fitOverlay(); }
  catch (e) { setStatus("Camera denied: " + e.message); }
};
$("btnClip").onclick = async () => {
  if (stream) { stream.getTracks().forEach(t => t.stop()); stream = null; }
  video.srcObject = null; video.src = "/static/real/detrac-junction.mp4"; video.muted = true; video.loop = true; video.playsInline = true;
  try { await video.play(); } catch (e) {}
  fitOverlay();
};

// ---- WebSocket ----
function connect() {
  if (!SID) return;
  ws = new WebSocket(`${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/ws?role=camera&s=${SID}`);
  ws.onmessage = (e) => {
    const m = JSON.parse(e.data);
    if (m.type === "live_ack") { rttMs = Math.round(performance.now() - m.t0); $("rtt").textContent = `Round trip ${rttMs} ms (measured)`; }
  };
  ws.onclose = () => { setTimeout(connect, 1500); };
}
const send = (m) => ws && ws.readyState === 1 && ws.send(JSON.stringify(m));
connect();

// ---- status ----
function setStatus(s) { $("status").textContent = s; }

// ---- detection loop ----
async function init() {
  setStatus("Loading AI model…");
  try { model = await cocoSsd.detect({ base: "lite_mobilenet_v2" }); }
  catch (e) { model = await cocoSsd.load({ base: "lite_mobilenet_v2" }); }
  setStatus(laneBox ? "Watching the lane…" : "Tap two corners on the video to set the lane box.");
  setInterval(detect, DETECT_MS);
  setInterval(statusTick, 1000);
}

async function detect() {
  if (!model || !video.videoWidth) return;
  fitOverlay();
  const preds = await model.detect(video);
  detCount++; const dt = performance.now() - detT0;
  if (dt > 0) fps = Math.round((detCount / dt) * 1000);
  const fw = video.videoWidth;
  const thres = STILL_FRAC * fw;

  const dets = preds.filter(p => KEEP.includes(p.class) && p.score >= SCORE_THR)
    .map(p => { const c = [p.bbox[0] + p.bbox[2] / 2, p.bbox[1] + p.bbox[3] / 2]; return { class: p.class, score: p.score, cx: c[0] / fw, cy: c[1] / video.videoHeight, raw: p }; })
    .filter(d => inLane(d.cx, d.cy));

  // match to previous pass by nearest centre
  const used = new Set();
  const next = [];
  for (const d of dets) {
    let best = null, bd = 1e9;
    for (let i = 0; i < prevDets.length; i++) {
      if (used.has(i)) continue;
      const dd = Math.hypot(d.cx - prevDets[i].cx, d.cy - prevDets[i].cy);
      if (dd < bd) { bd = dd; best = i; }
    }
    if (best != null) { used.add(best); d.still = bd < thres / fw; }
    else d.still = false;
    next.push(d);
  }
  prevDets = next; matched = next;

  // count stopped seconds
  const anyStill = next.some(d => d.still);
  if (next.length > 0 && anyStill) {
    if (!occupied) { occupied = true; stoppedS = 0; }
    stoppedS += DETECT_MS / 1000;
  } else if (next.length === 0) {
    if (occupied) { emptySince = performance.now(); }
    occupied = false; stoppedS = 0; alertSent = false;
  } else {
    // occupied but moving resets the still timer (but not occupancy)
    stoppedS = 0;
  }

  // cooldown: allow new alert after 5 s empty
  if (emptySince != null && performance.now() - emptySince >= COOLDOWN_S * 1000) {
    alertSent = false; emptySince = null;
  }

  // fire alert
  if (occupied && stoppedS >= ALERT_S && !alertSent) {
    alertSent = true;
    const d = next.find(x => x.still) || next[0];
    const snap = snapshot(d);
    const plate = ($("plateInput").value || "").trim();
    send({ type: "live_alert", label: d.class, score: Math.round(d.score * 100) / 100, stopped_s: Math.round(stoppedS * 10) / 10, snapshot: snap, plate, t0: performance.now() });
    setStatus(`Alert sent: ${d.class} stopped ${Math.round(stoppedS)} s`);
  }

  drawOverlay(next);
}

function snapshot(d) {
  const tmp = document.createElement("canvas");
  const vw = video.videoWidth || 640, vh = video.videoHeight || 480;
  const scale = 640 / vw;
  tmp.width = 640; tmp.height = Math.round(vh * scale);
  const tg = tmp.getContext("2d");
  tg.drawImage(video, 0, 0, tmp.width, tmp.height);
  if (laneBox) {
    tg.strokeStyle = "#ff453a"; tg.lineWidth = 3;
    tg.strokeRect(laneBox.x0 * tmp.width, laneBox.y0 * tmp.height, (laneBox.x1 - laneBox.x0) * tmp.width, (laneBox.y1 - laneBox.y0) * tmp.height);
  }
  return tmp.toDataURL("image/jpeg", 0.7);
}

function drawOverlay(dets) {
  ox.clearRect(0, 0, overlay.width, overlay.height);
  drawLane();
  const w = overlay.width, h = overlay.height;
  for (const d of dets) {
    const bb = d.raw.bbox;
    const x = bb[0] / video.videoWidth * w, y = bb[1] / video.videoHeight * h;
    const bw = bb[2] / video.videoWidth * w, bh = bb[3] / video.videoHeight * h;
    ox.strokeStyle = d.still ? "#ff453a" : "#30d158"; ox.lineWidth = 2;
    ox.strokeRect(x, y, bw, bh);
    ox.fillStyle = d.still ? "#ff453a" : "#30d158"; ox.font = "600 11px sans-serif";
    ox.fillText(`${d.class} ${Math.round(d.score * 100)}%${d.still ? " · still" : ""}`, x, y - 4);
  }
}

function statusTick() {
  $("fps").textContent = `FPS ${fps}`;
  if (alertSent) setStatus(`Alert sent · vehicle stopped ${Math.round(stoppedS)} s`);
  else if (occupied) setStatus(`Vehicle stopped ${Math.round(stoppedS)} s`);
  else setStatus(laneBox ? "Lane clear" : "Tap two corners on the video to set the lane box.");
  if (SID) send({ type: "live_status", occupied, stopped_s: Math.round(stoppedS * 10) / 10, fps });
}

init();
})();
