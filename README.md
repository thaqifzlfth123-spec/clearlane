---
title: ClearLane
emoji: 🚑
colorFrom: red
colorTo: yellow
sdk: docker
app_port: 8000
pinned: false
short_description: Keep the hospital emergency lane clear, without crying wolf
---

# ClearLane

Keep the hospital emergency lane clear, without crying wolf. Prototype for **AI NXT 2026, Challenge 02 (Safer Urban Mobility and Incident Detection)**.

Edge AI watches the emergency access lane at a hospital entrance through existing cameras and loops, 5G carries the evidence, an operator confirms, and a marshal's phone gets the dispatch. Two behaviours, done deeply: a **vehicle blocking the emergency lane** and a **vehicle entering it the wrong way**. The false-alarm guards are the centrepiece.

All data is synthetic (the brief allows it). The hospital entrance is **Site Config #1** (`config/site_hospital.json`), not a one-off app.

---

## Run it

You need Python 3.10 or newer.

**macOS / Linux**

```bash
./run.sh
```

**Windows**

Double-click `run.bat`. A black window opens and stays open: it checks Python, installs the packages (2 to 5 minutes the first time, with progress shown), then starts the server and opens http://localhost:8000 in your browser by itself. Keep that window open while you demo. If something fails, the window stays open with the error.

If it says Python was not found, install Python 3.10+ from python.org and tick "Add python.exe to PATH".

Or by hand:

```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m clearlane.server
```

Then open:

- **Operator console:** http://localhost:8000
- **Marshal phone:** `http://<your-laptop-ip>:8000/marshal?s=CODE` on a phone (CODE is the 4-letter demo code at the top right of the console; without it the page asks for the code) on the same network (or the U Mobile 5G hotspot). Tap **Go on duty** once so it can buzz and beep.
- **Ambulance crew:** `http://<your-laptop-ip>:8000/crew?s=CODE` on a second phone or tablet. Tap **Turn on sound** once.

If no phones are handy, press **Show phones** in the console to dock both views next to it (switch with the Marshal phone / Ambulance crew tabs). Find the laptop's IP with `ipconfig` (Windows) or `ifconfig` (macOS).

First start trains the model if it is missing (about 30 s) and computes the metrics panel in the background (about a minute). The repo ships with both already built.

Change the port with `PORT=9000 python -m clearlane.server`.

### Turn on the Tencent Cloud LLM brief

The triage brief and diversion rationale come from Tencent's Hy models through **Tencent Cloud TokenHub** (OpenAI-compatible). Without a key the card shows a template sentence built from the detector's numbers, and says so.

1. Sign in at https://console.tencentcloud.com with the hackathon account and activate **TokenHub** if asked.
2. Open **TokenHub > API Key Management**: https://console.tencentcloud.com/tokenhub/apikey . Pick the region, click **Create a Key**, name it `clearlane`, leave Access Scope on **Select All**, click **Confirm**, and copy the key. It is shown once.
3. In the ClearLane folder, open the file `.env` in Notepad (run.bat creates it from `.env.example`; or copy `.env.example` to `.env` yourself). Paste the key after `LLM_API_KEY=` with no spaces or quotes, and save.
4. Double-click `check_llm.bat` (or run `python -m clearlane.check_llm`). It lists the models the key can use and makes one test call. You want `SUCCESS`. If it says the model is not in the list, set `LLM_MODEL=` in `.env` to one it lists (the Hy API guide names `hy4-flash`, `hy4` and `hy3`).
5. Start `run.bat`. The window says `Tencent LLM brief: ON`, and alert cards say `Tencent Cloud LLM (hy4-flash)` under the AI triage brief instead of "Template".

Keep the key only in `.env`: never paste it into chat, slides or screenshots, and don't upload `.env` anywhere. If the call fails or takes more than 8 s, the card falls back to the template and shows the error type. Defaults: `LLM_BASE_URL=https://tokenhub-intl.tencentcloudmaas.com/v1`, `LLM_MODEL=hy4-flash`. If the mentors give you a different endpoint (for example the China-site Hunyuan API `https://api.hunyuan.cloud.tencent.com/v1` with `hunyuan-turbos-latest`), change those two lines.

### Public demo link (for judges)

See **[DEPLOY.md](DEPLOY.md)**: a free public link on Hugging Face Spaces, step by step, no command line needed. Each visitor gets their own demo session (the 4-letter **demo code** in the console header), so several judges can use the link at the same time. The backup video script is in **[DEMO_VIDEO_SCRIPT.md](DEMO_VIDEO_SCRIPT.md)**.

