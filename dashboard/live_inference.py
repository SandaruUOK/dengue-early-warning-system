"""Read-only inference using the original locked LightGBM Set C artifacts."""
from pathlib import Path
from datetime import datetime, timezone, timedelta
import hashlib
import json
import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
import feature_transformers  # Required by the original serialized pipeline.

ROOT = Path(__file__).resolve().parent
ASSETS = ROOT / "live_assets"
INPUTS = ["Dengue Cases", "Total_Rainfall_mm", "Avg_Temp_C", "Avg_Humidity_pct"]
KEYS = ["District", "Week_Start", "Week_End"]
TRANSITION = pd.Timestamp("2025-12-29")
PRE_TRANSITION = pd.Timestamp("2025-12-20")
DAY = pd.Timedelta(days=1)


def next_week(start):
    start = pd.Timestamp(start)
    return TRANSITION if start == PRE_TRANSITION else start + 7 * DAY


def target_week(origin):
    target = pd.Timestamp(origin)
    for _ in range(4):
        target = next_week(target)
    return target, target + 6 * DAY


def load_locked_assets():
    manifest = json.loads((ASSETS / "Live_Asset_Manifest.json").read_text())
    for name, expected in manifest.items():
        if hashlib.sha256((ROOT / name).read_bytes()).hexdigest() != expected:
            raise ValueError(f"Asset checksum mismatch: {name}")
    lock = json.loads((ASSETS / "Final_Configuration_Lock.json").read_text())
    for name in ("Final_LightGBM_Model.txt", "Final_Transformers.joblib",
                 "Final_Feature_Specification.json", "feature_transformers.py"):
        path = ROOT / name if name.endswith(".py") else ASSETS / name
        if hashlib.sha256(path.read_bytes()).hexdigest() != lock["artifacts"][name]:
            raise ValueError(f"Original model lock mismatch: {name}")
    threshold_lock = json.loads((ASSETS / "Outbreak_Threshold_Lock.json").read_text())
    if hashlib.sha256((ASSETS / "Outbreak_Thresholds_LOCKED.csv").read_bytes()).hexdigest() != threshold_lock["threshold_sha256"]:
        raise ValueError("Original threshold lock mismatch.")
    spec = json.loads((ASSETS / "Final_Feature_Specification.json").read_text())
    fitted = joblib.load(ASSETS / "Final_Transformers.joblib")
    model = lgb.Booster(model_file=str(ASSETS / "Final_LightGBM_Model.txt"))
    if not (spec["feature_set"] == lock["feature_set"] == "C"
            and lock["prediction_policy"] == "raw"
            and spec["horizon_reporting_weeks"] == 4
            and spec["feature_count"] == model.num_feature() == 61
            and spec["features"] == fitted["features"]
            and spec["model_feature_names"] == fitted["model_feature_names"] == model.feature_name()):
        raise ValueError("Model and feature manifest do not agree.")
    zones = pd.read_csv(ASSETS / "RDHS_Zone_Map.csv").set_index("District").Zone
    thresholds = pd.read_csv(ASSETS / "Outbreak_Thresholds_LOCKED.csv", float_precision="round_trip")
    if (len(zones) != 26 or not zones.index.is_unique or len(thresholds) != 312
        or set(thresholds.District) != set(zones.index)
        or set(thresholds.Target_Month) != set(range(1, 13))
        or thresholds.duplicated(["District", "Target_Month"]).any()
        or not np.isfinite(thresholds.Threshold).all()
        or threshold_lock["comparison_operator"] != ">"):
        raise ValueError("Region/threshold specification is invalid.")
    return {"model": model, "fitted": fitted, "spec": spec,
            "zones": zones, "thresholds": thresholds}


