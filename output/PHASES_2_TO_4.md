# Delhi Transit: development phases 2–4

Implemented on 1 December 2026. These phases extend the Phase 1 prototype;
they do not establish independently measured occupancy accuracy or production capacity.

## Phase 2 — Routing improvements

The planner now checks up to four boarding/alighting alternatives per candidate
route and direction before choosing a result. A closest stop without timetable
service no longer automatically excludes another nearby usable stop.

One-transfer search checks up to 80 candidate interchanges by default before
choosing the best feasible option for each ordered route/direction pair. A failed
connection at the first interchange no longer excludes all later interchanges for
that pair. Feasible alternatives compete using the selected fastest/comfortable
ranking. The two-minute connection buffer is retained.

The rider UI and `/journeys` now accept:

| Control | API parameter | Allowed values |
| --- | --- | --- |
| Walking limit | `max_walk_m` | 0–800 metres, further capped by dataset configuration |
| Connections | `max_transfers` | 0 for direct only; 1 to include one interchange |

The UI offers 200, 400 and 800 metres. The limit applies to each access walk;
it is not a total journey walking budget or an accessible pedestrian route.
Distances remain straight-line estimates. Search remains bounded; it does not
guarantee a network-wide optimum or cover every trip-specific branch.

## Phase 3 — Independent crowding validation workflow

`scripts/validate_occupancy.py` compares a frozen `crowding.parquet` with passenger
counts collected independently of the ticket model. Start with the empty header
in `examples/occupancy_observations.csv` and populate it with real observations.

| Column | Meaning |
| --- | --- |
| `observation_id` | Unique, nonempty count identifier |
| `observed_at` | Timestamp with explicit offset, such as `2026-12-01T08:05:00+05:30` |
| `route_id` | Exact internal GTFS route ID, preserving leading zeroes |
| `direction_id` | 0 or 1, matching the frozen model |
| `seg` | Segment index in the processed route stop sequence |
| `observed_load` | Independently counted onboard passengers on that segment |

Counts are converted to Asia/Kolkata and matched by route, direction, weekday or
weekend, half-hour bin and segment. Duplicate IDs, duplicate model bins, negative
or nonfinite counts, fractional segment indices and timestamps without offsets
are rejected. Missing bins stay unmatched and reduce reported coverage.

Fixed-model comparison:

```powershell
.\.venv\Scripts\python.exe scripts/validate_occupancy.py observations.csv --config config.yaml
```

Optional calibration and chronological evaluation:

```powershell
.\.venv\Scripts\python.exe scripts/validate_occupancy.py observations.csv --config config.yaml --cutoff '2026-12-10T00:00:00+05:30'
```

Only counts strictly before the cutoff fit a nonnegative, zero-intercept
least-squares uplift against the existing model's unscaled ticket estimate.
Counts at or after the cutoff evaluate both the unchanged and calibrated models.
A training-mean baseline is scored on those same later counts. The command never
modifies configuration or model files.

The JSON report contains MAE, RMSE, signed bias, label agreement, confusion counts,
per-route metrics for the current model, match coverage, split sizes, capacity
assumptions and SHA-256 hashes of both input files. Output defaults to
`outputs/independent_validation.json` and is ignored by Git.

The operator must freeze the model before collection and verify the counts'
independence, collection method and bus/segment mapping. Repeated counts from a
single vehicle trip are correlated. A small sample does not justify a general
accuracy claim. No independent passenger observations were available during this
implementation; tests use constructed fixtures and no real-world validation
result has been manufactured.

## Phase 4 — Deployment readiness and repeatable checks

`/livez` reports that the API process can respond. `/readyz` returns HTTP 200 only
when the required dataset components are ready, otherwise HTTP 503 with named
checks. Real data requires loaded stops, route stops, crowding, and a readable,
nonempty timetable with the expected query columns. Synthetic fixtures may omit
the timetable and explicitly report that fact. Optional GPS/account providers
are not required for guest journey planning readiness.

Render and Docker use `/readyz` for health checking. `requirements.lock` pins the
tested dependency versions; Docker, Render and GitHub Actions install that file.
`requirements.txt` retains the broad project dependency declarations. To update
the lock, resolve dependencies in a clean Python 3.12 environment, run the checks,
and replace the lock from that environment.

Local preflight uses the selected dataset:

