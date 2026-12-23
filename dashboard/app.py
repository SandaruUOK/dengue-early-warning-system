from html import escape
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from data_logic import (
    load_data,
    metrics,
    METHODS,
    PRED,
    ALERT,
    RDHS
)


# ============================================================
# PAGE CONFIGURATION
# ============================================================

st.set_page_config(
    page_title="Dengue Early Warning | Sri Lanka",
    page_icon="🦟",
    layout="wide"
)

NAVY = "#17324A"
TEAL = "#087F83"
ORANGE = "#C05C20"
SLATE = "#647A8D"

mode = st.sidebar.radio(
    "Dashboard mode",
    ["Generate forecast", "Historical evaluation"]
)

if mode == "Generate forecast":
    from live_page import render_forecast

    render_forecast()
    st.stop()

# ============================================================
# UI STYLING
# ============================================================

st.markdown("""
<style>

[data-testid="stAppViewContainer"] {
    background: #f3f6f8;
}

[data-testid="stHeader"] {
    background: rgba(243,246,248,.95);
}

.block-container {
    padding-top: 2rem;
    padding-bottom: 2rem;
    max-width: 1450px;
}

.hero {
    background: #17324a;
    border-radius: 16px;
    border-left: 6px solid #25b6ab;
    padding: 23px 27px;
    color: white;
    margin-bottom: 14px;
}

.hero h1 {
    font-size: 30px;
    color: white;
    letter-spacing: -.7px;
    margin: 0;
}

.hero p {
    color: #cde3eb;
    font-size: 14px;
    margin: 7px 0 0;
}

.kpi {
    background: white;
    border: 1px solid #dce6ea;
    border-radius: 12px;
    min-height: 96px;
    padding: 15px 17px;
}

.kpi-label {
    color: #526c7d;
    font-size: 13px;
    font-weight: 650;
}

.kpi-value {
    font-size: 31px;
    font-weight: 730;
    letter-spacing: -.6px;
    line-height: 1.25;
    margin: 8px 0;
}

[data-testid="stPlotlyChart"] {
    border: 1px solid #dce6ea;
    border-radius: 12px;
    background: white;
    overflow: hidden;
}

[data-testid="stDataFrame"] {
    border: 1px solid #dce6ea;
    border-radius: 10px;
}

</style>
""", unsafe_allow_html=True)


# ============================================================
# REUSABLE UI COMPONENTS
# ============================================================

def card(label, value, color=NAVY):

    st.markdown(
        f'<div class="kpi">'
        f'<div class="kpi-label">{escape(label)}</div>'
        f'<div class="kpi-value" style="color:{color}">'
        f'{escape(str(value))}</div>'
        f'</div>',
        unsafe_allow_html=True
    )


def chart(fig, height=350):

    fig.update_layout(
        height=height,
        template="plotly_white",
        paper_bgcolor="white",
        plot_bgcolor="white",
        font=dict(
            color=NAVY,
            size=12
        ),
        margin=dict(
            l=22,
            r=20,
            t=35,
            b=20
        ),
        legend=dict(
            orientation="h",
            y=1.12
        ),
        hoverlabel=dict(
            bgcolor="white"
        )
    )

    fig.update_yaxes(
        gridcolor="#e6eef2"
    )

    st.plotly_chart(fig)


# ============================================================
# LOAD AND VERIFY RESEARCH DATA
# ============================================================

@st.cache_data
def read():
    return load_data()


try:

    data, thresholds, history, ci = read()

except Exception as e:

    st.error(
        f"Unable to load verified research data: {e}"
    )

    st.stop()


# ============================================================
# SIDEBAR
# ============================================================

st.sidebar.title("Filters")

year = st.sidebar.selectbox(
    "Year",
    ["All periods", 2025, 2026]
)

area = st.sidebar.selectbox(
    "RDHS area",
    ["All RDHS areas", *RDHS]
)

scope = (
    data
    if year == "All periods"
    else data[data.Test_Year.eq(year)]
)

scope = (
    scope
    if area == "All RDHS areas"
    else scope[scope.District.eq(area)]
)