def validate_observations(raw, assets, today=None):
    if today is None:
        today = datetime.now(timezone(timedelta(hours=5, minutes=30))).date()
    missing = set(KEYS + INPUTS) - set(raw.columns)
    if missing:
        raise ValueError(f"Missing CSV columns: {', '.join(sorted(missing))}")
    if raw.empty:
        raise ValueError("The CSV has no records.")
    if not raw.columns.is_unique:
        raise ValueError("Duplicate column names.")
    # Select only original observations. Labels and pre-engineered columns are never read.
    d = raw[KEYS + INPUTS + (["Zone"] if "Zone" in raw else [])].copy()
    d["District"] = d.District.astype("string").str.strip()
    if d.District.isna().any() or not d.District.isin(assets["zones"].index).all():
        raise ValueError("Unrecognized RDHS name. Use the exact names in the template.")
    expected_zones = d.District.map(assets["zones"])
    if "Zone" in d and not d.Zone.astype("string").str.strip().eq(expected_zones).fillna(False).all():
        raise ValueError("Zone values do not match the locked training RDHS mapping.")
    d["Zone"] = expected_zones
    for col in ("Week_Start", "Week_End"):
        # Dates only, no locale-dependent parsing.
        dates = d[col].astype(str)
        if not dates.str.fullmatch(r"\d{4}-\d{2}-\d{2}").all():
            raise ValueError(f"{col} must use YYYY-MM-DD.")
        d[col] = pd.to_datetime(dates, format="%Y-%m-%d", errors="raise")
    if not (d.Week_End == d.Week_Start + 6 * DAY).all():
        raise ValueError("Each reporting week must contain seven calendar days.")
    weekday = np.where(d.Week_Start < TRANSITION, 5, 0)
    if not (d.Week_Start.dt.dayofweek == weekday).all():
        raise ValueError("Reporting calendar mismatch: Sat–Fri before 2025-12-29; Mon–Sun afterwards.")
    if (d.Week_End > pd.Timestamp(today)).any():
        raise ValueError("A reporting week has not ended yet. Upload complete observations only.")
    if d.duplicated(["District", "Week_Start"]).any():
        raise ValueError("Duplicate RDHS/reporting-week record.")
    if not d.groupby("Week_Start").District.nunique().eq(26).all():
        raise ValueError("Each reporting week must contain all 26 RDHS areas.")
    weeks = sorted(d.Week_Start.unique())
    if any(next_week(p) != n for p, n in zip(weeks, weeks[1:])):
        raise ValueError("Missing reporting week. Do not skip weeks or substitute missing data.")
    for col in INPUTS:
        d[col] = pd.to_numeric(d[col], errors="raise")
    if not np.isfinite(d[INPUTS].to_numpy(dtype=float)).all():
        raise ValueError("Missing or nonfinite observation. Fill in actual values before forecasting.")
    cases = d["Dengue Cases"]
    if (cases < 0).any() or not (cases % 1 == 0).all():
        raise ValueError("Dengue cases must be nonnegative whole numbers.")
    if (d.Total_Rainfall_mm < 0).any() or not d.Avg_Humidity_pct.between(0, 100).all():
        raise ValueError("Rainfall must be nonnegative and humidity must be in 0–100%.")
    return d.sort_values(["Week_Start", "District"]).reset_index(drop=True)


def prepare_history(history, assets, new_week=None, today=None):
    history = validate_observations(history, assets, today)
    if new_week is not None:
        new = validate_observations(new_week, assets, today)
        if len(new) != 26 or new.Week_Start.nunique() != 1:
            raise ValueError("New weekly file must contain exactly one complete reporting week (26 rows).")
        if new.Week_Start.iloc[0] != next_week(history.Week_Start.max()):
            raise ValueError("The new reporting week must immediately follow the saved history.")
        history = pd.concat([history, new], ignore_index=True)
    if history.Week_Start.nunique() < 9:
        raise ValueError("At least nine consecutive completed reporting weeks are required.")
    weeks = sorted(history.Week_Start.unique())[-9:]
    return history[history.Week_Start.isin(weeks)].reset_index(drop=True)


def build_features(history, assets):
    origin = history.Week_Start.max()
    target, target_end = target_week(origin)
    lagged = assets["fitted"]["lag_transformer"].transform(history)
    latest = lagged[lagged.Week_Start.eq(origin)].sort_values("District").copy()
    latest["Target_Week_Start"] = target
    transformed = assets["fitted"]["feature_pipeline"].transform(latest)
    X = transformed[assets["spec"]["features"]].copy()
    X.columns = assets["spec"]["model_feature_names"]
    if X.shape != (26, 61) or not np.isfinite(X.to_numpy(dtype=float)).all():
        raise ValueError("Expected 26 complete rows of 61 model features.")
    return latest, X, target, target_end


def predict(history, assets):
    latest, X, target, target_end = build_features(history, assets)
    y = assets["model"].predict(X, validate_features=True, num_threads=2)
    if len(y) != 26 or not np.isfinite(y).all():
        raise ValueError("Unexpected model output.")
    results = latest[KEYS].rename(columns={"Week_Start": "Input_Week_Start", "Week_End": "Input_Week_End"}).copy()
    results["Target_Week_Start"] = target
    results["Target_Week_End"] = target_end
    results["Horizon_Days"] = (target - latest.Week_Start).dt.days
    results["Predicted_Cases"] = y
    thresholds = assets["thresholds"].loc[assets["thresholds"].Target_Month.eq(target_end.month)]
    results = results.merge(thresholds[["District", "Threshold"]], on="District", validate="one_to_one")
    if len(results) != 26:
        raise ValueError("Missing regional threshold.")
    results["Alert"] = results.Predicted_Cases > results.Threshold
    return results.sort_values("District").reset_index(drop=True)