### Deploy on Tencent Cloud

`Dockerfile` is included. On a Lighthouse or CVM instance with Docker:

```bash
docker build -t clearlane .
docker run -d -p 80:8000 --env-file .env clearlane
```

Open port 80 in the instance firewall, then the console is at `http://<public-ip>/` and the marshal page at `http://<public-ip>/marshal`. WebSockets go over the same port.

---

## The four-minute demo

The console's header has the four demo steps from the brief. Each step shows the speaking line and ▶ buttons that play the right scenario on the right network. Use the 2× speed selector to rehearse; present at 1×.

| Step | Press | What to show |
|---|---|---|
| **1 Normal movement** | ▶ S0 Normal flow | Live speed about 31 km/h, crossing clear, all input ages green, anomaly score low. An ambulance uses the lane normally. |
| **2 Trigger a safety event** | ▶ S2 Wrong-way · 5G, then ▶ S2 · Batch Wi-Fi, then ▶ S2 · 4G, then ▶ S1 | Over 5G the critical alert lands about 0.6 s after the car enters the lane, 1 to 2 m in. On batch Wi-Fi the map shows "EDGE VIEW … BEHIND", every input goes stale, and the alert lands about 20 s late with the car 28 m deep, facing the ambulance. The **5G & latency** tab fills a comparison table and the bandwidth counter. S1 shows the slower-building blockage. |
| **3 Verify and coordinate** | ▶ S6 Blocked lane · busy crossing | Alert card: CCTV-style edge snapshot, urgency, input ages, trust layer, why the model flagged it, the LLM brief. The diversion check rejects the shortest route because crossing P2 is crowded and recommends the service road. Press **Confirm & dispatch**: the marshal phone buzzes with the snapshot, shows the measured round trip, **Acknowledge**, then **Lane cleared**: the car is removed and the lane reopens on the map. Watch for the **Ambulance AMB-07 inbound** pill: when the ambulance is under 2 minutes away the alert jumps to CRITICAL. After Confirm, the **Ambulance crew** tab shows "Main bay blocked: use side route" with the route and "clear in about 2 min", then "Main bay clear" after the marshal clears it. Try ▶ S1 for the same incident with a quiet crossing (shortest route accepted). Then ▶ **S6 No guard answers** and do nothing: after 30 s the crew gets an **UNCONFIRMED** advisory and the marshal phone gets "Please check on site". Tap **Confirmed on site** and the normal dispatch follows. Line: "Even with no guard at the desk, the ambulance hears about it, and a person still checks before anyone is sent." |
| **4 False-alarm guard** | ▶ S3, ▶ S4, ▶ S5 | S3 red-light queue and S4 45 s drop-off: the naive rule fires (grey, struck-through lines in the timeline and the "naive rule" counter) while ClearLane stays quiet. S5: LOOP-E1 is greyed out with its age, the card says **Unverified, needs review**, Confirm stays locked. Press **Need more evidence** for a fresh CAM-01 frame showing the lane clear, then **Dismiss** (the loop is flagged for maintenance). Close on the **Metrics** tab. |

Record the backup video of exactly this run.

### Look and themes

The header has a **Dark / Light / B&W** switch. Dark suits a darkened room or a control-room screen, Light suits a bright venue projector, and B&W is a fully black-and-white version (snapshots turn grayscale too) for printed handouts or judges who prefer it. The choice is remembered in the browser and the marshal and crew phones follow it. You can also open `/?theme=light` or `/?theme=mono` directly. Colour is used only for status (red critical, orange high, yellow needs review, green clear), so the screen stays calm until something is wrong.

![Dispatch, dark](docs/screenshot-dispatch.png)
![Light theme](docs/screenshot-light.png)
![Black and white theme](docs/screenshot-black-white.png)

---

## What is AI and what is a rule

Judges will ask, so the split is exact and the console labels each part.