weeks = (
    scope[
        ["Target_Week_Start", "Target_Week_End"]
    ]
    .drop_duplicates()
    .sort_values(
        "Target_Week_Start",
        ascending=False
    )
)

labels = {
    r.Target_Week_Start:
    f"{r.Target_Week_Start:%d %b} – "
    f"{r.Target_Week_End:%d %b %Y}"
    for r in weeks.itertuples()
}

target = st.sidebar.selectbox(
    "Forecast week",
    weeks.Target_Week_Start.tolist(),
    format_func=labels.get
)

only_alerts = st.sidebar.checkbox(
    "Show predicted alerts only",
    value=False
)

st.sidebar.divider()

st.sidebar.caption(
    "Forecasting period: 2025 – May 2026"
)


# ============================================================
# HEADER
# ============================================================

st.markdown("""
<div class="hero">
    <h1>Dengue Early Warning Dashboard</h1>
    <p>4-Week Dengue Forecasts · Sri Lanka</p>
</div>
""", unsafe_allow_html=True)

st.caption(
    "Research prototype · Saved forecasts from "
    "January 2025 to May 2026. Not a live warning service."
)


# ============================================================
# SELECTED FORECAST
# ============================================================

view = scope[
    scope.Target_Week_Start.eq(target)
].copy()

period = (
    f"{target:%d %b %Y} – "
    f"{view.Target_Week_End.iloc[0]:%d %b %Y}"
)

st.markdown(
    f"**{area}** · **{period}**"
)

st.caption(
    f"Forecast origin: "
    f"{view.Week_Start.iloc[0]:%d %b %Y} · "
    f"{int(view.Horizon_Days.iloc[0])}-day horizon"
)


# ============================================================
# KPI CARDS
# ============================================================

a, b, c = st.columns(3)

with a:

    card(
        "Predicted dengue cases",
        f"{view[PRED].sum():,.1f}",
        TEAL
    )

with b:

    card(
        "Predicted alerts",
        f"{view[ALERT].sum()} / {len(view)}",
        ORANGE
    )

with c:

    card(
        "RDHS areas covered",
        f"{view.District.nunique()}",
        NAVY
    )


# ============================================================
# DASHBOARD TABS
# ============================================================

forecast_tab, performance_tab, history_tab = st.tabs(
    [
        "Forecasts",
        "Model evaluation",
        "Historical trends"
    ]
)


# ============================================================
# TAB 1: FORECASTS
# ============================================================

