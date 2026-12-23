DENGUE FORECASTING RESEARCH
LIGHTGBM DEVELOPMENT RESULTS

Dataset version:
2.1-cutoff-document-week-end

Configuration ID: 198c85692a76
Dataset SHA256: a0a604f9810a5345d2e7b99f4339021a0461f81aa154a6b8b7573e1e9959850d

Architecture: Pooled
Forecast horizon: 28 days
RDHS areas: 26
Outer validation folds: 2021, 2022, 2023, 2024
Inner temporal folds per outer fold: 3
Feature sets: A, B, C, D

Hyperparameter search candidates: 27
Candidate trials: 432
Inner model fits: 1296
Outer model fits: 16

SELECTED FEATURE SET
Set: C
Number of features: 61
Validation records: 4914
MAE: 17.256359
RMSE: 38.989245
Bias: 3.192877
Negative predictions: 10

Selection criterion:
Lowest pooled outer validation MAE, followed by RMSE.

PREDICTION POLICY
Raw predictions were retained. Negative predictions
were not silently clipped.

BASELINE COMPARISON
LightGBM Set C achieved numerically lower MAE and
RMSE than the persistence and recent 3-week mean
baselines. However, superiority over the baselines
was not statistically conclusive.

BOOTSTRAP EVALUATION
Paired moving block bootstrap, 2000 replicates,
4-week primary block length, 8- and 12-week sensitivity.
These intervals describe validation error uncertainty,
conditional on the saved predictions.

PROTECTED DATA
2025 and 2026 test outcomes were not used for model
training, feature set selection or hyperparameter tuning.

FINAL STATUS
LightGBM development-stage evaluation completed.
Overall model selection is pending comparison with
Elastic Net and SARIMAX.
Final model retraining and unseen testing are pending.

MLFLOW
The tracking database and artifacts are included.
Artifact paths may need remapping if restored to a
different machine or Google Drive directory.