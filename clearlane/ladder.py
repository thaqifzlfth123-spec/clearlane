"""Automatic response ladder for verified obstruction alerts.

Runs as an asyncio task launched from ``runner.on_output``.  Every step is
wrapped in try/except so a failure is logged and swallowed — it must never
break detection, confirm, dismiss or the guard phone.

Stops immediately if:
  * the alert is dismissed (false alarm)
  * the alert is confirmed by a person (operator/marshal)
  * the lane clears

Steps (all times relative to the alert being created):
  t+3 s   read the existing trust/freshness result
  t+5 s   call the existing ``runner.set_sign``
  t+8 s   if the plate is registered, log a simulated bilingual SMS;
          if unknown, log "Plate not registered"
  t+20 s  if still blocked, call the existing ``runner.confirm(by="auto-escalation")``
          so the guard phone receives a normal dispatch

No new packages.  No modification to sim.py or scenarios.
"""
import asyncio

# Seconds after alert creation at which we escalate to the guard phone.
ESCALATE_AFTER_S = 20

# Step definitions for the guard-phone status card.
_STEPS = [
    {"label": "Check data freshness", "status": "pending"},
    {"label": "Switch entrance sign", "status": "pending"},
    {"label": "Notify driver", "status": "pending"},
    {"label": "Escalate to guard", "status": "pending"},
]


async def run_ladder(runner, alert):
    """Run the automatic response ladder for one obstruction alert.

    Everything is wrapped so any failure is logged and ignored.
    """
    try:
        aid = alert["id"]
        steps = [dict(s) for s in _STEPS]
        runner.ladder_steps[aid] = steps

        async def _broadcast_status():
            try:
                runner.ladder_steps[aid] = steps
                await runner.broadcast(
                    {"type": "auto_status", "alert_id": aid, "steps": steps},
                    roles=("marshal",),
                )
            except Exception:
                pass

        # Send the initial "all pending" card immediately.
        await _broadcast_status()

        # Helper: stop conditions.
        def _stopped():
            a = runner.alerts.get(aid)
            if not a:
                return True
            if a.get("state") in ("dismissed", "dispatched", "cleared"):
                return True
            if runner.lane.get("state") == "clear":
                return True
            return False

        async def _stop_and_log():
            """Log the appropriate stop message depending on why we stopped."""
            a = runner.alerts.get(aid)
            if a and a.get("state") == "dismissed":
                return  # dismiss already logged by the operator
            if a and a.get("state") in ("dispatched", "cleared"):
                # confirmed by a person or already dispatched — don't double-log.
                return
            # lane cleared without dispatch
            await _lane_cleared_log(runner)

        # ---- t+3 s: trust / freshness check ----
        await asyncio.sleep(3)
        if _stopped():
            await _stop_and_log()
            return
        try:
            tr = runner.edge.trust() if runner.edge else None
            if tr is None:
                # No edge (e.g. live camera) — trust the existing alert.
                await runner.log("ladder", "Checked: data is fresh", "info",
                                 simple="The automatic helper checked the data: it looks fresh.",
                                 alert=aid)
                steps[0]["status"] = "done"
            else:
                inputs = tr.get("inputs", [])
                stale_claims = [i for i in inputs if i.get("claim") and not i.get("fresh")]
                fresh_no = [i for i in inputs[:2] if i.get("fresh") and not i.get("claim")]
                # "low trust" or conflicting/stale data -> needs a person.
                if tr.get("status") != "VERIFIED" or stale_claims or (
                    fresh_no and any(i.get("claim") for i in inputs)
                ):
                    await runner.log("ladder", "Needs a person: stale or conflicting data", "warn",
                                     simple="The data isn't reliable enough to act automatically. A person should look.",
                                     alert=aid)
                    # Leave the existing Confirm button as-is; don't update step.
                    return
                await runner.log("ladder", "Checked: data is fresh", "info",
                                 simple="The automatic helper checked the data: it looks fresh.",
                                 alert=aid)
                steps[0]["status"] = "done"
        except Exception:
            # On any trust-read failure, stop safely and leave the button.
            await runner.log("ladder", "Needs a person: stale or conflicting data", "warn",
                             simple="The data isn't reliable enough to act automatically. A person should look.",
                             alert=aid)
            return
        await _broadcast_status()

        # ---- t+5 s: switch the entrance sign ----
        await asyncio.sleep(2)  # +2 s from t+3 -> t+5
        if _stopped():
            await _stop_and_log()
            return
        try:
            await runner.set_sign(alert)
            await runner.log("ladder", "Sign switched on automatically", "info",
                             simple="The entrance sign turned on by itself to tell the driver to move.",
                             alert=aid)
            steps[1]["status"] = "done"
        except Exception as e:
            await runner.log("ladder", f"Sign step skipped: {e}", "muted",
                             simple="The entrance sign step didn't run, but we keep going.",
                             alert=aid)
        await _broadcast_status()

        # ---- t+8 s: notify the driver (simulated SMS) ----
        await asyncio.sleep(3)  # +3 s from t+5 -> t+8
        if _stopped():
            await _stop_and_log()
            return
        try:
            v = alert.get("vehicle") or {}
            if v.get("plate") and v.get("category") != "unknown":
                masked = v.get("contact_masked") or "••••••"
                await runner.log(
                    "ladder",
                    f"Driver notified (simulated SMS, not actually sent) · {masked}: "
                    f"“Sila alihkan kenderaan anda dari lorong kecemasan dengan segera. "
                    f"Please move your vehicle from the emergency lane immediately.”",
                    "info",
                    simple="The system sent a text to the driver (simulated, not really sent): please move your car now.",
                    alert=aid,
                )
            else:
                await runner.log("ladder", "Plate not registered: no driver message", "muted",
                                 simple="We don't know this car's phone number, so no text was sent.",
                                 alert=aid)
            steps[2]["status"] = "done"
        except Exception as e:
            await runner.log("ladder", f"Driver notify step skipped: {e}", "muted",
                             simple="The driver text step didn't run, but we keep going.",
                             alert=aid)
        await _broadcast_status()

        # ---- t+20 s: if still blocked, escalate to guard phone ----
        await asyncio.sleep(ESCALATE_AFTER_S - 8)  # +12 s from t+8 -> t+ESCALATE_AFTER_S
        if _stopped():
            await _stop_and_log()
            return
        try:
            a = runner.alerts.get(aid)
            if a and a.get("state") == "open":
                await runner.confirm(aid, by="auto-escalation")
                await runner.log("ladder", "Still blocked: guard phone alerted", "warn",
                                 simple=f"The car didn't move after {ESCALATE_AFTER_S} seconds, so the guard phone got the alert automatically.",
                                 alert=aid)
                steps[3]["status"] = "done"
        except Exception as e:
            await runner.log("ladder", f"Escalation step skipped: {e}", "muted",
                             simple="The guard-phone escalation step didn't run.",
                             alert=aid)
        await _broadcast_status()

    except asyncio.CancelledError:
        raise
    except Exception as e:
        try:
            await runner.log("ladder", f"Ladder error (ignored): {e}", "muted",
                             simple="The automatic helper had a problem, but it's safely ignored.",
                             alert=alert.get("id"))
        except Exception:
            pass


async def _lane_cleared_log(runner):
    """Log that the lane cleared before the ladder finished."""
    try:
        await runner.log("ladder", "Lane cleared by driver (no staff needed)", "ok",
                         simple="The driver moved the car on their own — no staff needed!")
    except Exception:
        pass
