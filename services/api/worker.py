"""Workers. usage: worker.py [digitize|preview] [--once]
digitize: drafts/imports each size's pattern, meshes and validates it (seconds).
preview:  simulates each checked size on sample bodies or one person (about a minute each, the likeliest size first; GPU if there is one, or set VFP_DEVICE).
Run ONE process of each kind: at start it re-queues jobs of its kind that a crashed worker left behind."""
import concurrent.futures as cf, json, os, pathlib, queue, shutil, subprocess, sys, threading, time
from sqlalchemy import select, update
import db
from db import FitPreview, Job, Person, Product, WearTest
ROOT = pathlib.Path(__file__).resolve().parents[2]; P0 = ROOT / "phase0"; HERE = pathlib.Path(__file__).resolve().parent
TIMEOUT, MAX_RETRIES = 120, 3

def is_stretch(fabric): return "max_stretch" in json.loads((ROOT / f"phase1/fabrics/{fabric}.json").read_text())
def size_report(size, d, fabric="woven_nonstretch_v2", sleeve="short"):
    shutil.rmtree(d, ignore_errors=True); (d / "pattern").mkdir(parents=True); pf = d / "pattern/teagan_panels.json"
    if size.pattern_key: shutil.copy(db.STORAGE / size.pattern_key, pf)
    elif size.garment_m:                             # drafted from the garment's own measurements
        (d / "garment.json").write_text(json.dumps(size.garment_m))
        r = subprocess.run([str(P0 / ".venv/bin/python"), "-m", "vfp.tailor", str(d / "garment.json"), "stretch" if is_stretch(fabric) else "loose", str(d)], cwd=P0, capture_output=True, text=True, timeout=TIMEOUT)
        if r.returncode == 3: return dict(ok=False, errors=[r.stderr.strip()])      # cannot be sewn; says why
        if r.returncode: raise RuntimeError("pattern drafting failed: " + r.stderr[-400:])
    elif size.body_m and is_stretch(fabric):          # sizes made before garment measurements existed: drafted for a body
        (d / "body.json").write_text(json.dumps(size.body_m))
        r = subprocess.run([str(P0 / ".venv/bin/python"), "-m", "vfp.fitted", str(d / "body.json"), sleeve, str(d)], cwd=P0, capture_output=True, text=True, timeout=TIMEOUT)
        if r.returncode: raise RuntimeError("pattern drafting failed: " + r.stderr[-400:])
    elif size.body_m:
        (d / "none.json").write_text('{"measurements": {}}')
        r = subprocess.run(["node", "draft_tshirt.mjs", str(d / "none.json")], cwd=P0 / "s4_pattern", env=dict(os.environ, VFP_ARTIFACTS=str(d), VFP_SIZE_JSON=json.dumps(size.body_m)), capture_output=True, text=True, timeout=TIMEOUT)
        if r.returncode: raise RuntimeError("pattern drafting failed: " + r.stderr[-400:])
    else: return dict(ok=False, errors=["no measurements or pattern"])
    r = subprocess.run([str(P0 / ".venv/bin/python"), str(HERE / "garment_check.py"), str(pf), str(d)], capture_output=True, text=True, timeout=TIMEOUT)
    if r.returncode: raise RuntimeError("garment check crashed: " + r.stderr[-400:])
    return json.loads((d / "report.json").read_text())

def claim(s, kind):
    j = s.scalar(select(Job).where(Job.status == "queued", Job.kind == kind).order_by(Job.created_at))
    if j and s.execute(update(Job).where(Job.id == j.id, Job.status == "queued").values(status="processing")).rowcount == 1: s.commit(); return j.id
    s.rollback()

def run_digitize(jid):
    with db.Session() as s:
        j = s.get(Job, jid); p = s.get(Product, j.product_id); ver = j.version; res = {}
        try:
            for z in list(p.sizes):
                j.stage = f"size {z.label}"; s.commit(); res[z.id] = size_report(z, db.STORAGE / p.tenant_id / p.id / f"v{ver}" / z.id, p.fabric, p.sleeve)
            s.expire_all(); j = s.get(Job, jid)
            if j is None: return                                    # product deleted meanwhile
            p = s.get(Product, j.product_id)
            if p.construction_version != ver: j.status, j.error_code = "failed", "superseded_by_edit"
            else:
                for z in p.sizes: z.report, z.validated_version = res[z.id], ver
                bad = [r for r in res.values() if not r["ok"]]; j.status, j.error_code = ("needs_review", "invalid_garment") if bad else ("completed", None)
            j.stage = ""
        except Exception as e:
            print("job", jid, "failed:", e, file=sys.stderr, flush=True); s.rollback(); j = s.get(Job, jid)
            if j is None: return
            j.status, j.error_code, j.stage = "failed", "timed_out" if isinstance(e, subprocess.TimeoutExpired) else "worker_error", ""
        j.finished_at = db.now(); s.commit()

