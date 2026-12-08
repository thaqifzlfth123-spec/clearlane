"""Offline: turn a real traffic clip into ClearLane input, then score it with the SAME model.

This runs once on a laptop (it needs YOLO, so it is too heavy for the free web host).
It writes two small files that the console plays back:
    web/real/<name>.mp4    the clip, re-encoded small (no audio)
    web/real/<name>.json   detection boxes per frame + ClearLane's verdict per second

    pip install -r tools/requirements-video.txt
    python tools/realvideo.py tools/clips/<name>.json            # clip config, see README

Pipeline
  1. YOLO11 (Ultralytics, COCO weights) finds cars, buses, trucks and motorbikes in every frame.
  2. ByteTrack gives each vehicle an id that sticks from frame to frame.
  3. The bottom-centre of each box is mapped to metres on the road with a 4-point homography
     drawn by hand on the clip, so speeds are approximate (+/- 20 %).
  4. Every second we build the same 6 features the edge node builds from the synthetic feed
     and score them with the trained Isolation Forest (models/obstruction_iforest.joblib).
  5. An alert needs 4 anomalous seconds in a row (PERSIST) AND the camera seeing a vehicle
     stopped in the watched zone for 4 s or more, exactly like edge.py.
The clip has no traffic-light feed, so we tell the model the light might be red (is_green=0),
which is the most forgiving case: queues are treated as normal.
"""
import json
import math
import os
import subprocess
import sys
from collections import defaultdict, deque

import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
from clearlane.edge import FEATURES, PERSIST, STATIONARY, QUEUE_KMH, NAIVE_KMH, NAIVE_HOLD_S  # noqa: E402
from clearlane.geometry import point_in_poly  # noqa: E402
from clearlane.model import load_model  # noqa: E402

VEHICLES = {2: "car", 3: "motorbike", 5: "bus", 7: "truck"}
OUT_FPS = 10            # boxes stored 10 times a second; the console interpolates between them
CAM_CLAIM_S = 4.0       # camera must see the vehicle stopped this long (same as edge.trust)


def encode(cfg, src, dst):
    vf = f"scale={cfg.get('width', 640)}:-2"
    cmd = ["ffmpeg", "-v", "error", "-y"]
    if cfg.get("start") is not None:
        cmd += ["-ss", str(cfg["start"])]
    cmd += ["-i", src]
    if cfg.get("duration"):
        cmd += ["-t", str(cfg["duration"])]
    cmd += ["-vf", vf, "-an", "-c:v", "libx264", "-preset", "slow", "-crf", str(cfg.get("crf", 30)),
            "-pix_fmt", "yuv420p", "-movflags", "+faststart", dst]
    subprocess.run(cmd, check=True)


def homography(cfg):
    import cv2
    src = np.array(cfg["homography"]["image_px"], dtype=np.float32)
    dst = np.array(cfg["homography"]["road_m"], dtype=np.float32)
    return cv2.getPerspectiveTransform(src, dst)


def to_m(H, x, y):
    p = H @ np.array([x, y, 1.0])
    return float(p[0] / p[2]), float(p[1] / p[2])


def detect(cfg, video):
    from ultralytics import YOLO
    model = YOLO(cfg.get("weights", "yolo11s.pt"))
    frames = []
    for r in model.track(source=video, stream=True, persist=True, tracker="bytetrack.yaml",
                         classes=list(VEHICLES), conf=cfg.get("conf", 0.25), imgsz=cfg.get("imgsz", 960),
                         verbose=False):
        boxes = []
        b = r.boxes
        if b is not None and b.id is not None:
            for xyxy, tid, c, s in zip(b.xyxy.tolist(), b.id.int().tolist(), b.cls.int().tolist(), b.conf.tolist()):
                boxes.append((tid, VEHICLES.get(c, "car"), *[round(v, 1) for v in xyxy], round(s, 2)))
        frames.append(boxes)
    return frames


