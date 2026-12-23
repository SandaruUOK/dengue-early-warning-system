SARIMAX DEVELOPMENT RESULTS

Dataset version: 2.1
Forecast horizon: Four weeks (28 days during development)
Architecture: District-specific SARIMAX
RDHS areas: 26
Feature sets: A, B, C and D
Outer validation years: 2021-2024

All 240 inner candidate evaluations and 416 fitted outer
regional models have been preserved.

Each regional model checkpoint contains the fitted model,
feature scaler, target scale and validation predictions.

Selected SARIMAX feature set: A
Overall MAE: 19.6906
Overall RMSE: 40.8840

SARIMAX did not outperform the persistence or recent
three-week mean baseline on pooled validation MAE.

The original dataset archive contains the feature
transformer implementation and rainfall climatology.

MLflow records retain their original tracking and artifact
paths. The corresponding saved artifacts are included.

The notebook preserves experiment execution and recovery
history. Recovery cells should not be rerun indiscriminately.

No 2025 or 2026 unseen-data evaluation was conducted.
This package contains development results, not a final
deployment model.