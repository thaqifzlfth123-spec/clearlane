"""Obstruction model: an Isolation Forest trained on synthetic 'normal day' runs.

Normal days include red-light queues, long reds, slow drivers, drop-offs up to
85 s and ambulances pausing briefly in the emergency lane. The model learns what
that looks like across all six features together, so a queue at a red light or
a car in the drop-off bay is normal, but a queue that persists into the green
while something sits in the emergency lane is not.

Train:   python -m clearlane.model
"""
import json
import os
import random

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest

from .edge import Edge, FEATURES, FEATURE_LABELS
from .sim import Sim, load_site, load_scenario, ROOT

MODEL_PATH = os.path.join(ROOT, "models", "obstruction_iforest.joblib")
CALIB_PATH = os.path.join(ROOT, "models", "obstruction_iforest.calibration.json")


class ObstructionModel:
    def __init__(self, forest, calib):
        self.forest = forest
        self.calib = calib
        self.threshold = 0.6

    def vec(self, f):
        return np.array([[f[k] for k in FEATURES]], dtype=float)

    def raw(self, f):
        return float(-self.forest.score_samples(self.vec(f))[0])

    def anomaly(self, f):
        c = self.calib
        a = 0.2 + 0.4 * (self.raw(f) - c["raw_p50"]) / (c["raw_thr"] - c["raw_p50"])
        return float(min(1.0, max(0.0, a)))

    def explain(self, f):
        out = []
        for k in FEATURES:
            st = self.calib["features"][k]
            v = f[k]
            if k in ("is_green",):
                continue
            if v > st["p99"] + 1e-9:
                out.append({"feature": k, "label": FEATURE_LABELS[k], "value": v, "normal_p99": st["p99"],
                            "text": f"{FEATURE_LABELS[k]}: {v:g} (normal-day 99th percentile {st['p99']:g})"})
            elif v < st["p1"] - 1e-9:
                out.append({"feature": k, "label": FEATURE_LABELS[k], "value": v, "normal_p1": st["p1"],
                            "text": f"{FEATURE_LABELS[k]}: {v:g} (normal-day 1st percentile {st['p1']:g})"})
        if f["is_green"] and f["queue_len"] >= 3 and f["green_elapsed_s"] >= 12:
            out.append({"feature": "queue_in_green", "label": "queue persisting into green",
                        "text": f"{f['queue_len']} vehicles still queued {f['green_elapsed_s']:.0f} s into green"})
        return out


def load_model():
    if not os.path.exists(MODEL_PATH):
        return None
    return ObstructionModel(joblib.load(MODEL_PATH), json.load(open(CALIB_PATH)))


# ---------------------------------------------------------------- variants
def normal_variant(rng, i):
    base = rng.choice(["S0", "S3", "S4"])
    sc = load_scenario(base)
    k = rng.uniform(0.6, 1.5)
    sc["arrivals"] = {p: round(r * k * rng.uniform(0.8, 1.2), 2) for p, r in sc["arrivals"].items()}
    sc["seed"] = 10_000 + i
    sc["duration"] = 60
    sc["red_s"] = rng.choice([36, 36, 45, 55, 60])
    sc["signal_offset"] = rng.uniform(0, 100)
    sc["driver_speed_scale"] = rng.choice([1.0, 1.0, 0.9, 0.8])
    sc["peds"] = {"P1": rng.uniform(1, 8), "P2": rng.uniform(1, 12)}
    scripted = []
    for _ in range(rng.choice([0, 1, 1, 2, 2])):
        scripted.append({"t": rng.uniform(-15, 20), "path": "east_dropoff", "kind": "car", "kmh": 32,
                         "dwell_at": [87.5, rng.uniform(26, 36)], "dwell_s": rng.uniform(10, 85)})
    if rng.random() < 0.5:
        scripted.append({"t": rng.uniform(0, 40), "path": "emerg_in", "kind": "ambulance", "kmh": 36})
        sc["ambulance_pause_s"] = rng.choice([None, rng.uniform(1.5, 4)])
    sc["scripted"] = scripted
    sc["events"] = []
    sc["id"] = f"N{i}-{base}"
    return sc


def incident_variant(rng, i, kind):
    sc = load_scenario("S1" if kind == "obstruction" else "S2")
    k = rng.uniform(0.7, 1.4)
    sc["arrivals"] = {p: round(r * k, 2) for p, r in sc["arrivals"].items()}
    sc["seed"] = 50_000 + i
    sc["signal_offset"] = rng.uniform(0, 80)
    sc["driver_speed_scale"] = rng.choice([1.0, 0.9])
    for s in sc["scripted"]:
        if s.get("incident"):
            s["t"] = rng.uniform(0, 10)
            s["kmh"] = rng.uniform(18, 32)
    sc["duration"] = 80 if kind == "obstruction" else 40
    sc["id"] = f"I{i}-{kind}"
    return sc


def run_fast(site, sc, model=None, latency_s=0.02):
    """Run a scenario as fast as possible with a fixed network latency. Returns (edge, sim, outputs)."""
    sim = Sim(site, sc)
    edge = Edge(site, model)
    outs = []
    while sim.t < sc["duration"] - 1e-9:
        for m in sim.step():
            for o in edge.ingest(m, sim.t + latency_s):
                o["_sim_t"] = sim.t
                outs.append(o)
    return edge, sim, outs


def train(n_runs=240, seed=7):
    site = load_site()
    rng = random.Random(seed)
    X = []
    for i in range(n_runs):
        edge, _, _ = run_fast(site, normal_variant(rng, i))
        X += [[f[k] for k in FEATURES] for _, f in edge.feature_log[3:]]
    X = np.array(X, dtype=float)
    forest = IsolationForest(n_estimators=300, max_samples=512, random_state=seed).fit(X)
    raw = -forest.score_samples(X)
    calib = {
        "trained_on": f"{n_runs} synthetic normal-day runs (S0/S3/S4 variants), {len(X)} one-second windows",
        "features": {k: {"p1": float(np.percentile(X[:, j], 1)), "p50": float(np.percentile(X[:, j], 50)),
                         "p99": float(np.percentile(X[:, j], 99)), "max": float(X[:, j].max())}
                     for j, k in enumerate(FEATURES)},
        "raw_p50": float(np.percentile(raw, 50)),
        "raw_thr": float(np.percentile(raw, 99.7)),
        "n_windows": int(len(X)),
    }
    os.makedirs(os.path.dirname(MODEL_PATH), exist_ok=True)
    joblib.dump(forest, MODEL_PATH)
    json.dump(calib, open(CALIB_PATH, "w"), indent=1)
    print(f"trained on {len(X)} windows; raw p50={calib['raw_p50']:.3f} thr={calib['raw_thr']:.3f}")
    return ObstructionModel(forest, calib)


if __name__ == "__main__":
    train()
