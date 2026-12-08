"""Edge node logic (simulated MEC): detectors, trust layer and the naive baseline.

The edge only sees sensor messages (camera tracks, loops, signal). It never reads
the simulator's ground truth. Time inside the edge is sensor time (message ts)
plus the receive time stamped by the network layer, so a batch upload is
processed with exactly the same logic as a 5G stream, only later.

Layers (kept separate on purpose, because judges will ask):
  1. Wrong-way check ........ geometry RULE (heading vs lane direction, 3 samples)
  2. Obstruction model ...... ML: Isolation Forest over signal-aware features
  3. Trust and fusion ....... freshness gating + camera/loop agreement -> confidence
  (4. Operator brief ........ LLM, in llm.py; it explains, never decides)
"""
import math
from collections import deque

from .geometry import point_in_poly

STALE_S = 2.0            # an input older than this is stale
WW_SAMPLES = 3           # wrong-way: consecutive samples needed
WW_MIN_SPEED = 1.0       # m/s
STATIONARY = 0.8         # m/s (about 3 km/h)
QUEUE_KMH = 8.0
PERSIST = 4              # obstruction: consecutive anomalous 1 s windows
LOOP_CLAIM_S = 15        # a loop reporting a stationary vehicle this long raises a candidate
NAIVE_KMH = 10.0         # naive baseline: any vehicle under 10 km/h ...
NAIVE_HOLD_S = 5.0       # ... for 5 s

FEATURES = ["approach_kmh", "queue_len", "is_green", "green_elapsed_s", "emerg_stationary_s", "bay_dwell_ratio"]
FEATURE_LABELS = {
    "approach_kmh": "approach speed (km/h)",
    "queue_len": "vehicles queued on approach",
    "is_green": "signal green",
    "green_elapsed_s": "seconds into green",
    "emerg_stationary_s": "stationary time in emergency lane (s)",
    "bay_dwell_ratio": "drop-off dwell / allowed",
}


class Track:
    __slots__ = ("id", "cam", "kind", "hist", "last_ts", "v", "h", "ww", "ww_fired",
                 "stat_since", "stat_anchor", "bay_since", "slow_since", "in_emerg", "lane_entry_y", "conf")

    def __init__(self, tid, cam, kind):
        self.id, self.cam, self.kind = tid, cam, kind
        self.hist = deque(maxlen=12)
        self.last_ts = None
        self.v, self.h = 0.0, 0.0
        self.ww, self.ww_fired = 0, False
        self.stat_since = self.bay_since = self.slow_since = None
        self.stat_anchor = None
        self.in_emerg = False
        self.lane_entry_y = None
        self.conf = 0.9