| Layer | Type | Job | Scenarios |
|---|---|---|---|
| Wrong-way check | **Geometry rule** | Vehicle inside the one-way emergency lane, heading more than 120° against the lane direction, above 1 m/s, for 3 consecutive samples (0.6 s). Heading comes from the camera track's positions. | S2 |
| Obstruction model | **ML: Isolation Forest** (scikit-learn, 300 trees) | Trained on 240 synthetic normal-day runs (13,680 one-second windows) that include red-light queues, long reds, slow drivers, drop-offs up to 85 s and ambulances pausing briefly. Features: approach speed, queue length, signal green, seconds into green, stationary time in the emergency lane (camera, fused with the loop only when fresh), drop-off dwell ratio. Alerts when the calibrated score is at least 0.60 for 4 consecutive seconds. A plain "speed under 10 km/h" rule fires at every red light; the model does not. | S1, S3, S4, S6 |
| Trust and fusion | Confidence weighting and freshness gating | Every input carries its age. Over 2 s is stale and cannot support a claim. CAM-01 (0.55), LOOP-E1 (0.25) and the model (0.20) are weighted into one confidence. Stale or conflicting inputs turn the alert into **Unverified, needs review** with dispatch locked. An unverified alert is re-checked every second and upgrades if the camera agrees. A stalled loop reporting a stationary vehicle for 15 s raises a candidate, which goes through the same gate. | S5 |
| Operator brief | **LLM on Tencent Cloud** | Writes the 5-second triage brief and the diversion rationale from the structured facts. It explains; it never decides. | S1, S2, S6 |
| Diversion check | Graph search | All ambulance routes on the site's road graph; drops ones using the blocked lane; rejects any crossing a pedestrian crossing that is busy now (6+ people, live count from CAM-01); recommends the fastest safe one. | S6 |

Nothing reaches the marshal as a dispatch until a person confirms: the operator, or, after the fallback below, the marshal on site. Confirm is disabled for unverified alerts.

## Ambulance crew, ambulance priority and the no-guard fallback

Guards and the traffic team stay the primary users (the brief names them, and judges want a human to confirm). Three additions cover the "what if nobody is watching" weakness:

| What | How it works | Who decides |
|---|---|---|
| **Ambulance crew advisory** (`/crew`) | After a confirm: "Main bay blocked: use side route", the recommended route from the diversion check, "clear in about 2 min (estimate)" and the snapshot. "Main bay clear" when the marshal clears it, "Cancelled" if a report turns out false. | Sent on a person's confirm |
| **No-guard fallback** | If a verified alert has no answer for 30 s, the crew gets an advisory marked **UNCONFIRMED**, and the alert is escalated to the on-site marshal's phone: **Confirmed on site** dispatches as normal, **Nothing there** dismisses it (and sends the crew "Cancelled"). The operator can still act at any time. Unverified alerts (stale or conflicting sensors) never trigger the fallback. | The marshal's on-site check |
| **Ambulance priority** | A simulated ambulance dispatch feed (`AMB-FEED`, 1 Hz) gives each inbound unit's ETA. When one is under 2 minutes away, or held in traffic, open alerts jump to CRITICAL and say so on the card and the marshal phone. | Automatic, it only re-orders |
| **Entrance sign VMS-1** | On a verified blockage the sign at the lane mouth shows "LALUAN KECEMASAN - ALIHKAN KENDERAAN / EMERGENCY LANE - MOVE VEHICLE" (wrong-way: "SALAH ARAH - BERHENTI / WRONG WAY - STOP"), and goes blank when cleared or dismissed. | Automatic: low risk, no person needed |

The 30 s window, the 2 minute priority threshold and the "about 2 min" clear estimate are planning figures at the top of `clearlane/runner.py` (`FALLBACK_S`, `PRIORITY_ETA_S`, `CLEAR_EST_S`). The ambulance feed is synthetic; a real deployment would take it from the ambulance service's dispatch system.

## Measured results

From `python -m clearlane.evaluate` (written to `models/metrics.json`, shown on the Metrics tab). The evaluation uses seeds the model never saw in training.

| Metric | Result |
|---|---|
| False alarms over 50 noisy normal runs (S0, S3, S4 variants: random arrivals, reds up to 60 s, slow drivers, drop-offs, ambulance pauses) | **ClearLane 0**, naive "under 10 km/h for 5 s" rule **64** |
| Blocked-lane variants caught (verified) | 10 of 10 |
| Wrong-way variants caught | 10 of 10 |
| Precision over all alerts in the evaluation | 1.0 |
| Median event → alert, wrong-way (5G profile) | 0.52 s (max 0.62 s) |
| Median event → alert, blocked lane | 7.6 s (max 12.9 s), well inside one green phase |
| Named scenarios S0 to S6 | all give their expected result |

These are synthetic runs on our own simulator, so quote them as such. The operator clarity test (time to the right decision, "did you know what to do?" 1 to 5) is for the mentor rounds; the Metrics tab lists the operator decision times measured in the session.

## Road works plan (JKR TMP)

