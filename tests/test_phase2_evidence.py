import json
import pandas as pd
import pytest

from scripts.phase2_evidence import audit_artifacts, screen_tickets, time_patterns
from src.config import load_config


@pytest.fixture
def artifacts(tmp_path):
    evaluation={"records":100,"matched_records":60,"match_rate":.6,"train_records":80,"test_records":20,
        "test_bins":100,"evaluated_bins_min_5_trips_each":10,"mae":2.,"rmse":3.,"level_agreement":.7,
        "train_label_distribution_evaluated":{"seats":6,"standing":4,"crowded":0},
        "test_label_distribution_evaluated":{"seats":5,"standing":4,"crowded":1}}
    cfg=load_config();cfg["load"]["uplift"]=20.
    audit={"mae_ticket_derived_scaled_load":2.,"label_agreement":.7,"majority_label_agreement":.5,
           "configured_uplift":20.,"capacity_assumptions":cfg["crowding"]}
    (tmp_path/"evaluation.json").write_text(json.dumps(evaluation))
    (tmp_path/"validation_audit.json").write_text(json.dumps(audit))
    pd.DataFrame({"route_short":["R1","R2"],"records":[40,60],"matched":[20,40],
                  "match_rate":[.5,2/3]}).to_csv(tmp_path/"route_match_quality.csv",index=False)
    pd.DataFrame({"route_short_train":["R1","R2"],"direction_id":[0,0],"day_type":["weekday"]*2,
        "evaluated_bins":[4,6],"mae_scaled_ticket_load":[1.,8/3],"label_agreement":[.5,5/6]}
        ).to_csv(tmp_path/"route_holdout_diagnostics.csv",index=False)
    pd.DataFrame({"uplift_assumption":[20],"label_agreement":[.7]}).to_csv(tmp_path/"uplift_sensitivity.csv",index=False)
    pattern=pd.DataFrame({"day_type":["weekday"]*4,"half_hour":[16,17,24,34],
                          "mean_ticket_load":[30.,40.,20.,35.],"segment_bins":[1,3,1,1]})
    for name in ["train_time_patterns.csv","holdout_time_patterns.csv"]:
        pattern.to_csv(tmp_path/name,index=False)
    return tmp_path,cfg


def test_saved_metrics_are_weighted_by_bins_and_do_not_claim_occupancy_accuracy(artifacts):
    folder,cfg=artifacts
    report=audit_artifacts(folder,cfg)
    assert report["consistent"]
    assert report["mae_scaled_ticket_load"] == pytest.approx(2)
    assert report["label_agreement"] == pytest.approx(.7)
    assert report["majority_baseline_agreement"] == .5
    assert report["agreement_gain_percentage_points"] == pytest.approx(20)
    assert report["evaluated_test_bin_fraction"] == .1
    assert report["independent_occupancy_validation"] == "not_available"
    assert report["train_patterns"][0]["morning_08_10"] == 37.5


def test_corrupted_aggregate_totals_are_flagged(artifacts):
    folder,cfg=artifacts
    path=folder/"route_match_quality.csv"
    frame=pd.read_csv(path);frame.loc[0,"matched"]=41;frame.to_csv(path,index=False)
    report=audit_artifacts(folder,cfg)
    assert not report["consistent"]
    assert any(not item["passed"] and item["name"]=="Route matching rows are valid" for item in report["checks"])


def test_changed_scaling_is_not_treated_as_the_saved_experiment(artifacts):
    folder,cfg=artifacts
    cfg["load"]["uplift"]=25
    assert not audit_artifacts(folder,cfg)["consistent"]


def test_zero_evaluated_bins_are_rejected(artifacts):
    folder,cfg=artifacts
    path=folder/"evaluation.json";data=json.loads(path.read_text())
    data["evaluated_bins_min_5_trips_each"]=0;path.write_text(json.dumps(data))
    with pytest.raises(ValueError,match="Invalid record/bin"):
        audit_artifacts(folder,cfg)


def test_raw_screening_is_chunk_invariant_and_keeps_exclusions_disjoint(tmp_path):
    rows=[]
    for day in [24,25]:
        rows.append(dict(passenger_count="1",vehicle_number="BUS1",route="R1UP",
            start_stop_name="Alpha",end_stop_name="Bravo",created_at=f"2026-10-{day} 08:00:00+05:30"))
    rows += [dict(rows[0],vehicle_number=None),dict(rows[0],end_stop_name="ALPHA"),
             dict(rows[0],created_at="invalid")]
    path=tmp_path/"tickets.csv";pd.DataFrame(rows).to_csv(path,index=False)
    small=screen_tickets(path,chunksize=1)
    assert small == screen_tickets(path,chunksize=20)
    assert small["source_records"] == 5 and small["eligible_records"] == 2
    assert small["before_cutoff"] == 1 and small["at_or_after_cutoff"] == 1
    assert sum(small["sequential_exclusions"].values()) == 3


def test_missing_time_windows_remain_unknown():
    frame=pd.DataFrame({"day_type":["weekday"],"half_hour":[16],"mean_ticket_load":[30.],"segment_bins":[2]})
    report=time_patterns(frame)
    assert report[0]["midday_12_15"] is None
    assert report[0]["midday_drop_from_morning_pct"] is None
    assert report[1]["morning_08_10"] is None
