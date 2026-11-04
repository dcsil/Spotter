# Spotter Demo 1: Version-0 baseline CUJ

**Status:** TEMPLATE — no user test or measurement results recorded.  
**Owner:** TBD  
**Audit date:** TBD (target: before Demo 1 user session)  
**Application commit:** `d7ee203db673b3c8f86857dc29da4b7a5ec12310` (`d7ee203` on `feat/11` at authoring time)  
**Deployed URL:** Local Demo 1 stack — dashboard `http://localhost:5173`, Core API `http://localhost:8000` (Docker Compose). No shared production URL in repo yet.

Preserve the completed Version-0 results for comparison in later demos. Do not substitute API response times for human task-completion times, or API test output for required UI screenshots.

---

## Persona and value-driven goal

**Persona (proposed for validation):** Outdoor **event supervisor** responsible for restricted-area safety during a large event (e.g. concert, festival). They work from a command post or mobile laptop, juggle radio/chat with ground staff, and must triage drone-derived alerts quickly without deep ML expertise. Demo 1 assumes a **single authorized supervisor account** (`SUPERVISOR_EMAIL` in root `.env`, verified via Supabase Auth through `POST /v1/auth/login`). Confirm responsibilities, environment, and accessibility needs with a real participant before treating this persona as validated.

**Current alternative / tools used (proposed):** Manual monitoring of drone feeds on separate screens, radio coordination, and ad hoc notes/spreadsheets for incidents—context switches between video tools, comms, and dispatch records. Spotter Demo 1 replaces that with one **supervisor dashboard** that surfaces **new zone-breach alerts**, a **snapshot**, zone metadata, and a **dispatch/dismiss** decision persisted by the Core API.

**User goal:** For a **real** restricted-zone breach on live/replayed footage, decide whether to **dispatch** response staff or **dismiss** the alert, using on-screen **zone name**, **confidence**, **timestamp**, **snapshot**, and **map pin**—and have that decision **saved** so the alert leaves the active queue.

**Proposed task to confirm:** Review a worker-generated restricted-zone breach alert (YOLO + zone rule on replayed drone footage) and record a **Dispatch** or **Dismiss** decision in the dashboard.

**Task start (observable):** Timer starts when a **new** breach alert appears in the **New alerts** list on the signed-in dashboard while the ML worker is processing the configured replay stream (`CLIP` in `.env`, default `okutama-2.1.1-1080p.mp4` → RTSP `drone1`). Do **not** start the timer on login alone if the participant is waiting for the first detection.

**Task finish (observable):** Participant clicks **Dispatch** or **Dismiss**; the API accepts the decision (`POST` decision endpoints); the incident **no longer appears** in the **New alerts** feed (poll interval 1.5 s). For **Dismiss**, an optional reason (≤500 characters) may be entered.

**Completion rule:** Task counts as complete only if (1) the participant used the **dashboard UI** (not raw API/curl), (2) **snapshot and zone name** were available on the selected alert (`has_snapshot` true for worker path), and (3) the chosen decision is **persisted** (`decided_by` supervisor UUID, incident removed from “new” list in UI). Record **Dispatch** vs **Dismiss** in the session log.

**Out of scope for this CUJ timing:** Starting Docker/services, seeding, or starting `ml-workers`; fixing misconfigured `.env`; training or swapping models. Those are setup prerequisites documented in `README.md`, `frontend/README.md`, and `ml-workers/README.md`.

---

## Falsifiable hypothesis and success thresholds

Set numeric thresholds and the test protocol **before** collecting results. These are **targets until measured**; do not report them as achieved.

**Hypothesis:** For the defined participant and scenario (Demo 1 event `evt_demo1`, replayed Okutama-family clip at an angle suitable for COCO person detection), the supervisor can complete **alert review → dispatch or dismiss** within the limits below **without assistance**, staying in the dashboard.

