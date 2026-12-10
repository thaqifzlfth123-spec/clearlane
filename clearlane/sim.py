"""Seeded traffic simulator for a site config.

Moves synthetic vehicles along the site's paths with simple car following (IDM),
runs the signal cycle, walks pedestrians over the crossings, and emits the
sensor messages the edge node receives: camera tracks (CAM-*), inductive loops
(LOOP-*) and the signal controller (SIG-*), all at 5 Hz.

Everything is synthetic. The same scenario + seed always gives the same run.
"""
import json
import math
import os
import random

from .geometry import Path, point_in_poly, in_rect, angle_diff

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DT = 0.1            # physics step, s
EMIT_EVERY = 2      # sensor messages every 2 steps = 5 Hz
KMH = 1 / 3.6

DIMS = {"car": (4.5, 1.8), "van": (5.4, 2.0), "ambulance": (6.2, 2.2)}


def load_site(path=None):
    path = path or os.environ.get("CLEARLANE_SITE") or os.path.join(ROOT, "config", "site_hospital.json")
    with open(path) as f:
        site = json.load(f)
    site["_paths"] = {k: Path(k, v) for k, v in site["paths"].items()}
    # stop-line arc lengths per path
    site["_stops"] = {}
    for name, p in site["_paths"].items():
        stops = []
        for sl in site["signal"]["stop_lines"]:
            stops += p.crossings(sl["a"], sl["b"], sl["dir"])
        site["_stops"][name] = sorted(stops)
    return site


def load_scenario(sid):
    with open(os.path.join(ROOT, "config", "scenarios", f"{sid}.json")) as f:
        return json.load(f)


def list_scenarios():
    d = os.path.join(ROOT, "config", "scenarios")
    out = []
    for fn in sorted(os.listdir(d)):
        if fn.endswith(".json"):
            s = json.load(open(os.path.join(d, fn)))
            out.append({k: s.get(k) for k in ("id", "name", "description", "step", "expect", "duration")})
    return out


class Signal:
    def __init__(self, cfg, offset):
        self.g, self.a, self.r = cfg["green_s"], cfg["amber_s"], cfg["red_s"]
        self.cycle = self.g + self.a + self.r
        self.offset = offset

    def state(self, t):
        pos = (t + self.offset) % self.cycle
        if pos < self.g:
            return "green", pos, self.g - pos
        if pos < self.g + self.a:
            return "amber", pos - self.g, self.g + self.a - pos
        return "red", pos - self.g - self.a, self.cycle - pos


class Vehicle:
    __slots__ = ("id", "kind", "path", "s", "v", "v_des", "L", "W", "x", "y", "h",
                 "stop_s", "dwell_s", "dwell_left", "dwelling", "incident", "ignore_signal",
                 "stop_at_end", "stopped_since", "entered_lane_at", "done", "pause_used", "drop_ped")

    def __init__(self, vid, kind, path, v_des, **kw):
        self.id = vid
        self.kind = kind
        self.path = path
        self.s = 0.0
        self.v_des = v_des
        self.v = v_des * 0.9
        self.L, self.W = DIMS.get(kind, DIMS["car"])
        self.stop_s = None
        self.dwell_s = None
        self.dwell_left = 0.0
        self.dwelling = False
        self.incident = kw.get("incident")
        self.ignore_signal = kind == "ambulance"
        self.stop_at_end = kw.get("stop_at_end", False)
        self.stopped_since = None
        self.entered_lane_at = None
        self.done = False
        self.pause_used = False
        self.drop_ped = kw.get("drop_ped", False)     # a passenger gets out when the car stops (drop-off)
        self.x, self.y, self.h = path.at(0)


