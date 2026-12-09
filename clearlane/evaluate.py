"""Measure the three numbers on the metrics panel from our own synthetic runs.

  python -m clearlane.evaluate          (writes models/metrics.json)

- False alarms: 50 noisy normal runs (S0/S3/S4 variants, unseen seeds). Any
  ClearLane alert counts, unverified ones included. Compared with the naive
  rule "any vehicle under 10 km/h for 5 s" on the same runs.
- Recall and latency: 10 blocked-lane (S1) and 10 wrong-way (S2) variants.
- Also runs the 8 named scenarios and checks each gives its expected result.
"""
import json
import os
import random
import statistics
import time

from .model import load_model, train, normal_variant, incident_variant, run_fast, MODEL_PATH
from .sim import load_site, load_scenario, ROOT

OUT = os.path.join(ROOT, "models", "metrics.json")


def alerts_of(outs):
    return [o for o in outs if o.get("type") in ("obstruction", "wrong_way")]


def main(n_normal=50, n_inc=10, seed=99):
    site = load_site()
    model = load_model() or train()
    rng = random.Random(seed)
    t0 = time.time()
    fa_cl, fa_naive, fa_runs = 0, 0, []
    for i in range(n_normal):
        sc = normal_variant(rng, 900 + i)
        edge, sim, outs = run_fast(site, sc, model)
        a = alerts_of(outs)
        fa_cl += len(a)
        fa_naive += edge.naive_count
        if a:
            fa_runs.append({"id": sc["id"], "alerts": [x["title"] for x in a]})
    lat = {"obstruction": [], "wrong_way": []}
    caught = {"obstruction": 0, "wrong_way": 0}
    tp = fp_inc = 0
    for kind in ("obstruction", "wrong_way"):
        for i in range(n_inc):
            sc = incident_variant(rng, i, kind)
            edge, sim, outs = run_fast(site, sc, model, latency_s=0.02)
            truth = [t for t in sim.truth if t["type"] == kind]
            a = [x for x in alerts_of(outs) if x["type"] == kind and x["status"] == "VERIFIED"]
            ups = [u for u in outs if u.get("type") == "alert_update" and u["status"] == "VERIFIED"]
            if not a and ups:
                a = [{"recv": ups[0]["recv"]}]
            if truth and a:
                caught[kind] += 1
                tp += 1
                lat[kind].append(a[0]["recv"] - truth[0]["t"])
            fp_inc += len([x for x in alerts_of(outs) if x["type"] != kind])
    named = {}
    for sid in ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7"]:
        sc = load_scenario(sid)
        edge, sim, outs = run_fast(site, sc, model)
        a = alerts_of(outs)
        got = "none" if not a else ("unverified" if all(x["status"] == "UNVERIFIED" for x in a) else "alert")
        named[sid] = {"expect": sc["expect"], "got": got, "ok": got == sc["expect"], "naive_alerts": edge.naive_count,
                      "alerts": [{"title": x["title"], "status": x["status"], "t": x["recv"]} for x in a],
                      "truth": sim.truth}
    total_alerts = tp + fa_cl + fp_inc
    m = {
        "generated": time.strftime("%Y-%m-%d %H:%M"),
        "network": "5G profile, fixed 20 ms for repeatability",
        "false_alarms": {"runs": n_normal, "clearlane": fa_cl, "naive_rule": fa_naive,
                         "naive_rule_def": "any vehicle under 10 km/h for 5 s", "clearlane_runs_with_alerts": fa_runs},
        "recall": {k: {"caught": caught[k], "of": n_inc} for k in caught},
        "precision": round(tp / total_alerts, 3) if total_alerts else None,
        "latency_s": {k: ({"median": round(statistics.median(v), 2), "max": round(max(v), 2)} if v else None)
                      for k, v in lat.items()},
        "named_scenarios": named,
        "model": json.load(open(MODEL_PATH.replace(".joblib", ".calibration.json")))["trained_on"],
        "runtime_s": round(time.time() - t0, 1),
    }
    json.dump(m, open(OUT, "w"), indent=1)
    print(json.dumps({k: v for k, v in m.items() if k != "named_scenarios"}, indent=1))
    for sid, r in named.items():
        print(sid, "expect", r["expect"], "got", r["got"], "OK" if r["ok"] else "MISMATCH", "naive", r["naive_alerts"],
              [(a["title"], round(a["t"], 1)) for a in r["alerts"]], r["truth"])
    return m


if __name__ == "__main__":
    main()