| Metric | Definition / measurement method | Pre-set threshold | Observed baseline | Pass / fail |
|--------|--------------------------------|-------------------|-------------------|-------------|
| Task completion time | Human elapsed time from **first appearance** of the target alert in **New alerts** to **finish** boundary above (includes reading snapshot, map pin, and hesitation) | **120 s** maximum | Not measured | Not evaluated |
| Context switches | Count departures from the Spotter browser tab or use of non-Spotter tools to complete the decision (radio/notes OK if participant stays on dashboard; **curl/Postman/API client** to decide counts as a switch) | **1** maximum | Not measured | Not evaluated |
| Severe friction | Abandonment, external assistance, or significant frustration | **0** maximum occurrences | Not measured | Not evaluated |
| Moderate friction | Hesitation/confusion followed by unassisted recovery | **2** maximum occurrences | Not measured | Not evaluated |
| End-to-end completion | Successful tasks / attempted tasks; **3** timed runs per participant after one untimed practice sign-in | **100%** (3/3) minimum | Not measured | Not evaluated |

---

## Session protocol

| Field | Record |
|-------|--------|
| Participant identifier and relationship to team | TBD — anonymize; disclose if the tester is a teammate |
| Device, browser, network, deployment | **Target:** laptop or desktop; **Chrome, Firefox, or Safari** (current stable); **localhost** Docker Compose (`docker compose up -d` for `db`, `storage`, `backend`, `frontend`, `mediamtx`, `replay`); ML worker on host (`cd ml-workers && uv run python -m worker.main`) per `ml-workers/README.md`; network loopback unless testing remote deploy |
| Footage source / clip / labelled breach interval | **Replay:** `data/footage/${CLIP}` (see root `.env.example`; demo seed references Okutama-Action). **Eval reference labels:** `eval/labels.csv` (e.g. `okutama-action-01.mp4`, `breach-001`, 7.50–10.49 s, `zone_restricted_1`). CUJ must use **worker-detected** alerts on replay, not manual `POST /v1/detections` injection |
| Model/configuration and application version | **Detector:** Ultralytics `yolo11n.pt`, version string `yolo11n-coco-bytetrack`, `IMGSZ=960`, ByteTrack, person class only (`ml-workers/worker/detector.py`). **Breach rule:** feet (bbox bottom-centre) inside zone polygon for **3** consecutive processed frames; same person/zone suppressed ~1 min (`ml-workers/README.md`). **Event/zones:** seeded from `config/demo-event.json` — event `evt_demo1` (“Spotter Demo 1”), zone `zone_restricted_1` (“Restricted Area”), frame-fraction polygon + map pin. **Dashboard:** React 19 + Vite 7, `VITE_EVENT_ID=evt_demo1`, alert poll **1500 ms** (`useIncidentPoll.ts`). **API:** FastAPI Core API, bearer JWT (Supabase), snapshots in S3-compatible storage (local SeaweedFS) |
| Number of participants and runs | TBD — recommend **1** external supervisor for Version-0 plus **3** timed runs each |
| Timer / observer / recording method | TBD — e.g. screen recording + observer stopwatch synced to “alert visible” and “alert left queue”; log assistance verbatim |
| Instructions and assistance policy | TBD — provide only: dashboard URL, supervisor credentials, and “process the next restricted-zone alert using the product.” **No** coaching on which button to press. Record any hint as assistance (counts toward severe friction if it substitutes for discovery) |
| Raw evidence and measurement log | TBD — save under `evidence/demo-1-v0/` (screenshots, recording, session log CSV/markdown) |
| Consent, privacy, and evidence redactions | TBD — redact `.env` secrets, Supabase tokens, and faces in snapshots if sharing outside the team |

**Prerequisites checklist (not timed):**

1. Root `.env` configured (`SUPERVISOR_EMAIL` / password, Supabase URLs/keys, `WORKER_API_KEY`, `DATABASE_URL`, S3 settings).  
2. `docker compose up -d` — backend seeds `evt_demo1` from `/config`.  
3. Footage present at `data/footage/` for `CLIP`.  
4. ML worker running against `rtsp://localhost:8554/drone1` (or eval file path for controlled clip).  
5. Frontend at `http://localhost:5173` (dev `npm run dev` on port **5173** or compose nginx on **5173**).

---

## Journey audit

The steps below are a **proposed test outline** aligned with the current UI, **not observations**. Replace them with exactly what the participant did, including errors, retries, and recovery. Number each screenshot and link the real file after capture.

