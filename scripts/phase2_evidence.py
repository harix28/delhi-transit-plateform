"""Build reproducible Problem 2 evidence without claiming occupancy ground truth."""
import argparse
from contextlib import ExitStack
from datetime import datetime
import hashlib
import json
import math
from pathlib import Path
import sys
import zipfile
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import numpy as np
import pandas as pd
from src.config import ROOT, load_config, resolve
from src.utils import norm_name

TICKET_SHA256 = "3b0d051b13a7082697df1c0f03140611350e50b574b44e21d1fb62d4f23df7be"
ARTIFACTS = ["evaluation.json", "validation_audit.json", "route_match_quality.csv",
             "route_holdout_diagnostics.csv", "train_time_patterns.csv",
             "holdout_time_patterns.csv", "uplift_sensitivity.csv"]


def sha256(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def screen_tickets(path, cutoff="2026-10-25", chunksize=20000):
    """Stream structural screening only; trip grouping and matching are not rerun."""
    cutoff = pd.Timestamp(cutoff, tz="Asia/Kolkata")
    result = {"source_records": 0, "eligible_records": 0, "before_cutoff": 0,
              "at_or_after_cutoff": 0, "missing_vehicle_records_overall": 0,
              "passenger_counts_defaulted_or_clipped": 0,
              "eligible_without_fractional_seconds": 0,
              "sequential_exclusions": {"invalid_timestamp": 0, "missing_route_or_stop": 0,
                                         "missing_vehicle": 0, "same_normalized_stop": 0},
              "eligible_records_by_date": {}}
    required = ["passenger_count", "vehicle_number", "start_stop_name", "end_stop_name", "route", "created_at"]
    with ExitStack() as stack:
        if Path(path).suffix.lower() == ".zip":
            archive = stack.enter_context(zipfile.ZipFile(path))
            members = [n for n in archive.namelist() if n.lower().endswith(".csv") and not n.startswith("__MACOSX/")]
            if len(members) != 1:
                raise ValueError("Ticket archive must contain exactly one CSV")
            stream = stack.enter_context(archive.open(members[0]))
        else:
            stream = stack.enter_context(Path(path).open("rb"))
        reader = pd.read_csv(stream, dtype=str, chunksize=chunksize,
                             usecols=lambda name: name.strip() in required)
        for frame in reader:
            frame.columns = frame.columns.str.strip()
            if set(required) - set(frame):
                raise ValueError("Ticket source is missing required fields")
            timestamps = pd.to_datetime(frame.created_at, errors="coerce", format="mixed", utc=True).dt.tz_convert("Asia/Kolkata")
            valid_time = timestamps.notna()
            fields = frame[["route", "start_stop_name", "end_stop_name"]].notna().all(axis=1)
            vehicle = frame.vehicle_number.fillna("").str.strip().ne("")
            preliminary = valid_time & fields & vehicle
            same = pd.Series(False, index=frame.index)
            same.loc[preliminary] = (norm_name(frame.loc[preliminary,"start_stop_name"]) ==
                                     norm_name(frame.loc[preliminary,"end_stop_name"]))
            eligible = preliminary & ~same
            fractional = pd.to_datetime(frame.created_at, errors="coerce",
                                         format="%Y-%m-%d %H:%M:%S.%f%z", utc=True)
            result["eligible_without_fractional_seconds"] += int((eligible & fractional.isna()).sum())
            exclusions = result["sequential_exclusions"]
            exclusions["invalid_timestamp"] += int((~valid_time).sum())
            exclusions["missing_route_or_stop"] += int((valid_time & ~fields).sum())
            exclusions["missing_vehicle"] += int((valid_time & fields & ~vehicle).sum())
            exclusions["same_normalized_stop"] += int((preliminary & same).sum())
            result["source_records"] += len(frame)
            result["eligible_records"] += int(eligible.sum())
            result["missing_vehicle_records_overall"] += int((~vehicle).sum())
            result["before_cutoff"] += int((eligible & (timestamps < cutoff)).sum())
            result["at_or_after_cutoff"] += int((eligible & (timestamps >= cutoff)).sum())
            pax = pd.to_numeric(frame.passenger_count, errors="coerce")
            result["passenger_counts_defaulted_or_clipped"] += int((eligible & (pax.isna() | (pax < 1))).sum())
            for date, count in timestamps[eligible].dt.strftime("%Y-%m-%d").value_counts().items():
                result["eligible_records_by_date"][date] = result["eligible_records_by_date"].get(date,0) + int(count)
    if not result["source_records"]:
        raise ValueError("Ticket source contains no records")
    assert sum(result["sequential_exclusions"].values()) + result["eligible_records"] == result["source_records"]
    result["eligible_fraction"] = result["eligible_records"] / result["source_records"]
    result["scope"] = "Raw structural screening with mixed-format timestamp parsing; no trip reconstruction, stop matching or model fitting in this pass"
    result["eligible_records_by_date"] = dict(sorted(result["eligible_records_by_date"].items()))
    return result


def time_patterns(frame):
    result = []
    for day in ("weekday", "weekend"):
        values = {}
        for label, low, high in (("morning_08_10",16,19),("midday_12_15",24,29),("evening_17_20",34,39)):
            rows = frame[(frame.day_type == day) & frame.half_hour.between(low,high)]
            weight = float(rows.segment_bins.sum())
            values[label] = float((rows.mean_ticket_load * rows.segment_bins).sum() / weight) if weight else None
        morning, midday, evening = values.values()
        result.append({"day_type":day, **values,
            "midday_drop_from_morning_pct": (1-midday/morning)*100 if morning and midday is not None else None,
            "midday_drop_from_evening_pct": (1-midday/evening)*100 if evening and midday is not None else None})
    return result


def audit_artifacts(folder, cfg):
    folder = Path(folder)
    evaluation = json.loads((folder/"evaluation.json").read_text(encoding="utf-8"))
    audit = json.loads((folder/"validation_audit.json").read_text(encoding="utf-8"))
    matching = pd.read_csv(folder/"route_match_quality.csv")
    routes = pd.read_csv(folder/"route_holdout_diagnostics.csv")
    sensitivity = pd.read_csv(folder/"uplift_sensitivity.csv")
    for name in ("records","matched_records","train_records","test_records","test_bins","evaluated_bins_min_5_trips_each"):
        if not isinstance(evaluation[name],int) or isinstance(evaluation[name],bool):
            raise ValueError(f"Saved {name} must be an integer")
    records, matched = int(evaluation["records"]), int(evaluation["matched_records"])
    selected, test_bins = int(evaluation["evaluated_bins_min_5_trips_each"]), int(evaluation["test_bins"])
    if not (records > 0 and 0 <= matched <= records and 0 < selected <= test_bins):
        raise ValueError("Invalid record/bin counts in saved evaluation")
    for frame, columns in ((matching,["records","matched","match_rate"]),
                           (routes,["evaluated_bins","mae_scaled_ticket_load","label_agreement"])):
        for column in columns:
            if not np.isfinite(pd.to_numeric(frame[column],errors="raise")).all():
                raise ValueError(f"Nonfinite values in {column}")
    if (routes.evaluated_bins <= 0).any() or (routes.evaluated_bins % 1 != 0).any():
        raise ValueError("Route diagnostic weights must be positive")
    weights = routes.evaluated_bins
    weighted_mae = float((routes.mae_scaled_ticket_load * weights).sum()/weights.sum())
    weighted_agreement = float((routes.label_agreement * weights).sum()/weights.sum())
    train_dist, test_dist = evaluation["train_label_distribution_evaluated"], evaluation["test_label_distribution_evaluated"]
    majority = max(train_dist, key=train_dist.get)
    baseline = test_dist.get(majority,0)/selected
    checks = []
    def check(name, passed):
        checks.append({"name":name,"passed":bool(passed)})
    def close(a,b):
        return math.isclose(float(a),float(b),rel_tol=1e-8,abs_tol=1e-8)
    check("Train and test records reconcile", evaluation["train_records"]+evaluation["test_records"] == records)
    check("Saved matching rate reconciles", close(evaluation["match_rate"],matched/records))
    check("Route matching totals reconcile", matching.records.sum()==records and matching.matched.sum()==matched)
    check("Route matching rows are valid", ((matching.records>0)&(matching.matched>=0)&(matching.matched<=matching.records)).all() and
          np.allclose(matching.match_rate,matching.matched/matching.records))
    check("Route holdout bin counts reconcile", int(weights.sum())==selected)
    check("Route-weighted MAE reconciles", close(weighted_mae,evaluation["mae"]))
    check("Route-weighted agreement reconciles", close(weighted_agreement,evaluation["level_agreement"]))
    check("Train and test label distributions reconcile", sum(train_dist.values())==selected and sum(test_dist.values())==selected)
    check("Prior audit metrics reconcile", close(audit["mae_ticket_derived_scaled_load"],evaluation["mae"]) and
          close(audit["label_agreement"],evaluation["level_agreement"]) and close(audit["majority_label_agreement"],baseline))
    check("Configured scaling/capacity match the saved audit", close(cfg["load"]["uplift"],audit["configured_uplift"]) and
          all(cfg["crowding"][key]==audit["capacity_assumptions"][key] for key in ("seated","total")))
    row = sensitivity[np.isclose(sensitivity.uplift_assumption,cfg["load"]["uplift"])]
    check("Configured uplift sensitivity row reconciles", len(row)==1 and close(row.iloc[0].label_agreement,evaluation["level_agreement"]))
    routes = routes.assign(weighted_abs_error=routes.mae_scaled_ticket_load*weights)
    focus = routes.nlargest(8,"weighted_abs_error")
    return {"scope":"Cross-check of saved evaluation aggregates; original holdout rows and raw model rerun are not reproduced by these checks",
        "checks":checks,"consistent":all(row["passed"] for row in checks),
        "usable_records":records,"matched_records":matched,"unmatched_usable_records":records-matched,
        "match_rate":matched/records,"evaluated_bins":selected,"test_bins":test_bins,
        "evaluated_test_bin_fraction":selected/test_bins,
        "mae_scaled_ticket_load":weighted_mae,"rmse_scaled_ticket_load":float(evaluation["rmse"]),
        "label_agreement":weighted_agreement,"training_majority_label":majority,
        "majority_baseline_agreement":baseline,"agreement_gain_percentage_points":(weighted_agreement-baseline)*100,
        "configured_uplift":cfg["load"]["uplift"],"capacity_assumptions":{k:cfg["crowding"][k] for k in ("seated","total")},
        "route_day_groups":len(routes),"groups_with_fewer_than_20_evaluated_bins":int((weights<20).sum()),
        "largest_error_contributors":json.loads(focus.to_json(orient="records")),
        "train_patterns":time_patterns(pd.read_csv(folder/"train_time_patterns.csv")),
        "holdout_patterns":time_patterns(pd.read_csv(folder/"holdout_time_patterns.csv")),
        "uplift_sensitivity":json.loads(sensitivity.to_json(orient="records")),
        "independent_occupancy_validation":"not_available",
        "warnings":["Agreement is against ticket-derived targets, not independently counted onboard passengers.",
                    "Metrics describe the qualified overlapping bins; they do not cover the full test grid.",
                    "20x uplift and capacity thresholds remain assumptions, not field calibration.",
                    "Time-window means are conditional on observed segment bins; they are not total ridership or independently verified peak patterns."]}


def render_report(report):
    a=report["saved_evidence"]
    lines=["# Phase 2 Problem 2 evidence review", "",
        "Team shortlisting and organizer acceptance are not verified by this report.", "",
        "## Evidence scope", "", a["scope"], "",
        "Independent occupancy counts are unavailable. No real-world occupancy accuracy or seat probability is established.", "",
        "## Reconciled saved results", "", "| Measure | Value |", "|---|---:|",
        f"| Usable ticket records | {a['usable_records']:,} |",
        f"| Matched records | {a['matched_records']:,} ({a['match_rate']:.2%}) |",
        f"| Qualified held-out bins | {a['evaluated_bins']:,} / {a['test_bins']:,} ({a['evaluated_test_bin_fraction']:.2%}) |",
        f"| MAE / RMSE of scaled ticket load | {a['mae_scaled_ticket_load']:.2f} / {a['rmse_scaled_ticket_load']:.2f} |",
        f"| Ticket-derived label agreement | {a['label_agreement']:.2%} |",
        f"| Training-majority baseline | {a['majority_baseline_agreement']:.2%} |",
        f"| Agreement gain on the same selected bins | {a['agreement_gain_percentage_points']:.2f} percentage points |", "",
        "## Consistency checks", ""]
    lines += [f"- {'PASS' if check['passed'] else 'FAIL'}: {check['name']}" for check in a["checks"]]
    raw=report.get("raw_screening")
    if raw:
        lines += ["", "## Fresh raw-data screening", "", raw["scope"], "",
                  f"- Source records: {raw['source_records']:,}.",
                  f"- Structurally eligible: {raw['eligible_records']:,} ({raw['eligible_fraction']:.2%}).",
                  f"- Missing vehicle ID overall: {raw['missing_vehicle_records_overall']:,}.",
                  f"- Screening totals match saved usable/train/test counts: {report['raw_screening_reconciles']}.",
                  "- Archive SHA-256 matches the organizer's published checksum.",
                  f"- Eligible timestamps rejected by the source's predominant fractional-second format: {raw['eligible_without_fractional_seconds']:,}. Mixed-format screening preserves these rows; the frozen model has not been retrained.",
                  "- Sequential exclusions: " + "; ".join(f"{key}: {value:,}" for key,value in raw["sequential_exclusions"].items()) + "."]
    if "model_snapshot" in report:
        lines += ["", f"Frozen model snapshot: {report['model_snapshot']['rows']:,} stored rows. Its SHA-256 is recorded in the JSON evidence file."]
    lines += ["", "## Descriptive training patterns", "",
        "These means are scaled ticket-derived loads over observed segment bins, not passenger-count ground truth.", "",
        "| Day type | 08:00–10:00 | 12:00–15:00 | 17:00–20:00 | Midday drop vs morning |", "|---|---:|---:|---:|---:|"]
    for row in a["train_patterns"]:
        def number(value):return "unknown" if value is None else f"{value:.2f}"
        lines.append(f"| {row['day_type']} | {number(row['morning_08_10'])} | {number(row['midday_12_15'])} | {number(row['evening_17_20'])} | {number(row['midday_drop_from_morning_pct'])}% |")
    lines += ["", "## Claims to correct before submission", "",
        "- Use the configured 35/65 class thresholds; do not substitute 35/70 or claim verified fleet capacities.",
        "- Describe 72.81% as selected-bin agreement with ticket-derived labels, not occupancy accuracy.",
        "- Describe 7.53 as scaled ticket-load MAE, not independently measured onboard-passenger error.",
        "- Remove unsupported 38–46% off-peak and 32% weekend-demand claims; conditional means do not establish total demand.",
        "- Do not describe uplift as correcting known missing passenger groups: 20x is uncalibrated.",
        "- Use 800 m access limits, a two-minute transfer buffer and bounded candidate search; no guaranteed transfer/global optimum.",
        "- Comfort ranking uses historical load classes, not calibrated seat probabilities.",
        "- Replace less-than-100-MB deployment claims with measured, scoped release-check evidence.", "",
        "The existing locally edited methodology is preserved. Reconcile it with this evidence before submitting.", "",
        "## Remaining Phase 2 evidence", "",
        "1. Confirm the team's shortlist status and mentor instructions in the organizer dashboard.",
        "2. Rerun the complete chronological model experiment with the restored raw tickets when sufficient memory is available, resolving the timestamp screening difference; this report is not that rerun.",
        "3. Collect independently counted loads with timestamp, GTFS route, direction and segment IDs, after freezing the model.",
        "4. Use `scripts/validate_occupancy.py` with an earlier calibration split and later held-out observations; never fit on the held-out counts.",
        "5. Record matching, coverage and error by corridor/time; keep missing observations visible.",
        "6. Add the Render service secrets, verify the optional live features, and update the final demo and team contribution details.", "",
        "## Reproduction", "", "```powershell",
        ".\\.venv\\Scripts\\python.exe scripts/phase2_evidence.py --tickets data/raw/tickets/October-Delhi.csv.zip", "```", "",
        "Source snapshot hashes are in `outputs/phase2_evidence.json`. Raw records and credentials are not included.", ""]
    return "\n".join(lines)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config")
    parser.add_argument("--tickets", type=Path)
    args=parser.parse_args()
    cfg=load_config(args.config);folder=resolve(cfg,"outputs")
    try:
        evidence=audit_artifacts(folder,cfg)
    except (ValueError,FileNotFoundError,KeyError) as exc:
        parser.error(str(exc))
    report={"generated_at":datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(),"saved_evidence":evidence,
            "organizer_data_url":"https://pub-091bd9e794bb4877b10b29e6df80f065.r2.dev/2026-10/October-Delhi.csv.zip",
            "organizer_checksum_url":"https://pub-091bd9e794bb4877b10b29e6df80f065.r2.dev/2026-10/SHA256SUMS",
            "source_sha256":{name:sha256(folder/name) for name in ARTIFACTS}}
    model=resolve(cfg,"processed")/"crowding.parquet"
    if model.exists():
        import pyarrow.parquet as pq
        report["model_snapshot"]={"rows":pq.ParquetFile(model).metadata.num_rows,"sha256":sha256(model)}
    if args.tickets:
        digest=sha256(args.tickets)
        if digest != TICKET_SHA256:
            parser.error("The supplied archive does not match the organizer's October dataset checksum")
        raw=screen_tickets(args.tickets)
        report.update(raw_screening=raw,ticket_archive_sha256=digest,
            raw_screening_reconciles=(raw["eligible_records"]==evidence["usable_records"] and
                raw["before_cutoff"]==json.loads((folder/"evaluation.json").read_text())["train_records"] and
                raw["at_or_after_cutoff"]==json.loads((folder/"evaluation.json").read_text())["test_records"]))
    output=folder/"phase2_evidence.json"
    output.write_text(json.dumps(report,indent=2,allow_nan=False),encoding="utf-8")
    document=ROOT/"output/PHASE2_EVIDENCE.md"
    document.write_text(render_report(report),encoding="utf-8")
    print(json.dumps({"consistent":evidence["consistent"],"checks":len(evidence["checks"]),
                      "raw_screening_reconciles":report.get("raw_screening_reconciles"),
                      "report":str(document)},indent=2))
    return 0 if evidence["consistent"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
