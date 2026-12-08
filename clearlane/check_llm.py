"""Check the Tencent Cloud LLM connection:  python -m clearlane.check_llm

Reads .env, lists the models your key can see, then asks for one short brief.
Your key is never printed in full.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request

from .envfile import load_env
from . import llm


def main():
    found = load_env()
    key = os.environ.get("LLM_API_KEY", "")
    base = os.environ.get("LLM_BASE_URL", llm.DEFAULT_BASE).rstrip("/")
    model = os.environ.get("LLM_MODEL", llm.DEFAULT_MODEL)
    print(f".env file found: {found}")
    print(f"Endpoint: {base}")
    print(f"Model:    {model}")
    if not key:
        print("\nNo LLM_API_KEY set. Put it in the .env file next to run.bat (see README).")
        return 1
    print(f"Key:      {key[:4]}...{key[-4:]} ({len(key)} characters)\n")
    try:
        req = urllib.request.Request(base + "/models", headers={"Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=10) as r:
            ids = [m.get("id") for m in json.loads(r.read()).get("data", [])]
        print(f"Models this key can use ({len(ids)}): {', '.join(ids[:40])}")
        if ids and model not in ids:
            print(f"  NOTE: '{model}' is not in that list. Set LLM_MODEL in .env to one of them.")
    except Exception as e:
        print(f"(Could not list models: {e}. Not always supported; trying a chat call anyway.)")
    body = {"model": model, "max_tokens": 60, "messages": [{"role": "user", "content": "Reply with exactly: ClearLane LLM OK"}]}
    t0 = time.time()
    try:
        req = urllib.request.Request(base + "/chat/completions", data=json.dumps(body).encode(),
                                     headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read())
        print(f"\nSUCCESS in {(time.time() - t0) * 1000:.0f} ms. The model replied: {data['choices'][0]['message']['content']!r}")
        print("Start ClearLane (run.bat); alert cards will say 'Tencent Cloud LLM (...)' under the AI triage brief.")
        return 0
    except urllib.error.HTTPError as e:
        print(f"\nFAILED: HTTP {e.code}. Server said: {e.read().decode(errors='replace')[:500]}")
        print("401/403: key wrong or TokenHub not activated for it. 404 or 'model not found': check LLM_MODEL / LLM_BASE_URL.")
    except Exception as e:
        print(f"\nFAILED: {type(e).__name__}: {e}. Check the internet connection and LLM_BASE_URL.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