with forecast_tab:

    left, right = st.columns([1.35, 1])

        # --------------------------------------------------------
    # Weekly dengue forecast trend
    # --------------------------------------------------------

    with left:

        st.subheader("Weekly dengue forecasts")

        roll = scope.groupby(
            "Target_Week_Start",
            as_index=False
        )[PRED].sum()

        fig = go.Figure()

        fig.add_scatter(
            x=roll.Target_Week_Start,
            y=roll[PRED],
            name="Predicted cases",
            mode="lines+markers",
            line=dict(
                color=TEAL,
                width=2.5
            ),
            marker=dict(size=4)
        )

        if area != "All RDHS areas":

            fig.add_scatter(
                x=scope.Target_Week_Start,
                y=scope.Threshold,
                name="Alert threshold",
                mode="lines",
                line=dict(
                    color=ORANGE,
                    dash="dash"
                )
            )

        fig.add_vline(
            x=target.to_pydatetime().timestamp() * 1000,
            line_color=NAVY,
            line_dash="dot"
        )

        fig.update_yaxes(
            title="Predicted weekly cases",
            rangemode="tozero"
        )

        chart(fig, 360)

    # --------------------------------------------------------
    # Regional forecast comparison
    # --------------------------------------------------------

    with right:

        if area == "All RDHS areas":

            st.subheader("Top 10 areas by forecast")

        else:

            st.subheader("Forecast vs threshold")

        top = (
            view
            .sort_values(PRED, ascending=False)
            .head(10)
            .sort_values(PRED)
        )

        fig = go.Figure()

        fig.add_bar(
            y=top.District,
            x=top[PRED],
            orientation="h",
            name="Forecast",
            marker_color=[
                ORANGE if x else TEAL
                for x in top[ALERT]
            ]
        )

        fig.add_scatter(
            y=top.District,
            x=top.Threshold,
            mode="markers",
            name="Threshold",
            marker=dict(
                symbol="line-ns-open",
                color=NAVY,
                size=15,
                line=dict(width=2)
            )
        )

        fig.update_xaxes(
            title="Weekly cases",
            rangemode="tozero"
        )

        chart(fig, 360)


        # --------------------------------------------------------
    # Regional alert table
    # --------------------------------------------------------

    st.subheader("Regional alerts")

    st.caption(
        "An alert is generated when predicted cases "
        "exceed the historical threshold."
    )

    tab = view.sort_values(
        [ALERT, PRED],
        ascending=False
    ).copy()

    if only_alerts:

        tab = tab[
            tab[ALERT].eq(1)
        ]

    status_labels = {
        1: "Above threshold",
        0: "At or below threshold"
    }

    tab["Alert status"] = (
        tab[ALERT].map(status_labels)
    )

    visible = tab[
        [
            "District",
            PRED,
            "Threshold",
            "Alert status"
        ]
    ].rename(
        columns={
            "District": "RDHS area",
            PRED: "Predicted cases",
            "Threshold": "Alert threshold"
        }
    )

    if visible.empty:

        st.info(
            "No predicted alerts for the selected "
            "area and week."
        )

    else:

        def paint(value):

            if value == "Above threshold":

                return (
                    "color:#a44313;"
                    "background-color:#fff0e4;"
                    "font-weight:600"
                )

            return (
                "color:#087f83;"
                "background-color:#e4f5f2"
            )

        st.dataframe(
            visible.style
            .map(
                paint,
                subset=["Alert status"]
            )
            .format({
                "Predicted cases": "{:.2f}",
                "Alert threshold": "{:.2f}"
            }),
            hide_index=True,
            width="stretch"
        )


    # --------------------------------------------------------
    # Download forecast results
    # --------------------------------------------------------

    export_cols = [
        "Record_ID",
        "District",
        "Week_Start",
        "Target_Week_Start",
        "Target_Week_End",
        "Horizon_Days",
        PRED,
        "Threshold",
        ALERT,
        "Target_Month"
    ]

    st.download_button(
        "Download forecasts (CSV)",
        tab[export_cols].to_csv(
            index=False,
            date_format="%Y-%m-%d"
        ),
        file_name=f"dengue_forecast_{target:%Y-%m-%d}.csv",
        mime="text/csv"
    )

# ============================================================
# TAB 2: MODEL EVALUATION
# ============================================================

