import streamlit as st
from live_page import render_forecast

st.set_page_config(page_title="Dengue Early Warning | Forecast", layout="wide")
st.markdown("""
<style>
[data-testid="stAppViewContainer"]{background:#f3f6f8}
.block-container{padding-top:2rem;max-width:1450px}
[data-testid="stMetric"]{background:white;border:1px solid #dce6ea;border-radius:12px;padding:14px 18px}
[data-testid="stPlotlyChart"],[data-testid="stDataFrame"]{background:white;border:1px solid #dce6ea;border-radius:12px;overflow:hidden}
</style>
""",unsafe_allow_html=True)
render_forecast()
