import numpy as np
import pandas as pd
import pytest

from src.config import load_config
from src.models.validation import validate_observations


def fixtures():
    cfg = load_config()
    cfg["load"]["uplift"] = 20
    obs = pd.DataFrame([
        dict(observation_id="train", observed_at="2026-11-20T08:00:00+05:30",
             route_id="001", direction_id=0, seg=0, observed_load=20),
        dict(observation_id="test", observed_at="2026-11-23T02:30:00Z",
             route_id="001", direction_id=0, seg=0, observed_load=30),
        dict(observation_id="unmatched", observed_at="2026-11-23T08:00:00+05:30",
             route_id="missing", direction_id=0, seg=0, observed_load=90)])
    pred = pd.DataFrame([dict(route_id="001", direction_id=0, seg=0, day_type="weekday",
                              half_hour=16, load_est=40)])
    return obs, pred, cfg


def test_independent_calibration_uses_only_earlier_counts_and_reports_coverage():
    obs, pred, cfg = fixtures()
    report = validate_observations(obs, pred, cfg, "2026-11-21T00:00:00+05:30")
    assert report["recommended_uplift"] == 10
    assert report["calibration_observations"] == 1
    assert report["matched_evaluation_observations"] == 1
    assert report["evaluation_coverage"] == .5
    assert report["current_model"]["mae"] == 10
    assert report["current_model"]["bias"] == 10
    assert report["calibrated_model"]["bias"] == -10
    obs.loc[1, "observed_load"] = 1000
    assert validate_observations(obs, pred, cfg, "2026-11-21T00:00:00+05:30")["recommended_uplift"] == 10
    assert cfg["load"]["uplift"] == 20  # reports never apply calibration


def test_no_calibration_scores_every_match_and_preserves_leading_zero_ids():
    obs, pred, cfg = fixtures()
    result = validate_observations(obs, pred, cfg)
    assert result["matched_observations"] == 2
    assert result["unmatched_observations"] == 1
    assert result["current_model"]["mae"] == 15
    assert result["recommended_uplift"] is None


@pytest.mark.parametrize("column,value", [("observed_load", -1), ("observed_load", np.inf),
    ("observed_at", "2026-11-20T08:00:00"), ("direction_id", 2), ("seg", .5), ("route_id", "")])
def test_invalid_counts_are_rejected(column, value):
    obs, pred, cfg = fixtures()
    obs[column] = obs[column].astype(object)
    obs.loc[0, column] = value
    with pytest.raises(ValueError):
        validate_observations(obs, pred, cfg)


def test_duplicate_observations_or_predictions_are_rejected():
    obs, pred, cfg = fixtures()
    with pytest.raises(ValueError, match="unique"):
        validate_observations(pd.concat([obs, obs.iloc[:1]]), pred, cfg)
    with pytest.raises(ValueError, match="unique"):
        validate_observations(obs, pd.concat([pred, pred]), cfg)


def test_missing_matches_and_invalid_cutoffs_do_not_produce_success_reports():
    obs, pred, cfg = fixtures()
    with pytest.raises(ValueError, match="No observations match"):
        validate_observations(obs.assign(route_id="other"), pred, cfg)
    with pytest.raises(ValueError, match="both sides"):
        validate_observations(obs, pred, cfg, "2027-01-01T00:00:00Z")
