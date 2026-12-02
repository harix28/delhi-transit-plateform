"""Compare a frozen crowding model with independently collected passenger counts."""
import numpy as np
import pandas as pd

KEYS = ["route_id", "direction_id", "day_type", "half_hour", "seg"]


def _levels(values, capacities):
    return np.select([values <= capacities["seated"], values <= capacities["total"]],
                     ["seats", "standing"], default="crowded")


def validate_observations(observations, predictions, cfg, cutoff=None):
    """Optionally fit an uplift on earlier observations; score only later ones.

    The caller must ensure observations are independent of model training data.
    No model or configuration is changed by this function.
    """
    required = ["observation_id", "observed_at", "observed_load", "route_id", "direction_id", "seg"]
    missing = set(required) - set(observations)
    if missing:
        raise ValueError(f"Missing observation columns: {', '.join(sorted(missing))}")
    obs = observations[required].copy()
    if obs.empty or obs.isna().any().any():
        raise ValueError("Observations must be nonempty and contain no missing fields")
    if obs.observation_id.astype(str).str.strip().eq("").any() or obs.observation_id.duplicated().any():
        raise ValueError("Each observation_id must be nonempty and unique")
    # Explicit offsets prevent silently moving a count into the wrong time bin.
    timestamps = []
    for value in obs.observed_at:
        stamp = pd.Timestamp(value)
        if stamp.tzinfo is None or pd.isna(stamp):
            raise ValueError("observed_at must include a timezone offset")
        timestamps.append(stamp.tz_convert("Asia/Kolkata"))
    obs["observed_at"] = pd.DatetimeIndex(timestamps)
    obs["day_type"] = np.where(obs.observed_at.dt.day_of_week >= 5, "weekend", "weekday")
    obs["half_hour"] = obs.observed_at.dt.hour * 2 + obs.observed_at.dt.minute // 30
    pred = predictions.copy()
    if set(KEYS + ["load_est"]) - set(pred):
        raise ValueError("Predictions need route, direction, day, half_hour, seg and load_est columns")
    for frame in (obs, pred):
        if frame.route_id.isna().any() or frame.route_id.astype(str).str.strip().eq("").any():
            raise ValueError("route_id must be nonempty")
        frame["route_id"] = frame.route_id.astype(str)
        for key, maximum in (("direction_id", 1), ("seg", None), ("half_hour", 47)):
            values = pd.to_numeric(frame[key], errors="raise")
            if not np.isfinite(values).all() or (values < 0).any() or (values % 1 != 0).any():
                raise ValueError(f"{key} must contain nonnegative integers")
            if maximum is not None and (values > maximum).any():
                raise ValueError(f"{key} is outside its allowed range")
            frame[key] = values.astype(int)
    obs["observed_load"] = pd.to_numeric(obs.observed_load, errors="raise")
    pred["load_est"] = pd.to_numeric(pred.load_est, errors="raise")
    for values in (obs.observed_load, pred.load_est):
        if not np.isfinite(values).all() or (values < 0).any():
            raise ValueError("Passenger counts and predictions must be finite and nonnegative")
    if pred[KEYS].isna().any().any() or not pred.day_type.isin(["weekday", "weekend"]).all():
        raise ValueError("Prediction keys must be complete and use weekday/weekend")
    if pred.duplicated(KEYS).any():
        raise ValueError("Prediction keys must be unique; duplicate bins would inflate coverage")
    matched = obs.merge(pred[KEYS + ["load_est"]], on=KEYS, how="inner", validate="many_to_one")
    uplift = float(cfg["load"]["uplift"])
    if not np.isfinite(uplift) or uplift <= 0:
        raise ValueError("Configured uplift must be finite and positive")
    train = matched.iloc[:0]
    test = matched
    eligible = obs
    recommended = None
    if cutoff is not None:
        split = pd.Timestamp(cutoff)
        if split.tzinfo is None or pd.isna(split):
            raise ValueError("Calibration cutoff must include a timezone offset")
        train = matched[matched.observed_at < split]
        test = matched[matched.observed_at >= split]
        eligible = obs[obs.observed_at >= split]
        if train.empty or test.empty:
            raise ValueError("Calibration needs matched observations on both sides of the cutoff")
        raw = train.load_est / uplift
        denominator = float(np.dot(raw, raw))
        if denominator <= 0:
            raise ValueError("Cannot calibrate a model whose training predictions are all zero")
        recommended = float(np.dot(raw, train.observed_load) / denominator)
    if test.empty:
        raise ValueError("No observations match the frozen model's route/direction/time/segment bins")
    capacities = cfg["crowding"]
    if not 0 < capacities["seated"] <= capacities["total"]:
        raise ValueError("Capacity assumptions must satisfy 0 < seated <= total")

    def metrics(frame, values):
        error = np.asarray(values) - frame.observed_load.to_numpy()
        actual = _levels(frame.observed_load, capacities)
        estimated = _levels(np.asarray(values), capacities)
        return {"observations": len(frame), "mae": float(np.abs(error).mean()),
                "rmse": float(np.sqrt(np.square(error).mean())), "bias": float(error.mean()),
                "label_agreement": float((actual == estimated).mean()),
                "confusion": pd.crosstab(pd.Series(actual, name="observed"),
                                          pd.Series(estimated, name="predicted")).to_dict()}

    report = {
        "scope": "Independent count comparison; independence and collection quality require operator verification",
        "synthetic_model": bool(cfg.get("synthetic", False)),
        "input_observations": len(obs), "matched_observations": len(matched),
        "unmatched_observations": len(obs) - len(matched),
        "evaluation_observations": len(eligible), "matched_evaluation_observations": len(test),
        "evaluation_coverage": len(test) / len(eligible),
        "calibration_observations": len(train), "cutoff": str(cutoff) if cutoff is not None else None,
        "configured_uplift": uplift, "recommended_uplift": recommended,
        "capacity_assumptions": {k: capacities[k] for k in ("seated", "total")},
        "current_model": metrics(test, test.load_est),
        "by_route": {str(route): metrics(frame, frame.load_est) for route, frame in test.groupby("route_id")},
        "warnings": ["Coverage excludes unmatched observations from error metrics.",
                     "Counts must be collected independently after the frozen model's training period.",
                     "Repeated counts from the same bus or trip are correlated; sample size is not independent trip count.",
                     "Capacity thresholds remain assumptions; no seat guarantee is established."]}
    if recommended is not None:
        report["calibrated_model"] = metrics(test, test.load_est / uplift * recommended)
        # A training-only constant baseline avoids using held-out labels to fit it.
        report["training_mean_baseline"] = metrics(test, np.full(len(test), train.observed_load.mean()))
    return report
