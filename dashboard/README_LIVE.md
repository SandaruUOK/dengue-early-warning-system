# Dengue Early Warning | Forecast integration

This is an add-on to the existing Streamlit dashboard, not a replacement.
It uses the exact locked native LightGBM Set C model, original fitted scikit-learn
transformers, 61-feature manifest and 312 locked alert thresholds. It does not
train a model, fit transformers or access future case-count labels.

## Install / run (Windows VS Code terminal)

Copy the extracted files and the live_assets folder into the directory containing
your existing app.py. Do not replace app.py, data_logic.py or the evaluation data.
If a file called feature_transformers.py already exists, check its SHA256 against
the lock before copying; the supplied original module must be importable.

Activate the same virtual environment used by your current dashboard:
```powershell
python -m pip install -r live_requirements.txt
python -m streamlit run live_app.py
```

Choose Historical replay example, tick confirmation, then Generate forecast.
This example contains actual training-period observations (not unseen validation).

## Integrate into existing app.py

After st.set_page_config (and preferably after the CSS styling), before loading
the saved evaluation data, insert the following at top level:

```python
mode = st.sidebar.radio("Dashboard mode", ["Generate forecast", "Historical evaluation"])
if mode == "Generate forecast":
    from live_page import render_forecast
    render_forecast()
    st.stop()
```

Then run the existing app:
```powershell
python -m streamlit run app.py
```

## Weekly operation

- First upload: 9 or more consecutive completed reporting weeks, 26 RDHS per
  week; 234 rows minimum. More history is accepted if complete and contiguous.
- Required columns: District, Week_Start, Week_End, Dengue Cases,
  Total_Rainfall_mm, Avg_Temp_C, Avg_Humidity_pct.
- Use dates YYYY-MM-DD; actual weekly case totals, total rainfall in mm,
  weekly mean temperature in Celsius and mean relative humidity in percent.
  Weather must be prepared consistently with the original input dataset,
  including the original IMERG rainfall aggregation and geographic mapping.
- Zone is optional: if supplied it must match the locked original RDHS mapping.
  Other original historical dataset columns are ignored.
- Use the Download weekly CSV template button for the new data format.
- Forecast week is computed by advancing four reporting weeks, not adding
  a fixed 28 days. The known gap of 27–28 December 2025 is supported.
  Future reporting-calendar changes require an explicit software update.
- Validate actual completeness before confirming. The app checks records,
  dates, RDHS coverage, missing/nonfinite values and basic physical ranges,
  but cannot independently certify source accuracy or final reporting status.
- Save observation history using the button. Next week upload that retained
  history and the newly completed week's 26 rows. Duplicate, skipped and
  unfinished weeks are rejected. The app retains the latest 9 weeks.
- Download forecasts. Raw model values are preserved; alerts compare the
  prediction strictly greater than the locked RDHS × target week-end month
  historical mean + 2 standard deviations threshold (2019–2023).
  This is a research indicator, not an official or confirmed outbreak.
- This local prototype is manual CSV-based; no automated API ingestion,
  scheduled prediction, database or prospective performance validation.

## Verification

Integration_Verification.json documents exact feature and prediction agreement
for 11,518 reconstructable training rows (the first 8 origins cannot be
reconstructed from the eligible training CSV alone). To repeat against the
original final model ZIP:
```powershell
python verify_integration.py "path/to/Final_LightGBM_v2_1_20261223_034331_e395dbe9.zip"
```
The standalone Streamlit replay interaction was also tested. Uploaded prospective
observations and unseen-origin features were not available for independent replay.
Use only the included trusted model assets; never load arbitrary joblib files.