class Edge:
    def __init__(self, site, model=None):
        self.site = site
        self.model = model
        self.lanes = site["lanes"]
        self.emerg = site["lanes"]["emergency_lane"]
        self.bay = site["dropoff_bay"]
        self.monitored = [site["lanes"][k]["poly"] if k in site["lanes"] else site[k]["poly"]
                          for k in site["monitored"]]
        self.tracks = {}
        self.sensors = {}            # sensor id -> {"msg", "recv"}
        self.clock = None            # latest sensor ts processed
        self.now = 0.0               # latest receive time
        self.next_score = None
        self.feature_log = []
        self.score_hist = deque(maxlen=120)
        self.anom_run = 0
        self.speed_window = deque(maxlen=3)
        self.active = {"obstruction": None}
        self.active_alert = None
        self.naive_active = False
        self.naive_clear_since = None
        self.naive_count = 0
        self.alert_seq = 0
        self.last_features = None
        self.last_score = 0.0
        self.last_proc_ms = 0.0

    # --------------------------------------------------------------- ingest
    def ingest(self, msg, recv):
        """Process one sensor message received at sim time `recv`. Returns new outputs."""
        self.now = max(self.now, recv)
        out = []
        sid = msg["sensor"]
        self.sensors[sid] = {"msg": msg, "recv": recv}
        if msg["kind"] == "camera":
            out += self._camera(msg)
        elif msg["kind"] == "loop":
            out += self._loop(msg)
        ts = msg["ts"]
        self.clock = ts if self.clock is None else max(self.clock, ts)
        if self.next_score is None:
            self.next_score = math.floor(self.clock) + 1
        while self.clock is not None and self.clock >= self.next_score:
            out += self._score(self.next_score)
            self.next_score += 1
        return out

    def _camera(self, msg):
        out = []
        ts, cam = msg["ts"], msg["sensor"]
        seen = set()
        lane_dir = self.emerg["dir"]
        for tr in msg["tracks"]:
            seen.add(tr["id"])
            t = self.tracks.get(tr["id"])
            if t is None:
                t = self.tracks[tr["id"]] = Track(tr["id"], cam, tr["kind"])
            t.hist.append((ts, tr["x"], tr["y"]))
            t.last_ts = ts
            t.conf = tr.get("conf", 0.9)
            # velocity from positions ~0.6 s apart (the camera only gives positions)
            old = None
            for h in t.hist:
                if ts - h[0] <= 0.65:
                    old = h
                    break
            if old and ts - old[0] > 0.1:
                dt = ts - old[0]
                dx, dy = tr["x"] - old[1], tr["y"] - old[2]
                t.v = math.hypot(dx, dy) / dt
                if t.v > 0.5:
                    t.h = math.atan2(dy, dx)
            x, y = tr["x"], tr["y"]
            t.in_emerg = point_in_poly(x, y, self.emerg["poly"])
            # stationary bookkeeping
            # stationary with hysteresis: stays stationary while within 1.2 m of where it stopped
            if t.stat_since is not None:
                if math.hypot(tr["x"] - t.stat_anchor[0], tr["y"] - t.stat_anchor[1]) > 1.2:
                    if t.v < STATIONARY:          # creeping: still effectively stopped
                        t.stat_anchor = (tr["x"], tr["y"])
                    else:
                        t.stat_since = t.stat_anchor = None
            elif t.v < STATIONARY and len(t.hist) >= 3:
                t.stat_since, t.stat_anchor = ts, (tr["x"], tr["y"])
            in_bay = point_in_poly(x, y, self.bay["poly"])
            t.bay_since = (t.bay_since if t.bay_since is not None else ts) if in_bay else None
            # --- layer 1: wrong-way geometry rule
            if t.in_emerg:
                if t.lane_entry_y is None:
                    t.lane_entry_y = y
                dot = math.cos(t.h) * lane_dir[0] + math.sin(t.h) * lane_dir[1]
                if t.v > WW_MIN_SPEED and dot < -0.5:
                    t.ww += 1
                else:
                    t.ww = 0
                if t.ww >= WW_SAMPLES and not t.ww_fired:
                    t.ww_fired = True
                    out.append(self._wrong_way_alert(t, msg))
            else:
                t.ww = 0
            # naive baseline bookkeeping
            mon = any(point_in_poly(x, y, p) for p in self.monitored)
            if mon and t.v * 3.6 < NAIVE_KMH and len(t.hist) >= 3:
                t.slow_since = t.slow_since if t.slow_since is not None else ts
            else:
                t.slow_since = None
        for tid in [k for k, t in self.tracks.items() if t.cam == cam and k not in seen]:
            del self.tracks[tid]
        out += self._naive(ts)
        return out

    def _naive(self, ts):
        slow = [t for t in self.tracks.values() if t.slow_since is not None and ts - t.slow_since >= NAIVE_HOLD_S]
        if slow and not self.naive_active:
            self.naive_active = True
            self.naive_count += 1
            self.naive_clear_since = None
            t = max(slow, key=lambda t: ts - t.slow_since)
            return [{"type": "naive", "ts": ts, "recv": self.now,
                     "text": f"Naive rule would alert: {t.id} under {NAIVE_KMH:.0f} km/h for {ts - t.slow_since:.0f} s"}]
        if not slow and self.naive_active:
            self.naive_clear_since = self.naive_clear_since or ts
            if ts - self.naive_clear_since >= 10:
                self.naive_active = False
        elif slow:
            self.naive_clear_since = None
        return []

    def _loop(self, msg):
        out = []
        if msg["sensor"] == "LOOP-E1" and msg.get("occupied") and (msg.get("speed_kmh") or 0) < 3 \
                and msg.get("occupied_for_s", 0) >= LOOP_CLAIM_S and not self.active["obstruction"]:
            out += self._obstruction_candidate("loop")
        return out

    # --------------------------------------------------------------- features
    def age(self, sensor):
        s = self.sensors.get(sensor)
        if not s:
            return None
        return max(0.0, self.now - s["msg"]["ts"])

    def features(self, T):
        appr = self.lanes["approach"]["poly"]
        ap = [t for t in self.tracks.values() if t.last_ts is not None and T - t.last_ts < 0.6
              and point_in_poly(t.hist[-1][1], t.hist[-1][2], appr)]
        inst = sum(t.v for t in ap) / len(ap) * 3.6 if ap else 33.0
        self.speed_window.append(inst)
        queue = sum(1 for t in ap if t.v * 3.6 < QUEUE_KMH)
        sig = self.sensors.get(self.site["signal"]["id"])
        phase = sig["msg"]["phase"] if sig else "green"
        green_el = sig["msg"]["elapsed_s"] if sig and phase == "green" else 0.0
        es = 0.0
        for t in self.tracks.values():
            if t.in_emerg and t.stat_since is not None:
                es = max(es, T - t.stat_since)
        loop = self.sensors.get("LOOP-E1")
        if loop and self.age("LOOP-E1") <= STALE_S and loop["msg"].get("occupied") \
                and (loop["msg"].get("speed_kmh") or 0) < 3:
            es = max(es, loop["msg"].get("occupied_for_s", 0))     # fused, fresh loops only
        bay = 0.0
        for t in self.tracks.values():
            if t.bay_since is not None:
                bay = max(bay, (T - t.bay_since) / self.bay["max_dwell_s"])
        return {"approach_kmh": round(sum(self.speed_window) / len(self.speed_window), 2),
                "queue_len": queue, "is_green": 1 if phase == "green" else 0,
                "green_elapsed_s": round(green_el, 1), "emerg_stationary_s": round(es, 1),
                "bay_dwell_ratio": round(bay, 3)}

    def _score(self, T):
        f = self.features(T)
        self.last_features = f
        self.feature_log.append((T, f))
        out = []
        if self.model is None:
            return out
        a = self.model.anomaly(f)
        self.last_score = a
        self.score_hist.append((T, a))
        if a >= self.model.threshold:
            self.anom_run += 1
        else:
            self.anom_run = 0
        if self.anom_run >= PERSIST and not self.active["obstruction"]:
            out += self._obstruction_candidate("model")
        out += self._recheck()
        return out

    def _recheck(self):
        """An unverified obstruction is re-checked every second; it upgrades when the evidence agrees."""
        a = self.active_alert
        if not a or a["status"] != "UNVERIFIED" or a.get("closed"):
            return []
        tr = self.trust()
        if tr["status"] == "VERIFIED":
            a.update(status="VERIFIED", urgency="HIGH", title="Emergency access lane blocked", trust=tr,
                     confidence=tr["confidence"], score=round(self.last_score, 3))
            return [{"type": "alert_update", "id": a["id"], "status": "VERIFIED", "trust": tr,
                     "confidence": tr["confidence"], "title": a["title"], "urgency": "HIGH", "recv": self.now,
                     "evidence_ts": self.clock}]
        a["trust"] = tr
        return []

    # --------------------------------------------------------------- trust layer
    def trust(self):
        """Fuse CAM-01, LOOP-E1 and the model into one verdict for 'emergency lane obstructed'."""
        T = self.clock
        cam_age = self.age("CAM-01")
        cam_fresh = cam_age is not None and cam_age <= STALE_S
        stat = [t for t in self.tracks.values() if t.cam == "CAM-01" and t.in_emerg and t.stat_since is not None]
        cam_dwell = max((T - t.stat_since for t in stat), default=0.0)
        cam_says = cam_dwell >= 4
        loop = self.sensors.get("LOOP-E1")
        loop_age = self.age("LOOP-E1")
        lm = loop["msg"] if loop else {}
        loop_fresh = loop_age is not None and loop_age <= STALE_S
        loop_says = bool(lm.get("occupied")) and (lm.get("speed_kmh") or 0) < 3 and lm.get("occupied_for_s", 0) >= 4
        model_says = self.model is not None and self.anom_run >= PERSIST
        W = {"CAM-01": 0.55, "LOOP-E1": 0.25, "MODEL": 0.20}
        inputs = [
            {"sensor": "CAM-01", "age_s": round(cam_age, 3) if cam_age is not None else None, "fresh": cam_fresh,
             "says": f"stationary vehicle in lane {cam_dwell:.0f} s" if cam_says else "emergency lane clear",
             "claim": cam_says, "weight": W["CAM-01"]},
            {"sensor": "LOOP-E1", "age_s": round(loop_age, 3) if loop_age is not None else None, "fresh": loop_fresh,
             "says": f"occupied, stationary {lm.get('occupied_for_s', 0):.0f} s" if loop_says else "not occupied",
             "claim": loop_says, "weight": W["LOOP-E1"]},
            {"sensor": "MODEL", "age_s": 0.0,
             "fresh": True, "says": f"anomaly score {self.last_score:.2f}", "claim": model_says, "weight": W["MODEL"]},
        ]
        conf = sum(i["weight"] for i in inputs if i["fresh"] and i["claim"]) / sum(W.values())
        stale_claims = [i["sensor"] for i in inputs if i["claim"] and not i["fresh"]]
        fresh_no = [i["sensor"] for i in inputs[:2] if i["fresh"] and not i["claim"]]
        fresh_yes = [i["sensor"] for i in inputs[:2] if i["fresh"] and i["claim"]]
        reasons = []
        if stale_claims:
            reasons.append(", ".join(f"{s} reading is {self.age(s):.0f} s old" for s in stale_claims))
        if fresh_no and (fresh_yes or stale_claims):
            reasons.append(", ".join(f"{s} says {next(i['says'] for i in inputs if i['sensor'] == s)}" for s in fresh_no))
        if not cam_fresh:
            reasons.append(f"camera feed is {cam_age:.0f} s old" if cam_age is not None else "no camera feed")
        verified = cam_fresh and cam_says and not (loop_fresh and not loop_says and not model_says)
        return {"status": "VERIFIED" if verified else "UNVERIFIED", "confidence": round(conf, 2),
                "inputs": inputs, "reasons": reasons, "stationary_tracks": [t.id for t in stat]}

    # --------------------------------------------------------------- alerts
    def _new_id(self, prefix):
        self.alert_seq += 1
        return f"{prefix}-{self.alert_seq:03d}"

    def _obstruction_candidate(self, source):
        tr = self.trust()
        T = self.clock
        stat = [self.tracks[i] for i in tr["stationary_tracks"] if i in self.tracks]
        t = max(stat, key=lambda t: T - t.stat_since) if stat else None
        if t is not None and t.ww_fired:
            # the stopped vehicle is the wrong-way car we already alerted on: same incident, no second card
            self.active["obstruction"] = "linked:" + t.id
            return []
        f = self.last_features or self.features(T)
        alert = {
            "id": self._new_id("OBS"), "type": "obstruction", "source": source,
            "status": tr["status"], "confidence": tr["confidence"],
            "urgency": "HIGH" if tr["status"] == "VERIFIED" else "REVIEW",
            "title": "Emergency access lane blocked" if tr["status"] == "VERIFIED" else "Possible obstruction: unverified, needs review",
            "location": "Emergency access lane, mouth at junction J1",
            "evidence_ts": T, "recv": self.now, "age_at_alert_s": round(self.now - T, 3),
            "track": ({"id": t.id, "kind": t.kind, "x": t.hist[-1][1], "y": t.hist[-1][2],
                       "kmh": round(t.v * 3.6, 1), "stationary_s": round(T - t.stat_since, 1)} if t else None),
            "trust": tr, "score": round(self.last_score, 3), "features": f,
            "explain": self.model.explain(f) if self.model else [],
            "camera": "CAM-01",
        }
        self.active["obstruction"] = alert["id"]
        self.active_alert = alert
        return [alert]

    def _wrong_way_alert(self, t, msg):
        ts = msg["ts"]
        age = self.now - ts
        travelled = abs(t.hist[-1][2] - (t.lane_entry_y if t.lane_entry_y is not None else t.hist[-1][2]))
        return {
            "id": self._new_id("WW"), "type": "wrong_way", "source": "rule",
            "status": "VERIFIED", "late": age > STALE_S, "confidence": round(min(0.99, 0.75 + 0.2 * t.conf), 2),
            "urgency": "CRITICAL", "title": "Wrong-way vehicle in emergency lane",
            "location": "Emergency access lane, heading south against one-way flow",
            "evidence_ts": ts, "recv": self.now, "age_at_alert_s": round(age, 3),
            "track": {"id": t.id, "kind": t.kind, "x": t.hist[-1][1], "y": t.hist[-1][2],
                      "kmh": round(t.v * 3.6, 1), "heading_deg": round(math.degrees(t.h)),
                      "lane_dir_deg": round(math.degrees(math.atan2(self.emerg["dir"][1], self.emerg["dir"][0]))),
                      "samples": t.ww, "travelled_in_lane_m": round(travelled, 1),
                      "trail": [[round(h[1], 2), round(h[2], 2)] for h in t.hist]},
            "trust": {"status": "VERIFIED", "inputs": [
                {"sensor": "CAM-01", "age_s": round(age, 3), "fresh": age <= STALE_S,
                 "says": f"{t.ww} consecutive samples heading against lane", "claim": True, "weight": 1.0}],
                "reasons": ([f"evidence arrived {age:.1f} s after capture"] if age > STALE_S else [])},
            "camera": "CAM-01",
        }

    def resolve(self, alert_type):
        if alert_type == "obstruction":
            if self.active_alert:
                self.active_alert["closed"] = True
            self.active["obstruction"] = None
            self.anom_run = 0

    def status(self):
        """Compact live state for the console."""
        sens = {}
        for sid, s in self.sensors.items():
            sens[sid] = {"age_s": round(self.now - s["msg"]["ts"], 2), "stale": self.now - s["msg"]["ts"] > STALE_S}
        amb = self.sensors.get("AMB-FEED")
        ambulances = amb["msg"]["units"] if amb and self.now - amb["msg"]["ts"] < 5 else []
        return {"clock": self.clock, "features": self.last_features, "ambulances": ambulances, "score": round(self.last_score, 3),
                "threshold": self.model.threshold if self.model else None, "sensors": sens,
                "naive_active": self.naive_active, "naive_count": self.naive_count,
                "peds": (self.sensors.get("CAM-01") or {}).get("msg", {}).get("peds", {})}
