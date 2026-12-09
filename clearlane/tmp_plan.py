"""JKR Traffic Management Plan (TMP) view of a ClearLane run.

ATJ 2C/85 (Pindaan 2017) section 9.2.4 asks the work zone team to record the start and end time,
location, personnel, equipment and any change to temporary traffic control devices, plus photos with
date, time and location. ClearLane already time-stamps all of that, so this module only reshapes the
run's timeline into those columns. The plan summary itself lives in config/tmp_plan.json.
"""
import csv
import io
import json
import os
import time

HERE = os.path.dirname(os.path.abspath(__file__))
PLAN_PATH = os.path.join(HERE, "..", "config", "tmp_plan.json")

# timeline kind -> (who did it, which equipment / device)
WHO = {
    "alert": ("ClearLane AI", "Cameras CAM-01 / CAM-02"),
    "watch": ("ClearLane AI", "Cameras CAM-01 / CAM-02"),
    "naive": ("Simple speed rule (comparison only)", "Loop detector"),
    "operator": ("Control room operator", "ClearLane console"),
    "marshal": ("Flagman / guard (Pengawal Bendera)", "Guard phone"),
    "escalation": ("ClearLane AI", "Guard phone"),
    "priority": ("ClearLane AI", "Ambulance feed"),
    "sign": ("ClearLane AI", "Variable message sign VMS-1"),
    "crew": ("ClearLane AI", "Ambulance crew phone"),
    "scenario": ("System", "Simulation"),
    "network": ("System", "Network"),
    "error": ("System", "-"),
}


def load_plan():
    with open(PLAN_PATH, encoding="utf-8") as f:
        return json.load(f)


def build_record(runner, sid):
    plan = load_plan()
    rows = []
    for e in runner.timeline:
        who, device = WHO.get(e.get("kind"), ("System", "-"))
        wall = e.get("wall")
        rows.append({
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(wall)) if wall else "",
            "run_s": e.get("t"),
            "what": e.get("simple") or e.get("text"),
            "detail": e.get("text"),
            "personnel": who,
            "equipment": device,
            "device_change": e.get("kind") == "sign",
            "photo": None,
        })
    # attach snapshot photos to the alert rows (ATJ 2C/85 9.2.4: photos keyed to the diary)
    for a in runner.alerts.values():
        url = (a.get("snapshot") or {}).get("url")
        if not url:
            continue
        for r in rows:
            if a["id"] in (r["detail"] or "") and r["photo"] is None:
                r["photo"] = url
                break
    dispatches = list(runner.dispatches.values())
    return {
        "session": sid,
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "location": plan["project"]["location"],
        "scenario": runner.sc and {"id": runner.sc.get("id"), "name": runner.sc.get("name")},
        "simulated": True,
        "summary": {
            "alerts": sum(1 for a in runner.alerts.values() if a.get("status") == "VERIFIED"),
            "guard_dispatches": len(dispatches),
            "lane_cleared": sum(1 for d in dispatches if d.get("state") == "cleared"),
            "sign_changes": sum(1 for r in rows if r["device_change"]),
        },
        "rows": rows,
    }


def record_csv(rec):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Work zone record (ATJ 2C/85 9.2.4 style) - ClearLane demo, simulated data"])
    w.writerow(["Location", rec["location"]])
    w.writerow(["Generated", rec["generated"]])
    w.writerow([])
    w.writerow(["Date/time", "Run time (s)", "What happened", "Personnel", "Equipment / device",
                "Change to temporary device?", "Photo", "Technical detail"])
    for r in rec["rows"]:
        w.writerow([r["time"], r["run_s"], r["what"], r["personnel"], r["equipment"],
                    "yes" if r["device_change"] else "", r["photo"] or "", r["detail"]])
    return buf.getvalue()
