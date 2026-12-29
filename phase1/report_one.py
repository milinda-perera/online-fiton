"""Run inside phase0/.venv: compute metrics for one size dir. usage: VFP_ARTIFACTS=dir report_one.py"""
import os, sys, json, pathlib
root = pathlib.Path(__file__).resolve().parents[1] / "phase0"
sys.path.insert(0, str(root / "s7_sim")); sys.path.insert(0, str(root))
import metrics
out, _ = metrics.metrics(os.environ.get("VFP_SIM", "sim"))
json.dump(out, open(pathlib.Path(os.environ["VFP_ARTIFACTS"]) / "metrics.json", "w"), indent=1)