| Step # | Action | Context switches | Time (seconds) | Friction severity | Evidence |
|--------|--------|------------------|----------------|-------------------|----------|
| 1 | Open dashboard (`http://localhost:5173`). On **Supervisor sign in**, enter email/password → **Sign in** (`LoginPage.tsx`; token in `sessionStorage`). | Not observed | Not measured | Not assessed | Screenshot pending |
| 2 | Land on **Spotter** header with event tagline (**Spotter Demo 1** when `GET /v1/events/evt_demo1` succeeds). Wait until **New alerts (N)** shows N ≥ 1 from worker (poll every 1.5 s). Select an alert in the list if not auto-selected (`Dashboard.tsx` selects newest). | Not observed | Not measured | Not assessed | Screenshot pending |
| 3 | In **Alert detail**, read type, **zone name**, **confidence %**, **time**; view **snapshot** JPEG (or loading/error state). Optionally view **Event map** panel: sample site-map SVG with a dot at `map_point`, or the **zone pin** at `pin_x`/`pin_y` when there is none (`EventMapPanel.tsx`). Opening detail marks incident seen (`useMarkSeen`). | Not observed | Not measured | Not assessed | Screenshot pending |
| 4 | In **Decision**, optionally enter **Dismiss reason**; click **Dispatch** or **Dismiss** (`DecisionControls.tsx`). Confirm alert disappears from **New alerts** and feed count drops. Note **409** path: “Already decided by someone else.” | Not observed | Not measured | Not assessed | Screenshot pending |
| Additional steps / errors / recovery | TBD — e.g. token expiry (re-sign-in), “Alert feed unavailable”, snapshot failure, empty feed while worker catches up | Not observed | Not measured | Not assessed | Evidence pending |
| **Total** | Apply defined task boundaries; exclude setup and time before first alert in queue | Not measured | Not measured | Not assessed | Session log pending |

**Severity rubric:** None/Great = unassisted, clear completion; Moderate = hesitation or confusion with independent recovery; Severe = abandonment, outside help, or significant frustration. Record failed tasks and timeouts, not just successful attempts.

**Known product constraints to watch during the audit (not pass/fail by themselves):**

- Map is a **static sample SVG**; dots need `map_point` from the API (`LIMITATIONS.md`).  
- Only **`SUPERVISOR_EMAIL`** may use supervisor APIs.  
- COCO `yolo11n` may **miss people** in nadir/downward footage; Demo 1 clips must be filmed at an angle.  
- Alerts may lag up to ~**1.5 s** plus detection latency; worker may **skip frames** if inference is slow.

---

## Highlights and lowlights

| Finding ID | Highlight / lowlight | Observed behavior | Severity | Step and evidence | Proposed fix / what to preserve |
|------------|----------------------|-------------------|----------|-------------------|--------------------------------|
| TBD | TBD | Not observed | Not assessed | Pending | TBD |
| TBD | TBD | Not observed | Not assessed | Pending | TBD |

---

## Product recommendations

At least two specific improvements must follow from **observed** pain points, not speculation. Rows below stay open until Version-0 measurement.

| Priority | Observed finding and evidence | Actionable technical/design change | Expected metric improvement | Owner / issue | How the next demo will test it |
|----------|-------------------------------|------------------------------------|-----------------------------|---------------|--------------------------------|
| 1 | TBD — pending user test | TBD | TBD | TBD | TBD |
| 2 | TBD — pending user test | TBD | TBD | TBD | TBD |

**Pre-test watch list (limitations only—not findings):** token refresh UX (`LIMITATIONS.md`), map asset delivery (#11), push vs poll feed, zone drift on moving drone, eval harness (#12).

---

## Baseline summary and validation gate

| Item | Value |
|------|--------|
| Total human task time | Not measured |
| Context switches | Not measured |
| Severe / moderate friction counts | Not assessed |
| Task completion rate and assistance | Not measured |
| Threshold comparison | Not evaluated |
| **Outcome** | **NOT YET EVALUATED** — choose Go or No-Go only after comparing results against **every** threshold |

**Measurement limitations:** TBD — participant representativeness, single-event/zone scope (`evt_demo1` / primarily `zone_restricted_1` in seed), sample size, localhost vs field network, detection variability on replay, and observer bias.

**Next sprint:** TBD — after the gate, pick one layer (e.g. dashboard map + `map_image_ref`, auth session refresh, or worker model/footage fit) and one **observed** friction category. For **No-Go**, specify the prerequisite fix and retest instead of adjusting thresholds retroactively.

Carry measured values into the cumulative tracker in `reflections.md` when that file exists; do not rewrite this baseline to make later results appear better.
