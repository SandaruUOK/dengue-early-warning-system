"""Verify packaged forecast logic against the original locked final-training CSV."""
from pathlib import Path
from io import BytesIO
import zipfile
import hashlib
import json
import sys
import numpy as np
import pandas as pd
from live_inference import *

def run_checks(archive):
    a = load_locked_assets()
    with zipfile.ZipFile(archive) as z:
        entry = next(n for n in z.namelist() if n.endswith("/Final_Training_Dataset.csv"))
        raw = z.read(entry)
    assert hashlib.sha256(raw).hexdigest() == a["spec"]["training_data_sha256"]
    ref = pd.read_csv(BytesIO(raw), float_precision="round_trip")
    rename = {"cases_lag4": "Dengue Cases", "rain_lag4": "Total_Rainfall_mm",
              "temp_lag4": "Avg_Temp_C", "humidity_lag4": "Avg_Humidity_pct"}
    obs = ref[KEYS + ["Zone", *rename]].rename(columns=rename)
    weeks = sorted(ref.Week_Start.unique())
    max_feature_diff = max_prediction_diff = 0.0
    # All eligible origins with 9 weeks in the locked training dataset.
    # Batch feature reconstruction for all weeks, then compare model inputs.
    hist = validate_observations(obs, a)
    lagged = a["fitted"]["lag_transformer"].transform(hist)
    eligible = lagged[lagged.Week_Start.isin(pd.to_datetime(weeks[8:]))].copy()
    eligible["Target_Week_Start"] = eligible.Week_Start.map(lambda x: target_week(x)[0])
    calculated = a["fitted"]["feature_pipeline"].transform(eligible).sort_values(["Week_Start", "District"])
    original = ref[ref.Week_Start.isin(weeks[8:])].sort_values(["Week_Start","District"])
    assert calculated.District.tolist() == original.District.tolist()
    assert calculated.Week_Start.tolist() == pd.to_datetime(original.Week_Start).tolist()
    assert calculated.Target_Week_Start.tolist() == pd.to_datetime(original.Target_Week_Start).tolist()
    features = a["spec"]["features"]
    X = calculated[features].copy()
    X_ref = original[features].copy()
    max_feature_diff = float(np.max(np.abs(X.to_numpy(dtype=float)-X_ref.to_numpy(dtype=float))))
    np.testing.assert_allclose(X, X_ref, atol=1e-10, rtol=1e-12)
    X.columns = X_ref.columns = a["spec"]["model_feature_names"]
    pred1 = a["model"].predict(X, validate_features=True, num_threads=2)
    pred2 = a["model"].predict(X_ref, validate_features=True, num_threads=2)
    max_prediction_diff = float(np.max(np.abs(pred1-pred2)))
    np.testing.assert_allclose(pred1, pred2, atol=1e-10, rtol=1e-12)
    # Real example and weekly append equivalence.
    sample = pd.read_csv(ASSETS/"Historical_Replay_Example.csv", float_precision="round_trip")
    history = prepare_history(sample, a)
    latest = sample.Week_Start.max()
    appended = prepare_history(sample[sample.Week_Start.ne(latest)],a,sample[sample.Week_Start.eq(latest)])
    pd.testing.assert_frame_equal(history, appended)
    result = predict(history, a)
    assert len(result) == 26 and "Target_Cases_t_plus_4" not in result
    np.testing.assert_allclose(result.Predicted_Cases, pred2[-26:], atol=1e-10)
    assert result.Alert.eq(result.Predicted_Cases > result.Threshold).all()
    # Explicit known calendar transition, including target end-month.
    assert target_week("2025-11-29") == (pd.Timestamp("2025-12-29"),pd.Timestamp("2026-01-04"))
    assert (target_week("2025-12-06")[0]-pd.Timestamp("2025-12-06")).days == 30
    assert target_week("2025-12-29")[0] == pd.Timestamp("2026-01-26")
    bad_inputs = [sample.iloc[:-1], pd.concat([sample, sample.iloc[:1]]),
                  sample[sample.Week_Start.ne(sample.Week_Start.unique()[3])],
                  sample.assign(**{"Dengue Cases": -1}), sample.assign(Avg_Humidity_pct=101),
                  sample.assign(Week_Start="2030-01-07",Week_End="2030-01-13")]
    for bad in bad_inputs:
        try: prepare_history(bad,a)
        except ValueError: pass
        else: raise AssertionError("Invalid data was accepted")
    report = {"asset_lock_verification":"PASS","training_reference_rows":len(original),
              "feature_count":61,"max_absolute_feature_difference":max_feature_diff,
              "max_absolute_prediction_difference":max_prediction_diff,
              "reference_date_alignment":"PASS","weekly_append_equivalence":"PASS",
              "calendar_transition":"PASS","invalid_input_rejection":"PASS",
              "forecast_rows":len(result),"model_refitting":False,"threshold_refitting":False,
              "unseen_outcome_access":False,"prospective_accuracy_tested":False}
    print(json.dumps(report,indent=2))
    (ROOT/"Integration_Verification.json").write_text(json.dumps(report,indent=2))
if __name__=="__main__":
    run_checks(Path(sys.argv[1]))