with performance_tab:

    st.subheader("Forecasting performance")

    st.caption(
        f"LightGBM – Set C · {area} · {year} · "
        f"{len(scope):,} records across all weeks "
        "in the selected period."
    )

    m = metrics(scope)

    l = m.iloc[0]

    a, b, c, d = st.columns(4)

    with a:

        card(
            "MAE",
            f"{l.MAE:.4f}"
        )

    with b:

        card(
            "RMSE",
            f"{l.RMSE:.4f}"
        )

    with c:

        card(
            "Alert precision",
            f"{l.Precision:.2%}"
            if pd.notna(l.Precision)
            else "N/A"
        )

    with d:

        card(
            "Alert recall",
            f"{l.Recall:.2%}"
            if pd.notna(l.Recall)
            else "N/A"
        )

        # --------------------------------------------------------
    # Actual vs Predicted comparison
    # --------------------------------------------------------

    st.subheader("Actual vs predicted cases")

    roll = scope.groupby(
        "Target_Week_Start",
        as_index=False
    )[[PRED, "Actual"]].sum()

    fig = go.Figure()

    fig.add_scatter(
        x=roll.Target_Week_Start,
        y=roll[PRED],
        name="Predicted cases",
        mode="lines",
        line=dict(
            color=TEAL,
            width=2.5
        )
    )

    fig.add_scatter(
        x=roll.Target_Week_Start,
        y=roll.Actual,
        name="Reported cases",
        mode="lines",
        line=dict(
            color=SLATE,
            width=2
        )
    )

    fig.update_yaxes(
        title="Weekly dengue cases",
        rangemode="tozero"
    )

    chart(fig, 350)

    st.caption(
        "Comparison using previously unseen historical test data."
    )

    evaluation_cols = [
        "Record_ID",
        "District",
        "Target_Week_Start",
        "Target_Week_End",
        PRED,
        "Actual",
        "Threshold",
        ALERT,
        "Actual_Alert"
    ]

    st.download_button(
        "Download prediction comparison (CSV)",
        scope[evaluation_cols].to_csv(
            index=False,
            date_format="%Y-%m-%d"
        ),
        file_name="prediction_comparison.csv",
        mime="text/csv"
    )
    # --------------------------------------------------------
    # Model comparison table
    # --------------------------------------------------------

    st.markdown("#### Model comparison")

    t = m.copy()

    t.Model = t.Model.map(METHODS)

    comparison = t[
        [
            "Model",
            "N",
            "MAE",
            "RMSE",
            "Bias",
            "Precision",
            "Recall",
            "F1_Score",
            "Accuracy"
        ]
    ].rename(
        columns={
            "N": "Records",
            "F1_Score": "F1-score"
        }
    )

    st.dataframe(
        comparison.style.format(
            {
                c: "{:.4f}"
                for c in [
                    "MAE",
                    "RMSE",
                    "Bias",
                    "Precision",
                    "Recall",
                    "F1-score",
                    "Accuracy"
                ]
            },
            na_rep="N/A"
        ),
        hide_index=True,
        width="stretch"
    )


    # --------------------------------------------------------
    # Error comparison and confusion matrix
    # --------------------------------------------------------

    left, right = st.columns(2)

    with left:

        st.markdown("#### Prediction errors")

        fig = go.Figure()

        for metric, color in [
            ("MAE", TEAL),
            ("RMSE", SLATE)
        ]:

            fig.add_bar(
                x=t.Model,
                y=t[metric],
                name=metric,
                marker_color=color
            )

        fig.update_layout(
            barmode="group"
        )

        fig.update_yaxes(
            title="Cases",
            rangemode="tozero"
        )

        chart(fig, 315)


    with right:

        st.markdown("#### Alert confusion matrix")

        matrix = [
            [int(l.TN), int(l.FP)],
            [int(l.FN), int(l.TP)]
        ]

        fig = go.Figure(
            go.Heatmap(
                z=matrix,
                x=["No alert", "Alert"],
                y=["Not exceeded", "Exceeded"],
                text=matrix,
                texttemplate="%{text}",
                colorscale=[
                    [0, "#eff6f7"],
                    [1, "#087f83"]
                ],
                showscale=False
            )
        )

        fig.update_xaxes(
            title="Predicted status"
        )

        fig.update_yaxes(
            title="Reported status",
            autorange="reversed"
        )

        chart(fig, 315)


    # --------------------------------------------------------
    # Statistical analysis
    # --------------------------------------------------------

    with st.expander("Statistical analysis"):

        st.caption(
            "Full test-period paired four-week block bootstrap "
            "with 2,000 repetitions. These results are not "
            "affected by the dashboard filters."
        )

        c4 = ci[
            ci.Block_Weeks.eq(4)
            & ci.Metric.isin(["MAE", "RMSE"])
        ][
            [
                "Baseline",
                "Metric",
                "Improvement",
                "CI_Lower",
                "CI_Upper"
            ]
        ].rename(
            columns={
                "CI_Lower": "Lower CI",
                "CI_Upper": "Upper CI"
            }
        )

        c4["Baseline"] = c4["Baseline"].replace(
            {"Mean3": "Three-week mean"}
        )

        st.dataframe(
            c4.style.format({
                "Improvement": "{:.4f}",
                "Lower CI": "{:.4f}",
                "Upper CI": "{:.4f}"
            }),
            hide_index=True,
            width="stretch"
        )

        st.markdown(
            "Positive improvement values indicate lower "
            "LightGBM forecasting errors."
        )

        st.info(
            "LightGBM achieved lower overall forecasting errors, "
            "but statistically significant improvements over "
            "the baseline methods were not established."
        )

        st.caption(
            "All MAE and RMSE improvement confidence intervals "
            "included zero across the 4, 8 and 12-week block "
            "lengths. LightGBM alert precision was lower "
            "than both baselines."
        )


    # --------------------------------------------------------
    # Download evaluation results
    # --------------------------------------------------------

    st.download_button(
        "Download model evaluation (CSV)",
        m.to_csv(index=False),
        file_name="model_evaluation.csv",
        mime="text/csv"
    )