BODIES = {k: ROOT / "phase1/sizes" / dict(male="my_request.json", female="female_request.json").get(k, f"sample_{k}.json") for k in db.SAMPLES}; SIM_TIMEOUT = 1500
def device():
    if os.environ.get("VFP_DEVICE"): return os.environ["VFP_DEVICE"]
    try: return "cuda:0" if subprocess.run(["nvidia-smi"], capture_output=True, timeout=20).returncode == 0 else "cpu"
    except (OSError, subprocess.TimeoutExpired): return "cpu"
def body_measurements(s, body): return json.loads(BODIES[body].read_text())["measurements_m"] if body in BODIES else s.get(Person, body).body_m
def fit_one(vdir, zid, body_m, body, fabric, dev):
    """Simulate one checked size on one test body; returns its fit report. Files stay in vdir/preview/<body>/size_<zid>."""
    out = vdir / "preview" / body; out.mkdir(parents=True, exist_ok=True); chart = out / f"chart_{zid}.json"; chart.write_text(json.dumps(dict(sizes={zid: body_m})))
    
    if body in BODIES: request, ready = BODIES[body], ROOT / (f"phase1/out_{body}/_body" if body in ("male", "female") else f"phase1/sample_bodies/{body}/_body")
    else:                                          # a person's files are in their own tenant, which for customers is not the shop's
        with db.Session() as s: person = db.STORAGE / s.get(Person, body).tenant_id / "people" / body
        request, ready = person / "request.json", person / "_body"
    if not (out / "_body").exists() and ready.exists(): shutil.copytree(ready, out / "_body")      # already fitted; fit.py checks its cache key
    r = subprocess.run([str(P0 / ".venv/bin/python"), str(ROOT / "phase1/fit.py"), str(request), "--size", zid, "--chart", str(chart), "--patterns", str(vdir), "--out", str(out),
                        "--fabric", str(ROOT / f"phase1/fabrics/{fabric}.json"), "--device", dev], capture_output=True, text=True, timeout=SIM_TIMEOUT)
    if r.returncode: raise RuntimeError("simulation crashed: " + (r.stdout + r.stderr)[-600:])
    return json.loads((out / f"size_{zid}" / "fit_report.json").read_text())
def reason(r):
    if r["status"] == "failed": return str(r["simulation"].get("failure") or "simulation failed")
    return (r.get("impossible_reason") or "; ".join(f"{t['where'].split(' (')[0]} too small by {t['short_by_cm']} cm" for t in r.get("too_small", [])))[:600]