def analyse(cfg, frames, fps):
    H = homography(cfg)
    zone, appr = cfg["zone_px"], cfg["approach_px"]
    model = load_model()
    pos = defaultdict(deque)        # id -> deque[(t, xm, ym)]
    stat = {}                       # id -> (since, anchor)
    slow = {}                       # id -> since (naive rule)
    kinds = {}
    out_frames, seconds, events = [], [], []
    speed_win = deque(maxlen=3)
    anom_run, alert_on, naive_n, cl_n = 0, False, 0, 0
    naive = {a: {"on": False, "clear_since": None} for a in ("zone", "appr")}
    first_in_zone = {}
    step = max(1, round(fps / OUT_FPS))
    next_sec = 1.0
    live = {}
    for i, boxes in enumerate(frames):
        t = i / fps
        live = {}
        for tid, kind, x1, y1, x2, y2, conf in boxes:
            kinds[tid] = kind
            gx, gy = (x1 + x2) / 2, y2 - 0.08 * (y2 - y1)      # ground contact point
            xm, ym = to_m(H, gx, gy)
            q = pos[tid]
            q.append((t, xm, ym))
            while q and t - q[0][0] > 1.0:
                q.popleft()
            v = 0.0
            if len(q) >= 3 and t - q[0][0] > 0.4:
                v = math.hypot(xm - q[0][1], ym - q[0][2]) / (t - q[0][0])
            in_zone = point_in_poly(gx, gy, zone)
            in_appr = point_in_poly(gx, gy, appr)
            if in_zone and tid not in first_in_zone:
                first_in_zone[tid] = t
            # stationary with hysteresis, same idea as edge.py
            if tid in stat:
                since, anc = stat[tid]
                if math.hypot(xm - anc[0], ym - anc[1]) > 1.5 and v >= STATIONARY:
                    del stat[tid]
            elif v < STATIONARY and len(q) >= 5:
                stat[tid] = (t, (xm, ym))
            if (in_zone or in_appr) and v * 3.6 < NAIVE_KMH and len(q) >= 5:
                slow.setdefault(tid, t)
            else:
                slow.pop(tid, None)
            live[tid] = dict(kind=kind, box=(x1, y1, x2, y2), v=v, zone=in_zone, appr=in_appr, conf=conf)
        for gone in [k for k in list(stat) if k not in live]:
            del stat[gone]
        for gone in [k for k in list(slow) if k not in live]:
            del slow[gone]
        # naive rule (same as edge.py): any vehicle under 10 km/h for 5 s in a watched area.
        # Counted per area, and it re-arms after 10 s with no slow vehicle there.
        for area, label in (("zone", "in the lane box"), ("appr", "in the queue on the left")):
            sl = [k for k, s0 in slow.items() if t - s0 >= NAIVE_HOLD_S and live.get(k, {}).get(area)]
            st = naive[area]
            if sl:
                st["clear_since"] = None
                if not st["on"]:
                    st["on"] = True
                    naive_n += 1
                    events.append({"t": round(t, 2), "kind": "naive",
                                   "text": f"A simple “slow car” rule would ring the alarm now: a car {label} is under 10 km/h."})
            elif st["on"]:
                st["clear_since"] = st["clear_since"] if st["clear_since"] is not None else t
                if t - st["clear_since"] >= 10:
                    st["on"] = False
        if i % step == 0:
            out_frames.append([round(t, 2), [[k, d["kind"][0], *[round(c) for c in d["box"]], round(d["v"] * 3.6),
                                              1 if d["zone"] else 0,
                                              round(t - stat[k][0], 1) if k in stat and d["zone"] else 0]
                                             for k, d in live.items()]])
        # once per second: features -> Isolation Forest, exactly like edge._score
        while t >= next_sec:
            ap = [d for d in live.values() if d["appr"]]
            inst = sum(d["v"] for d in ap) / len(ap) * 3.6 if ap else 33.0
            speed_win.append(inst)
            es = max([t - stat[k][0] for k, d in live.items() if d["zone"] and k in stat] or [0.0])
            f = {"approach_kmh": round(sum(speed_win) / len(speed_win), 2),
                 "queue_len": sum(1 for d in ap if d["v"] * 3.6 < QUEUE_KMH),
                 "is_green": 0, "green_elapsed_s": 0.0,
                 "emerg_stationary_s": round(es, 1), "bay_dwell_ratio": 0.0}
            a = model.anomaly(f)
            anom_run = anom_run + 1 if a >= model.threshold else 0
            cam_says = es >= CAM_CLAIM_S
            flag = anom_run >= PERSIST and cam_says
            if flag and not alert_on:
                alert_on, cl_n = True, cl_n + 1
                who = max(((t - stat[k][0], k) for k, d in live.items() if d["zone"] and k in stat), default=(0, None))[1]
                events.append({"t": round(next_sec, 2), "kind": "alert", "track": who,
                               "text": f"A {kinds.get(who, 'vehicle')} has not moved in the lane box for {es:.0f} s. ClearLane asks a person to check.",
                               "explain": [e["text"] for e in model.explain(f)]})
            elif not flag and alert_on and es < 1:
                alert_on = False
                events.append({"t": round(next_sec, 2), "kind": "clear", "text": "The stopped cars drove off. The lane is clear again."})
            seconds.append({"t": round(next_sec, 2), "f": f, "score": round(a, 3), "run": anom_run,
                            "cam": cam_says, "alert": alert_on})
            next_sec += 1.0
    return out_frames, seconds, events, {"naive_alerts": naive_n, "clearlane_alerts": cl_n,
                                          "tracks": len(kinds), "threshold": model.threshold, "persist": PERSIST}


