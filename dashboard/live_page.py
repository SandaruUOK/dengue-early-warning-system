"""Streamlit forecast page. Does not load test outcomes or retrain the model."""
import hashlib
import pandas as pd
import plotly.graph_objects as go
import streamlit as st
from live_inference import ASSETS, load_locked_assets, prepare_history, target_week, predict


@st.cache_resource(show_spinner=False)
def assets():
    return load_locked_assets()


def render_forecast():
    st.title("Generate dengue forecast")
    st.caption("Four reporting weeks ahead · Sri Lanka · 26 RDHS areas")
    st.info("Research prototype. Forecast alerts indicate estimated cases above historical thresholds, not confirmed outbreaks or official warnings.")
    try:
        locked = assets()
    except Exception as exc:
        st.error(f"Unable to load the verified model: {exc}")
        return

    source = st.radio("Input source", ["Upload weekly data", "Historical replay example"], horizontal=True)
    if source == "Historical replay example":
        st.caption("Training-period observations (September–November 2024). For testing the integration only, not a new forecast or independent evaluation.")
        raw = pd.read_csv(ASSETS / "Historical_Replay_Example.csv", float_precision="round_trip")
        new = None
    else:
        st.write("For the first forecast, upload at least nine consecutive completed reporting weeks. After that, add one new week at a time.")
        st.download_button("Download weekly CSV template", (ASSETS / "Weekly_Input_Template.csv").read_bytes(),
                           "Weekly_Input_Template.csv", mime="text/csv", key="live_template")
        history_file = st.file_uploader("Recent observation history (CSV)", type=["csv"], key="live_history")
        weekly_file = st.file_uploader("New completed reporting week (optional)", type=["csv"], key="live_new_week")
        if history_file is None:
            st.caption("Waiting for observation history.")
            return
        try:
            raw = pd.read_csv(history_file, float_precision="round_trip")
            new = pd.read_csv(weekly_file, float_precision="round_trip") if weekly_file is not None else None
        except Exception as exc:
            st.error(f"Unable to read the CSV: {exc}")
            return

    try:
        history = prepare_history(raw, locked, new)
        origin = history.Week_Start.max()
        end = history.Week_End.max()
        target, target_end = target_week(origin)
    except Exception as exc:
        st.error(f"Input validation failed: {exc}")
        return

    fmt = lambda date: date.strftime("%d %b %Y")
    c1, c2 = st.columns(2)
    c1.metric("Latest reporting week", f"{fmt(origin)} – {fmt(end)}")
    c2.metric("Forecast week", f"{fmt(target)} – {fmt(target_end)}")
    st.caption(f"26 RDHS areas · 9 completed reporting weeks retained · {(target-origin).days}-day start-to-start horizon")
    st.caption("Calendar: Saturday–Friday before the known 2025/2026 transition; Monday–Sunday afterwards. Update the calendar policy before use if reporting schedules change.")

    data_bytes = history.to_csv(index=False, date_format="%Y-%m-%d").encode()
    signature = hashlib.sha256(source.encode() + data_bytes).hexdigest()
    state = st.session_state
    if state.get("live_signature") != signature:
        state["live_signature"] = signature
        state.pop("live_result", None)
    confirmed = st.checkbox("I confirm that the weekly observations are complete and use the correct reporting calendar.",
                            key=f"live_confirm_{signature}")
    if st.button("Generate forecast", type="primary", disabled=not confirmed, key="live_generate"):
        try:
            state["live_result"] = predict(history, locked)
        except Exception as exc:
            state.pop("live_result", None)
            st.error(f"Prediction failed: {exc}")
    if "live_result" not in state or not confirmed:
        return

    result = state["live_result"]
    st.divider()
    st.subheader("Forecast summary")
    a, b, c = st.columns(3)
    a.metric("Predicted cases", f"{result.Predicted_Cases.sum():,.1f}")
    b.metric("Areas above threshold", f"{result.Alert.sum()} / 26")
    c.metric("Areas at or below threshold", f"{(~result.Alert).sum()} / 26")
    if (result.Predicted_Cases < 0).any():
        st.warning("The locked model returned negative raw estimates for some areas. They are retained for consistency with the research; negative case counts are not physically meaningful.")
    st.caption("Alert = predicted cases strictly greater than the area's historical threshold for the target week-end month.")

    left, right = st.columns([1, 1])
    with left:
        st.subheader("Top 10 areas by forecast")
        top = result.nlargest(10, "Predicted_Cases").sort_values("Predicted_Cases")
        fig = go.Figure()
        fig.add_bar(x=top.Predicted_Cases, y=top.District, orientation="h",
                    marker_color=["#b75a1b" if v else "#087d82" for v in top.Alert],
                    name="Predicted cases")
        fig.add_scatter(x=top.Threshold, y=top.District, mode="markers", name="Threshold",
                        marker=dict(symbol="line-ns", color="#16354b", size=16, line=dict(width=2)))
        fig.update_layout(height=380, margin=dict(l=0,r=15,t=25,b=10),
                          legend=dict(orientation="h", y=1.12), xaxis_title="Cases")
        st.plotly_chart(
            fig,
            use_container_width=True,
            config={"displayModeBar": False}
        )
    with right:
        st.subheader("Area forecast")
        only = st.checkbox("Show alerts only", key="live_only_alerts")
        shown = result[result.Alert] if only else result
        table = shown.sort_values("Predicted_Cases", ascending=False).assign(
            Status=lambda t: t.Alert.map({True: "Above threshold", False: "At or below threshold"})
        )[["District", "Predicted_Cases", "Threshold", "Status"]]
        st.dataframe(table, hide_index=True, width="stretch", height=380,
                     column_config={"District": "RDHS area", "Predicted_Cases": st.column_config.NumberColumn("Predicted cases", format="%.1f"),
                                    "Threshold": st.column_config.NumberColumn("Threshold", format="%.1f")})
    d1, d2 = st.columns(2)
    d1.download_button("Download forecasts (CSV)", result.to_csv(index=False, date_format="%Y-%m-%d").encode(),
                       f"Dengue_Forecast_{target:%Y-%m-%d}.csv", mime="text/csv", key="live_output")
    d2.download_button("Save observation history (CSV)", data_bytes,
                       f"Recent_History_{origin:%Y-%m-%d}.csv", mime="text/csv", key="live_save_history")
    with st.expander("Model and threshold details"):
        st.write("Locked LightGBM · Set C · 61 features. The original fitted transformers and trained model are used without refitting.")
        st.write("Threshold: historical mean + 2 standard deviations, by RDHS and target reporting week-end month (2019–2023).")
        st.write("No future case counts are used or displayed. This is a research prototype; operational deployment and prospective validation remain necessary.")