Mentors asked how ClearLane fits JKR road-works rules. **More options → Road works (JKR TMP)** opens `/tmp-plan`:

- **How it fits:** each Traffic Management Plan item from JKR Arahan Teknik (Jalan) ATJ 2C/85 (Pindaan 2017) and JKR/SPJ/2017 Section 19 next to what ClearLane does. The flagman (*pengawal bendera*) is the guard with the ClearLane phone, the warning sign is VMS-1, the diversion is the crew's side route, and record keeping (ATJ 2C/85 9.2.4) is the automatic timeline.
- **Work zone layout:** advance warning 250 m, taper 100 m, buffer 50 m, termination 15 m for an urban road under 60 km/h (ATJ 2C/85 Table 5.2), with cones every 5 m on the taper and 15 m along the buffer and work area (Table 5.3), and the limit cut by at most 20 km/h (60 → 40).
- **Work zone record:** the current run's events as time, what happened, who, equipment, sign changes and photos. You can download it as CSV (`/api/tmp?s=CODE&format=csv`) or print it.
- **Twice-daily inspection checklist** for the TMO.

The plan values live in `config/tmp_plan.json`. This is a demo summary, not a Professional-Engineer-endorsed TMP. In a real project the contractor prepares the TMP and the SO/PD approves it.

## Real video test (public dataset)

Everything above runs on synthetic data. To show the same AI works on real footage, the console has a **Real video** button (page `/real`). It plays a 62-second clip of a real Beijing junction from the public **UA-DETRAC** dataset (sequence MVI_39361), with detection boxes and ClearLane's verdict on top. It is not a hospital, and the page says so.

