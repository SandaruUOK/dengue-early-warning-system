# Final LightGBM Research Package

Registered model: Dengue_LightGBM_Set_C_v2_1
Model version: 1
Selected feature set: C
Model predictors: 61
Training records: 11,726

Unseen evaluation records: 1,898
2025 records: 1,352
2026 records: 546 (partial year)

Forecast target: Dengue cases four reporting weeks ahead
Forecast horizons: 28 and 30 days

Outbreak alert method: Historical Mean + 2 SD
Reference period: 2019-2023
RDHS-specific monthly thresholds: 312
Alert rule: Predicted cases > Threshold

Outbreak labels represent historical threshold exceedances,
not independently confirmed official outbreak events.

The portable MLflow model directory can be loaded
without reconnecting to the original model registry.

The SQLite backup contains the MLflow tracking and
registry metadata. Original external artifact references
may remain linked to their original storage locations.

This is an internal research package containing historical
and unseen evaluation case counts. It is not a production
deployment approval or public data release.
