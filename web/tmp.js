/* ClearLane · Road works plan (JKR TMP). Shows how ClearLane fits a JKR Traffic Management Plan
   (ATJ 2C/85 Pindaan 2017) and turns the current demo run into a work zone record (section 9.2.4). */
(() => {
const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({"&":"&amp;","<":"&lt;",">":"&gt;","\"":"&quot;"}[c]));
const Q = new URLSearchParams(location.search);
const SID = (Q.get("s") || "MAIN").replace(/[^A-Za-z0-9]/g, "").slice(0, 12).toUpperCase() || "MAIN";

// ------------------------------------------------------------------ theme (same keys as the console)
const THEMES = [["dark","Dark"],["light","Light"],["mono","B&W"]];
function setTheme(t){
  t = THEMES.some(x => x[0] === t) ? t : "dark";
  document.documentElement.dataset.theme = t;
  try { localStorage.setItem("cl-theme", t); } catch (e) {}
  document.querySelectorAll("#themeSeg button").forEach(b => b.classList.toggle("on", b.dataset.t === t));
}
$("themeSeg").innerHTML = THEMES.map(([k,l]) => `<button data-t="${k}" title="${l} theme">${l}</button>`).join("");
$("themeSeg").onclick = (e) => { const b = e.target.closest("[data-t]"); if (b) setTheme(b.dataset.t); };
setTheme(Q.get("theme") || localStorage.getItem("cl-theme") || "dark");
$("backBtn").href = $("demoLink").href = `/?s=${SID}`;
$("csvBtn").href = `/api/tmp?s=${SID}&format=csv`;
$("printBtn").onclick = () => window.print();

// ------------------------------------------------------------------ plan
function renderPlan(plan){
  const p = plan.project;
  $("fit").innerHTML = `<tr><th>What the TMP asks for</th><th>What ClearLane does</th></tr>` +
    plan.fit.map(f => `<tr><td>${esc(f.tmp)}</td><td>${esc(f.clearlane)}</td></tr>`).join("");
  $("roadClass").textContent = `${p.road_class} · ${p.existing_speed_kmh} → ${p.work_zone_speed_kmh} km/h in the work zone`;
  $("zones").innerHTML = plan.zones.map((z, i) =>
    `<div class="tmp-zone z-${z.key}"><b>${i + 1}. ${esc(z.name)}</b><span class="len">${z.length_m != null ? z.length_m + " m" : "as needed"}</span><p>${esc(z.what)}</p></div>`).join("");
  $("speedRule").textContent = `${p.speed_rule} ${p.tmo}.`;
  $("inspect").textContent = p.inspection;
  $("check").innerHTML = plan.checklist.map((c, i) =>
    `<label><input type="checkbox" id="ck${i}"> ${esc(c)}</label>`).join("") +
    `<label class="tmp-sign">Checked by (TMO): <input type="text" placeholder="name"> Time: <input type="text" placeholder="hh:mm"></label>`;
  $("honest").innerHTML = `<b>Honest note:</b> ${esc(plan._note)} Source: ${esc(plan.source)}. The demo traffic is simulated.`;
  drawZones(plan);
}

// Work zone diagram: traffic drives left to right, the top lane is closed for the works.
function drawZones(plan){
  const W = 1000, x0 = 20, usable = 960, workDraw = 140;   // the work area has no fixed length: draw it 140 m long
  const len = plan.zones.map(z => z.length_m ?? workDraw), total = len.reduce((a, b) => a + b, 0), k = usable / total;
  const xs = [x0]; len.forEach(l => xs.push(xs[xs.length - 1] + l * k));
  const top = 70, mid = 112, bot = 154;
  const s = [];
  s.push(`<rect class="road" x="${x0}" y="${top}" width="${usable}" height="${bot - top}" rx="4"/>`);
  s.push(`<line class="lanemark" x1="${x0}" y1="${mid}" x2="${x0 + usable}" y2="${mid}"/>`);
  s.push(`<text class="arrowtx" x="${x0 + 8}" y="${bot - 12}">traffic →</text>`);
  // work area (closed lane)
  s.push(`<rect class="workarea" x="${xs[3]}" y="${top + 3}" width="${xs[4] - xs[3]}" height="${mid - top - 6}"/>`);
  s.push(`<text class="worktx" x="${(xs[3] + xs[4]) / 2}" y="${(top + mid) / 2 + 4}" text-anchor="middle">WORKS</text>`);
  // cones: 5 m on the taper, 15 m along buffer + work area (ATJ 2C/85 Table 5.3)
  for (let m = 0; m <= len[1]; m += 5) { const f = m / len[1]; s.push(`<circle class="cone" cx="${xs[1] + m * k}" cy="${top + 3 + f * (mid - top - 3)}" r="3"/>`); }
  for (let m = 15; m <= len[2] + len[3]; m += 15) s.push(`<circle class="cone" cx="${xs[2] + m * k}" cy="${mid}" r="3"/>`);
  // termination taper back to normal
  s.push(`<line class="taperline" x1="${xs[4]}" y1="${mid}" x2="${xs[5]}" y2="${top + 3}"/>`);
  // advance warning signs
  [["AWAS", 0.15], ["ORANG BEKERJA", 0.45], [`${plan.project.work_zone_speed_kmh}`, 0.8]].forEach(([t, f], i) => {
    const x = xs[0] + f * (xs[1] - xs[0]);
    s.push(`<line class="post" x1="${x}" y1="${top - 4}" x2="${x}" y2="${top - 24}"/>`);
    s.push(i === 2 ? `<circle class="speedsign" cx="${x}" cy="${top - 36}" r="13"/><text class="signtx" x="${x}" y="${top - 32}" text-anchor="middle">${t}</text>`
                   : `<polygon class="warnsign" points="${x},${top - 52} ${x + 13},${top - 26} ${x - 13},${top - 26}"/><text class="smalltx" x="${x}" y="${top - 56}" text-anchor="middle">${t}</text>`);
  });
  s.push(`<rect class="endsign" x="${xs[5] - 104}" y="${top - 40}" width="104" height="18" rx="2"/><text class="endtx" x="${xs[5] - 52}" y="${top - 27}" text-anchor="middle">PEMBINAAN TAMAT</text><line class="post" x1="${xs[5] - 4}" y1="${top - 22}" x2="${xs[5] - 4}" y2="${top - 4}"/>`);
  // flagman = ClearLane guard, at the start of the transition
  s.push(`<g class="guard"><circle cx="${xs[1] - 6}" cy="${bot + 14}" r="8"/><text class="guardtx" x="${xs[1] + 8}" y="${bot + 18}">Flagman = ClearLane guard (phone)</text></g>`);
  // camera + VMS over the work area
  const cx = (xs[2] + xs[3]) / 2;
  s.push(`<rect class="cam" x="${cx - 9}" y="${top - 36}" width="18" height="11" rx="2"/><line class="post" x1="${cx}" y1="${top - 25}" x2="${cx}" y2="${top - 4}"/><text class="smalltx" x="${cx}" y="${top - 42}" text-anchor="middle">ClearLane camera</text>`);
  // hospital ambulance lane branches off after the termination area
  s.push(`<text class="ambtx" x="${xs[5]}" y="${bot + 36}" text-anchor="end">Hospital ambulance lane: watched by ClearLane and kept clear</text>`);
  // zone brackets
  plan.zones.forEach((z, i) => {
    const a = xs[i] + 2, b = xs[i + 1] - 2, y = 205;
    s.push(`<line class="bracket z-${z.key}" x1="${a}" y1="${y}" x2="${b}" y2="${y}"/><line class="bracket z-${z.key}" x1="${a}" y1="${y - 5}" x2="${a}" y2="${y + 5}"/><line class="bracket z-${z.key}" x1="${b}" y1="${y - 5}" x2="${b}" y2="${y + 5}"/>`);
    const short = ["Advance warning", "Taper", "Buffer", "Work area", "End"][i];
    s.push(`<text class="ztx" x="${(a + b) / 2}" y="${y + 18}" text-anchor="middle">${short}${z.length_m != null ? " " + z.length_m + " m" : ""}</text>`);
  });
  $("zoneSvg").setAttribute("viewBox", `0 0 ${W} 230`);
  $("zoneSvg").innerHTML = s.join("");
}

// ------------------------------------------------------------------ record
function renderRecord(rec){
  const sm = rec.summary;
  $("recKpis").innerHTML = [
    ["Alerts raised", sm.alerts], ["Guard sent", sm.guard_dispatches], ["Lane cleared by guard", sm.lane_cleared], ["Sign changes", sm.sign_changes],
  ].map(([k, v]) => `<div class="kpi"><div class="k">${k}</div><div class="v">${v}</div></div>`).join("") +
    `<div class="kpi"><div class="k">Location</div><div class="v small">${esc(rec.location)}</div></div>`;
  $("rec").innerHTML = `<tr><th>Date / time</th><th>What happened</th><th>Who</th><th>Equipment / device</th><th>Photo</th></tr>` +
    (rec.rows.length ? rec.rows.slice().reverse().map(r =>
      `<tr class="${r.device_change ? "chg" : ""}"><td class="mono">${esc(r.time)}</td><td>${esc(r.what)}${r.device_change ? ` <span class="pill">temporary sign changed</span>` : ""}</td>` +
      `<td>${esc(r.personnel)}</td><td>${esc(r.equipment)}</td><td>${r.photo ? `<a href="${esc(r.photo)}" target="_blank" rel="noopener"><img src="${esc(r.photo)}" alt="photo at alert"></a>` : ""}</td></tr>`).join("")
    : `<tr><td colspan="5" class="muted">Nothing recorded yet. Press ▶ Play full demo on the live demo page.</td></tr>`);
}

let lastN = -1;
async function load(first){
  try {
    const d = await fetch(`/api/tmp?s=${SID}`).then(r => r.json());
    if (first) renderPlan(d.plan);
    if (d.record.rows.length !== lastN) { lastN = d.record.rows.length; renderRecord(d.record); }
  } catch (e) { if (first) $("fit").innerHTML = `<tr><td>Could not load the plan. Is the ClearLane server running?</td></tr>`; }
}
load(true);
setInterval(load, 4000);
})();
