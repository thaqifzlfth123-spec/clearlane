"""Real-time scenario replay: simulator -> simulated network -> edge -> console/marshal.

One run at a time. The simulator emits sensor messages at 5 Hz; the network
profile (5G / 4G / batch Wi-Fi, all SIMULATED and labelled so) decides when each
message reaches the edge; the edge's alerts are enriched with a CCTV-style
snapshot, a diversion check and an LLM brief, then pushed over WebSocket.
"""
import asyncio
import heapq
import json
import os
import random
import time
from collections import OrderedDict

from . import diversion, llm
from . import ladder
from . import plates
from .geometry import point_in_poly
from .edge import Edge
from .sim import Sim, load_scenario, ROOT
from .snapshot import render, to_data_url

MAX_RUN_S = 180
FALLBACK_S = 30           # no operator answer in this many seconds -> warn crew (unconfirmed) + escalate
PRIORITY_ETA_S = 120      # an ambulance closer than this raises open alerts to CRITICAL
CLEAR_EST_S = 120         # planning figure shown to the crew for "clear in about"
DRIVE_OFF_S = 8.0   # sim seconds after "I'm on my way": ~4.5 s run to the car + ~3.5 s standing there
PERSIST_S = 4       # same as the edge: a car must stand still at least this long before an alert
GUARD_TITLE = {   # plain titles for the guard's phone
    "obstruction": "A car is blocking the ambulance lane",
    "wrong_way": "A car is going the wrong way in the ambulance lane",
}
SIMPLE_SCENARIO = {"S0": "a normal, busy afternoon", "S1": "a car stops where ambulances need to go",
                   "S2": "a car drives in the wrong way", "S3": "cars waiting at a red light",
                   "S4": "someone dropping off a patient", "S5": "one sensor is giving old news",
                   "S6": "a car blocks the lane while people are crossing",
                   "S7": "a car pops into the ambulance lane to drop off a patient, and cars wait at a red light"}
SIGN_TEXT = {"obstruction": "LALUAN KECEMASAN - ALIHKAN KENDERAAN / EMERGENCY LANE - MOVE YOUR VEHICLE NOW",
             "wrong_way": "SALAH ARAH - BERHENTI / WRONG WAY - STOP - REVERSE OUT"}
HD_MBPS_PER_CAM = 4.0     # continuous 1080p H.264, for the bandwidth comparison


def load_profiles():
    return json.load(open(os.path.join(ROOT, "config", "network_profiles.json")))


