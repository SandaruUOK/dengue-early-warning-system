# Dengue Early Warning Dashboard — final research prototype

A local Streamlit dashboard displaying the locked LightGBM–Set C v2.1 results from the completed 2025/2026 retrospective evaluation. No demo values, API, database, or model retraining. The original research packages and earlier dashboard folder were left unchanged.

## Run on Windows with VS Code

Extract the ZIP, open the `dengue-dashboard-final` folder (containing app.py) in VS Code, then open Terminal > New Terminal:

```powershell
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m streamlit run app.py
```

Open http://localhost:8501 if the browser does not open automatically. Stop with Ctrl+C. Python 3.11 or 3.12 is recommended. If `py` is not available use `python` for the first command. The app runs locally and needs internet only for initial package installation.

Linux/macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m streamlit run app.py
```

## Views
- Forecast explorer: reporting year/week and RDHS filters; predicted and observed counts; forecast/actual trends; predicted alert and observed threshold-exceedance statuses; downloadable selected records.
- Model evaluation: LightGBM vs Mean3 and Persistence for the selected year and RDHS (all weeks in scope); regression and alert metrics; confusion matrix; fixed full-period bootstrap comparison.
- Historical reference: observed eligible development targets by their actual reporting dates, and the original locked district/month thresholds.

## Scientific methodology
The 312 locked threshold values are from the final research export. Each is the 2019–2023 RDHS/month historical mean plus two **sample** standard deviations (6,786 reference observations in total). The month is taken from reporting **week end**, for both reference and target weeks. The strict rule is forecast > threshold; equality is not an alert. No P90, recomputation for alert generation, sparse-group override, clipping or rounding is applied to forecasts or decisions. The app independently reproduces the historical statistics only to validate the locked reference. All model and observed alert flags are checked against the original locks. Reporting-year grouping follows the supplied Test_Year field, including the transition week; the four actual reporting weeks are preserved (28 days for 1,794 rows and 30 days for 104 rows).

All model outputs come from `Final_LightGBM_v2_1_20261223_034331_e395dbe9.zip`. Source files are copied without changes and checked against the original export manifest and prediction/threshold/alert locks. Development_History.csv is derived from the final training dataset's historical target observations and their original reporting dates (11,726 records, ending 2024-12-06); it is not the full raw 2016–2026 dataset. Runtime verification independently reproduces the 312 historical thresholds and reproduces the saved pooled metrics. No held-out outcomes are used for fitting or threshold selection.

Expected results: 1,898 records (1,352 in 2025 and 546 in partial 2026), 26 RDHS, 268 LightGBM predicted alerts, 223 observed threshold exceedances, MAE 15.5277, RMSE 31.1343, TP 131, FP 137, FN 92, TN 1,538, precision 48.88%, recall 58.74%. Bootstrap confidence intervals for case count error improvement include zero; statistical superiority over baselines is not established.

## Tests
Run from project root with the virtual environment Python:
```powershell
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
.\.venv\Scripts\python.exe tests/smoke_dashboard.py
```

## Important limitations
This is a retrospective research demonstration and **not** a live operational warning system. The model is not executed in the dashboard; it reads the already locked forecasts. No future dates beyond the evaluated period are generated. Actual held-out counts are included only because the final evaluation has already been completed. This archive contains internal research data; keep it private unless the team has approved release. Threshold exceedances are not official confirmed outbreaks. Do not interpret a below-threshold forecast as no risk.