```powershell
$env:TRANSIT_CONFIG = 'config.yaml'
.\.venv\Scripts\python.exe scripts/prepare_deploy.py
.\.venv\Scripts\python.exe scripts/check_runtime.py
```

The GitHub Actions workflow installs Python 3.12 and Node 22, builds synthetic
fixtures, runs Python and vehicle-motion tests, checks rider JavaScript syntax,
and runs the synthetic readiness preflight. It will run when the changes are
pushed; it has not been executed on GitHub as part of this local implementation.

A bounded smoke workload can target a running local or deployed service:

```powershell
.\.venv\Scripts\python.exe scripts/smoke_test.py http://127.0.0.1:8000 --from 'Kashmere Gate ISBT' --to AIIMS --depart '2026-11-20T08:00:00+05:30' --requests 20 --concurrency 4 --output outputs/smoke-local.json
```

The tool reports failures, empty journey responses, p50/p95 latency and request
throughput. It exits nonzero for failed requests. A valid empty timetable result
is counted separately and is not automatically a service error. This workload
does not establish public hosting, memory limits or production capacity.

## Verification

- Python: 50 tests passed, including timetable-feasible boarding/interchange
  alternatives, direct-only and walking constraints, count validation and readiness.
- JavaScript: four vehicle-motion tests passed; rider script syntax passed.
- Browser: Edge desktop and 390 px mobile checked; selected controls reached the
  API and returned direct-only results, with no horizontal body overflow.
- Local synthetic smoke: 20 requests, four concurrent clients, zero failures,
  zero empty responses; p95 about 1.04 seconds in this environment.
- Synthetic and restored real-data readiness preflights passed, including the real
  timetable queryability check. Public deployment and independent field
  passenger-count collection remain external follow-up work.

## Follow-up — timetable reliability, 2 December 2026

Journey searches now filter timetable trips by the selected route direction when
that metadata exists. Legacy timetable bundles without a direction column remain
usable; null or blank direction values remain unspecified.

Journey planning chooses the earliest destination arrival within the existing
two-hour boarding window. This allows a later express service to beat an earlier
local service. Departure boards retain earliest-departure ordering. Midnight
lookups compare arrivals across the previous/current/next service-day candidates.

Direct journeys and individual transfer legs now expose `trip_id`,
`scheduled_arrival`, and an unrounded `arrival` including access/egress walking.
The existing `scheduled_departure` remains available. Onward legs start after
the full, unrounded first-leg arrival plus the connection buffer; display rounding
cannot shorten that buffer. Timetable reads now use read-only connections and
close those connections explicitly.

Verification after these changes:

- 57 Python tests passed, including overtaking express trips, direction metadata,
  numeric exception types, midnight arrivals, API ordering, and transfer precision.
- Real-data readiness passed. A direct Kashmere Gate → AIIMS search for
  2 December 2026 at 08:00 IST returned three scheduled options with trip IDs.
- A real-data smoke workload including transfer search completed four requests
  with two concurrent clients: zero failures and zero empty responses. Observed
  p50 was about 5.35 seconds and p95 about 7.33 seconds. These are local checks
  on one stop pair, not public hosting or network-wide performance measurements.
- Changes remain local. No public deployment or independent passenger-count
  accuracy validation was performed.

## Transfer-search optimization — 2 December 2026

Profiling identified repeated categorical-index reconstruction in crowding
lookups, repeated leg calculations and repeated timetable connections/calendar
queries. Exact crowding-index lookup, a bounded per-search leg cache and a
per-search read-only timetable session reduce that work. Calendar caches and
connections are isolated between concurrent searches and discarded at the end
of each search. Timetable build/restore now creates a route/service/trip index.

The optimized real-data search matched the saved baseline result exactly on
the checked Kashmere Gate → AIIMS query. Warm single-search measurements were
about 1.3–1.8 seconds. Repeating the four-request, two-client HTTP smoke workload
gave zero failures/empty responses and p95 about 3.18 seconds, compared with
7.33 seconds before optimization on the same stop pair and departure. This small
local workload does not establish performance across the network or in hosting.

59 Python tests and four JavaScript tests passed. The Python suite was also run
with the synthetic dataset configuration used by CI. New tests cover concurrent
timetable sessions, exception cleanup and fresh calendars between searches.