- **What we did:** we drew a "pretend ambulance lane" box over one lane of the junction. Two cars wait in it for about 55 s (at a red light). ClearLane flags it after 7 s and asks a person to check. The queue on the left road makes the simple "slow car" rule ring the alarm too; ClearLane stays quiet about it because the lane box is free there.
- **How:** `tools/realvideo.py` runs YOLO11 (Ultralytics, COCO weights) and ByteTrack on the clip, maps each car to metres on the road with a hand-drawn 4-point homography, builds the same six features every second and scores them with the same Isolation Forest (`models/obstruction_iforest.joblib`). The alert rule is the same as `edge.py`: 4 anomalous seconds in a row and the camera seeing a car stopped for 4 s or more.
- **Why offline:** YOLO is too heavy for the free web host, so detection runs once on a laptop and the result is saved as `web/real/detrac-junction.json` (≈0.5 MB) next to a small re-encoded clip `web/real/detrac-junction.mp4` (≈1.2 MB). The browser only plays them back.
- **Honest limits:** no traffic-light feed for this clip (ClearLane assumes the light may be red, the kindest case for queues); speeds are rough (±20 %) because the road map is hand-made; the cars in the box are really waiting at a red light, in a real ambulance lane no car should wait at all.
- **Licence:** UA-DETRAC is free for academic research and non-commercial use with a citation: L. Wen, D. Du, Z. Cai et al., *UA-DETRAC: A New Benchmark and Protocol for Multi-Object Detection and Tracking*, CVIU 2020 ([dataset page](https://sites.google.com/view/daweidu/projects/ua-detrac)). We use it only for this non-commercial hackathon demo. Ultralytics YOLO is AGPL-3.0; it is only used by the offline tool, not by the web app.

To redo it or add another clip: `pip install -r tools/requirements-video.txt`, write a clip config like `tools/clips/detrac_junction.json` (source video, lane box, queue area, 4 homography points), then `python tools/realvideo.py tools/clips/<clip>.json`. Open `/real?clip=<name>` to view it.

## Trust and privacy

The bottom row of the console has a **Trust & privacy** panel with the same plain-wording style as the other cards. The detail:

- **What we detect:** vehicles stopped in the marked emergency lane, and wrong-way movement. We do **not** use face recognition.
- **Number plates:** read only to contact a registered driver; matched against the hospital's own permit list; kept 24 h per incident; personal data under Malaysia's PDPA 2010 (as amended 2024). Production would need a privacy notice at the entrance and a named data protection officer.
- **Human control:** automatic steps are low-risk (sign, message). Towing/escalation always needs a person. Stale or conflicting data always goes to a person.
- **Signs:** wording is bilingual (BM/EN). Production sign faces to be designed by a traffic engineer against JKR Arahan Teknik (Jalan) traffic-sign standards. Any pole/cabling work on a public road would need an approved Traffic Management Plan.
- **What is real vs simulated:**
  - **Detection** — real on `/camera` (live on-device) and `/real` (public-dataset clip); scripted in the demo scenarios.
  - **Plates** — simulated ANPR feed.
  - **SMS** — simulated, not sent.
  - **5G** — alert delivery time measured on the guard phone; network slicing proposed, not tested.

## 5G: what is real and what is simulated

- **Simulated, and labelled SIMULATED on screen:** the 5G / 4G / batch Wi-Fi latency profiles between the roadside sensors and the edge. The numbers live in `config/network_profiles.json`. Replace them with figures from U Mobile or the Tencent mentors before quoting them.
- **Measured live:** the marshal phone's round trip to the edge server (shown on the phone, the console's 5G tab, and in the timeline when a dispatch is delivered). Run the phone on U Mobile 5G at the finale for the real number.
- **Bandwidth counter:** bytes of events and snapshots actually sent in the replay versus continuous HD video from the same cameras (4 Mbps each).
- Be honest on stage: 5G vs 4G differs by fractions of a second on a small event. The 5G case is consistent low latency, evidence frames on demand, and a reserved slice at peak hours. Batch Wi-Fi is where the gap is dramatic.

## Scenarios

| ID | Scenario | Expected |
|---|---|---|
| S0 | Normal flow, an ambulance uses the lane | No alert |
| S1 | A car stops at the mouth of the emergency lane; turning traffic squeezes past and the approach queues during green. Ambulance AMB-07 is announced at 0:30 (ETA about 45 s) | Alert, high urgency, raised to critical when the ambulance is announced |
| S2 | A car turns into the one-way emergency lane against the flow; an ambulance is inbound | Alert in under 2 s, critical |
| S3 | Long red: speeds fall to zero and vehicles queue, then move on green | No alert |
| S4 | A car stops 45 s in the drop-off bay (allowed 90 s) | No alert |
| S5 | LOOP-E1 keeps re-sending a 40 s old "stationary vehicle" reading; CAM-01 shows the lane clear | Unverified, needs review, no dispatch |
| S6 | S1 with a crowded crossing at the main entrance | Shortest diversion rejected with the reason; safer route offered |

Scenarios are JSON files in `config/scenarios/` and are seeded, so every replay is identical. In S1/S6 the slowdown of turning traffic is part of the synthetic scenario (a speed cap while the blockage is present); the edge only sees the resulting camera tracks.

## How it fits together

```
config/site_hospital.json ─┐
config/scenarios/S*.json ──┴─> sim.py ──(sensor messages, 5 Hz)──> runner.Network (5G / 4G / Wi-Fi, simulated)
                                                                          │
                                                                          v
                                    edge.py: wrong-way rule · features · Isolation Forest (model.py) · trust layer · naive baseline
                                                                          │ alerts
                                                                          v
                             runner.py: snapshot.py (CCTV frame) · diversion.py · llm.py (Tencent Cloud LLM / template)
                                                                          │ WebSocket
                                    ┌─────────────────────────────┼─────────────────────────────┐
                                    v                             v                             v
                      web/console.html (operator)     web/marshal.html (guard)      web/crew.html (ambulance)
```

- `clearlane/sim.py`: seeded traffic simulator (car following, signal cycle, pedestrians) that emits camera tracks, loop readings and signal state.
- `clearlane/edge.py`: the edge node. It only sees sensor messages, never the simulator's ground truth.
- `clearlane/model.py`: trains the Isolation Forest (`python -m clearlane.model`).
- `clearlane/evaluate.py`: the metrics (`python -m clearlane.evaluate`).
- `clearlane/snapshot.py`: renders the CCTV-style still through a pinhole camera model, with grain, burned-in camera ID and timestamp, lane overlay, bounding box and trajectory arrow. Each frame is marked SYNTHETIC.
- `clearlane/runner.py` and `clearlane/server.py`: real-time replay and the FastAPI + WebSocket server.

## Adapt it to another site

Copy `config/site_hospital.json`, change the lane polygons, crossings, cameras, loops, paths and road graph, and start with `CLEARLANE_SITE=config/your_site.json python -m clearlane.server`. Retrain with `python -m clearlane.model` and re-measure with `python -m clearlane.evaluate`, since normal traffic differs per site.

## Notes

- If the saved model fails to load (for example a different scikit-learn version), the server retrains it on start.
- The team still needs the Tencent WorkBuddy / CodeBuddy prompt screenshots as AI proof.