def main(cfg_path):
    cfg = json.load(open(cfg_path))
    base = os.path.dirname(os.path.abspath(cfg_path))
    name = cfg["name"]
    out_dir = os.path.join(ROOT, "web", "real")
    os.makedirs(out_dir, exist_ok=True)
    mp4 = os.path.join(out_dir, name + ".mp4")
    src = cfg["source_file"] if os.path.isabs(cfg["source_file"]) else os.path.join(base, cfg["source_file"])
    encode(cfg, src, mp4)
    import cv2
    cap = cv2.VideoCapture(mp4)
    fps = cap.get(cv2.CAP_PROP_FPS)
    W, Hh = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH)), int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    cap.release()
    s = W / cfg["config_width"]          # zone/homography are drawn on a frame of config_width
    for k in ("zone_px", "approach_px"):
        cfg[k] = [[x * s, y * s] for x, y in cfg[k]]
    cfg["homography"]["image_px"] = [[x * s, y * s] for x, y in cfg["homography"]["image_px"]]
    cache = os.path.join(base, "cache", name + ".det.json")     # raw detections, not committed
    if os.path.exists(cache) and "--redetect" not in sys.argv:
        frames = json.load(open(cache))
        print(f"using cached detections {cache}")
    else:
        print(f"detecting on {mp4} ({W}x{Hh} @ {fps:.2f} fps)...", flush=True)
        frames = detect(cfg, mp4)
        os.makedirs(os.path.dirname(cache), exist_ok=True)
        json.dump(frames, open(cache, "w"))
    out_frames, seconds, events, summary = analyse(cfg, frames, fps)
    doc = {"name": name, "title": cfg["title"], "source": cfg["source"], "video": f"/static/real/{name}.mp4",
           "w": W, "h": Hh, "fps": fps, "duration": round(len(frames) / fps, 2),
           "zone": [[round(x, 1), round(y, 1)] for x, y in cfg["zone_px"]], "zone_label": cfg.get("zone_label", "Watched lane"),
           "approach": [[round(x, 1), round(y, 1)] for x, y in cfg["approach_px"]],
           "detector": f"YOLO11 ({cfg.get('weights', 'yolo11s.pt')}, COCO) + ByteTrack, run offline",
           "frames": out_frames, "seconds": seconds, "events": events, "summary": summary,
           "notes": cfg.get("notes", [])}
    with open(os.path.join(out_dir, name + ".json"), "w") as f:
        json.dump(doc, f, separators=(",", ":"))
    print(json.dumps(summary), "\n", "\n ".join(f"{e['t']:6.1f}s {e['kind']}: {e['text']}" for e in events))


if __name__ == "__main__":
    main(next(a for a in sys.argv[1:] if not a.startswith("--")))
