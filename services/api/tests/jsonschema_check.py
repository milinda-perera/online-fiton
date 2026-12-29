import json, pathlib, subprocess
R = pathlib.Path(__file__).resolve().parents[3]
def valid(name, data):      # the pipeline's own environment has jsonschema
    r = subprocess.run([str(R / "phase0/.venv/bin/python"), "-c", "import json,sys,jsonschema; a=json.load(sys.stdin); jsonschema.validate(a[0], a[1])"], input=json.dumps([data, json.loads((R / f"contracts/json-schema/{name}.schema.json").read_text())]), text=True, capture_output=True); assert not r.returncode, r.stderr[-400:]; return True
