# Dengue Early Warning System — Sri Lanka

**Private research repository draft.** Not an official warning service.
This repository packages the research implementation and evidence for four-reporting-week-ahead dengue forecasting across 26 RDHS areas. The final selected model is pooled LightGBM with document-based Set C (61 inputs). No model was retrained during packaging.

## Repository layout

- `dashboard/`: unchanged integrated Streamlit interface and inference code from the team's latest local ZIP, with consolidated deployment dependencies.
- `preprocessing/`: original corrected v4 pipeline, reference version 2.1 feature dataset and verification.
- `research/lightgbm_development/`, `research/elastic_net/`, `research/sarimax/`: original training notebooks and primary evaluation records.
- `research/model_comparison/`: original final development comparison outputs.
- `research/lightgbm_final/`: locked final model, transformers, configuration and unseen evaluation artifacts.
- `SOURCE_ARCHIVES.json`: source archive checksum inventory.

## Local dashboard

Use Python 3.12 in a new environment:
```bash
python -m venv .venv
# Windows: .venv\Scripts\activate
# Linux/macOS: source .venv/bin/activate
python -m pip install -r dashboard/requirements.txt
cd dashboard
python -m streamlit run app.py
```

The historical mode shows saved 2025–May 2026 results and the forecast mode uses the original locked model. For a smoke test choose Historical replay example, confirm and generate: 788.3 predicted cases, 0/26 above threshold. This is a training replay, not independent prospective validation. For new predictions provide nine complete consecutive reporting weeks for all 26 RDHS areas, then optionally add each newly completed week. See `dashboard/README_LIVE.md`.

## Research method

A/B/C/D feature sets contain 34/37/61/37 inputs. Model selection used nested temporal validation (outer 2021–2024, 4,914 records per feature set). Final training target cutoff was 6 December 2024. Only the selected LightGBM Set C was finally trained and evaluated on the protected 2025–2026 test periods. Forecasts advance four actual reporting weeks (28 days normally, 30 across the known transition). Thresholds are historical mean + two standard deviations by RDHS and target reporting week-end month using 2019–2023; strict exceedances are research alerts, not confirmed outbreaks.

## Deployment (after access approval)

Streamlit Community Cloud entrypoint: `dashboard/app.py`. Use Python 3.12 and the adjacent `dashboard/requirements.txt`. Keep the GitHub repository private. Keep the app restricted to approved viewers unless the supervisor approves the displayed and downloadable results for public release. The historical data and model assets are included in this private draft; confirm permissions before pushing or hosting it. No credentials or virtual environment are required in Git.

## Reproducibility and remaining items

The exact executed final LightGBM training/testing/threshold notebook and final comparison notebook still need to be supplied/confirmed. Original raw corrected 11-column CSV and weather acquisition scripts should be linked or included only if sharing is authorized. Protected outcomes must not be used for feature selection or tuning. Notebooks preserve their original Colab paths and may need path adjustments to rerun. The archived outer/inner model checkpoints and MLflow database/artifacts remain in the original source ZIPs; this Git-friendly draft retains primary results and source, but omits repeated binaries and redundant MLflow artifact trees. Keep original ZIPs in private backup storage. The dashboard was previously verified locally; this packaging step performs static checks, not a fresh cloud deployment.
