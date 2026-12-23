"""Regression and serialized-output checks; no model fitting or protected outcomes."""
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import joblib
import numpy as np
import pandas as pd
from src.phase1_v4 import (
    load_fold, read_reference, features_from_manifest, same, same_exact, read_development,
    resolve_target_calendar, DEVELOPMENT_POLICY, REPORTING_POLICY, EXPECTED_COUNTS,
    CANDIDATE_MODELS, VERSION, DOCUMENT_STEPS, METADATA, TARGET, DATE_COLUMNS,
    FOLD_COUNTS, FINALIZATION_CUTOFF, REFERENCE_PACKAGE, REFERENCE_SHA, sha256,
)

ROOT = Path(os.environ.get("V4_OUTPUT","outputs/v4_development_document"))
REFERENCES = Path(os.environ.get("V4_REFERENCES","references"))


class DevelopmentTests(unittest.TestCase):
    def setUp(self):
        self.manifest = ROOT/"feature_manifest.json"

    def test_audit(self):
        audit = json.loads((ROOT/"audit_report.json").read_text())
        self.assertEqual(audit["status"],"PASS")
        self.assertEqual(audit["version"],VERSION)
        self.assertEqual(audit["representation"],"document")
        self.assertEqual(audit["outer_folds"],4)
        self.assertEqual(audit["inner_folds"],12)
        self.assertEqual(audit["outer_reference_datasets_checked"],32)
        self.assertTrue(all(r["verification"]=="PASS" and r["feature_order_exact"] and
                            r["record_metadata_target_exact"] for r in audit["outer_reference_checks"]))
        self.assertFalse(audit["protected_test_data_used_in_features_or_labels"])
        self.assertFalse(audit["post_cutoff_outcome_columns_loaded"])
        self.assertFalse(audit["model_training_performed"])
        self.assertEqual(audit["n_outer_validation"],4914)
        self.assertEqual(audit["feature_counts"],EXPECTED_COUNTS)
        self.assertEqual(audit["unique_model_features"],64)
        self.assertEqual(audit["cutoff_confirmation"],"PENDING")

    def test_32_serialized_outer_references(self):
        manifest = json.loads(self.manifest.read_text())
        path = REFERENCES/REFERENCE_PACKAGE
        self.assertEqual(sha256(path),REFERENCE_SHA)
        checked = 0
        with ZipFile(path) as z:
            specs = features_from_manifest(json.loads(z.read("feature_manifest.json")))
            self.assertEqual({k:v["features"] for k,v in manifest["feature_sets"].items()},specs)
            self.assertEqual(manifest["common_feature_order"],list(dict.fromkeys(
                c for cols in specs.values() for c in cols)))
            for year,(nt,nv) in FOLD_COUNTS.items():
                for split,n in (("train",nt),("validation",nv)):
                    for set_name,features in specs.items():
                        X,y,meta = load_fold(ROOT/"outer"/str(year),set_name,self.manifest,split)
                        old = read_reference(z,year,split,set_name)
                        actual = pd.concat([meta,X,y],axis=1)
                        self.assertEqual(list(actual.columns),list(old.columns))
                        self.assertEqual(len(X),n)
                        same_exact(actual,old,METADATA+[TARGET])
                        same_exact(actual,old,[f for f in features if f.startswith(("rdhs_","zone_"))])
                        same(actual,old,features)
                        checked += 1
        self.assertEqual(checked,32)

    def test_each_saved_split_and_train_only_transformer(self):
        manifest = json.loads(self.manifest.read_text())
        folders = sorted((ROOT/"outer").iterdir()) + sorted((ROOT/"inner").glob("*/*"))
        self.assertEqual(len(folders),16)
        membership = pd.read_csv(REFERENCES/"Inner_Temporal_Split_Membership.csv.gz",
                                 dtype={"Record_ID":"string"})
        for folder in folders:
            tf = joblib.load(folder/"transformers.joblib")
            pipeline = tf["feature_pipeline"]
            self.assertEqual(tuple(pipeline.named_steps),DOCUMENT_STEPS)
            combined = {s:pd.read_csv(folder/f"{s}.csv",parse_dates=DATE_COLUMNS,
                                      float_precision="round_trip") for s in ("train","validation")}
            train,valid = combined["train"],combined["validation"]
            self.assertEqual(tf["fit_record_count"],len(train))
            self.assertEqual(tf["fit_record_id_sha256"],hashlib.sha256(
                "\n".join(train.Record_ID.astype(str)).encode()).hexdigest())
            self.assertTrue(set(train.Record_ID).isdisjoint(valid.Record_ID))
            encoder = pipeline.named_steps["region_encoding"]
            self.assertEqual(list(encoder.encoder_.categories_[0]),sorted(train.District.unique()))
            self.assertEqual(list(encoder.encoder_.categories_[1]),sorted(train.Zone.unique()))
            profile = train.groupby(["District",train.Week_End.dt.month]).rain_lag4.mean()
            climatology = pipeline.named_steps["rainfall_anomalies"].climatology_
            self.assertEqual(len(climatology),312)
            self.assertEqual(list(climatology.sort_index().index),list(profile.sort_index().index))
            np.testing.assert_allclose(climatology.sort_index(),profile.sort_index(),rtol=1e-12,atol=1e-10)
            for split,frame in combined.items():
                self.assertTrue(frame.Week_Start.add(pd.Timedelta(days=28)).eq(frame.Target_Week_Start).all())
                self.assertTrue(frame.Target_Week_Start.add(pd.Timedelta(days=6)).le(FINALIZATION_CUTOFF).all())
                self.assertTrue(frame.groupby("Week_Start").District.nunique().eq(26).all())
                self.assertTrue(np.isfinite(frame[manifest["common_feature_order"]].to_numpy(float)).all())
                self.assertFalse({"Latitude","Longitude"}&set(frame.columns))
                for prefix,meta_col in (("rdhs_","District"),("zone_","Zone")):
                    cols = [f for f in manifest["common_feature_order"] if f.startswith(prefix)]
                    self.assertTrue(frame[cols].isin([0,1]).all().all())
                    self.assertTrue(frame[cols].sum(axis=1).eq(1).all())
                    for c in cols:
                        self.assertTrue(frame[c].eq(frame[meta_col].eq(c[len(prefix):]).astype(int)).all())
                for s,n in EXPECTED_COUNTS.items():
                    X,y,meta = load_fold(folder,s,self.manifest,split)
                    self.assertEqual(list(X.columns),manifest["feature_sets"][s]["features"])
                    self.assertEqual(X.shape[1],n)
                    self.assertTrue(set(X).isdisjoint(meta.columns))
                    self.assertNotIn(y.name,X)
                if folder.parent.parent.name=="inner":
                    outer,inner = int(folder.parent.name),int(folder.name)
                    archived = membership.loc[membership.Outer_Fold.eq(outer)&
                        membership.Inner_Fold.eq(inner)&membership.Split.eq(split),"Record_ID"]
                    self.assertEqual(frame.Record_ID.tolist(),archived.tolist())
            self.assertLess(train.Target_Week_Start.max()+pd.Timedelta(days=6),valid.Week_Start.min())

    def test_all_model_feature_configurations(self):
        folder = ROOT/"outer"/"2021"
        for model in CANDIDATE_MODELS:
            for s,n in EXPECTED_COUNTS.items():
                for split in ("train","validation"):
                    X,y,meta = load_fold(folder,s,self.manifest,split,model=model)
                    self.assertEqual(X.shape[1],n)
                    self.assertEqual(len(X),len(y))
                    self.assertEqual(len(X),len(meta))
        with self.assertRaises(ValueError):
            load_fold(folder,"A",self.manifest,model="Unsupported")

    def test_calendar_policy_synthetic_only(self):
        # A nine-day reporting week spans the synthetic Saturday-to-Monday transition.
        starts = pd.to_datetime(["2025-12-06","2025-12-13","2025-12-20",
                                 "2025-12-27","2026-01-05","2026-01-12"])
        ends = pd.to_datetime(["2025-12-12","2025-12-19","2025-12-26",
                               "2026-01-04","2026-01-11","2026-01-18"])
        calendar = pd.DataFrame({"District":"Synthetic","Week_Start":starts,"Week_End":ends})
        mapped = resolve_target_calendar(calendar,REPORTING_POLICY)
        self.assertEqual(mapped.iloc[0].Target_Week_Start,pd.Timestamp("2026-01-05"))
        self.assertEqual(mapped.iloc[0].Horizon_Days,30)
        self.assertTrue(pd.isna(mapped.iloc[-1].Target_Week_Start))
        with self.assertRaises(ValueError):
            resolve_target_calendar(calendar,DEVELOPMENT_POLICY)
        regular = pd.DataFrame({"District":"Synthetic",
            "Week_Start":pd.date_range("2024-01-06",periods=6,freq="7D")})
        regular["Week_End"] = regular.Week_Start+pd.Timedelta(days=6)
        exact = resolve_target_calendar(regular,DEVELOPMENT_POLICY)
        self.assertEqual(exact.iloc[0].Horizon_Days,28)
        with self.assertRaises(ValueError):
            resolve_target_calendar(calendar.drop(index=2),REPORTING_POLICY)

    def test_protected_rows_not_loaded_into_cleaner(self):
        # Synthetic sentinel: ensure the cleaner is never handed a post-cutoff value.
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/"synthetic.csv"
            path.write_text("Week_End,Dengue Cases\n2024-12-06,12\n2025-01-03,DO_NOT_LOAD\n")
            class StopAfterCheck(Exception): pass
            def inspect_input(frame):
                self.assertEqual(len(frame),1)
                self.assertEqual(frame["Dengue Cases"].iloc[0],12)
                raise StopAfterCheck
            with patch("src.phase1_v4.validate_and_clean",side_effect=inspect_input):
                with self.assertRaises(StopAfterCheck):
                    read_development(path)


if __name__ == "__main__":
    unittest.main()
