"""
CaliPerf Pro - Point d'entrée principal (alias vers caliperf.py).
Permet le lancement via `streamlit run app.py` ou `AppTest.from_file("app.py")`.
"""
import os
import sys

_ROOT = os.path.dirname(os.path.abspath(__file__))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

_caliperf_entry = os.path.join(_ROOT, "caliperf.py")
with open(_caliperf_entry, "r", encoding="utf-8") as _f:
    exec(compile(_f.read(), _caliperf_entry, "exec"), globals())
