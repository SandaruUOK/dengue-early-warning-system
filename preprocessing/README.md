# Dengue Phase 1 v4 — Document-Based Corrected

**Status:** verified development preprocessing only. Supersedes the incorrect geographic v4 package. No model training, model selection, final training dataset or unseen test outcomes are included.

## Colab (recommended)
1. Extract this ZIP on your computer to obtain `Colab_Run_Phase1_v4_Document_Corrected.ipynb`.
2. Open the notebook in Google Colab and run the cells in order. It mounts Drive, checks the audited v3 source and original 11-column CSV fingerprints, asks you to upload the corrected ZIP, and creates a separate project. Neither v3 nor the earlier v4 project is edited.
3. After the last cell, check the printed verification summary and `outputs/v4_development_document/audit_report.json`. A PASS plus six passing regression tests indicates the verified development outputs were regenerated.

Default original folder: `/content/drive/MyDrive/dengue_phase1_v3`.

Default corrected folder: `/content/drive/MyDrive/dengue_phase1_v4_document_corrected`.

If actual paths differ, edit the first cell. The notebook stops rather than overwriting files or silently accepting a different source.

## Final research methodology
Authoritative archive: `references/M2_Document_Feature_Sets_Cutoff_WeekEnd_Corrected_v2.1.zip`.
The embedded reference transformer source is byte-identical to the archive; the active v4 wrapper locks its document representation.

| Set | Features | Definition |
|---|---:|---|
| A | 34 | Three dengue case lags, two target seasonality terms, 26 RDHS OHE and 3 Zone OHE |
| B | 37 | A + rainfall lags 8–10 |
| C | 61 | A + all 27 rainfall, temperature and humidity lags 4–12 |
| D | 37 | A + rainfall anomalies at lags 8–10 |

All names and ordering are taken directly from the v2.1 manifest. The union contains 64 unique model features. Latitude and Longitude are **not** model inputs. District, Zone and Month remain available as metadata; only the named OHE columns enter X. Cases lag4 is the observation at the origin for a direct four-reporting-week forecast.

## Retained and strengthened
- Existing v3 validation, cleaning, strict development horizon and 12-week warm-up are retained.
- Original v2.1 outer train/validation records, targets, dates and order are retained; all four outer years and twelve archived inner memberships are verified.
- The provisional 2024-12-06 cutoff is applied to the actual target Week_End. **Formal approval is pending.** It is not silently changed.
- The input reader first scans Week_End metadata only, then skips every post-cutoff row when loading the data columns. The source fingerprint is checked without using held-out outcomes.
- Preserve original reporting dates and observed values. No imputation, interpolation or calendar rewriting.
- All four outer and twelve inner splits have separately fitted training-only regional encoders and rainfall climatologies. Target seasonality is deterministic. Raw observed lags are independently verified.
- Validation can access newly observed history at each origin; future outcomes never enter predictors.
- Existing v3 and verified references remain unchanged; no old geographic outputs are reused.

## Calendar policies
The development build is locked to `development_exact_28_days` for reproducibility. Its strict date checks are not a global limit on future calendar support.
`resolve_target_calendar(calendar, policy="four_reporting_weeks")` maps each origin to the fourth subsequent reporting period using **calendar metadata only** and actual start/end dates. Synthetic tests demonstrate a 30-day four-reporting-week transition and a regular 28-day interval. Incomplete/overlapping reporting periods are rejected. No real unseen test outcomes or holdout datasets are used here.
The corrected transition rules and full future label/inference entry point must be confirmed and implemented at finalization; merely enabling the calendar resolver does not generate final labels or authorize a change to the development reference.

## Output structure and configuration
`outputs/v4_development_document/outer/<year>/{train.csv,validation.csv,transformers.joblib}`

`outputs/v4_development_document/inner/<outer-year>/<inner-year>/{train.csv,validation.csv,transformers.joblib}`

The common table stores metadata, the 64-feature union and target once per split, to avoid duplicated A-D files. **Never use all common-table columns as X.** Use the manifest-ordered loader for the selected feature set and model. A fresh fitted transformer bundle is written for each temporal split.

```python
from src.phase1_v4 import load_fold
root = "outputs/v4_development_document"
folder = f"{root}/outer/2021"
manifest = f"{root}/feature_manifest.json"

# Change feature_set to A, B, C, or D.
# Change model to LightGBM, Elastic Net, or SARIMAX.
feature_set = "C"
model = "LightGBM"
X_train, y_train, meta_train = load_fold(folder,feature_set,manifest,"train",model=model)
X_val, y_val, meta_val = load_fold(folder,feature_set,manifest,"validation",model=model)
```

All 12 model/set combinations select the same ordered candidate data on shared temporal splits. Model selection does not change shared features or perform estimator training. Model-specific transformations (e.g. Elastic Net scaling) belong inside each tuning split's own training-only estimator pipeline. SARIMAX's origin-by-origin endogenous/exogenous time-series construction remains its own adapter; the common loader exposes aligned X, y and metadata, not a trained SARIMAX model. Existing model-specific prediction adapters are not automatically migrated.

## Local verification
See `verification_report.json`, `verified_feature_manifest.json` and `regression_verification.txt`. The corrected active pipeline and serialized fold outputs reproduce all 32 document reference datasets, with exact record metadata, target, names and ordering, and maximum absolute feature difference 0.0 in the local build. The numeric acceptance tolerance is 1e-10 absolute and 1e-12 relative for floating values; OHE, metadata and targets are explicitly checked for exact values. Twelve inner folds independently match archived assignments, training-only climatologies and deterministic features. No unseen test output or scores were generated.

Six automated regression tests verify saved outer reference datasets, all model/feature configurations, per-split outputs and transformer state, protected-row filtering using synthetic sentinels, and the synthetic calendar transition. Seven original v3 regression tests also passed on the untouched source snapshot: 13 local tests in total. The actual Colab run has not yet been performed.

## Pending
- Formal confirmation of the 2024-12-06 cutoff.
- Model-specific training, common development comparison, final model/feature set selection, final training, inference, and unseen testing.
- Confirm the actual reporting-calendar transition and publication-delay policy before enabling future label or inference generation. No unseen test outcomes were accessed for this correction.
