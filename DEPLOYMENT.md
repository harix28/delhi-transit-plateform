# Hosting Delhi Transit

The frontend and FastAPI backend run as **one Python web service**. Open the service URL directly; no separate frontend host or CORS setup is needed.

## Render (recommended first deployment)

1. Commit and push this project to your GitHub repository, including `data/deploy/schedule.sqlite.gz`, its JSON checksum, the processed Parquet files, and the frontend assets. Do not commit `.env`, `.venv`, raw tickets, or raw GPS.
2. In Render choose **New > Blueprint**, connect that repository, and select its `render.yaml`. For an existing Render service, update its build and start commands to the values below, then deploy the new commit.
3. The repository root should be the folder containing `requirements.txt`. This checkout already has that layout. If you uploaded the outer `Public Transit` folder instead, set the service's **Root Directory** to `delhi-transit-platform` (and select the YAML in that folder when using a Blueprint).
4. Use these settings:

| Setting | Value |
| --- | --- |
| Service type | Web Service |
| Runtime | Python 3 |
| Build command | `pip install -r requirements.lock && python scripts/prepare_deploy.py` |
| Start command | `python -m uvicorn src.api.main:app --host 0.0.0.0 --port $PORT --workers 1` |
| Health check path | `/readyz` |
| `PYTHON_VERSION` | `3.12.14` |
| `TRANSIT_CONFIG` | `config.yaml` |

5. Add any credentials you need under the service's **Environment** settings. Values from your local `.env` are not uploaded by Git:

| Variable | When needed |
| --- | --- |
| `TRANSPORTSTACK_API_KEY` | Real bus GPS feed; without it the map reports GPS unavailable |
| `TRANSPORTSTACK_ETA_API_KEY` | Approved ETA Calculator service; sent only from the backend in `x-api-key` |
| `TRANSPORTSTACK_JOURNEY_API_KEY` | Separately approved journey-planner service; enables the optional provider planner |
| `TRANSPORTSTACK_VEHICLE_URL` | Optional provider-approved feed URL; the documented default is built in |
| `SUPABASE_URL` | Optional verified rider accounts |
| `SUPABASE_PUBLISHABLE_KEY` | Optional verified rider accounts; use the publishable key, never a service-role key |
| `APP_ORIGIN` | Exact service origin, e.g. `https://your-service.onrender.com`, without a trailing slash; needed for account writes behind a proxy |

For Supabase accounts, enable the desired email/phone OTP provider in Supabase and configure its email/SMS delivery. Entering keys alone does not configure delivery. The app remains usable as a guest.

6. Open the public service URL after deployment. Check `/health`: `ready` and `timetable_available` should both be true for the real dataset. Check `/vehicles`: an unavailable feed returns an empty list with `available: false`, never simulated buses disguised as live GPS.

