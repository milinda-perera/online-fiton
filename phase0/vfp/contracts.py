"""Shared helpers for versioned asset metadata (project.md §6, §17 rule 9)."""
import hashlib, json, pathlib, datetime

SCHEMA_VERSION = "1.0"
COORD = {"units": "m", "up_axis": "Y", "forward_axis": "+Z", "handedness": "right", "origin": "feet-centre on y=0"}

def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()

def write_json(path, obj):
    pathlib.Path(path).parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(obj, f, indent=2, sort_keys=True)

def now():
    return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")