class Sim:
    def __init__(self, site, scenario, variant=None):
        self.site = site
        self.sc = dict(scenario)
        if variant:
            self.sc.update(variant)
        self.rng = random.Random(self.sc.get("seed", 1))
        self.srng = random.Random(self.sc.get("seed", 1) * 7919 + 3)   # sensor noise
        self.signal = Signal(site["signal"], self.sc.get("signal_offset", 0))
        if "red_s" in self.sc:
            self.signal.r = self.sc["red_s"]
            self.signal.cycle = self.signal.g + self.signal.a + self.signal.r
        self.t = -float(self.sc.get("warmup", 0))
        self.step_n = 0
        self.vehicles = []
        self.peds = []
        self.next_id = 1
        self.pending = {k: 0 for k in self.sc.get("arrivals", {})}
        self.scripted = sorted(self.sc.get("scripted", []), key=lambda s: s["t"])
        self.events = [dict(e) for e in self.sc.get("events", [])]
        self.caps = []
        self.faults = {}
        self.amb_units = [dict(u, vehicle=None, status="inbound") for u in self.sc.get("ambulance_inbound", [])]
        self.truth = []          # ground-truth incident events (for metrics, never used by the edge)
        self.incident_cleared = False
        self.loop_state = {k: {"occ_since": None} for k in site["loops"]}
        self.lane_poly = site["lanes"]["emergency_lane"]["poly"]
        self.speed_scale = self.sc.get("driver_speed_scale", 1.0)
        self.amb_pause = self.sc.get("ambulance_pause_s")       # used by noisy normal runs
        while self.t < -1e-9:
            self._step()

    # ------------------------------------------------------------------ physics
    def _zone_limit(self, x, y):
        lim = 1e9
        for z in self.site["speed_zones"]:
            if in_rect(x, y, z["rect"]):
                lim = min(lim, z["kmh"] * KMH)
        for c in self.caps:
            if in_rect(x, y, c["rect"]):
                lim = min(lim, c["kmh"] * KMH)
        return lim

    def _spawn(self, path_name, kind="car", kmh=None, **kw):
        p = self.site["_paths"][path_name]
        s0 = p.nearest_s(*kw["start_at"]) if kw.get("start_at") else 0.0   # scripted cars may start part-way along
        sx, sy, _ = p.at(s0)
        clear = 9
        for o in self.vehicles:
            if math.hypot(o.x - sx, o.y - sy) < clear:
                return None
        if kmh is None:
            kmh = self.rng.gauss(33.5, 2.2) * self.speed_scale
            kind = "van" if self.rng.random() < 0.15 else kind
        v = Vehicle(f"V{self.next_id}", kind, p, kmh * KMH, **kw)
        self.next_id += 1
        if s0:
            v.s = s0
            v.x, v.y, v.h = p.at(s0)
        if kw.get("dwell_at"):
            da = kw["dwell_at"]
            v.dwell_s = p.length if da == "end" else p.nearest_s(*da)   # "end" = wait at the end of the path
            v.dwell_left = kw.get("dwell_s", 30)
        if v.stop_at_end:
            v.stop_s = p.length
        if kind == "ambulance" and self.amb_pause:
            v.dwell_s = p.nearest_s(63.5, 30)
            v.dwell_left = self.amb_pause
        self.vehicles.append(v)
        return v

    def _leader_terms(self, v, phase):
        """List of (gap, lead_speed, s0) obstacles ahead of v."""
        out = []
        ch, sh = math.cos(v.h), math.sin(v.h)
        for o in self.vehicles:
            if o is v:
                continue
            dx, dy = o.x - v.x, o.y - v.y
            if abs(dx) > 45 or abs(dy) > 45:
                continue
            proj = dx * ch + dy * sh
            if proj <= 0:
                continue
            lat = abs(-dx * sh + dy * ch)
            if lat > 1.9:
                continue
            hd = angle_diff(o.h, v.h)
            if hd < 1.05:
                out.append((proj - (v.L + o.L) / 2, o.v, 2.0))
            elif hd > 2.1:
                out.append((proj - (v.L + o.L) / 2, 0.0, 3.0))
        if not v.ignore_signal and phase != "green":
            for st in self.site["_stops"][v.path.name]:
                d = st - (v.s + v.L / 2)
                if -0.3 < d < 70:
                    if phase == "amber" and d < v.v * v.v / 6 + 1:
                        break
                    out.append((max(d, 0.01), 0.0, 0.6))
                    break
        if v.stop_s is not None and v.stop_s - v.s < 80:
            out.append((max(v.stop_s - v.s, 0.01), 0.0, 0.2))
        if v.dwell_s is not None and v.dwell_left > 0 and not v.dwelling and v.dwell_s - v.s < 60:
            out.append((max(v.dwell_s - v.s, 0.01), 0.0, 0.2))
        return out

    def _step(self):
        t = self.t
        phase, _, _ = self.signal.state(t)
        # scripted vehicles
        while self.scripted and self.scripted[0]["t"] <= t + 1e-9:
            s = self.scripted.pop(0)
            v = self._spawn(s["path"], s.get("kind", "car"), s.get("kmh", 30),
                            incident=s.get("incident"), stop_at_end=s.get("stop_at_end", False),
                            dwell_at=s.get("dwell_at"), dwell_s=s.get("dwell_s"), drop_ped=s.get("drop_ped", False), start_at=s.get("start_at"))
            if v is None:       # entry blocked: retry next step
                s["t"] = t + DT
                self.scripted.insert(0, s)
                break
        # inbound ambulances from the dispatch feed appear on the map at arrive_t
        for u in self.amb_units:
            if u["vehicle"] is None and t >= u["arrive_t"]:
                v = self._spawn("emerg_in", "ambulance", u.get("kmh", 40))
                if v is not None:
                    u["vehicle"] = v.id
        # random arrivals
        for path, rate in self.sc.get("arrivals", {}).items():
            if self.rng.random() < rate / 60 * DT:
                self.pending[path] += 1
            if self.pending[path] and self._spawn(path):
                self.pending[path] -= 1
        # time-triggered events
        for e in self.events:
            if e.get("t") is not None and not e.get("_done") and t >= e["t"]:
                e["_done"] = True
                self._fire(e)
        # move vehicles
        A, B, T = 1.6, 2.8, 1.1
        for v in self.vehicles:
            if v.dwelling:
                v.dwell_left -= DT
                if v.dwell_left <= 0:
                    v.dwelling = False
                    v.dwell_s = None
                continue
            ax, ay, _ = v.path.at(v.s + 8)
            v0 = min(v.v_des, self._zone_limit(v.x, v.y), self._zone_limit(ax, ay) * 1.15)
            acc = A * (1 - (v.v / max(v0, 0.3)) ** 4)
            for gap, vl, s0 in self._leader_terms(v, phase):
                ss = s0 + max(0.0, v.v * T + v.v * (v.v - vl) / (2 * math.sqrt(A * B)))
                acc = min(acc, A * (1 - (v.v / max(v0, 0.3)) ** 4 - (ss / max(gap, 0.05)) ** 2))
            acc = max(-7.5, min(A, acc))
            v.v = max(0.0, v.v + acc * DT)
            v.s += v.v * DT
            if v.dwell_s is not None and v.dwell_left > 0 and v.s >= v.dwell_s - 0.6 and v.v < 0.6:
                v.v = 0.0
                v.dwelling = True
                if v.drop_ped:          # the passenger walks from the car door to the hospital entrance
                    v.drop_ped = False
                    self.peds.append({"c": None, "axis": "y", "pos": v.y, "end": 9.0, "lat": v.x + 2.6, "v": -1.4})
            if v.stop_s is not None and v.s >= v.stop_s - 0.4:
                v.s = min(v.s, v.stop_s)
                if v.v < 0.5:
                    v.v = 0.0
            v.x, v.y, v.h = v.path.at(v.s)
            # ground truth incident bookkeeping
            if v.incident == "wrong_way" and v.entered_lane_at is None and point_in_poly(v.x, v.y, self.lane_poly):
                v.entered_lane_at = (t, v.y)
                self._truth("wrong_way", t, v)
            if v.incident == "obstruction" and v.stopped_since is None and v.stop_s is not None \
                    and v.s >= v.stop_s - 0.5 and v.v < 0.3:
                v.stopped_since = t
                self._truth("obstruction", t, v)
            if v.s >= v.path.length - 0.01 and not v.stop_at_end:
                v.done = True
        self.vehicles = [v for v in self.vehicles if not v.done]
        self._step_peds()
        self.t = round(t + DT, 6)
        self.step_n += 1

    def _truth(self, typ, t, v):
        self.truth.append({"type": typ, "t": round(t, 2), "vehicle": v.id})
        for e in self.events:
            if e.get("on") == "incident_start" and not e.get("_done"):
                e["_done"] = True
                self._fire(e)

    def _fire(self, e):
        if e["type"] == "speed_cap":
            self.caps.append({"rect": e["rect"], "kmh": e["kmh"]})
        elif e["type"] == "sensor_fault":
            self.faults[e["sensor"]] = {"since": self.t, "ts": round(self.t - e["age_s"], 2),
                                        "value": e["value"], "mode": e["mode"]}

    def _step_peds(self):
        for cid, rate in self.sc.get("peds", {}).items():
            if self.rng.random() < rate / 60 * DT:
                c = self.site["crossings"][cid]
                xs = [p[0] for p in c["poly"]]
                ys = [p[1] for p in c["poly"]]
                fwd = self.rng.random() < 0.5
                if c["axis"] == "x":
                    a, b = (min(xs), max(xs)) if fwd else (max(xs), min(xs))
                    lat = self.rng.uniform(min(ys) + 0.5, max(ys) - 0.5)
                else:
                    a, b = (min(ys), max(ys)) if fwd else (max(ys), min(ys))
                    lat = self.rng.uniform(min(xs) + 0.5, max(xs) - 0.5)
                self.peds.append({"c": cid, "axis": c["axis"], "pos": a, "end": b, "lat": lat,
                                  "v": self.rng.uniform(1.0, 1.5) * (1 if b > a else -1)})
        for p in self.peds:
            p["pos"] += p["v"] * DT
        self.peds = [p for p in self.peds if (p["end"] - p["pos"]) * p["v"] > 0]

    # ------------------------------------------------------------------ public
    def incident_drive_off(self):
        """The driver sees the marshal and moves on: incident vehicles leave the lane (the console animates them away).
        The lane is only reported clear once the marshal taps "Lane is clear" (clear_incident)."""
        self.vehicles = [v for v in self.vehicles if not v.incident or v.kind == "ambulance"]
        self.caps = []

    def clear_incident(self):
        """Marshal reports the lane cleared: incident vehicles leave, squeeze-past caps lift."""
        self.vehicles = [v for v in self.vehicles if not v.incident or v.kind == "ambulance"]
        self.caps = []
        self.faults = {}
        self.incident_cleared = True

    def step(self):
        """Advance one sensor period (0.2 s). Returns the list of sensor messages emitted."""
        for _ in range(EMIT_EVERY):
            self._step()
        return self.sensor_messages()

    def ped_xy(self, p):
        return (p["pos"], p["lat"]) if p["axis"] == "x" else (p["lat"], p["pos"])

    def frame(self):
        phase, el, rem = self.signal.state(self.t)
        return {
            "t": round(self.t, 2),
            "signal": {"phase": phase, "remaining": round(rem, 1)},
            "vehicles": [{"id": v.id, "x": round(v.x, 2), "y": round(v.y, 2), "h": round(v.h, 3),
                          "kmh": round(v.v * 3.6, 1), "kind": v.kind, "L": v.L, "W": v.W,
                          "incident": v.incident} for v in self.vehicles],
            "peds": [[round(c, 2) for c in self.ped_xy(p)] for p in self.peds],
        }

    def sensor_messages(self):
        t = round(self.t, 2)
        msgs = []
        for cid, cam in self.site["cameras"].items():
            tracks = []
            for v in self.vehicles:
                if point_in_poly(v.x, v.y, cam["covers"]):
                    tracks.append({"id": f"{cid[-2:]}-{v.id[1:]}", "x": round(v.x + self.srng.gauss(0, 0.12), 2),
                                   "y": round(v.y + self.srng.gauss(0, 0.12), 2), "kind": v.kind,
                                   "conf": round(min(0.99, self.srng.uniform(0.86, 0.99)), 2)})
            peds = {}
            for cxid, c in self.site["crossings"].items():
                n = sum(1 for p in self.peds if p["c"] == cxid and point_in_poly(*self.ped_xy(p), cam["covers"]))
                if any(point_in_poly(px, py, cam["covers"]) for px, py in c["poly"]):
                    peds[cxid] = n
            msgs.append({"sensor": cid, "kind": "camera", "ts": t, "tracks": tracks, "peds": peds})
        for lid, lp in self.site["loops"].items():
            if lid in self.faults:
                f = self.faults[lid]
                msgs.append({"sensor": lid, "kind": "loop", "ts": f["ts"], **f["value"]})
                continue
            occ = [v for v in self.vehicles if in_rect(v.x, v.y, lp["rect"])]
            st = self.loop_state[lid]
            if occ:
                st["occ_since"] = st["occ_since"] if st["occ_since"] is not None else t
            else:
                st["occ_since"] = None
            msgs.append({"sensor": lid, "kind": "loop", "ts": t, "occupied": bool(occ),
                         "occupied_for_s": round(t - st["occ_since"], 1) if occ else 0.0,
                         "speed_kmh": round(min(v.v for v in occ) * 3.6, 1) if occ else None})
        if self.amb_units and self.step_n % 10 == 0:          # ambulance dispatch feed, 1 Hz
            units = []
            ent = self.site["_paths"]["emerg_in"]
            for u in self.amb_units:
                if t < u.get("announce_t", -1e9) or u["status"] == "arrived":
                    continue
                if u["vehicle"] is None:
                    units.append({"id": u["id"], "status": "inbound" if t < u["arrive_t"] else "held",
                                  "eta_s": round(u["arrive_t"] - t + ent.length / 11, 1) if t < u["arrive_t"] else None})
                    continue
                v = self.vehicle(u["vehicle"])
                if v is None:
                    u["status"] = "arrived"
                    continue
                held = v.v < 0.5 and v.s > 5
                units.append({"id": u["id"], "status": "held" if held else "on_site",
                              "eta_s": None if held else round((v.path.length - v.s) / max(v.v, 3), 1),
                              "x": round(v.x, 1), "y": round(v.y, 1)})
            msgs.append({"sensor": "AMB-FEED", "kind": "ambulance", "ts": t, "units": units})
        phase, el, rem = self.signal.state(self.t)
        msgs.append({"sensor": self.site["signal"]["id"], "kind": "signal", "ts": t,
                     "phase": phase, "elapsed_s": round(el, 1), "remaining_s": round(rem, 1)})
        return msgs

    def vehicle(self, vid):
        for v in self.vehicles:
            if v.id == vid:
                return v
        return None
