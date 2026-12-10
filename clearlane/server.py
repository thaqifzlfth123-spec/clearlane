"""ClearLane edge server: serves the operator console and marshal page, and runs replays.

  python -m clearlane.server            (http://localhost:8000, marshal page at /marshal)
  PORT=9000 python -m clearlane.server
"""
print("ClearLane: loading (first start can take up to a minute)...", flush=True)
import asyncio
import json
import os
import threading
import time

import uvicorn
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from .envfile import load_env
load_env()
from . import tmp_plan
from .model import load_model, train
from .runner import Runner, load_profiles, FALLBACK_S, PRIORITY_ETA_S
from .sim import load_site, list_scenarios, ROOT

WEB = os.path.join(ROOT, "web")
METRICS = os.path.join(ROOT, "models", "metrics.json")

site = load_site()
try:
    model = load_model()
except Exception as e:      # e.g. a different scikit-learn version: retrain locally
    print(f"Could not load the saved model ({e}); retraining.")
    model = None
if model is None:
    print("Training the obstruction model on synthetic normal-day runs (about 30 s)...")
    model = train()

_metrics = {"data": json.load(open(METRICS)) if os.path.exists(METRICS) else None}


def get_metrics():
    return _metrics["data"]


if _metrics["data"] is None:
    def _bg():
        from .evaluate import main
        _metrics["data"] = main()
    threading.Thread(target=_bg, daemon=True).start()

print("ClearLane: model ready, starting web server...", flush=True)
# One demo session per visitor (code in the URL, ?s=ABCD), so several judges can use one public link.
MAX_SESSIONS = int(os.environ.get("MAX_SESSIONS", 25))
IDLE_S = 600
sessions = {}           # sid -> Runner


def clean_sid(s):
    s = "".join(ch for ch in (s or "") if ch.isalnum())[:12].upper()
    return s or "MAIN"


def get_runner(sid):
    r = sessions.get(sid)
    if r is None:
        if len(sessions) >= MAX_SESSIONS:       # evict the longest-idle session without clients
            idle = [(x.last_seen, k) for k, x in sessions.items() if not x.clients]
            if idle:
                old = sessions.pop(min(idle)[1])
                if old.task:
                    old.task.cancel()
        r = sessions[sid] = Runner(site, model, get_metrics)
        r.last_seen = time.time()
    return r


async def _janitor():
    while True:
        await asyncio.sleep(60)
        now = time.time()
        for k, r in list(sessions.items()):
            if not r.clients and now - r.last_seen > IDLE_S:
                await r.stop(silent=True)
                sessions.pop(k, None)


app = FastAPI(title="ClearLane edge")


@app.on_event("startup")
async def _start_janitor():
    asyncio.create_task(_janitor())
app.mount("/static", StaticFiles(directory=WEB), name="static")


def public_site():
    return {k: v for k, v in site.items() if not k.startswith("_")}


@app.get("/")
def console():
    return FileResponse(os.path.join(WEB, "console.html"))


@app.get("/marshal")
def marshal():
    return FileResponse(os.path.join(WEB, "guard", "index.html"))


@app.get("/camera")
def camera():
    return FileResponse(os.path.join(WEB, "camera", "index.html"))


@app.get("/real")
def real():
    return FileResponse(os.path.join(WEB, "real.html"))


@app.get("/tmp-plan")
def tmp_page():
    return FileResponse(os.path.join(WEB, "tmp.html"))


@app.get("/api/tmp")
def tmp_api(s: str = "", format: str = "json"):
    sid = clean_sid(s)
    plan = tmp_plan.load_plan()
    rec = tmp_plan.build_record(get_runner(sid), sid)
    if format == "csv":
        return Response(tmp_plan.record_csv(rec), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="clearlane-work-zone-record-{sid}.csv"'})
    return JSONResponse({"plan": plan, "record": rec})


@app.get("/crew")
def crew():
    return FileResponse(os.path.join(WEB, "crew.html"))


@app.get("/api/bootstrap")
def bootstrap():
    return JSONResponse({"site": public_site(), "scenarios": list_scenarios(), "profiles": load_profiles(),
                         "metrics": get_metrics(), "llm": bool(os.environ.get("LLM_API_KEY")),
                         "policy": {"fallback_s": FALLBACK_S, "priority_eta_s": PRIORITY_ETA_S},
                         "llm_model": os.environ.get("LLM_MODEL", "hy4-flash")})


@app.get("/api/metrics")
def metrics():
    return JSONResponse(get_metrics() or {"pending": True})


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    role = ws.query_params.get("role", "console")
    runner = get_runner(clean_sid(ws.query_params.get("s")))
    runner.clients[ws] = role
    runner.last_seen = time.time()
    await runner.send(ws, runner.snapshot_state())
    if role == "marshal":
        await runner.send(ws, runner.guard_live_msg())
        try:
            auto = runner.auto_status_msg()
            if auto:
                await runner.send(ws, auto)
        except Exception:
            pass
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            runner.last_seen = time.time()
            t = msg.get("type")
            if t == "ping":
                await runner.send(ws, {"type": "pong", "t0": msg.get("t0")})
            elif t == "rtt":
                runner.marshal_rtt_ms = msg.get("ms")
            elif t == "play":
                await runner.start(msg["scenario"], msg.get("profile"), msg.get("speed", 1))
            elif t == "stop":
                await runner.stop()
            elif t == "profile":
                await runner.set_profile(msg["profile"])
            elif t == "speed" and msg.get("speed"):
                runner.speed = float(msg["speed"])
            elif t == "confirm":
                await runner.confirm(msg["id"])
            elif t == "dismiss":
                await runner.dismiss(msg["id"])
            elif t == "more_evidence":
                await runner.more_evidence(msg["id"])
            elif t == "site_confirm":
                await runner.confirm(msg["id"], by="marshal")
            elif t == "site_reject":
                await runner.dismiss(msg["id"], by="marshal")
            elif t in ("received", "ack", "cleared"):
                await runner.marshal(msg)
            elif t == "live_alert":
                await runner.live_alert(msg)
                await runner.send(ws, {"type": "live_ack", "t0": msg.get("t0")})
            elif t == "live_status":
                await runner.broadcast(msg, roles=("console", "marshal"))
    except WebSocketDisconnect:
        pass
    finally:
        runner.clients.pop(ws, None)
        runner.last_seen = time.time()


def main():
    port = int(os.environ.get("PORT", 8000))
    print(f"  Tencent LLM brief:  {'ON, model ' + os.environ.get('LLM_MODEL', 'hy4-flash') if os.environ.get('LLM_API_KEY') else 'OFF (no LLM_API_KEY in .env, using the template)'}")
    print(f"\n  ClearLane console:  http://localhost:{port}\n  Marshal phone:      http://<this-computer-ip>:{port}/marshal\n  Ambulance crew:     http://<this-computer-ip>:{port}/crew\n")
    if os.environ.get("CLEARLANE_OPEN"):
        import webbrowser
        threading.Timer(2.0, lambda: webbrowser.open(f"http://localhost:{port}")).start()
    uvicorn.run(app, host=os.environ.get("HOST", "0.0.0.0"), port=port, log_level="warning")


if __name__ == "__main__":
    main()
