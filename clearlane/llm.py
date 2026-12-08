"""Operator brief and diversion rationale from an LLM on Tencent Cloud.

The LLM explains; it never decides. Detection, verification and the route choice
are made by the detectors, the trust layer and diversion.py before it is called.

Configure in the .env file next to run.bat (or environment variables):
  LLM_API_KEY    your Tencent Cloud TokenHub API key
  LLM_BASE_URL   default https://tokenhub-intl.tencentcloudmaas.com/v1  (TokenHub, international site)
  LLM_MODEL      default hy4-flash  (Tencent Hy; hy3 / hy4 also listed in the Hy API guide)
  LLM_TIMEOUT_S  default 8
Any OpenAI-compatible endpoint works, e.g. the China-site Hunyuan API at
https://api.hunyuan.cloud.tencent.com/v1 with model hunyuan-turbos-latest.
Test the connection with:  python -m clearlane.check_llm
If the key is missing or the call fails, a template sentence filled from the
detector's numbers is used instead, and the card says so.
"""
import json
import os
import re
import time
import urllib.request

DEFAULT_BASE = "https://tokenhub-intl.tencentcloudmaas.com/v1"
DEFAULT_MODEL = "hy4-flash"

SYSTEM = ("You are the triage assistant in a traffic-safety operations console at a hospital entrance. "
          "You explain detector output to a human operator; you never decide or dispatch. Be factual, use only the "
          "numbers given, no speculation. Reply with JSON only: {\"brief\": \"<=30 words, readable in 5 seconds, "
          "what is happening and what the operator should consider\", \"diversion_rationale\": \"<=30 words on why "
          "the recommended ambulance route was chosen and others rejected\"}")


def facts(alert):
    tr = alert.get("track") or {}
    div = alert.get("diversion") or {}
    rec = next((r for r in div.get("routes", []) if r["status"] == "recommended"), None)
    rej = [r for r in div.get("routes", []) if r["status"] in ("rejected", "blocked")]
    f = alert.get("features") or {}
    return {
        "alert": alert["title"], "status": alert["status"], "urgency": alert["urgency"],
        "confidence": alert.get("confidence"), "location": alert.get("location"),
        "vehicle": {k: tr.get(k) for k in ("kind", "kmh", "stationary_s", "travelled_in_lane_m") if tr.get(k) is not None},
        "approach_speed_kmh": f.get("approach_kmh"), "queued_vehicles": f.get("queue_len"),
        "signal_green": bool(f.get("is_green")) if f else None,
        "inputs": [{"sensor": i["sensor"], "age_s": i["age_s"], "fresh": i["fresh"], "says": i["says"]}
                   for i in alert.get("trust", {}).get("inputs", [])],
        "trust_reasons": alert.get("trust", {}).get("reasons", []),
        "model_explanation": [e["text"] for e in alert.get("explain", [])],
        "recommended_route": rec and {"name": rec["name"], "eta_s": rec["eta_s"], "extra_s": rec.get("delta_s")},
        "rejected_routes": [{"name": r["name"], "reason": r["reason"]} for r in rej],
    }


def template(alert):
    tr = alert.get("track") or {}
    f = alert.get("features") or {}
    div = alert.get("diversion") or {}
    rec = next((r for r in div.get("routes", []) if r["status"] == "recommended"), None)
    rej = [r for r in div.get("routes", []) if r["status"] == "rejected"]
    if alert["type"] == "wrong_way":
        brief = (f"{tr.get('kind', 'vehicle').capitalize()} driving the wrong way into the emergency lane at "
                 f"{tr.get('kmh', 0):.0f} km/h, {tr.get('travelled_in_lane_m', 0):.0f} m in. Send a marshal to stop "
                 f"it and hold inbound ambulances.")
    elif alert["status"] == "UNVERIFIED":
        rs = "; ".join(alert.get("trust", {}).get("reasons", [])) or "inputs disagree"
        brief = f"Possible obstruction, not confirmed: {rs}. Request a fresh camera frame before dispatching anyone."
    else:
        brief = (f"Stationary {tr.get('kind', 'vehicle')} blocking the emergency lane for {tr.get('stationary_s', 0):.0f} s. "
                 f"Approach down to {f.get('approach_kmh', 0):.0f} km/h with {f.get('queue_len', 0)} queued. "
                 f"Camera and loop agree. Dispatch a marshal to clear it.")
    if rec:
        why = f"{rec['name']} recommended (ETA {rec['eta_s']:.0f} s"
        why += f", +{rec['delta_s']:.0f} s)." if rec.get("delta_s") else ")."
        if rej:
            why += f" Rejected: {rej[0]['name'].lower()}, {rej[0]['reason'][0].lower() + rej[0]['reason'][1:]}."
    else:
        why = "No diversion needed." if alert["status"] == "UNVERIFIED" else "No safe diversion found; hold ambulances."
    return {"brief": brief, "diversion_rationale": why}


def generate(alert):
    t0 = time.time()
    key = os.environ.get("LLM_API_KEY")
    model = os.environ.get("LLM_MODEL", DEFAULT_MODEL)
    if not key:
        out = template(alert)
        out.update(source="Template (no LLM key set)", ms=round((time.time() - t0) * 1000))
        return out
    base = os.environ.get("LLM_BASE_URL", DEFAULT_BASE).rstrip("/")
    body = {"model": model, "temperature": 0.2, "max_tokens": 220,
            "messages": [{"role": "system", "content": SYSTEM},
                         {"role": "user", "content": json.dumps(facts(alert), ensure_ascii=False)}]}
    try:
        req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=float(os.environ.get("LLM_TIMEOUT_S", 8))) as r:
            data = json.loads(r.read())
        text = data["choices"][0]["message"]["content"]
        m = re.search(r"\{.*\}", text, re.S)
        out = json.loads(m.group(0)) if m else {"brief": text.strip()}
        tmpl = template(alert)
        out = {"brief": str(out.get("brief") or tmpl["brief"]),
               "diversion_rationale": str(out.get("diversion_rationale") or tmpl["diversion_rationale"])}
        out.update(source=f"Tencent Cloud LLM ({model})", ms=round((time.time() - t0) * 1000))
        return out
    except Exception as e:  # network, auth, parse: fall back, and say so on the card
        out = template(alert)
        out.update(source=f"Template fallback (LLM error: {type(e).__name__})", ms=round((time.time() - t0) * 1000))
        return out
