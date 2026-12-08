"""Diversion check: enumerate ambulance routes on the site's road graph, drop blocked
edges, and reject any route that crosses a pedestrian crossing that is busy right
now (live count from CAM-01). Picks the fastest route that passes."""
import math


def _paths(adj, a, b, seen=None):
    seen = (seen or []) + [a]
    if a == b:
        yield seen
        return
    for n, e in adj.get(a, []):
        if n not in seen:
            yield from _paths(adj, n, b, seen)


def check(site, blocked_edges, ped_counts):
    g = site["road_graph"]
    nodes = g["nodes"]
    edges = {e["id"]: e for e in g["edges"]}
    adj = {}
    for e in g["edges"]:
        adj.setdefault(e["a"], []).append((e["b"], e))
    names = g.get("route_names", {})
    routes = []
    for p in _paths(adj, g["origin"], g["destination"]):
        es = []
        for a, b in zip(p[:-1], p[1:]):
            es.append(next(e for n, e in adj[a] if n == b))
        length = sum(math.dist(nodes[e["a"]], nodes[e["b"]]) for e in es)
        eta = sum(math.dist(nodes[e["a"]], nodes[e["b"]]) / (e["kmh"] / 3.6) for e in es)
        name = next((names[e["id"]] for e in es if e["id"] in names), " / ".join(e["name"] for e in es))
        r = {"id": "R-" + "-".join(e["id"] for e in es if e["id"] in names) or "R", "name": name,
             "edges": [e["id"] for e in es], "length_m": round(length), "eta_s": round(eta, 1),
             "polyline": [nodes[n] for n in p], "status": "ok", "reason": None, "crossings": []}
        for e in es:
            for c in e.get("crossings", []):
                n = ped_counts.get(c, 0)
                thr = site["crossings"][c].get("busy_threshold", 6)
                r["crossings"].append({"id": c, "peds": n, "busy": n >= thr})
        if any(e in blocked_edges for e in r["edges"]):
            r["status"] = "blocked"
            r["reason"] = "Uses the blocked emergency access lane"
        elif any(c["busy"] for c in r["crossings"]):
            c = next(c for c in r["crossings"] if c["busy"])
            r["status"] = "rejected"
            r["reason"] = (f"Crosses {site['crossings'][c['id']]['label']} with {c['peds']} pedestrians on it now "
                           f"(busy at {site['crossings'][c['id']].get('busy_threshold', 6)}+)")
        routes.append(r)
    routes.sort(key=lambda r: r["eta_s"])
    ok = [r for r in routes if r["status"] == "ok"]
    if ok:
        ok[0]["status"] = "recommended"
        base = min(r["eta_s"] for r in routes if r["status"] != "blocked")
        ok[0]["delta_s"] = round(ok[0]["eta_s"] - base, 1)
    return {"routes": routes, "recommended": ok[0]["id"] if ok else None,
            "fastest_unsafe": next((r["id"] for r in routes if r["status"] == "rejected"), None)}
