# Dengue Early Warning System — Sri Lanka

A research-based dengue forecasting and early warning system
developed for the University of Kelaniya.

The system provides four-reporting-week-ahead dengue case
forecasts and regional threshold-based alerts across all
26 Regional Director of Health Services (RDHS) areas
in Sri Lanka.

The final selected forecasting model is LightGBM with
Feature Set C, containing 61 predictor features.

## Live Dashboard

[Access the Dengue Early Warning Dashboard](https://dengue-early-warning-system-bbdpa7ryjhm3jk2lchs2a2.streamlit.app/)

The dashboard supports:

- Four-reporting-week-ahead dengue case forecasting.
- Regional threshold-based alerts.
- Historical forecasting results.
- Model performance evaluation.
- Weekly CSV data uploads.
- Downloadable forecasting results.

The application is a research prototype and is not an
official public health warning service.

## Meteorological Data Collection

A separate Python and Streamlit application was developed
to retrieve and prepare meteorological observations from
the NASA POWER API across all 26 RDHS areas in Sri Lanka.

[Weather Data Collection Repository](https://github.com/SandaruUOK/nasa-weather)

The repository supports:

- Daily temperature and relative humidity data retrieval.
- GPM IMERG rainfall data retrieval.
- Epidemiological weekly data aggregation.
- Missing observation and incomplete week validation.
- Excel and CSV data exports.
- Replacement of historical rainfall values using IMERG.

The resulting weather observations are integrated with
weekly dengue case records before feature engineering
and model training.

[Reviewed source code snapshot](https://github.com/SandaruUOK/nasa-weather/tree/d2cbf57756e22ecca44e650febe825ed69c81fb8)

## Research Methodology

- Historical data: 2016 to May 2026.
- Geographical coverage: 26 RDHS areas.
- Original dataset: 14,144 records.
- Forecasting horizon: Four actual reporting weeks.
- Models: LightGBM, Elastic Net and SARIMAX.
- Feature sets: A (34), B (37), C (61) and D (37).
- Validation: Expanding-window walk-forward validation.
- Hyperparameter tuning: Temporal inner validation.
- Experiment tracking and model management: MLflow.
- Independent testing period: 2025 to May 2026.

The final training target cutoff was 6 December 2024.
The protected testing datasets were excluded from
feature selection and hyperparameter tuning.

The forecasting horizon is normally 28 days and extends
to 30 days for records affected by the reporting
calendar transition.

## Final Model and Results

Selected model: LightGBM — Feature Set C.

| Metric | Result |
|---|---:|
| Model input features | 61 |
| Final training records | 11,726 |
| Unseen testing records | 1,898 |
| MAE | 15.5277 |
| RMSE | 31.1343 |
| Bias | -2.1478 |
| Alert precision | 48.88% |
| Alert recall | 58.74% |
| F1-score | 53.36% |
| Alert accuracy | 87.93% |

LightGBM achieved lower observed forecasting errors than
the Persistence and Recent Three-Week Mean baselines.
However, statistically significant superiority over
these baselines could not be established.

## Regional Alert Methodology

Historical weekly dengue observations from 2019 to 2023
were used to calculate regional monthly thresholds.

Threshold = Historical Mean + 2 Standard Deviations

A total of 312 thresholds were calculated across
26 RDHS areas and 12 calendar months.

An alert is generated when the predicted case count
strictly exceeds the threshold corresponding to the
RDHS area and target reporting week-ending month.

These alerts indicate potential threshold exceedances
rather than independently confirmed dengue outbreaks.

## Repository Structure

| Directory | Description |
|---|---|
| `preprocessing/` | Data preprocessing and feature engineering pipeline |
| `research/lightgbm_development/` | LightGBM development and validation experiments |
| `research/elastic_net/` | Elastic Net training and evaluation |
| `research/sarimax/` | SARIMAX training and evaluation |
| `research/model_comparison/` | Comparative evaluation and final model selection |
| `research/lightgbm_final/` | Final training, unseen testing, trained model and supporting artifacts |
| `dashboard/` | Streamlit dashboard and forecasting integration |
| `SOURCE_ARCHIVES.json` | Original source archive information |
| `PACKAGING_STATUS.md` | Repository verification and packaging status |

## Research Notebooks

- [Final Model Comparison](research/model_comparison/Final_Model_Comparison.ipynb)
- [Final LightGBM Training and Testing](research/lightgbm_final/Final_LightGBM_Training_and_Testing.ipynb)

The repository also includes the development-stage
training notebooks and supporting evaluation results.

## Running the Dashboard Locally

Python 3.11 is recommended for compatibility with the
deployed dashboard dependencies.

Clone the repository:

```bash
git clone https://github.com/SandaruUOK/dengue-early-warning-system.git
cd dengue-early-warning-system
```

Create a virtual environment:

```bash
python -m venv .venv
```

Activate the environment on Windows:

```powershell
.venv\Scripts\Activate.ps1
```

On Linux or macOS:

```bash
source .venv/bin/activate
```

Install the required dependencies:

```bash
python -m pip install -r dashboard/requirements.txt
```

Run the application:

```bash
cd dashboard
python -m streamlit run app.py
```

Open:

http://localhost:8501

## Dashboard Usage

### Forecast Generation

Upload at least nine consecutive completed reporting weeks
of dengue and meteorological observations covering all
26 RDHS areas.

The system uses the locked preprocessing components and
trained LightGBM model to generate forecasts and
regional alerts.

A historical replay example is included to demonstrate
the forecasting workflow.

### Historical Evaluation

Explore saved predictions, observed dengue cases,
regional alert results and evaluation metrics from
the 2025 and partial 2026 testing periods.

## Reproducibility

The final model comparison and final LightGBM training
and testing notebooks are included in the repository
together with their saved execution outputs.

The notebooks retain their original Google Colab paths.
Users may need to adjust dataset paths and obtain the
required source datasets before reproducing experiments.

Full original experiment archives, repeated model
checkpoints and complete MLflow artifact trees are
maintained separately in research backup storage.

Data and research materials should be reused in
accordance with their applicable access permissions.

## Disclaimer

This system was developed for academic research and
demonstration purposes.

Further prospective evaluation and operational validation
are required before adoption within official public health
decision-making processes.

## Research Publications

Academic contributions associated with this research
project are documented in the
[Research Publications](publications/README.md) section.

The associated IAMST 2027 conference short paper is
currently awaiting publication.

## Institution

Software Engineering Teaching Unit  
Faculty of Science  
University of Kelaniya, Sri Lanka
