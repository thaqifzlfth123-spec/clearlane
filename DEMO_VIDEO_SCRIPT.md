# ClearLane: backup demo video script (about 4 minutes)

The submission needs the prototype link **or** a video that covers all four steps of the brief, the false-alarm guard included. Record this once the public link works, so the video and the link show the same thing.

## Before you record

- **Screen:** 1920×1080, browser full screen (F11), zoom 100%. Close other tabs and notifications.
- **Recorder:** Windows **Win+Alt+R** (Xbox Game Bar) records the window; OBS Studio works too. Use a headset mic and a quiet room.
- **Phones:** press **Show phones** in the console so the marshal and ambulance crew views are docked on the right.
- **Speed:** the dropdown next to "Any scenario…" sets the replay speed. The script says when to use 2×. When you speed up, say so ("sped up two times"), because judges value honesty.
- **Rehearse twice.** Timings below are targets. If a take goes wrong, keep recording, press the ▶ button again, and cut the mistake out later (Clipchamp, which comes with Windows, is enough).

## Script

| Time | Do this | Say this |
|---|---|---|
| **0:00–0:20** Intro | Console open, nothing playing. Point at the map. | "Every minute an ambulance waits at a blocked hospital entrance matters. Today, a car stopped in the emergency lane goes unnoticed until it escalates. ClearLane watches the emergency lane through the hospital's existing cameras, at the edge, over 5G." |
| **0:20–0:45** Step 1, normal movement | Click **1 Normal movement**, then **▶ S0 Normal flow** (1×). | "A normal afternoon. Approach traffic around 31 km/h, the crossing is clear, every sensor input is fresh, shown in green at the bottom. The anomaly score stays low. An ambulance uses its lane normally. No alert." |
| **0:45–1:10** Step 2, wrong-way on 5G | Click **2 Trigger a safety event**, then **▶ S2 Wrong-way · 5G**. Wait for the red CRITICAL card (about 12 s). | "A car turns into the one-way emergency lane against the flow. A geometry rule, not AI, sees it heading the wrong way for three samples. Over 5G the alert lands in about half a second, the car barely a metre in, with the camera snapshot from the edge. An ambulance is inbound, so it is already top priority." |
| **1:10–1:40** Same event on Wi-Fi | Set speed **2×**. Click **▶ S2 Wrong-way · Batch Wi-Fi**. Point at "EDGE VIEW … BEHIND" and the red STALE badges. When the card lands, open the **5G & latency** tab. | "Sped up two times. Same event on batch Wi-Fi: the edge only gets data every 30 seconds. Every input goes stale, and the alert arrives about 20 seconds late, with the car nearly 30 metres in, face to face with the ambulance. Between 5G and 4G the gap is fractions of a second; the 5G case is consistent low latency, evidence frames on demand, and a reserved slice at peak hours. The latency profiles are simulated; the phone round trip is measured live." |
| **1:40–2:45** Step 3, verify and coordinate | Click **3 Verify & coordinate**, keep **2×**, then **▶ S6 Blocked lane · busy crossing**. When the card appears, point at: snapshot, trust layer inputs, "Why the model flagged it", the AI triage brief, the diversion check with the ✕ on crossing P2, the **Ambulance AMB-07** pill when it jumps to CRITICAL, and the entrance sign VMS-1 on the map. Click **Confirm & dispatch marshal**. On the docked phone press **Acknowledge**, then **Lane cleared**. Switch the phone tab to **Ambulance crew** to show the history. | "A car stops in the emergency lane. A speed rule alone would fire at every red light, so an Isolation Forest trained on normal days looks at speed, queue, signal phase and dwell time together. Camera and loop agree, and the inputs are milliseconds old: verified. The LLM on Tencent Cloud writes a five-second brief. It explains, it never decides. The diversion check rejects the shortest route because the crossing is crowded, and recommends the service road. An ambulance is now two minutes out, so the alert jumps to critical. The entrance sign already tells the driver to move, automatically. The AI suggests, a person decides: I confirm. The marshal's phone buzzes, they acknowledge, they clear the lane, and the ambulance crew is told: main bay clear." |
| **2:45–3:10** No guard at the desk | Click **▶ S6 No guard answers**, set **4×**, do nothing. When the yellow "No operator response" banner appears, show the marshal phone ("Please check on site") and the crew's **UNCONFIRMED** advisory, then press **Confirmed on site**. | "Sped up four times. What if nobody is at the desk? After 30 seconds with no answer, ClearLane warns the ambulance crew, clearly marked unconfirmed, and escalates to the marshal on site. A person still checks before anyone is sent." |
| **3:10–3:45** Step 4, false-alarm guard | Click **4 False-alarm guard**, speed **2×**. **▶ S3 Red-light queue**: point at the grey struck-through "Naive rule would alert" lines and the naive counter, while ClearLane shows All clear. Then **▶ S5 Stale loop**: point at the struck-through LOOP-E1 input "40 s old", the locked Confirm button, press **Need more evidence**, then **Dismiss**. | "A red-light queue: speeds hit zero, a naive rule raises an alarm, ClearLane stays quiet. Here a loop sensor keeps resending a 40-second-old reading, while the camera shows the lane clear. ClearLane does not dispatch: unverified, needs review. A fresh frame confirms it's clear, and the faulty loop is flagged for maintenance." |
| **3:45–4:00** Close | Open the **Metrics** tab. | "Over 50 noisy normal runs, the naive rule raised 64 false alarms. ClearLane raised zero, and caught every blocked lane and wrong-way entry in our tests. All on existing cameras, at the edge, over 5G. This hospital entrance is site config number one; the same setup fits malls, towers and transport hubs." |

## Notes

- All data is synthetic, and the camera frames are marked SYNTHETIC. Say "in our synthetic tests" if you quote the numbers.
- If the Tencent key isn't set, the card says "Template" under the brief. Set the key first so the video shows the Tencent Cloud LLM.
- Remember the separate requirement: WorkBuddy / CodeBuddy prompt screenshots as AI proof.

## Optional extra (about 30 s): real video test

Use it after the close, or in Q&A when someone asks "is it all fake data?"

| Do this | Say this |
|---|---|
| Click **Real video** (top bar of the console), press ▶. Point at the red "Pretend ambulance lane" box and at the "BLOCKING LANE" brackets when they appear at 0:07. Then point at the queue on the left and the "simple rule" counter. | "This is a real junction camera from UA-DETRAC, a public research dataset. It is not a hospital. We drew a pretend ambulance lane on it. A car detector finds every vehicle, and the same AI model from the demo scores it. After 7 seconds of a car standing still in the lane, ClearLane asks a person to check. The queue on the left fools a simple speed rule, but ClearLane stays calm about it." |