def run_preview(jid):
    with db.Session() as s:
        j = s.get(Job, jid); p = s.get(Product, j.product_id); ver, pid, tid, fabric, person = j.version, p.id, p.tenant_id, p.fabric, j.person_id; only = [z for z in p.sizes if j.size_id in (None, z.id)]; sizes = [(z.id, z.body_m) for z in only]
        if not only: j.status, j.error_code, j.finished_at = "failed", "superseded_by_edit", db.now(); s.commit(); return      # the chosen size was removed
        order = {b: [z.id for z in db.nearest_first(only, body_measurements(s, b), is_stretch(fabric))] for b in ([person] if person else ["male", "female"])}      # the most likely size is shown first
    vdir, dev, total, done, errs, stop = db.STORAGE / tid / pid / f"v{ver}", device(), (1 if person else 2) * len(sizes), 0, [], threading.Event(); bodies = [person] if person else ["male", "female"]; person = None if person in BODIES else person
    def one_body(body):                       # two bodies run side by side; for one body the likeliest size runs alone, so it is ready soonest, and then the others in pairs
        first, *rest = order[body]; one_size(body, first)
        with cf.ThreadPoolExecutor(2 if len(bodies) == 1 and dev != "cpu" else 1) as pair: list(pair.map(lambda z: one_size(body, z), rest))
    def one_size(body, zid):
        if stop.is_set(): return
        try: r = fit_one(vdir, zid, dict(sizes)[zid], body, fabric, dev); q.put((zid, body, r["status"], reason(r)))
        except Exception as e: q.put((zid, body, "failed", "")); errs.append(e); print("preview", jid, body, zid, e, file=sys.stderr, flush=True)
    q = queue.Queue()
    def finish(status, code):
        with db.Session() as s:
            if j := s.get(Job, jid): j.status, j.error_code, j.stage, j.finished_at = status, code, "", db.now(); s.commit()
    with cf.ThreadPoolExecutor(len(bodies)) as ex:
        fs = [ex.submit(one_body, b) for b in bodies]
        while done < total:
            try: zid, body, st, why = q.get(timeout=1)
            except queue.Empty:
                if all(f.done() for f in fs) and q.empty(): break
                continue
            done += 1
            with db.Session() as s:
                j, p = s.get(Job, jid), s.get(Product, pid)
                if j is None or p is None or p.construction_version != ver or (person and s.get(Person, person) is None): stop.set(); break
                for old in s.scalars(select(FitPreview).where(FitPreview.size_id == zid, FitPreview.version == ver, FitPreview.body == body)): s.delete(old)
                s.flush(); s.add(FitPreview(tenant_id=tid, product_id=pid, size_id=zid, version=ver, body=body, status=st, reason=why))
                s.execute(update(WearTest).where(WearTest.size_id == zid, WearTest.version == ver, WearTest.person_id == body).values(simulated=st)); j.stage = f"{done} of {total}"; s.commit()
    if stop.is_set(): finish("failed", "superseded_by_edit")
    elif errs: finish("failed", "timed_out" if any(isinstance(e, subprocess.TimeoutExpired) for e in errs) else "worker_error")
    else: finish("completed", None)
    with db.Session() as s:
        if s.get(Product, pid) is None: shutil.rmtree(db.STORAGE / tid / pid, ignore_errors=True)     # deleted while simulating
        elif person and s.get(Person, person) is None: shutil.rmtree(vdir / "preview" / person, ignore_errors=True)

def make_body(d, dev="cpu"):
    """Create the 3D body for d/request.json in d/_body; returns its meta data."""
    r = subprocess.run([str(P0 / ".venv/bin/python"), str(ROOT / "phase1/fit.py"), str(d / "request.json"), "--body-only", "--out", str(d)], capture_output=True, text=True, timeout=400)
    if r.returncode: raise RuntimeError("body creation failed: " + (r.stdout + r.stderr)[-600:])
    return json.loads((d / "_body/body/body_fitted.meta.json").read_text())
def next_person():
    """Make one waiting body, if any."""
    with db.Session() as s:
        x = s.scalar(select(Person).where(Person.status == "queued").order_by(Person.created_at))
        if not x: return False
        x.status = "processing"; s.commit(); xid, tid, req = x.id, x.tenant_id, dict(schema_version="1.0", gender=1.0 if x.build == "female" else 0.0, measurements_m=x.body_m)
    d = db.STORAGE / tid / "people" / xid; d.mkdir(parents=True, exist_ok=True); (d / "request.json").write_text(json.dumps(req)); rep = None
    try: m = make_body(d); rep = dict(max_error_cm=round(m["fit_quality"]["max_abs_error_m"] * 100, 1), measured_cm={k: round(v["value"] * 100, 1) for k, v in m["measurements"].items()})
    except Exception as e: print("body", xid, e, file=sys.stderr, flush=True)
    with db.Session() as s:
        if x := s.get(Person, xid): x.status, x.report = ("ready" if rep else "failed"), rep; s.commit()
        else: shutil.rmtree(d, ignore_errors=True)          # deleted while it was being made
    return True

def recover(kind):
    with db.Session() as s:
        for j in s.scalars(select(Job).where(Job.status == "processing", Job.kind == kind)):
            j.retries += 1; j.status = "queued" if j.retries < MAX_RETRIES else "failed"; j.error_code = None if j.status == "queued" else "worker_crashed"
        for x in s.scalars(select(Person).where(Person.status == "processing")) if kind == "digitize" else []: x.retries += 1; x.status = "queued" if x.retries < MAX_RETRIES else "failed"
        s.commit()
RUN = dict(digitize=run_digitize, preview=run_preview)
def main(kind="digitize", once=False):
    db.init(); recover(kind)
    while True:
        with db.Session() as s: jid = claim(s, kind)
        if jid: RUN[kind](jid)
        elif kind == "digitize" and next_person(): continue
        elif once: return
        else: time.sleep(0.5)
if __name__ == "__main__": main("preview" if "preview" in sys.argv else "digitize", "--once" in sys.argv)
