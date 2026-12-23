"""Smoke test for both integrated modes. Requires dashboard dependencies."""
from pathlib import Path
import sys
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=40).run()
assert not at.exception, list(at.exception)
at.radio[1].set_value("Historical replay example").run()
assert not at.exception
at.checkbox[0].check().run()
at.button[0].click().run()
assert not at.exception, list(at.exception)
assert any(m.label == "Predicted cases" and m.value == "788.3" for m in at.metric)
at.radio[0].set_value("Historical evaluation").run()
assert not at.exception, list(at.exception)
assert len(at.get("plotly_chart")) >= 5
at.selectbox[0].select(2025).run()
assert not at.exception
at.selectbox[1].select("Colombo").run()
assert not at.exception
at.checkbox[0].check().run()
assert not at.exception
at.selectbox[0].select(2026).run()
assert not at.exception
print("Both dashboard modes: PASS")
