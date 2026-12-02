# Phase 2 Problem 2 evidence review

Team shortlisting and organizer acceptance are not verified by this report.

## Evidence scope

Cross-check of saved evaluation aggregates; original holdout rows and raw model rerun are not reproduced by these checks

Independent occupancy counts are unavailable. No real-world occupancy accuracy or seat probability is established.

## Reconciled saved results

| Measure | Value |
|---|---:|
| Usable ticket records | 1,317,662 |
| Matched records | 891,048 (67.62%) |
| Qualified held-out bins | 78,588 / 849,259 (9.25%) |
| MAE / RMSE of scaled ticket load | 7.53 / 10.54 |
| Ticket-derived label agreement | 72.81% |
| Training-majority baseline | 59.76% |
| Agreement gain on the same selected bins | 13.05 percentage points |

## Consistency checks

- PASS: Train and test records reconcile
- PASS: Saved matching rate reconciles
- PASS: Route matching totals reconcile
- PASS: Route matching rows are valid
- PASS: Route holdout bin counts reconcile
- PASS: Route-weighted MAE reconciles
- PASS: Route-weighted agreement reconciles
- PASS: Train and test label distributions reconcile
- PASS: Prior audit metrics reconcile
- PASS: Configured scaling/capacity match the saved audit
- PASS: Configured uplift sensitivity row reconciles

## Fresh raw-data screening

Raw structural screening with mixed-format timestamp parsing; no trip reconstruction, stop matching or model fitting in this pass

- Source records: 2,559,899.
- Structurally eligible: 1,317,664 (51.47%).
- Missing vehicle ID overall: 1,242,167.
- Screening totals match saved usable/train/test counts: False.
- Archive SHA-256 matches the organizer's published checksum.
- Eligible timestamps rejected by the source's predominant fractional-second format: 2. Mixed-format screening preserves these rows; the frozen model has not been retrained.
- Sequential exclusions: invalid_timestamp: 0; missing_route_or_stop: 0; missing_vehicle: 1,242,167; same_normalized_stop: 68.

Frozen model snapshot: 1,642,871 stored rows. Its SHA-256 is recorded in the JSON evidence file.

## Descriptive training patterns

These means are scaled ticket-derived loads over observed segment bins, not passenger-count ground truth.

| Day type | 08:00–10:00 | 12:00–15:00 | 17:00–20:00 | Midday drop vs morning |
|---|---:|---:|---:|---:|
| weekday | 27.80 | 24.96 | 26.96 | 10.21% |
| weekend | 26.85 | 26.14 | 26.99 | 2.66% |

## Claims to correct before submission

- Use the configured 35/65 class thresholds; do not substitute 35/70 or claim verified fleet capacities.
- Describe 72.81% as selected-bin agreement with ticket-derived labels, not occupancy accuracy.
- Describe 7.53 as scaled ticket-load MAE, not independently measured onboard-passenger error.
- Remove unsupported 38–46% off-peak and 32% weekend-demand claims; conditional means do not establish total demand.
- Do not describe uplift as correcting known missing passenger groups: 20x is uncalibrated.
- Use 800 m access limits, a two-minute transfer buffer and bounded candidate search; no guaranteed transfer/global optimum.
- Comfort ranking uses historical load classes, not calibrated seat probabilities.
- Replace less-than-100-MB deployment claims with measured, scoped release-check evidence.

The existing locally edited methodology is preserved. Reconcile it with this evidence before submitting.

## Remaining Phase 2 evidence

1. Confirm the team's shortlist status and mentor instructions in the organizer dashboard.
2. Rerun the complete chronological model experiment with the restored raw tickets when sufficient memory is available, resolving the timestamp screening difference; this report is not that rerun.
3. Collect independently counted loads with timestamp, GTFS route, direction and segment IDs, after freezing the model.
4. Use `scripts/validate_occupancy.py` with an earlier calibration split and later held-out observations; never fit on the held-out counts.
5. Record matching, coverage and error by corridor/time; keep missing observations visible.
6. Add the Render service secrets, verify the optional live features, and update the final demo and team contribution details.

## Reproduction

```powershell
.\.venv\Scripts\python.exe scripts/phase2_evidence.py --tickets data/raw/tickets/October-Delhi.csv.zip
```

Source snapshot hashes are in `outputs/phase2_evidence.json`. Raw records and credentials are not included.