Render free services sleep after 15 minutes without traffic and can take about a minute to wake. For a responsive public app, choose an always-on paid instance. The Blueprint keeps the free plan so creating it does not silently select paid compute. See [Render FastAPI hosting](https://render.com/hosting/fastapi) and [free-service limits](https://render.com/docs/free).

Keep one worker for the bundled local tables. Additional workers each load their own dataset and increase memory use. Check Render's memory chart under realistic journey-search traffic before choosing the final instance size; a small-instance capacity guarantee has not been established.

## Why the timetable bundle matters

The full `schedule.sqlite` and raw `stop_times.txt` are intentionally Git-ignored. A fresh deployment previously lacked a timetable. The tracked compressed bundle contains the public static GTFS schedule tables; the build verifies its checksum, restores SQLite, and recreates query indexes. No private ticket or raw GPS archive is needed at runtime.

After updating your GTFS data, rebuild the timetable and its bundle locally before committing:

```powershell
$env:TRANSIT_CONFIG = 'config.yaml'
.\.venv\Scripts\python.exe scripts/build_schedule.py
.\.venv\Scripts\python.exe scripts/prepare_deploy.py --bundle-schedule
```

The current bundle is about 30 MB. Keep the `.gz` and `.json` files together. If the bundle is absent, the build can use an existing schedule or rebuild from raw `stop_times.txt`; otherwise it fails with a setup error instead of deploying fabricated schedules.

Files restored during the build are included in the deployment. No persistent disk is required for this read-only dataset. Render free instances lose files written at runtime on restart/redeploy; updates must go through a new build. See [Render filesystem limits](https://render.com/docs/free) and [Blueprint reference](https://render.com/docs/blueprint-spec).

## Railway or another Docker host

The included `Dockerfile` restores the same timetable during image build. The `.dockerignore` excludes local credentials and private raw data.

On Railway: create a project from GitHub, select this repository, let it detect the Dockerfile, add the environment variables above, and use **Settings > Networking > Generate Domain**. Set `APP_ORIGIN` to that domain for accounts. See [Railway's FastAPI guide](https://railway.com/guides/fastapi).

For another container host, expose its assigned `PORT`; the image defaults to 8000. Set the health path to `/readyz`. Build and test locally if Docker is installed:

```text
docker build -t delhi-transit .
docker run --rm -p 8000:8000 --env-file .env delhi-transit
```

## If something fails

- **Build cannot find requirements.txt:** correct the service Root Directory.
- **Timetable bundle missing/checksum mismatch:** regenerate it and push both bundle files.
- **`/health` returns 503:** inspect deployment logs for missing/invalid selected processed tables.
- **`timetable_available: false`:** confirm the build command includes `prepare_deploy.py` and the bundle is committed.
- **No GPS buses:** set the separately approved Vehicle Positions key in `TRANSPORTSTACK_API_KEY` in local `.env` or the host's environment settings, then restart/redeploy the server. ETA and journey keys do not configure GPS. `/vehicles.reason` distinguishes `missing_key`, `unauthorized`, timeout and provider failures. Connected feeds can also be empty or contain only stale positions; the tracker displays these states separately.
- **Account writes return 403:** set `APP_ORIGIN` to the exact HTTPS origin. All account requests should use that same app origin.
- **First visit is slow:** this is expected when a free Render instance wakes. Use an always-on instance if this delay is unacceptable.
- **Old UI after a deploy:** reload the installed app. The service worker now updates static resources from the network and never caches account or transit API responses.


Live-map responsiveness: the browser checks every 2 seconds using conditional requests, and the shared backend checks the provider every 10 seconds by default (`TRANSIT_FEED_REFRESH_SECONDS`, minimum 5; adjust to your provider quota). Unchanged responses return HTTP 304. Markers ease to newly reported coordinates over 700 ms and never extrapolate beyond confirmed GPS samples. This does not provide millisecond GPS measurements; accuracy and freshness depend on the provider and vehicle timestamps.

After the first GPS fetch, expired feed caches refresh in one background worker while requests receive the last snapshot immediately. Positions older than five minutes are still marked stale. The first fetch after a process restart can wait for the provider. Route trackers load station/GPS details independently of historical crowding; late crowding responses update the active timeline without delaying its initial display.

Before deployment, run `python scripts/check_runtime.py` with the real dataset selected. `/readyz` requires crowding and a queryable timetable for real data; `/livez` checks only process liveness. A bounded journey workload is available through `scripts/smoke_test.py`. See [phases 2–4](output/PHASES_2_TO_4.md) for usage and verification limits. Docker, Render and CI use the pinned `requirements.lock` file.

## Approved ETA and journey services

The provider clients call only the documented HTTPS Transport Stack backend and
do not follow redirects with credentials. The three service credentials are
separate: GPS, ETA and journey planning. An ETA/journey approval does not configure
GPS access. Keep values in local `.env` or the host's secret environment settings;
never put them into frontend code or Git.

- `/transit/stops/{stop_id}/etas` exposes normalized stop-arrival predictions.
- `/transit/vehicles/{vehicle_id}/etas` exposes normalized upcoming-stop predictions.
- `/transportstack/journeys?from=...&to=...` uses the separate provider planner.

Stop explorer shows predictions and scheduled departures in separate sections.
Predictions refresh every 30 seconds while the sheet is open and visible. The
server caches successful provider snapshots for 20 seconds, bounds the cache,
limits concurrent upstream requests and times out requests after eight seconds.
Unknown freshness is labelled; positions older than five minutes and stop
snapshots older than two minutes are excluded. Cached minute estimates count down
from the original snapshot, rather than restarting on every browser request.

The planner's new selector keeps the crowding-aware planner as the default. The
optional Transport Stack planner uses provider walking/interchange choices, so
local walk limits, transfer limits and historical-crowding ranking controls are
disabled for that selection. The documented provider request accepts only a time
of day; dates other than today return `unsupported_date` without an upstream call.
Static provider responses are labelled timetable estimates. Provider itineraries
do not acquire local crowding scores. No-route/error responses offer a return to
the local planner. Synthetic demos never request live provider data.

Provider errors and failed authentication produce explicit unavailable responses;
raw upstream errors and credentials are not relayed to the browser. The initial
live validation saw both a temporary journey-service HTTP 503 and a later valid
v2 itinerary response, so upstream availability can vary.

## When a feature works locally but not on Render

Check `/health` and `/readyz` first. `/health.services` reports whether GPS, ETA,
journey-planner and account configuration is present, without exposing values.
`revision` reports Render's deployed Git commit, so you can distinguish an older
deployment from a newer source commit.

For the existing service, add `TRANSPORTSTACK_ETA_API_KEY` and
`TRANSPORTSTACK_JOURNEY_API_KEY` under **Environment**, using the separately approved
values. Save and redeploy. The local ignored `.env` is intentionally absent from
GitHub and Render. New Blueprint installations prompt for these secrets through
`sync: false`; adding those declarations does not populate secrets on an existing
service. See [Render's secret-variable rules](https://render.com/docs/blueprint-spec#prompting-for-secret-values).

GPS requires its own approved `TRANSPORTSTACK_API_KEY`. Accounts require valid
Supabase URL/key and configured message delivery. Missing optional services do
not disable guest timetable planning. `APP_ORIGIN` remains the override for custom
domains; otherwise the account adapter uses Render's trusted `RENDER_EXTERNAL_URL`
to handle HTTPS termination correctly.

Crowding diagnostics now scans the Parquet file in bounded batches and keeps
only the highest-ranked requested rows. Previously, converting the entire
historical table to pandas produced an observed local process peak around
596 MiB. A fresh process with the bounded implementation peaked around 442 MiB
while exercising diagnostics and a direct journey. These Windows measurements
do not guarantee production memory use under concurrent traffic.

The first Linux release-budget check additionally caught a 583.8 MiB process
peak. Startup now decodes repetitive crowding strings as Arrow dictionaries
before conversion to pandas, with threaded reads disabled. Converting the full
string columns first and only then categorizing them can exceed the budget even
when steady-state memory is lower. Crowding data now retains compact columns and
looks up route/direction groups without constructing and sorting a global
four-level index over every historical segment observation.
The Linux release limit remains 480 MiB.

The release workflow now restores the real timetable and runs:

```text
python scripts/check_runtime.py --functional --memory-limit-mib 480
```

This Linux check verifies static assets, stop search, a scheduled Delhi journey,
crowding diagnostics and peak process memory. Optional credentials are not
required for this check, and it makes no authenticated external service calls.

Journey search ranks timetable/crowding candidates before loading their road
shapes. Only the returned journeys receive map geometry, with repeated retained
legs sharing the same per-search shape result. Route-stop rows are indexed lazily
by route and direction instead of repeatedly scanning the full network for each
leg. This preserves the candidate search and returned routes while reducing I/O.
On the checked five-option Kashmere Gate → AIIMS search, road-shape reads fell
from 115 to seven and local profiled time from about 7.6 to 2.1 seconds. The
returned JSON, including geometry, matched the saved baseline exactly. A live
pre-change request took about 46 seconds on the existing Render service; timings
depend on the stop pair, instance load and whether the service is already awake.
