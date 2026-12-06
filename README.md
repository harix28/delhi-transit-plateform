# Delhi Transit: crowdedness-aware journey planner

A working **Phase 1 / Problem 2 research prototype** for Transport Stack Hackathon 2026. It combines historical ticket-derived crowding estimates, GTFS journey planning and a separate live GPS map. Crowding estimates are uncalibrated historical estimates, not live passenger counts or seat guarantees.

The [phases 2–4 implementation](output/PHASES_2_TO_4.md) adds walking and connection controls, timetable-feasible routing alternatives, independent passenger-count validation tooling, readiness probes, pinned deployment dependencies and CI checks.

Timetable routing also respects available direction metadata, compares destination arrival times, and preserves full arrival precision for transfer buffers. Journey results include selected trip IDs and scheduled arrival timestamps; departure boards still show the next departure.

## Run locally on Windows

From this repository folder, create a Python 3.12 virtual environment and install dependencies if needed:

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.lock
.\start.ps1 -RealData
```

Open http://127.0.0.1:8000. For another device on the same network, use this computer's LAN address and port 8000. The default start script binds all interfaces. Windows Firewall must allow the connection.

For an explicitly synthetic demo:

```powershell
.\.venv\Scripts\python.exe scripts/create_demo.py
.\start.ps1
```

Demo fixtures contain 20 stops, eight illustrative routes in both directions and 6,048 synthetic tickets. They are not actual Delhi operations. Selected configuration is respected; missing data is not silently replaced by a demo.

## Features and limits

- Compact dark interface throughout the planner, cost calculator, nearby stops, profile, saved stops, help, stop picker, departure explorer and bus tracker. A shared header, carbon-dark surfaces, electric-lime accents and a bundled Manrope typeface keep the journey form prominent. A dedicated booking card and tracking/fare shortcuts give the home screen a consistent visual hierarchy. Optional calculator and profile controls expand on demand; route cards keep transfer details visible with schedule/crowding diagnostics in a disclosure. The map uses compact bus markers until zoomed in or filtered by route. Larger-text and reduced-motion preferences remain available in Profile.
- A separate **Trip cost** screen compares estimated adult fares for direct buses and journeys with one bus change. Each boarding is priced separately. Distance-entry mode supports mixed AC/Non-AC legs, 1–20 adults and a doubled return estimate without requiring route data. Route estimates use map geometry rather than official fare stages; concessions and special-service fares are excluded.
- Profile settings work for guests: home/work stop shortcuts, journey and walking preferences, larger text and reduced animations. These settings, saved stops and recent searches stay on the device. The five main tabs are Plan, Trip cost, Live map, Nearby and Profile; saved stops are available from Profile. Extra planner controls are under Journey options.
- Direct and bounded one-transfer bus journeys on GTFS, with an 800 m access-walking limit.
- Fastest or comfortable ranking among searched candidates; no global-optimum guarantee.
- Historical segment crowding, with explicit unknown stretches, coverage and sample confidence.
- Real GPS positions when provider access is configured. Browser checks every second; shared upstream checks default to one second. Open stop arrival predictions also check every second, with shared requests for the same stop. Provider rate limits and slow responses can delay new data. Marker animation does not increase GPS precision.
- Approved Transport Stack ETA predictions in stop explorer, separate from the timetable; stale data is excluded. A separate optional provider bus planner is available through the planner selector. Its static results are labelled timetable estimates and do not carry local crowding scores.
- No fabricated departures. If a timetable exists but has no matching service, the planner returns no journey. Without a timetable, journey timing is labelled estimated.
- Straight-line walking, heuristic ticket-trip grouping, uniform stop-time offsets, assumed capacity and unvalidated real-data uplift remain limitations.

## Data and reproducibility

Put authorized static GTFS under `data/raw/gtfs`, ticket CSV/ZIP under `data/raw/tickets`, and optional historical GPS SQLite files under `data/raw/gps`. See [the technical note](output/METHODOLOGY.md) for commands and assumptions. Private raw archives and `.env` are ignored by Git.

The saved evaluation reports 1,317,662 usable ticket records and 891,048 matched records (67.62% of usable records). In 78,588 qualified held-out bins, scaled ticket-load MAE is 7.53 and label agreement is 72.81%. These cover 9.25% of test bins and do **not** measure actual onboard occupancy accuracy. See [validation audit](outputs/validation_audit.json) and [uplift sensitivity](outputs/uplift_sensitivity.csv).

```powershell
.\.venv\Scripts\python.exe scripts/audit_crowding.py
.\.venv\Scripts\python.exe -m pytest -q
node --test tests/vehicle-motion.test.cjs tests/live-tracker.test.cjs
```

Unit/API tests verify software behavior, not predictive accuracy on real buses.

The [Phase 2 evidence review](output/PHASE2_EVIDENCE.md) reconciles saved evaluation artifacts, documents fresh structural screening of the organizer's ticket archive, and lists the remaining field-validation work. Reproduce the saved-aggregate checks with `python scripts/phase2_evidence.py --config config.yaml`; add `--tickets data/raw/tickets/October-Delhi.csv.zip` for checksum-verified raw screening. This does not retrain the model or establish independently measured occupancy accuracy.

## API

- `/health`: readiness, selected dataset and timetable/speed-data availability.
- `/livez`: process liveness. `/readyz`: required data readiness, with HTTP 503 for incomplete real datasets.
- `/journeys?from=...&to=...&depart=...&mode=fastest&max_walk_m=400&max_transfers=0`: bus journey candidates with walking/connection constraints.
- `/crowding/route/{route}?depart=...`: exact route/direction historical crowding and coverage; optional `direction`, `day_type`, `half_hour` filters.
- `/crowding/top`: historical load diagnostics.
- `/vehicles`: real GPS availability, timestamps and positions; conditional requests supported.
- `/transit/stops/{stop_id}/departures`: timetable departures, not live traffic ETAs.
- `/transit/stops/{stop_id}/etas` and `/transit/vehicles/{vehicle_id}/etas`: approved provider arrival estimates, with availability/freshness information.
- `/transportstack/journeys`: optional provider itineraries for today; requires its separately approved key.
- `/docs`: interactive API documentation.

Times without offsets are interpreted as Asia/Kolkata. Raw route IDs and public route codes are distinct; use `code:729` for an explicitly public code where IDs could collide.

## Hosting and submission

[DEPLOYMENT.md](DEPLOYMENT.md) explains Render and Docker/Railway deployment. Include the compressed timetable bundle and checksum in Git; the build restores the index. Add provider credentials to the host's environment settings. Supabase accounts are optional; guest journey planning works without them.

[Phase 1 proposal draft](output/PHASE1_PROPOSAL.md), [demo script](output/DEMO_SCRIPT.md), and [submission checklist](output/SUBMISSION_CHECKLIST.md) describe the remaining submission steps. The application has not been independently certified as production-ready.

## Credits

Uses FastAPI, Uvicorn, pandas, NumPy, PyArrow, SQLite, PyYAML, HTTPX, GTFS Realtime bindings, Leaflet and OpenStreetMap. Transit data: Delhi Transport Stack. Record team contributions and AI assistance accurately before submission. Dependencies and transit datasets retain their own licences/terms; select an explicit project source-code licence before calling the repository open-source.

The bundled Manrope font is distributed under the SIL Open Font License; see `frontend/fonts/OFL.txt`.