# ============================================================
# TAB 3: HISTORICAL TRENDS
# ============================================================

with history_tab:

    st.subheader("Historical dengue cases")

    hh = (
        history
        if area == "All RDHS areas"
        else history[
            history.District.eq(area)
        ]
    )

    roll = hh.groupby(
        "Week_End",
        as_index=False
    ).Observed_Cases.sum()

    fig = go.Figure(
        go.Scatter(
            x=roll.Week_End,
            y=roll.Observed_Cases,
            mode="lines",
            name="Reported cases",
            line=dict(
                color=TEAL,
                width=1.7
            )
        )
    )

    fig.update_yaxes(
        title="Weekly cases",
        rangemode="tozero"
    )

    chart(fig, 320)

    st.caption(
        "April 2016 – December 2024"
    )


    # --------------------------------------------------------
    # Historical thresholds
    # --------------------------------------------------------

    st.subheader("Regional alert thresholds")

    ref = (
        thresholds
        if area == "All RDHS areas"
        else thresholds[
            thresholds.District.eq(area)
        ]
    )

    month = int(
        view.Target_Month.iloc[0]
    )

    month_name = pd.Timestamp(
        2025,
        month,
        1
    ).strftime("%B")

    if area == "All RDHS areas":

        show = ref[
            ref.Target_Month.eq(month)
        ]

        st.caption(
            f"Historical thresholds for {month_name}"
        )

    else:

        show = ref

        st.caption(
            f"Monthly thresholds for {area}"
        )

    threshold_display = show[
        [
            "District",
            "Target_Month",
            "Historical_Mean",
            "Historical_SD",
            "Threshold"
        ]
    ].copy()

    threshold_display["Target_Month"] = (
        threshold_display["Target_Month"]
        .map(
            lambda x: pd.Timestamp(
                2025,
                int(x),
                1
            ).strftime("%B")
        )
    )

    threshold_display = threshold_display.rename(
        columns={
            "District": "RDHS area",
            "Target_Month": "Month",
            "Historical_Mean": "Historical mean",
            "Historical_SD": "Standard deviation"
        }
    )

    st.dataframe(
        threshold_display.style.format({
            "Historical mean": "{:.2f}",
            "Standard deviation": "{:.2f}",
            "Threshold": "{:.2f}"
        }),
        hide_index=True,
        width="stretch"
    )


    # --------------------------------------------------------
    # Threshold methodology
    # --------------------------------------------------------

    with st.expander("About the model and alert methodology"):

        st.markdown("""
        **Forecasting model:** LightGBM – Feature Set C

        **Model inputs:** 61 features

        **Forecast horizon:** Four reporting weeks ahead

        **Threshold reference period:** 2019–2023

        **Historical reference records:** 6,786

        **Regional monthly thresholds:** 312

        Thresholds were calculated separately for each
        RDHS area and calendar month. The month was
        determined using the reporting week-ending date.
        """)

        st.latex(
            r"T_{d,m} = \\mu_{d,m} + 2\\sigma_{d,m}"
        )

        st.markdown("""
        A potential outbreak alert is generated when
        the predicted dengue case count is strictly
        greater than the corresponding threshold.

        All thresholds were locked before accessing
        the protected test outcomes.

        The dashboard displays saved research forecasts.
        It does not retrain the model or generate live
        predictions.

        Threshold exceedances represent potential alerts,
        rather than officially confirmed outbreaks.
        """)


    # --------------------------------------------------------
    # Download locked thresholds
    # --------------------------------------------------------

    threshold_file = (
        Path(__file__).resolve().parent
        / "data"
        / "Outbreak_Thresholds_LOCKED.csv"
    )

    st.download_button(
        "Download thresholds (CSV)",
        threshold_file.read_bytes(),
        file_name="Outbreak_Thresholds_LOCKED.csv",
        mime="text/csv"
    )