class Network:
    def __init__(self, profiles, key, seed=1):
        self.profiles = profiles
        self.key = key
        self.rng = random.Random(seed)
        self.heap = []
        self.seq = 0
        self.bytes_up = 0
        self.msgs = 0
        self.lat_ms = []

    @property
    def p(self):
        return self.profiles[self.key]

    def send(self, msg, t):
        size = len(json.dumps(msg, separators=(",", ":")))
        self.bytes_up += size
        self.msgs += 1
        p = self.p
        lat = max(1.0, self.rng.gauss(p["latency_ms"], p.get("jitter_ms", 0))) / 1000
        tx = size * 8 / (p["uplink_mbps"] * 1e6)
        if p["mode"] == "batch":
            iv = p["interval_s"]
            deliver = (int(t // iv) + 1) * iv + lat + tx
        else:
            deliver = t + lat + tx
        self.lat_ms.append((deliver - t) * 1000)
        self.lat_ms = self.lat_ms[-25:]
        self.seq += 1
        heapq.heappush(self.heap, (deliver, self.seq, t, msg))

    def due(self, now):
        out = []
        while self.heap and self.heap[0][0] <= now:
            d, _, sent, m = heapq.heappop(self.heap)
            out.append((d, sent, m))
        return out

    def upload_ms(self, nbytes):
        return nbytes * 8 / (self.p["uplink_mbps"] * 1e6) * 1000 + self.p["latency_ms"]

    def summary(self, now):
        p = self.p
        s = {"profile": self.key, "label": p["label"], "mode": p["mode"], "bytes_up": self.bytes_up,
             "msgs": self.msgs, "avg_latency_ms": round(sum(self.lat_ms) / len(self.lat_ms), 1) if self.lat_ms else None}
        if p["mode"] == "batch":
            iv = p["interval_s"]
            s["next_upload_in_s"] = round((int(now // iv) + 1) * iv - now, 1)
        return s


class Runner:
    def __init__(self, site, model, metrics_getter):
        self.site = site
        self.model = model
        self.metrics = metrics_getter
        self.profiles = load_profiles()
        self.profile = "5g"
        self.clients = {}          # ws -> role
        self.task = None
        self.reset_state()

    # ------------------------------------------------------------ state
    def reset_state(self):
        self.sim = self.edge = self.net = None
        self.sc = None
        self.alerts = OrderedDict()
        self.timeline = []
        self.dispatches = OrderedDict()
        self.history = OrderedDict()
        self.lane = {"state": "clear", "since": None, "alert": None}
        self.speed = 1.0
        self.wall_base = time.time()
        self.marshal_rtt_ms = None
        self.status = "idle"
        self.script_end_marked = False
        self.last_frame = None
        self.crew = []
        self.sign = {"on": False, "text": "", "alert": None}
        self.ladder_steps = {}   # alert_id -> [{label, status}, ...]  (auto-response card)
        self._short_stops = {}

    def snapshot_state(self):
        return {"type": "state", "alerts": list(self.alerts.values()), "timeline": self.timeline,
                "crew": self.crew, "sign": self.sign,
                "dispatches": list(self.dispatches.values()), "lane": self.lane, "profile": self.profile,
                "status": self.status, "scenario": self.sc and {k: self.sc[k] for k in ("id", "name", "duration", "description")},
                "frame": self.last_frame}

    # ------------------------------------------------------------ clients
    async def send(self, ws, msg):
        try:
            await ws.send_text(json.dumps(msg, separators=(",", ":")))
        except Exception:
            self.clients.pop(ws, None)

    async def broadcast(self, msg, roles=("console", "marshal", "crew")):
        data = json.dumps(msg, separators=(",", ":"))
        for ws, role in list(self.clients.items()):
            if role in roles:
                try:
                    await ws.send_text(data)
                except Exception:
                    self.clients.pop(ws, None)

    async def log(self, kind, text, level="info", **extra):
        e = {"t": round(self.sim.t, 2) if self.sim else None, "wall": time.time(), "kind": kind,
             "text": text, "level": level, **extra}
        self.timeline.append(e)
        await self.broadcast({"type": "timeline", "entry": e}, roles=("console",))

    # ------------------------------------------------------------ run control
    async def start(self, sid, profile=None, speed=1.0):
        await self.stop(silent=True)
        self.reset_state()
        if profile in self.profiles:
            self.profile = profile
        self.speed = float(speed or 1.0)
        self.sc = load_scenario(sid)
        self.sim = Sim(self.site, self.sc)
        self.edge = Edge(self.site, self.model)
        self.net = Network(self.profiles, self.profile, seed=self.sc.get("seed", 1))
        self.wall_base = time.time()
        self.status = "running"
        await self.broadcast(self.snapshot_state())
        await self.log("scenario", f"{sid} {self.sc['name']} started on {self.net.p['label']}", "muted",
                       simple=f"We start watching the hospital entrance: {SIMPLE_SCENARIO.get(sid, self.sc['name'])}.")
        self.task = asyncio.create_task(self._loop())

    async def stop(self, silent=False):
        if self.task and not self.task.done():
            self.task.cancel()
            try:
                await self.task
            except (asyncio.CancelledError, Exception):
                pass
        self.task = None
        if not silent and self.sim:
            self.status = "stopped"
            await self.log("scenario", "Replay stopped", "muted", simple="We stopped watching.")
            await self.broadcast({"type": "status", "status": self.status})

    async def set_profile(self, key):
        if key not in self.profiles:
            return
        self.profile = key
        if self.net:
            self.net.key = key
            await self.log("network", f"Network switched to {self.profiles[key]['label']}", "muted",
                           simple=f"The cameras now send their messages over {self.profiles[key]['label'].replace(' (simulated)', '')}.")

    async def _loop(self):
        loop = asyncio.get_running_loop()
        clock = 0.0
        last = loop.time()
        last_push = -1
        try:
            while True:
                await asyncio.sleep(0.02)
                now = loop.time()
                clock += (now - last) * self.speed
                last = now
                while self.sim.t + 0.2 <= clock + 1e-9:
                    msgs = self.sim.step()
                    fr = self.sim.frame()
                    self.history[fr["t"]] = fr
                    while len(self.history) > 900:
                        self.history.popitem(last=False)
                    self.last_frame = fr
                    for m in msgs:
                        self.net.send(m, self.sim.t)
                for deliver, sent, m in self.net.due(clock):
                    t0 = time.perf_counter()
                    outs = self.edge.ingest(m, deliver)
                    proc_ms = (time.perf_counter() - t0) * 1000
                    for o in outs:
                        await self.on_output(o, proc_ms)
                await self.policies()
                await self.watch_short_stops()
                if not self.script_end_marked and self.sim.t >= self.sc["duration"]:
                    self.script_end_marked = True
                    await self.log("scenario", f"End of {self.sc['id']} script (traffic keeps running)", "muted",
                                   simple="That's the end of this story. The cars keep driving.")
                if self.last_frame and self.last_frame["t"] != last_push:
                    last_push = self.last_frame["t"]
                    await self.broadcast(self.frame_msg(), roles=("console",))
                    now_wall = time.time()
                    if not hasattr(self, "_guard_wall") or now_wall - self._guard_wall >= 1:
                        self._guard_wall = now_wall
                        await self.broadcast(self.guard_live_msg(), roles=("marshal",))
                if self.sim.t >= MAX_RUN_S:
                    self.status = "ended"
                    await self.broadcast({"type": "status", "status": "ended"})
                    break
        except asyncio.CancelledError:
            raise
        except Exception as e:  # keep the server alive; show the error on the console
            import traceback
            traceback.print_exc()
            await self.log("error", f"Replay error: {e}", "error", simple="Oops, something broke while playing.")

    def frame_msg(self):
        st = self.edge.status()
        elapsed = max(0.0, self.sim.t)
        cams = len(self.site["cameras"])
        return {"type": "frame", "frame": self.last_frame, "edge": st, "lane": self.lane, "sign": self.sign,
                "net": {**self.net.summary(self.sim.t), "hd_equiv_bytes": int(cams * HD_MBPS_PER_CAM * 1e6 / 8 * elapsed),
                        "marshal_rtt_ms": self.marshal_rtt_ms},
                "run": {"id": self.sc["id"], "name": self.sc["name"], "duration": self.sc["duration"],
                        "speed": self.speed, "status": self.status, "t": self.sim.t}}

    def guard_live_msg(self):
        if not self.sim or self.edge is None:
            return {"type": "guard_live", "lane": "idle"}
        st = self.edge.status()
        amb = (st["ambulances"] or [None])[0]
        cam = st["sensors"].get("CAM-01", {})
        msg = {"type": "guard_live", "lane": self.lane["state"],
               "stopped_s": (self.edge.last_features or {}).get("emerg_stationary_s", 0),
               "approach_kmh": (self.edge.last_features or {}).get("approach_kmh"),
               "signal": self.last_frame["signal"]["phase"] if self.last_frame else None,
               "ambulance": amb, "camera_age_s": cam.get("age_s"), "camera_stale": cam.get("stale"),
               "server_time": time.time(), "simulated": True}
        try:
            now = time.time()
            if not hasattr(self, "_guard_still_at") or now - self._guard_still_at >= 5:
                self._guard_still_at = now
                if self.last_frame:
                    img = render(self.site, "CAM-01", self.last_frame,
                                 when=self.wall_base + self.last_frame["t"], overlay={"lane": True})
                    msg["camera_still"] = to_data_url(img)[0]
        except Exception:
            pass
        return msg

    def auto_status_msg(self):
        """Return the latest auto_status message for the active ladder, or None."""
        if not self.ladder_steps:
            return None
        # Pick the most recent ladder (last inserted).
        for aid in reversed(list(self.ladder_steps.keys())):
            a = self.alerts.get(aid)
            if a and a.get("state") == "open":
                return {"type": "auto_status", "alert_id": aid,
                        "steps": self.ladder_steps[aid]}
        # If none open, return the last one anyway (shows finished card).
        aid = list(self.ladder_steps.keys())[-1]
        return {"type": "auto_status", "alert_id": aid,
                "steps": self.ladder_steps[aid]}

    # ------------------------------------------------------------ edge outputs
    def frame_at(self, ts):
        if not self.history:
            return self.last_frame
        best = min(self.history.keys(), key=lambda k: abs(k - ts))
        return self.history[best]

    def snapshot(self, alert, ts, fresh=False):
        fr = self.last_frame if fresh else self.frame_at(ts)
        tr = alert.get("track") or {}
        verified = alert["status"] == "VERIFIED"
        ov = {"lane": True, "colour": (255, 64, 64) if verified else (255, 176, 32)}
        if tr and not fresh:
            ov["vehicle"] = "V" + tr["id"].split("-")[1]
            if alert["type"] == "wrong_way":
                ov["label"] = f"WRONG WAY  {tr['kmh']:.0f} km/h"
                ov["trail"] = tr.get("trail")
            else:
                ov["label"] = f"STATIONARY {tr.get('stationary_s', 0):.0f}s"
        elif tr and fresh:
            vid = "V" + tr["id"].split("-")[1]
            if any(v["id"] == vid for v in fr["vehicles"]):
                ov["vehicle"] = vid
                ov["label"] = "STILL PRESENT"
        img = render(self.site, alert.get("camera", "CAM-01"), fr, when=self.wall_base + fr["t"], overlay=ov,
                     network_label=self.net.p["label"].replace(" (simulated)", ""), seed=int(fr["t"] * 10))
        url, nbytes = to_data_url(img)
        self.net.bytes_up += nbytes
        return {"url": url, "bytes": nbytes, "ts": fr["t"], "upload_ms": round(self.net.upload_ms(nbytes), 1)}

    def latency(self, a, proc_ms, snap):
        truth = [t for t in self.sim.truth if t["type"] == a["type"]]
        lat = {"edge_proc_ms": round(proc_ms, 2), "snapshot_upload_ms": snap["upload_ms"],
               "evidence_ts": a["evidence_ts"], "edge_recv": round(a["recv"], 3),
               "network_s": round(a["recv"] - a["evidence_ts"], 3), "profile": self.net.p["label"]}
        if truth:
            t0 = truth[0]["t"]
            lat["event_start"] = t0
            lat["detect_window_s"] = round(a["evidence_ts"] - t0, 2)
            lat["total_s"] = round(a["recv"] - t0 + proc_ms / 1000 + snap["upload_ms"] / 1000, 2)
        return lat

    async def on_output(self, o, proc_ms):
        typ = o.get("type")
        if typ == "naive":
            await self.log("naive", o["text"], "naive",
                           simple="A simple “slow car means trouble” rule would ring the alarm here. ClearLane checks more first.")
            return
        if typ == "alert_update":
            a = self.alerts.get(o["id"])
            if not a:
                return
            await self.enrich_verified(a)
            await self.log("alert", f"{a['id']} upgraded to VERIFIED: camera now agrees", "warn",
                           simple="Now the camera sees it too, so we're sure: a car is stuck in the ambulance lane!")
            await self.broadcast({"type": "alert", "alert": a}, roles=("console",))
            asyncio.create_task(self.triage(a))
            return
        if typ not in ("obstruction", "wrong_way"):
            return
        a = o
        a["state"] = "open"
        a["profile"] = self.profile
        a["network"] = self.net.p["label"]
        snap = self.snapshot(a, a["evidence_ts"])
        a["snapshot"] = snap
        a["latency"] = self.latency(a, proc_ms, snap)
        a["shown_wall"] = time.time()
        if a["type"] == "wrong_way":
            v = self.sim.vehicle("V" + a["track"]["id"].split("-")[1])
            if v and v.entered_lane_at:
                a["latency"]["travelled_at_alert_m"] = round(abs(v.y - v.entered_lane_at[1]), 1)
        if a["status"] == "VERIFIED":
            a["diversion"] = diversion.check(self.site, {"emerg_lane"}, self.edge.status()["peds"])
            self.lane = {"state": "blocked", "since": self.sim.t, "alert": a["id"]}
        else:
            a["diversion"] = None
            self.lane = {"state": "unverified", "since": self.sim.t, "alert": a["id"]}
        a["triage"] = {"pending": True, **llm.template(a), "source": "Template (LLM brief loading)"}
        a["created_t"] = self.sim.t
        if a["status"] == "VERIFIED":
            a["verified_t"] = self.sim.t
        self.alerts[a["id"]] = a
        # Attach vehicle plate info for obstruction alerts only (never block/crash if missing).
        if a["type"] == "obstruction":
            self._attach_vehicle(a)
        lvl = "critical" if a["urgency"] == "CRITICAL" else ("warn" if a["status"] == "VERIFIED" else "review")
        extra = ""
        if "total_s" in a["latency"]:
            extra = f" ({a['latency']['total_s']:.1f} s after the event started)"
        if a["type"] == "wrong_way":
            simple = "A car is driving the wrong way into the ambulance lane!"
        elif a["status"] == "VERIFIED":
            simple = "A car stopped in the ambulance lane and isn't moving!"
        else:
            simple = "Something might be stuck in the ambulance lane, but the sensors don't agree. A person should look."
        if "total_s" in a["latency"]:
            n = round(a["latency"]["total_s"])
            simple += " We noticed in about a second." if n <= 1 else f" We noticed in {n} seconds."
        await self.log("alert", f"{a['id']} {a['title']}{extra}", lvl, alert=a["id"], simple=simple)
        await self.broadcast({"type": "alert", "alert": a}, roles=("console",))
        asyncio.create_task(self.triage(a))
        if a["status"] == "VERIFIED":
            await self.set_sign(a)
        if a["type"] == "obstruction":
            asyncio.create_task(ladder.run_ladder(self, a))

    def _attach_vehicle(self, a, source="sim", camera_plate=None):
        """Attach plate + registry info to an obstruction alert. Never raises."""
        try:
            tr = a.get("track") or {}
            track_id = tr.get("id") or a["id"]
            plate, plate_source = plates.plate_for_track(track_id, source, camera_plate=camera_plate)
            entry = plates.lookup(plate) if plate else {"category": "unknown"}
            retain = plates.retain_until_ts(a.get("shown_wall") or time.time())
            a["vehicle"] = {
                "plate": plate,
                "plate_source": plate_source,
                "category": entry.get("category", "unknown"),
                "name_label": entry.get("name_label", ""),
                "contact_masked": entry.get("contact_masked", ""),
                "retain_until": round(retain, 1),
            }
        except Exception:
            a["vehicle"] = {"plate": None, "plate_source": "not read", "category": "unknown",
                            "name_label": "", "contact_masked": "", "retain_until": None}
        # Privacy timeline entry — plates kept in memory 24 h for this incident only.
        if a.get("vehicle", {}).get("plate"):
            self.timeline.append({
                "t": round(self.sim.t, 2) if self.sim else None, "wall": time.time(),
                "kind": "privacy", "text": f"Plate kept 24 h for this incident only ({a['id']})",
                "level": "info", "simple": "Plate kept 24 h for this incident only."})

    async def live_alert(self, msg):
        """Create an alert from the on-device live camera and broadcast to console."""
        n = sum(1 for k in self.alerts if k.startswith("LIVE-"))
        aid = f"LIVE-{n + 1:03d}"
        label = msg.get("label", "vehicle")
        stopped = msg.get("stopped_s", 0)
        a = {
            "id": aid,
            "type": "obstruction",
            "status": "VERIFIED",
            "urgency": "HIGH",
            "state": "open",
            "title": "Vehicle stopped in the emergency lane (live camera)",
            "location": "Live camera zone",
            "source": "On-device AI (COCO-SSD)",
            "snapshot": {"url": msg.get("snapshot")},
            "triage": {"brief": f"Live camera: a {label} has been stopped in the lane for {stopped} s.",
                       "source": "Rule text"},
            "diversion": None,
            "shown_wall": time.time(),
            "latency": {},
            "trust": {"inputs": []},
            "network": "Live camera",
            "confidence": msg.get("score", 0),
            "score": None,
            "track": None,
            "explain": [],
            "crew": [],
        }
        self.alerts[aid] = a
        self.lane = {"state": "blocked", "since": self.sim.t if self.sim else None, "alert": aid}
        self._attach_vehicle(a, source="camera", camera_plate=msg.get("plate"))
        await self.log("alert", f"{aid} {a['title']}", "warn", alert=aid,
                       simple=f"A live camera saw a {label} stopped in the lane for {stopped} seconds!")
        await self.broadcast({"type": "alert", "alert": a}, roles=("console",))

    async def enrich_verified(self, a):
        a["snapshot"] = self.snapshot(a, self.sim.t)
        a["diversion"] = diversion.check(self.site, {"emerg_lane"}, self.edge.status()["peds"])
        if a.get("track") is None:
            stat = a["trust"].get("stationary_tracks") or []
            if stat and stat[0] in self.edge.tracks:
                t = self.edge.tracks[stat[0]]
                a["track"] = {"id": t.id, "kind": t.kind, "x": t.hist[-1][1], "y": t.hist[-1][2],
                              "kmh": round(t.v * 3.6, 1), "stationary_s": round(self.edge.clock - t.stat_since, 1)}
                a["snapshot"] = self.snapshot(a, self.sim.t)
        self.lane = {"state": "blocked", "since": self.sim.t, "alert": a["id"]}
        a["verified_t"] = self.sim.t
        await self.set_sign(a)

    async def triage(self, a):
        res = await asyncio.to_thread(llm.generate, a)
        a["triage"] = res
        await self.broadcast({"type": "alert_patch", "id": a["id"], "patch": {"triage": res}}, roles=("console",))

    # ------------------------------------------------------------ automatic policies
    async def set_sign(self, a):
        """Entrance sign: low-risk, automatic, needs no person."""
        if self.sign["on"]:
            return
        self.sign = {"on": True, "text": SIGN_TEXT.get(a["type"], ""), "alert": a["id"]}
        await self.log("sign", f"Entrance sign VMS-1 shows \"{self.sign['text']}\" (automatic)", "info",
                       simple=("The big sign told the driver: wrong way, please stop and go back!" if a["type"] == "wrong_way"
                               else "The big sign told the driver: please move your car now!"))

    async def clear_sign(self):
        if self.sign["on"]:
            self.sign = {"on": False, "text": "", "alert": None}
            await self.log("sign", "Entrance sign VMS-1 back to blank", "muted", simple="The big sign is switched off again.")

    def route_of(self, a):
        return next((r for r in (a.get("diversion") or {}).get("routes", []) if r["status"] == "recommended"), None)

    async def crew_advise(self, a, level):
        unit = (self.edge.status()["ambulances"] or [{}])[0].get("id") if self.edge else None
        rec = self.route_of(a)
        nm = rec["name"][4:] if rec and rec["name"].lower().startswith("via ") else (rec["name"] if rec else "")
        route = f"the {nm} (about {rec['eta_s']:.0f} s from the site boundary)" if rec else "the side entrance"
        what = "A wrong-way car is in the emergency lane" if a["type"] == "wrong_way" else "The emergency lane is blocked by a stopped vehicle"
        est = f"Clear in about {round(CLEAR_EST_S / 60)} min (estimate)."
        if level == "confirmed":
            title = "Main bay blocked: use side route"
            text = f"{what}. Use {route}. Marshal dispatched. {est}"
        elif level == "unconfirmed":
            title = "UNCONFIRMED: main bay may be blocked"
            text = (f"Sensors report: {what.lower()}. No guard has confirmed yet. Plan for {route}. "
                    f"Escalated to the on-site marshal.")
        elif level == "clear":
            title = "Main bay clear"
            text = "The emergency lane is clear again. Use the normal route."
        else:
            title = "Cancelled"
            text = "The earlier report was not confirmed on site. Use the normal route."
        adv = {"id": f"C-{len(self.crew) + 1:03d}", "alert_id": a["id"], "level": level, "unit": unit, "title": title,
               "text": text, "route": rec and {"name": rec["name"], "eta_s": rec["eta_s"]},
               "clear_est_s": CLEAR_EST_S if level in ("confirmed", "unconfirmed") else None,
               "snapshot": a["snapshot"]["url"] if level in ("confirmed", "unconfirmed") else None,
               "urgency": a["urgency"], "wall": time.time(), "t": self.sim.t if self.sim else None}
        self.crew.append(adv)
        a.setdefault("crew", []).append({"id": adv["id"], "level": level, "t": adv["t"]})
        simple = {"confirmed": "We told the ambulance driver: the main door is blocked, please use the other way.",
                  "unconfirmed": "We told the ambulance driver: the main door might be blocked, so get ready to use the other way.",
                  "clear": "We told the ambulance driver: the main door is open again!",
                  }.get(level, "We told the ambulance driver: it was a false alarm, use the main door.")
        await self.log("crew", f"Ambulance crew{' ' + unit if unit else ''} advised ({level}): {title}",
                       "review" if level == "unconfirmed" else "ok", simple=simple)
        await self.broadcast({"type": "crew", "advisory": adv}, roles=("console", "crew"))
        await self.broadcast({"type": "alert_patch", "id": a["id"], "patch": {"crew": a["crew"]}}, roles=("console",))

    async def watch_short_stops(self):
        """Plain-words narration for a car that stops briefly in the ambulance lane (e.g. a drop-off).
        Nothing here raises an alert: the edge decides that. It only explains why there was no alarm."""
        if not self.sim:
            return
        seen = self._short_stops
        now_ids = set()
        for v in self.sim.vehicles:
            if v.kind == "ambulance" or v.incident or not point_in_poly(v.x, v.y, self.sim.lane_poly):
                continue
            now_ids.add(v.id)
            st = seen.get(v.id)
            if v.v < 0.3 and st is None:
                seen[v.id] = {"t": self.sim.t, "left": False}
                await self.log("watch", f"{v.id} stopped in the emergency lane (drop-off?). Watching; no alert below "
                                        f"{PERSIST_S} s stopped plus model agreement.", "muted",
                               simple="A car stopped in the ambulance lane to let someone out. ClearLane is watching, "
                                      "but a short stop like this is normal, so no alarm yet.")
        moving = {v.id for v in self.sim.vehicles if v.v > 1.0}
        for vid, st in list(seen.items()):
            if not st["left"] and (vid not in now_ids or vid in moving):
                st["left"] = True
                took = self.sim.t - st["t"]
                await self.log("watch", f"{vid} moved on after a {took:.0f} s stop in the emergency lane. No alert raised, guard not disturbed.",
                               "ok", simple=f"The car drove off after stopping for about {took:.0f} seconds. No alarm, and nobody "
                                            f"was called out. That's a false alarm ClearLane avoided.")

    async def policies(self):
        # The marshal reaches the car (about a 4-5 s run on the map) and stands by it for a few seconds:
        # the driver then moves away by themselves, and the marshal can tap "Lane is clear".
        for d in self.dispatches.values():
            if (d["state"] == "acknowledged" and not d.get("car_left") and d.get("ack_t") is not None
                    and self.sim and self.sim.t - d["ack_t"] >= DRIVE_OFF_S):
                d["car_left"] = True
                self.sim.incident_drive_off()
                await self.log("marshal", f"Blocking vehicle left the lane after the marshal arrived ({d['id']}). Waiting for the marshal to confirm.",
                               "ok", simple="The driver saw the guard and drove the car away. The guard can now tap “Lane is clear”.")
                await self.broadcast({"type": "dispatch", "dispatch": d})
        if not self.sim or self.edge is None:
            return
        st = self.edge.status()
        near = [u for u in st["ambulances"] if u["status"] == "held" or (u.get("eta_s") is not None and u["eta_s"] <= PRIORITY_ETA_S)]
        for a in list(self.alerts.values()):
            if a["status"] != "VERIFIED" or a["state"] not in ("open", "dispatched"):
                continue
            # ambulance close: raise to the top
            if near and not a.get("priority"):
                u = near[0]
                a["priority"] = {"unit": u["id"], "eta_s": u.get("eta_s"), "status": u["status"], "t": self.sim.t,
                                 "from": a["urgency"]}
                a["urgency"] = "CRITICAL"
                eta = f"ETA {u['eta_s']:.0f} s" if u.get("eta_s") is not None else "held in traffic"
                kid = (f"An ambulance is coming in {u['eta_s']:.0f} seconds. This is now super urgent!" if u.get("eta_s") is not None
                       else "An ambulance is stuck waiting to get in. This is now super urgent!")
                await self.log("priority", f"Priority raised: ambulance {u['id']} inbound, {eta}. {a['id']} now CRITICAL", "critical",
                               simple=kid)
                await self.broadcast({"type": "alert_patch", "id": a["id"],
                                      "patch": {"priority": a["priority"], "urgency": "CRITICAL"}}, roles=("console",))
                if a.get("dispatch") in self.dispatches:      # keep the guard's dispatch in step with the alert
                    self.dispatches[a["dispatch"]]["priority"] = a["priority"]
                await self.broadcast({"type": "priority", "alert_id": a["id"], "priority": a["priority"]}, roles=("marshal",))
            # nobody answered: warn the crew (unconfirmed) and escalate to the marshal
            if a["state"] == "open" and not a.get("escalated") and self.sim.t - a.get("verified_t", a["created_t"]) >= FALLBACK_S:
                a["escalated"] = {"t": self.sim.t, "after_s": FALLBACK_S}
                await self.log("escalation", f"No operator response in {FALLBACK_S} s on {a['id']}: escalating to the on-site marshal", "review",
                               simple=f"Nobody answered for {FALLBACK_S} seconds, so we called the guard outside to go and look.")
                await self.crew_advise(a, "unconfirmed")
                await self.broadcast({"type": "alert_patch", "id": a["id"], "patch": {"escalated": a["escalated"]}}, roles=("console",))
                await self.broadcast({"type": "escalation", "alert": {
                    "id": a["id"], "title": GUARD_TITLE.get(a["type"], a["title"]), "location": a["location"], "urgency": a["urgency"],
                    "snapshot": a["snapshot"]["url"], "after_s": FALLBACK_S, "priority": a.get("priority"),
                    "vehicle": a.get("vehicle")}}, roles=("marshal",))

    # ------------------------------------------------------------ operator / marshal actions
    async def confirm(self, aid, by="operator"):
        a = self.alerts.get(aid)
        if not a or a["status"] != "VERIFIED" or a["state"] not in ("open",):
            return
        a["state"] = "dispatched"
        a["confirmed_by"] = by
        a["confirmed_wall"] = time.time()
        a["operator_s"] = round(a["confirmed_wall"] - a["shown_wall"], 1)
        did = f"D-{len(self.dispatches) + 1:03d}"
        rec = next((r for r in (a.get("diversion") or {}).get("routes", []) if r["status"] == "recommended"), None)
        d = {"id": did, "alert_id": aid, "title": GUARD_TITLE.get(a["type"], a["title"]), "urgency": a["urgency"],
             "location": a["location"], "priority": a.get("priority"),
             "snapshot": a["snapshot"]["url"],
             # plain words for the guard's phone; the technical brief stays on the console
             "brief": ("An ambulance needs this lane, so it has to be free before it arrives."
                       if a.get("priority") else "Ambulances need this lane kept free at all times."),
             "tech_brief": a["triage"]["brief"],
             "instruction": ("Go to the lane, stop the car and guide it out. Then tap “Lane is clear”."
                             if a["type"] == "wrong_way" else
                             "Go to the lane and ask the driver to move the car. Then tap “Lane is clear”."),
             "route": rec and {"name": rec["name"], "eta_s": rec["eta_s"]},
             "vehicle": a.get("vehicle"),
             "sent_wall": time.time(), "state": "sent"}
        self.dispatches[did] = d
        a["dispatch"] = did
        who = "Operator" if by == "operator" else "Marshal on site"
        await self.log("operator", f"{who} confirmed {aid} after {a['operator_s']:.1f} s. Dispatch {did} sent to marshal.", "ok",
                       simple=("A person looked at the photo and said: yes, it's real! We sent a message to the guard." if by == "operator"
                               else "The guard outside looked and said: yes, it's real!"))
        await self.broadcast({"type": "alert_patch", "id": aid, "patch": {"state": "dispatched", "dispatch": did,
                                                                           "operator_s": a["operator_s"]}}, roles=("console",))
        await self.broadcast({"type": "dispatch", "dispatch": d})
        await self.crew_advise(a, "confirmed")
        if not any(r == "marshal" for r in self.clients.values()):
            await self.log("marshal", "No marshal phone connected. Open /marshal on a phone or use the phone panel.", "warn",
                           simple="Uh-oh, the guard's phone isn't switched on. Press Show phones to open it.")

    async def dismiss(self, aid, by="operator"):
        a = self.alerts.get(aid)
        if not a or a["state"] not in ("open",):
            return
        a["state"] = "dismissed"
        if self.sign.get("alert") == aid:
            await self.clear_sign()
        if a.get("crew"):
            await self.crew_advise(a, "cancelled")
        if a["type"] == "obstruction" and self.edge:
            self.edge.resolve("obstruction")
        if self.lane.get("alert") == aid:
            self.lane = {"state": "clear", "since": self.sim.t if self.sim else None, "alert": None}
        txt = f"{'Operator' if by == 'operator' else 'Marshal on site'} dismissed {aid}"
        bad = [i["sensor"] for i in a.get("trust", {}).get("inputs", []) if i["claim"] and not i["fresh"]]
        if bad:
            txt += f". {', '.join(bad)} flagged for maintenance (stale reading)."
        kid = ("A person looked and said: no problem here, it was a false alarm." if by == "operator"
               else "The guard outside looked and said: no problem here, it was a false alarm.")
        if bad:
            kid += " One of the sensors was giving old news, so we asked someone to fix it."
        await self.log("operator", txt, "muted", simple=kid)
        await self.broadcast({"type": "alert_patch", "id": aid, "patch": {"state": "dismissed"}}, roles=("console",))

    async def more_evidence(self, aid):
        a = self.alerts.get(aid)
        if not a or not self.sim:
            if a:
                await self.log("operator", f"No fresh frame available for {aid} (no replay running).", "muted",
                               simple="This alert came from the live camera, so there's no simulated fresh frame to fetch.")
            return
        tr = self.edge.trust()
        snap = self.snapshot(a, self.sim.t, fresh=True)
        a["fresh_snapshot"] = snap
        cam = next(i for i in tr["inputs"] if i["sensor"] == "CAM-01")
        loop = next(i for i in tr["inputs"] if i["sensor"] == "LOOP-E1")
        a["evidence_check"] = {"camera_says": cam["says"], "loop_says": loop["says"], "loop_age_s": loop["age_s"],
                               "loop_fresh": loop["fresh"], "verdict": tr["status"]}
        await self.log("operator", f"Fresh frame from CAM-01 ({snap['upload_ms']:.0f} ms upload, {self.net.p['label']}): "
                                   f"{cam['says']}. LOOP-E1: {loop['says']} ({loop['age_s']:.0f} s old).", "info",
                       simple=("We took a brand-new photo to check again. The camera says a car is still there."
                               if cam["claim"] else "We took a brand-new photo to check again. The camera says the lane looks empty."))
        await self.broadcast({"type": "alert_patch", "id": aid,
                              "patch": {"fresh_snapshot": snap, "evidence_check": a["evidence_check"]}}, roles=("console",))

    async def marshal(self, msg):
        d = self.dispatches.get(msg.get("dispatch_id"))
        if not d:
            return
        kind = msg["type"]
        now = time.time()
        if kind == "received" and d["state"] == "sent":
            d["state"] = "received"
            d["rtt_ms"] = round((now - d["sent_wall"]) * 1000)
            await self.log("marshal", f"Marshal phone received {d['id']}: round trip {d['rtt_ms']} ms (measured)", "ok",
                           simple="Beep! The guard's phone got the message.")
        elif kind == "ack" and d["state"] in ("sent", "received"):
            d["state"] = "acknowledged"
            d["ack_wall"] = now
            d["ack_t"] = self.sim.t if self.sim else None
            await self.log("marshal", f"Marshal acknowledged {d['id']} {now - d['sent_wall']:.0f} s after dispatch, on the way", "ok",
                           simple="The guard said “I'm coming!” and is running to the car.")
        elif kind == "cleared" and d["state"] != "cleared":
            d["state"] = "cleared"
            d["cleared_wall"] = now
            a = self.alerts.get(d["alert_id"])
            if a:
                a["state"] = "cleared"
                await self.broadcast({"type": "alert_patch", "id": a["id"], "patch": {"state": "cleared"}}, roles=("console",))
            if self.sim:
                self.sim.clear_incident()
            if self.edge:
                self.edge.resolve("obstruction")
            self.lane = {"state": "clear", "since": self.sim.t if self.sim else None, "alert": None}
            await self.log("marshal", f"Marshal reports {d['id']} cleared. Emergency lane reopened.", "ok",
                           simple="The guard got the car to move. The ambulance lane is free again!")
            await self.clear_sign()
            if a:
                await self.crew_advise(a, "clear")
        await self.broadcast({"type": "dispatch", "dispatch": d})
