"""Development-only extension of the existing Phase 1 pipeline.

The v3 cleaner and strict calendar feature engine are retained. The verified
v2.1 transformers supply target-relative A-D features. The archived split
membership is reused, never recomputed from model performance.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from zipfile import ZipFile
import tempfile
import shutil
import joblib
import numpy as np
import pandas as pd

from .phase1 import (validate_and_clean, engineer_features, WEATHER_LAGS,
                     DENGUE_LAGS, ROLLING)
from .feature_transformers_v21 import (build_fold, METADATA, TARGET,
    DATE_COLUMNS, FOLD_COUNTS, FINALIZATION_CUTOFF, target_week_ends)

REFERENCE_SHA = "a0a604f9810a5345d2e7b99f4339021a0461f81aa154a6b8b7573e1e9959850d"
MEMBERSHIP_SHA = "44e4ab9f4775c4ce73b2769ae2ced116d26be680f962481e8e72dec1dfb35391"
SUMMARY_SHA = "b0bce54962462c140bc2f1f38ea6c3aa3cb51fd8cf5eda5adf052eeed0b8bf0a"
EXPECTED_COUNTS = {"A": 34, "B": 37, "C": 61, "D": 37}
VERSION = "4-development-document-corrected"
CANDIDATE_MODELS = ("LightGBM", "Elastic Net", "SARIMAX")
DOCUMENT_STEPS = ("seasonality", "region_encoding", "rainfall_anomalies")
FORBIDDEN_FEATURES = {"Latitude", "Longitude", TARGET, *METADATA}
DEVELOPMENT_POLICY = "development_exact_28_days"
REPORTING_POLICY = "four_reporting_weeks"
REFERENCE_PACKAGE = "M2_Document_Feature_Sets_Cutoff_WeekEnd_Corrected_v2.1.zip"


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def require(condition, message):
    if not bool(condition):
        raise ValueError(message)


def read_reference(z, year, split, feature_set):
    with z.open(f"Set_{feature_set}/validation_{year}/{split}_dataset.csv") as f:
        return pd.read_csv(f, dtype={"Record_ID": "string"}, parse_dates=DATE_COLUMNS,
                           float_precision="round_trip")


def same(actual, expected, columns):
    pd.testing.assert_frame_equal(actual[columns].reset_index(drop=True),
        expected[columns].reset_index(drop=True), check_dtype=False,
        check_exact=False, rtol=1e-12, atol=1e-10)


def same_exact(actual, expected, columns):
    pd.testing.assert_frame_equal(actual[columns].reset_index(drop=True),
        expected[columns].reset_index(drop=True), check_dtype=False, check_exact=True)


def features_from_manifest(manifest):
    """The v2.1 manifest, not an experimental feature-selection rule, is authoritative."""
    require(manifest["version"] == "2.1-cutoff-document-week-end" and
            manifest["representation"] == "document", "Wrong reference representation")
    require(list(manifest["feature_sets"]) == list(EXPECTED_COUNTS), "Reference sets changed")
    specs = {name: list(spec["features"]) for name, spec in manifest["feature_sets"].items()}
    require({s:len(f) for s,f in specs.items()} == EXPECTED_COUNTS,
            "Unexpected original A-D feature definitions")
    for name, features in specs.items():
        require(len(set(features)) == len(features), f"Duplicate features in {name}")
        require(not set(features) & FORBIDDEN_FEATURES, f"Forbidden model input in {name}")
        require(sum(f.startswith("rdhs_") for f in features) == 26 and
                sum(f.startswith("zone_") for f in features) == 3 and
                {"week_sin","week_cos"}.issubset(features), f"Document features missing in {name}")
        require(manifest["feature_sets"][name]["feature_count"] == len(features),
                f"Reference count mismatch for {name}")
    require(len(set(f for cols in specs.values() for f in cols)) == 64, "Unexpected feature union")
    return specs


def resolve_target_calendar(calendar, policy=DEVELOPMENT_POLICY):
    """Calendar-only target mapping. Four actual reporting rows ahead, never an outcome lookup.

    Development strictly requires exact 28-day intervals. The separate reporting-week
    policy permits the known calendar transition, without fabricating or interpolating
    dates. A future protocol must supply a complete approved reporting calendar.
    No held-out data is needed to exercise this function.
    """
    require(policy in (DEVELOPMENT_POLICY, REPORTING_POLICY), "Unknown horizon policy")
    cols = ["District", "Week_Start", "Week_End"]
    out = calendar[cols].copy()
    for col in ("Week_Start","Week_End"):
        out[col] = pd.to_datetime(out[col], errors="raise")
    require(not out.isna().any().any() and not out.duplicated(["District","Week_Start"]).any(),
            "Invalid calendar identifiers or dates")
    out = out.sort_values(["District","Week_Start"]).reset_index(drop=True)
    require(out.Week_End.ge(out.Week_Start).all(), "End precedes start")
    groups = out.groupby("District", sort=False)
    # Consecutive, nonoverlapping reporting periods, allowing a longer transition week.
    previous_end = groups.Week_End.shift()
    require((previous_end.isna() | out.Week_Start.eq(previous_end+pd.Timedelta(days=1))).all(),
            "Incomplete or overlapping reporting calendar")
    if policy == DEVELOPMENT_POLICY:
        require(out.Week_End.sub(out.Week_Start).dt.days.eq(6).all(),
                "Development calendar must contain seven-day reporting periods")
    out["Target_Week_Start"] = groups.Week_Start.shift(-4)
    out["Target_Week_End"] = groups.Week_End.shift(-4)
    out["Horizon_Days"] = out.Target_Week_Start.sub(out.Week_Start).dt.days.astype("Int64")
    if policy == DEVELOPMENT_POLICY:
        require(out.Horizon_Days.dropna().eq(28).all(), "Development horizon mismatch")
    return out



def read_development(raw_path):
    """Only rows whose observed week ends by cutoff are passed to processing."""
    # First read only date metadata. Then skip every protected row before loading
    # the data columns; no post-cutoff outcome values enter a DataFrame.
    dates = pd.read_csv(raw_path, usecols=["Week_End"], skip_blank_lines=False)
    week_end = pd.to_datetime(dates["Week_End"], errors="raise")
    require(week_end.notna().all(), "Missing Week_End metadata")
    keep = week_end.le(FINALIZATION_CUTOFF)
    excluded_line_numbers = (np.flatnonzero(~keep.to_numpy()) + 1).tolist()
    development = pd.read_csv(raw_path, skiprows=excluded_line_numbers, skip_blank_lines=False)
    require(len(development) == int(keep.sum()) and
            pd.to_datetime(development.Week_End, errors="raise").le(FINALIZATION_CUTOFF).all(),
            "Protected post-cutoff rows in development data")
    clean, audit = validate_and_clean(development)
    require(clean["District"].nunique() == 26 and clean["Zone"].nunique() == 3,
            "Unexpected RDHS/zone coverage")
    require(clean.groupby("Week_Start")["District"].nunique().eq(26).all(),
            "Incomplete RDHS reporting-week group")
    require(clean.groupby("District")["Week_Start"].diff().dropna()
            .eq(pd.Timedelta(days=7)).all(), "Development reporting week gap")
    require(clean["Week_End"].sub(clean["Week_Start"]).dt.days.eq(6).all(),
            "Irregular development reporting week length")
    require(pd.to_datetime(clean["Month"], format="%B").dt.month.eq(
        clean["Week_End"].dt.month).all(), "Month does not match actual Week_End")
    require(not any(audit["missing_weather_counts"].values()), "Missing observed weather")
    require(not any(audit["numeric_out_of_range_flags"].values()), "Weather out of range")
    return clean, audit


def make_eligible(clean):
    """Independently reproduce the legacy 12-week warmup and exact 28-day labels."""
    history = engineer_features(clean)
    ready = history.loc[history[WEATHER_LAGS + DENGUE_LAGS + ROLLING]
                        .notna().all(axis=1) & history[TARGET].notna()].copy()
    ready["Record_ID"] = ready["District"] + "|" + ready["Week_Start"].dt.strftime("%Y-%m-%d")
    ready["Target_Week_End"] = target_week_ends(ready, clean)
    # Independent calendar-only mapping confirms the v3 28-day engine against
    # the actual fourth reporting week in development.
    calendar = resolve_target_calendar(clean, DEVELOPMENT_POLICY)
    aligned = ready.merge(calendar[["District","Week_Start","Target_Week_Start","Target_Week_End"]],
                          on=["District","Week_Start"], how="left", validate="one_to_one",
                          suffixes=("","_calendar"), sort=False)
    for col in ("Target_Week_Start","Target_Week_End"):
        require(aligned[col].eq(aligned[col+"_calendar"]).all(), "Calendar alignment mismatch")
    require(ready["Target_Week_End"].le(FINALIZATION_CUTOFF).all(),
            "Protected target present")
    return ready


def validate_reference(ref, eligible, raw):
    require(ref.Record_ID.is_unique, "Duplicate reference IDs")
    require(ref["Week_Start"].add(pd.Timedelta(days=28)).eq(
        ref["Target_Week_Start"]).all(), "Not an exact 28-day development target")
    expected = eligible.set_index("Record_ID").loc[ref.Record_ID].reset_index()
    same_exact(ref, expected, METADATA + [TARGET])
    require(ref.groupby("Week_Start")["District"].nunique().eq(26).all(),
            "Partial reporting-week group")
    require(target_week_ends(ref, raw).le(FINALIZATION_CUTOFF).all(), "Cutoff violation")


def verify_split(train, valid, clean):
    require(not (set(train.Record_ID) & set(valid.Record_ID)), "Split overlap")
    require(target_week_ends(train, clean).max() < valid.Week_Start.min(),
            "Training labels overlap validation origins")
    for frame in (train, valid):
        require(frame.groupby("Week_Start").District.nunique().eq(26).all(),
                "Split divides an RDHS weekly group")


def verify_anomaly(frame, pipeline, train, clean):
    """Independent expected values from observed rainfall and actual lag Week_End."""
    training_obs = train[["District","Week_Start"]].merge(
        clean[["District","Week_Start","Week_End","Total_Rainfall_mm"]],
        on=["District","Week_Start"], validate="one_to_one")
    profile = training_obs.groupby(
        ["District",training_obs.Week_End.dt.month]).Total_Rainfall_mm.mean()
    saved = pipeline.named_steps["rainfall_anomalies"].climatology_
    np.testing.assert_allclose(saved.sort_index(), profile.sort_index(), rtol=1e-12, atol=1e-10)
    require(len(saved) == 26*12, "Climatology missing RDHS-month combinations")
    lookup = clean.sort_values(["District","Week_Start"]).copy()
    groups = lookup.groupby("District", sort=False)
    for lag in (8,9,10):
        lookup[f"_rain{lag}"] = groups.Total_Rainfall_mm.shift(lag-4)
        lookup[f"_month{lag}"] = groups.Week_End.shift(lag-4).dt.month
    merged = frame.merge(lookup[["District","Week_Start"] +
                       [f"_{v}{l}" for l in (8,9,10) for v in ("rain","month")]],
                       on=["District","Week_Start"], validate="one_to_one", sort=False)
    for lag in (8,9,10):
        idx = pd.MultiIndex.from_arrays([merged.District, merged[f"_month{lag}"]])
        expected = merged[f"_rain{lag}"].to_numpy() - profile.reindex(idx).to_numpy()
        np.testing.assert_allclose(merged[f"rain_anom_lag{lag}"], expected, rtol=1e-12, atol=1e-10)


def combine_sets(result, specs, split):
    """Store common record data once, rather than duplicate all A-D files."""
    base = result[split]["A"][METADATA + [TARGET]].copy()
    for name, cols in specs.items():
        frame = result[split][name]
        same_exact(base, frame, METADATA+[TARGET])
        shared = [c for c in cols if c in base]
        same(base, frame, shared)
        for col in cols:
            if col not in base:
                base[col] = frame[col].to_numpy()
    union = list(dict.fromkeys(c for cols in specs.values() for c in cols))
    require(np.isfinite(base[union].to_numpy(float)).all(), "Nonfinite feature value")
    return base[METADATA+union+[TARGET]]


def verify_document_features(frame, pipeline, train, raw, specs):
    """Independent checks of trained categories, seasonality and all raw history lags."""
    require(tuple(pipeline.named_steps) == DOCUMENT_STEPS, "Wrong active transformer steps")
    encoder = pipeline.named_steps["region_encoding"]
    district_cols = [c for c in specs["A"] if c.startswith("rdhs_")]
    zone_cols = [c for c in specs["A"] if c.startswith("zone_")]
    require(list(encoder.feature_names_) == district_cols + zone_cols, "OHE order mismatch")
    for i,(col,prefix,features) in enumerate((("District","rdhs_",district_cols),
                                               ("Zone","zone_",zone_cols))):
        categories = sorted(train[col].unique())
        require(list(encoder.encoder_.categories_[i]) == categories, "Encoder category mismatch")
        require(features == [prefix+v for v in categories], "OHE category order mismatch")
        require(frame[features].isin([0,1]).all().all() and
                frame[features].sum(axis=1).eq(1).all(), "Invalid OHE values")
        for name,category in zip(features,categories):
            require(frame[name].eq(frame[col].eq(category).astype(int)).all(),
                    "OHE category/metadata misalignment")
    dates = pd.to_datetime(frame.Target_Week_Start)
    angle = 2*np.pi*(dates.dt.dayofyear-1)/np.where(dates.dt.is_leap_year,366,365)
    np.testing.assert_allclose(frame.week_sin,np.sin(angle),rtol=1e-12,atol=1e-10)
    np.testing.assert_allclose(frame.week_cos,np.cos(angle),rtol=1e-12,atol=1e-10)

    # Independent direct observation lookup for all cases/weather lags; no use of target labels.
    # Development weeks are strictly seven days, so origin minus (lag-4)*7 days
    # also checks that the stateless reporting-row shift has not crossed an RDHS.
    lookup = raw.set_index(["District","Week_Start"])
    for prefix,source,lags in (("cases","Dengue Cases",range(4,7)),
                                ("rain","Total_Rainfall_mm",range(4,13)),
                                ("temp","Avg_Temp_C",range(4,13)),
                                ("humidity","Avg_Humidity_pct",range(4,13))):
        for lag in lags:
            col = f"{prefix}_lag{lag}"
            idx = pd.MultiIndex.from_arrays([frame.District,
                        frame.Week_Start-pd.Timedelta(days=(lag-4)*7)])
            values = lookup[source].reindex(idx).to_numpy()
            np.testing.assert_allclose(frame[col], values, rtol=1e-12, atol=1e-10)
    verify_anomaly(frame,pipeline,train,raw)


def build_document(raw, train, valid, specs, folder):
    """One fresh fit per temporal split. One common table per split, ordered A-D views."""
    verify_split(train, valid, raw)
    result, lag_transformer, pipeline = build_fold(raw, train, valid, specs,
        representation="document", cutoff=FINALIZATION_CUTOFF)
    for split in ("train","validation"):
        for name, cols in specs.items():
            require(list(result[split][name].columns) == METADATA+cols+[TARGET],
                    f"Generated feature ordering mismatch: {name}/{split}")
    frames = {s:combine_sets(result,specs,s) for s in ("train","validation")}
    for frame in frames.values():
        verify_document_features(frame,pipeline,train,raw,specs)
    folder.mkdir(parents=True, exist_ok=False)
    for name, frame in frames.items():
        frame.to_csv(folder / f"{name}.csv", index=False, date_format="%Y-%m-%d")
    train_id_sha = hashlib.sha256("\n".join(train.Record_ID.astype(str)).encode()).hexdigest()
    joblib.dump({"lag_transformer":lag_transformer,"feature_pipeline":pipeline,
                 "fit_record_count":len(train),"fit_record_id_sha256":train_id_sha},
                folder/"transformers.joblib")
    return frames



def build_development(raw_path, references, output):
    """Verify, then publish development-only fold outputs in a new folder."""
    references, output = Path(references), Path(output)
    require(not output.exists(), f"Output already exists: {output}")
    refpath = references / REFERENCE_PACKAGE
    membership_file = references / "Inner_Temporal_Split_Membership.csv.gz"
    summary_file = references / "Inner_Temporal_Split_Summary.csv"
    for path, expected in [(refpath, REFERENCE_SHA), (membership_file, MEMBERSHIP_SHA),
                           (summary_file, SUMMARY_SHA)]:
        require(sha256(path) == expected, f"Reference checksum mismatch: {path.name}")
    membership = pd.read_csv(membership_file, dtype={"Record_ID":"string"})
    inner_summary = pd.read_csv(summary_file)
    require(len(inner_summary) == 12 and not inner_summary.duplicated(["Outer_Fold","Inner_Fold"]).any(),
            "Unexpected archived inner split count")
    require(not membership.duplicated(["Outer_Fold","Inner_Fold","Record_ID"]).any(),
            "Duplicate inner membership")
    require(set(membership.Split) == {"train","validation"}, "Unexpected inner split type")
    require(set(zip(membership.Outer_Fold,membership.Inner_Fold)) ==
            set(zip(inner_summary.Outer_Fold,inner_summary.Inner_Fold)), "Unexpected inner membership")
    clean, audit = read_development(raw_path)
    eligible = make_eligible(clean)
    output.parent.mkdir(parents=True,exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix=".v4_build_",dir=output.parent))
    reports = []
    reference_checks = []
    try:
        with ZipFile(refpath) as z:
            require(z.testzip() is None,"Corrupt reference ZIP")
            manifest = json.loads(z.read("feature_manifest.json"))
            specs = features_from_manifest(manifest)
            union = list(dict.fromkeys(c for cols in specs.values() for c in cols))
            require(Path(__file__).with_name("feature_transformers_v21.py").read_bytes() ==
                    z.read("code/feature_transformers.py"), "Reference transformer source changed")
            for year, (nt,nv) in FOLD_COUNTS.items():
                train = read_reference(z,year,"train","A")
                valid = read_reference(z,year,"validation","A")
                require((len(train),len(valid)) == (nt,nv),"Unexpected outer counts")
                for ref in (train,valid):
                    validate_reference(ref,eligible,clean)
                # Independent membership check, not simply copying the archived CSV labels.
                expected_train = eligible.loc[eligible.Target_Week_End.lt(valid.Week_Start.min())]
                expected_val = eligible.loc[(eligible.Week_Start.dt.year == year) &
                                            (eligible.Target_Week_Start.dt.year == year)]
                require(set(train.Record_ID) == set(expected_train.Record_ID),"Outer train membership mismatch")
                require(set(valid.Record_ID) == set(expected_val.Record_ID),"Outer validation membership mismatch")
                # Validate the actual published representation, not a separate shadow build.
                frames = build_document(clean,train,valid,specs,temp/"outer"/str(year))
                for split in ("train","validation"):
                    for name, cols in specs.items():
                        old = read_reference(z,year,split,name)
                        expected_columns = METADATA+cols+[TARGET]
                        require(list(old.columns)==expected_columns, "Reference feature ordering mismatch")
                        view = frames[split][expected_columns]
                        require(list(view.columns)==list(old.columns), "Output ordering mismatch")
                        same_exact(view,old,METADATA+[TARGET])
                        same_exact(view,old,[f for f in cols if f.startswith(("rdhs_","zone_"))])
                        same(view,old,cols)
                        max_delta = float(np.abs(view[cols].to_numpy(float)-old[cols].to_numpy(float)).max())
                        reference_checks.append({"outer_fold":year,"split":split,"set":name,
                            "rows":len(old),"features":len(cols),"feature_order_exact":True,
                            "record_metadata_target_exact":True,"maximum_absolute_feature_difference":max_delta,
                            "verification":"PASS"})
                reports.append({"outer_fold":year,"inner_fold":None,"train":nt,
                                "validation":nv,"verification":"PASS"})
                outer_train = train.set_index("Record_ID",drop=False)
                for row in inner_summary.loc[inner_summary.Outer_Fold.eq(year)].itertuples(index=False):
                    group = membership.loc[membership.Outer_Fold.eq(year) &
                                           membership.Inner_Fold.eq(row.Inner_Fold)]
                    ids = {s:group.loc[group.Split.eq(s),"Record_ID"].tolist()
                           for s in ("train","validation")}
                    require(set(ids["train"]+ids["validation"]).issubset(outer_train.index),
                            "Inner split not limited to outer training")
                    tr, va = [outer_train.loc[ids[s]].reset_index(drop=True) for s in ("train","validation")]
                    require((len(tr),len(va)) == (row.Training_Rows,row.Validation_Rows),
                            "Inner count mismatch")
                    for ref, a,b,end in [(tr,row.Training_Input_Start,row.Training_Input_End,row.Latest_Training_Target_End),
                                         (va,row.Validation_Input_Start,row.Validation_Input_End,row.Latest_Validation_Target_End)]:
                        require(ref.Week_Start.min() == pd.Timestamp(a) and ref.Week_Start.max() == pd.Timestamp(b)
                                and target_week_ends(ref,clean).max() == pd.Timestamp(end),
                                "Inner temporal boundaries changed")
                    inner_frames = build_document(clean,tr,va,specs,temp/"inner"/str(year)/str(row.Inner_Fold))
                    # Deterministic lags, OHE and seasonality must match the archived outer
                    # training rows. Anomalies deliberately use the independent inner climatology.
                    stable = METADATA + [c for c in union if not c.startswith("rain_anom_")] + [TARGET]
                    for part,ref in (("train",tr),("validation",va)):
                        prior = frames["train"].set_index("Record_ID",drop=False).loc[ref.Record_ID]
                        same_exact(inner_frames[part],prior,METADATA+[TARGET])
                        same(inner_frames[part],prior,stable)
                    reports.append({"outer_fold":year,"inner_fold":int(row.Inner_Fold),"train":len(tr),
                                    "validation":len(va),"verification":"PASS"})
                print(f"PASS outer {year}: {nt}/{nv}, 3 archived inner folds",flush=True)
        require(len(reference_checks)==32 and len(reports)==16, "Incomplete verification")
        out_manifest = {"version":VERSION,"representation":"document",
            "reference_dataset_version":"2.1-cutoff-document-week-end","cutoff":str(FINALIZATION_CUTOFF.date()),
            "cutoff_status":"carried forward provisionally; formal approval required",
            "target_horizon_days":28,"horizon_reporting_weeks":4,
            "active_horizon_policy":DEVELOPMENT_POLICY,
            "future_calendar_policy":REPORTING_POLICY,
            "future_calendar_policy_status":"calendar-only resolver; future label generation and testing not enabled",
            "candidate_models":list(CANDIDATE_MODELS),
            "model_training_performed":False,
            "metadata_columns":METADATA,"target_column":TARGET,
            "feature_sets":{s:{"features":v,"feature_count":len(v)} for s,v in specs.items()},
            "common_feature_order":union,"source_reference_sha256":REFERENCE_SHA,
            "inner_membership_sha256":MEMBERSHIP_SHA,
            "final_model_selected":False,"protected_test_outputs_generated":False}
        (temp/"feature_manifest.json").write_text(json.dumps(out_manifest,indent=2))
        (temp/"audit_report.json").write_text(json.dumps({
            "status":"PASS","outer_folds":4,"inner_folds":12,"n_outer_validation":sum(nv for _,nv in FOLD_COUNTS.values()),
            "version":VERSION,"representation":"document","cutoff_confirmation":"PENDING",
            "fold_reports":reports,"outer_reference_datasets_checked":len(reference_checks),
            "outer_reference_checks":reference_checks,"source_sha256":sha256(raw_path),
            "clean_development_audit":audit,"document_reference_reconstruction":"PASS",
            "feature_counts":EXPECTED_COUNTS,"unique_model_features":len(union),
            "exact_feature_order":"PASS","document_ohe_and_seasonality":"PASS",
            "independent_raw_lags":"PASS","raw_targets_and_28_day_horizon":"PASS",
            "archived_inner_membership":"PASS","independent_inner_transformer_fits":"PASS",
            "training_only_rainfall_anomalies":"PASS",
            "post_cutoff_outcome_columns_loaded":False,"protected_test_data_used_in_features_or_labels":False,
            "model_training_performed":False},indent=2))
        require(not output.exists(),"Output destination appeared during build")
        temp.rename(output)
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True)
        raise
    return out_manifest


def load_fold(folder, feature_set, manifest_path, split="train", model=None):
    """Return ordered X, y and metadata for any candidate; no model fitting or scaling."""
    require(model is None or model in CANDIDATE_MODELS, "Unknown candidate model")
    require(split in ("train","validation"),"Unknown split")
    manifest = json.loads(Path(manifest_path).read_text())
    require(manifest.get("version")==VERSION and manifest.get("representation")=="document",
            "Wrong feature manifest; use the document-corrected version")
    require(feature_set in EXPECTED_COUNTS, "Unknown feature set")
    cols = manifest["feature_sets"][feature_set]["features"]
    require(len(cols)==EXPECTED_COUNTS[feature_set] and not set(cols)&FORBIDDEN_FEATURES,
            "Invalid feature definition")
    data = pd.read_csv(Path(folder)/f"{split}.csv",parse_dates=DATE_COLUMNS,float_precision="round_trip")
    require(list(data.columns)==METADATA+manifest["common_feature_order"]+[TARGET],
            "Fold file does not match manifest")
    return data[cols].copy(),data[TARGET].copy(),data[METADATA].copy()
