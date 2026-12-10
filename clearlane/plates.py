"""Number-plate lookup for obstruction alerts.

Reads config/plate_registry.json (the hospital's own permit registry) and
provides a normaliser, a registry lookup, and a source-aware resolver that
decides which plate to attach to a given alert:

  * scripted sim  -> deterministic fake plate from the registry
    (same track always gets the same plate), plate_source = "simulated ANPR feed"
  * live /camera  -> the plate string the page sent, plate_source = "camera"
  * anything else -> None, plate_source = "not read"

No external API calls. No new packages. Plates live in memory only.
"""
import hashlib
import json
import os
import time

RETAIN_H = 24          # plates kept in memory this long after the alert

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_REGISTRY = None


def _load():
    global _REGISTRY
    if _REGISTRY is None:
        with open(os.path.join(_ROOT, "config", "plate_registry.json")) as fh:
            _REGISTRY = json.load(fh)
    return _REGISTRY


def normalise(plate):
    """Uppercase, collapse internal spaces -> 'WXY 1234' style."""
    return " ".join(str(plate or "").upper().split())


def lookup(plate):
    """Return the registry entry for *plate*, or {"category": "unknown"}."""
    norm = normalise(plate)
    if not norm:
        return {"category": "unknown"}
    for e in _load()["plates"]:
        if normalise(e["plate"]) == norm:
            return e
    return {"category": "unknown"}


def plate_for_track(track_id, source, camera_plate=None):
    """Resolve a plate for an alert.

    Returns (plate_or_None, plate_source_str) so callers never crash when the
    plate is missing — they just get ``None, "not read"``.
    """
    if source == "sim":
        # Deterministic: same track_id always maps to the same registry plate.
        plates = [e["plate"] for e in _load()["plates"]]
        if not plates:
            return None, "not read"
        h = int(hashlib.sha256(str(track_id).encode()).hexdigest(), 16)
        return plates[h % len(plates)], "simulated ANPR feed"

    if source == "camera" and camera_plate:
        plate = normalise(camera_plate)
        if plate:
            return plate, "camera"

    return None, "not read"


def retain_until_ts(alert_wall_time=None):
    """Wall-clock timestamp 24 h after the alert, for the privacy timeline."""
    return (alert_wall_time or time.time()) + RETAIN_H * 3600
