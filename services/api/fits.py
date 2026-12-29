"""Saved fits: the finished result of one size on one body, kept so that it is never simulated twice.
A row in `saved_fits` holds the verdict and report; the 3D files are in data/saved_fits/<fit id>/ (not in git).
`input_key` is a checksum of everything that decides the result. When the garment or the body changes the key no longer matches: the fit is deleted, and made again when someone asks for it."""
import functools, hashlib, json, pathlib, re, shutil
from sqlalchemy import select
from sqlalchemy.orm import object_session
import db
from db import FitPreview, Person, Product, SavedFit, Size

ROOT = pathlib.Path(__file__).resolve().parents[2]
SIM_VERSION = 1      # raise this when a change in phase0/ or phase1/ makes earlier results wrong: every saved fit is then deleted at the next start
SOFT_VERSION = 1     # the same for phase0/vfp/soft.py: only close-fitting garments on women, the ones it shapes (same rule as in phase1/fit.py)
FILES = ("fitted/fit_phase0.glb", "body/body_fitted.glb")      # what the 3D viewer shows
BODIES = {k: ROOT / "phase1/sizes" / dict(male="my_request.json", female="female_request.json").get(k, f"sample_{k}.json") for k in db.SAMPLES}

@functools.lru_cache(maxsize=64)
def _json(path, mtime): return json.loads(path.read_text())
def read(path): return _json(path, path.stat().st_mtime_ns)
def body_inputs(s, body):
    """Shape and measurements of a sample body or a person; None if the person is gone."""
    if body in BODIES: r = read(BODIES[body]); return dict(gender=r.get("gender", 0.0), m=r["measurements_m"])
    x = s.get(Person, body); return x and dict(gender=1.0 if x.build == "female" else 0.0, m=x.body_m)
def input_key(p, z, body):
    b = body_inputs(object_session(p), body)
    if b is None: return None
    fabric = read(ROOT / f"phase1/fabrics/{p.fabric}.json"); soft = [SOFT_VERSION] if "max_stretch" in fabric and fabric.get("fit") != "relaxed" and b["gender"] > .5 else []
    garment = dict(pattern=z.pattern_sha256) if z.pattern_key else dict(garment_m=z.garment_m) if z.garment_m else {}
    return hashlib.sha256(json.dumps([SIM_VERSION, garment, z.body_m, p.sleeve, fabric, b, *soft], sort_keys=True).encode()).hexdigest()
def current(p, body=None):
    """The saved fits of a product that still belong to its present sizes, fabric and bodies."""
    return [f for z in p.sizes for f in z.fits if body in (None, f.body) and f.input_key == input_key(p, z, f.body)]
def usable(p): return {(f.size_id, f.body) for f in current(p) if f.status != "failed"}      # a failed simulation may be tried again
def drop_stale(p):
    """Delete what no longer matches. Call it after changing a garment, before the commit."""
    for z in p.sizes:
        for f in [f for f in z.fits if f.input_key != input_key(p, z, f.body)]: z.fits.remove(f)
def path(f, name): return db.SAVED / f.id / name
def save(s, z, body, key, status, reason, src):
    """Keep the result found in the folder `src` in place of an earlier one. The caller commits."""
    for old in [f for f in z.fits if f.body == body]: z.fits.remove(old)
    s.flush(); f = SavedFit(id=db.uid(), size_id=z.id, body=body, input_key=key, status=status, reason=reason); r = src / "fit_report.json"
    if r.is_file(): f.report = {k: v for k, v in json.loads(r.read_text()).items() if k != "artifacts"}      # without the paths on this computer
    for n in FILES:
        if (src / n).is_file(): path(f, n).parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(src / n, path(f, n))
    z.fits.append(f)
def tidy():
    """At the start of the try-on worker: take over results from before this table existed, drop what is out of date, remove folders that a crash left behind."""
    with db.Session() as s:
        for o in s.scalars(select(FitPreview)).all():
            p, z = s.get(Product, o.product_id), s.get(Size, o.size_id)
            if o.version == p.construction_version and (key := input_key(p, z, o.body)) and not any(f.body == o.body for f in z.fits):
                save(s, z, o.body, key, o.status, o.reason, db.STORAGE / p.tenant_id / p.id / f"v{o.version}" / "preview" / o.body / f"size_{z.id}")
            s.delete(o)
        s.commit()
        for p in s.scalars(select(Product)): drop_stale(p)
        s.commit(); ids = set(s.scalars(select(SavedFit.id)))
    if ids and db.SAVED.exists():      # an empty table may also mean that another database is in use: then nothing is removed
        for d in db.SAVED.iterdir():
            if re.fullmatch("[0-9a-f]{32}", d.name) and d.name not in ids: shutil.rmtree(d, ignore_errors=True)
