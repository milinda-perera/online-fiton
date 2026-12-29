"""Workers. usage: worker.py [digitize|preview] [--once]
digitize: drafts/imports each size's pattern, meshes and validates it (seconds).
preview:  simulates each checked size on sample bodies or one person (about a minute each, the likeliest size first; GPU if there is one, or set VFP_DEVICE).
Run ONE process of each kind: at start it re-queues jobs of its kind that a crashed worker left behind."""
import concurrent.futures as cf, json, os, pathlib, queue, shutil, signal, subprocess, sys, threading, time
from sqlalchemy import select, update
import db, fits
from db import Job, Person, Product, WearTest
from fits import BODIES
ROOT = pathlib.Path(__file__).resolve().parents[2]; P0 = ROOT / "phase0"; HERE = pathlib.Path(__file__).resolve().parent
TIMEOUT, MAX_RETRIES = 120, 3

def profile(fabric): return json.loads((ROOT / f"phase1/fabrics/{fabric}.json").read_text())
def is_stretch(fabric): return "max_stretch" in profile(fabric)
def cut_of(fabric, sleeve="short"): return "strappy" if sleeve == "straps" else "loose" if not is_stretch(fabric) else "relaxed" if profile(fabric).get("fit") == "relaxed" else "stretch"
def size_report(size, d, fabric="woven_nonstretch_v2", sleeve="short"):
    shutil.rmtree(d, ignore_errors=True); (d / "pattern").mkdir(parents=True); pf = d / "pattern/teagan_panels.json"
    if size.pattern_key: shutil.copy(db.STORAGE / size.pattern_key, pf)
    elif size.garment_m:                             # drafted from the garment's own measurements
        (d / "garment.json").write_text(json.dumps(size.garment_m))
        r = subprocess.run([str(P0 / ".venv/bin/python"), "-m", "vfp.tailor", str(d / "garment.json"), cut_of(fabric, sleeve), str(d)], cwd=P0, capture_output=True, text=True, timeout=TIMEOUT)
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

SIM_TIMEOUT = dict(cpu=5400)      # seconds; without a graphics card one no-stretch garment can take over 20 minutes
def device():
    if os.environ.get("VFP_DEVICE"): return os.environ["VFP_DEVICE"]
    try: return "cuda:0" if subprocess.run(["nvidia-smi"], capture_output=True, timeout=20).returncode == 0 else "cpu"
    except (OSError, subprocess.TimeoutExpired): return "cpu"
COPY = threading.Lock()
def fit_one(vdir, zid, body_m, body, fabric, dev):
    """Simulate one checked size on one test body; returns its fit report. Files stay in vdir/preview/<body>/size_<zid>."""
    out = vdir / "preview" / body; out.mkdir(parents=True, exist_ok=True); chart = out / f"chart_{zid}.json"; chart.write_text(json.dumps(dict(sizes={zid: body_m})))
    
    if body in BODIES: request, ready = BODIES[body], ROOT / (f"phase1/out_{body}/_body" if body in ("male", "female") else f"phase1/sample_bodies/{body}/_body")
    else:                                          # a person's files are in their own tenant, which for customers is not the shop's
        with db.Session() as s: person = db.STORAGE / s.get(Person, body).tenant_id / "people" / body
        request, ready = person / "request.json", person / "_body"
    with COPY:
        made = lambda d: (d / "cache_key").stat().st_mtime if (d / "cache_key").exists() else 0
        if ready.exists() and (made(ready) > made(out / "_body") or not (out / "_body").exists()): shutil.rmtree(out / "_body", ignore_errors=True); shutil.copytree(ready, out / "_body")      # already fitted, or rebuilt since; fit.py checks its cache key
    r = subprocess.run([str(P0 / ".venv/bin/python"), str(ROOT / "phase1/fit.py"), str(request), "--size", zid, "--chart", str(chart), "--patterns", str(vdir), "--out", str(out),
                        "--fabric", str(ROOT / f"phase1/fabrics/{fabric}.json"), "--device", dev], capture_output=True, text=True, timeout=SIM_TIMEOUT.get(dev, 1500), env=dict(os.environ, VFP_DIE_WITH_PARENT="1"))
    if r.returncode: raise RuntimeError("simulation crashed: " + (r.stdout + r.stderr)[-600:])
    return json.loads((out / f"size_{zid}" / "fit_report.json").read_text())
def part_done(d, since, two):
    """How far one simulation is, 0 to 1. Files older than `since` belong to an earlier run."""
    def read(n):
        try: f = d / n; return float(f.read_text()) if f.stat().st_mtime >= since else 0.0
        except (OSError, ValueError): return 0.0
    sim = read("sim.progress"); return .1 + .8 * ((read("fit.progress") + sim) / 2 if two else sim)      # the rest: getting body and cloth ready, and making the 3D file
def reason(r):
    if r["status"] == "failed": return str(r["simulation"].get("failure") or "simulation failed")
    return (r.get("impossible_reason") or "; ".join(f"{t['where'].split(' (')[0]} too small by {t['short_by_cm']} cm" for t in r.get("too_small", [])))[:600]

def run_preview(jid):
    with db.Session() as s:
        j = s.get(Job, jid); p = s.get(Product, j.product_id); ver, pid, tid, fabric, person, sleeve = j.version, p.id, p.tenant_id, p.fabric, j.person_id, p.sleeve; only = [z for z in p.sizes if j.size_id in (None, z.id)]; sizes = [(z.id, z.body_m) for z in only]
        if not only: j.status, j.error_code, j.finished_at = "failed", "superseded_by_edit", db.now(); s.commit(); return      # the chosen size was removed
        saved = fits.usable(p); order = {b: [z.id for z in db.nearest_first(only, fits.body_inputs(s, b)["m"], cut_of(fabric, sleeve)) if (z.id, b) not in saved] for b in ([person] if person else ["male", "female"])}      # the most likely size is shown first; saved fits are not made again
        keys = {(z, b): fits.input_key(p, next(x for x in only if x.id == z), b) for b, zs in order.items() for z in zs}
    vdir, dev, total, done, errs, stop = db.STORAGE / tid / pid / f"v{ver}", device(), len(keys), 0, [], threading.Event(); bodies = [person] if person else ["male", "female"]; person = None if person in BODIES else person
    active, two = {}, "fit_stage" in profile(fabric).get("solver_params", {}).get("style3d", {})
    def one_body(body):                       # two bodies run side by side; for one body the likeliest size runs alone, so it is ready soonest, and then the others in pairs
        if not order[body]: return
        first, *rest = order[body]; one_size(body, first)
        with cf.ThreadPoolExecutor(2 if len(bodies) == 1 and dev != "cpu" else 1) as pair: list(pair.map(lambda z: one_size(body, z), rest))
    def one_size(body, zid):
        if stop.is_set(): return
        active[body, zid] = time.time()
        try: r = fit_one(vdir, zid, dict(sizes)[zid], body, fabric, dev); q.put((zid, body, r["status"], reason(r)))
        except Exception as e: q.put((zid, body, "failed", "")); errs.append(e); print("preview", jid, body, zid, e, file=sys.stderr, flush=True)
    q, shown = queue.Queue(), 0
    def finish(status, code):
        with db.Session() as s:
            if j := s.get(Job, jid): j.status, j.error_code, j.stage, j.finished_at = status, code, "", db.now(); s.commit()
    with cf.ThreadPoolExecutor(len(bodies)) as ex:
        fs = [ex.submit(one_body, b) for b in bodies]
        while done < total:
            try: zid, body, st, why = q.get(timeout=1)
            except queue.Empty:
                if all(f.done() for f in fs) and q.empty(): break
                now = min(99, int(100 * (done + sum(part_done(vdir / "preview" / b / f"size_{z}", t, two) for (b, z), t in list(active.items()))) / total))
                if now > shown:
                    with db.Session() as s: s.execute(update(Job).where(Job.id == jid).values(progress=now)); s.commit()
                    shown = now
                continue
            done += 1; active.pop((body, zid), None); shown = max(shown, int(100 * done / total))
            with db.Session() as s:
                j, p = s.get(Job, jid), s.get(Product, pid)
                if j is None or p is None or (person and s.get(Person, person) is None): stop.set(); break
                z = next((z for z in p.sizes if z.id == zid), None); made = vdir / "preview" / body / f"size_{zid}"
                if z and fits.input_key(p, z, body) == keys[zid, body]: fits.save(s, z, body, keys[zid, body], st, why, made)      # also when only another size was edited meanwhile
                if p.construction_version != ver: s.commit(); stop.set(); break
                s.execute(update(WearTest).where(WearTest.size_id == zid, WearTest.version == ver, WearTest.person_id == body).values(simulated=st)); j.stage, j.progress = f"{done} of {total}", shown; s.commit()
            if st != "failed": shutil.rmtree(made, ignore_errors=True)      # the saved fit has all that is shown; working files of failures stay for a look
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

def stopped(kind): return db.STORAGE.parent / f"stopped-{kind}"
def recover(kind):      # jobs that were running when the worker ended start again; only crashes count towards MAX_RETRIES, not restarts of the site
    asked = stopped(kind).exists(); stopped(kind).unlink(missing_ok=True)
    with db.Session() as s:
        for j in s.scalars(select(Job).where(Job.status == "processing", Job.kind == kind)):
            j.progress = 0; j.retries += not asked; j.status = "queued" if j.retries < MAX_RETRIES else "failed"; j.error_code = None if j.status == "queued" else "worker_crashed"
        for x in s.scalars(select(Person).where(Person.status == "processing")) if kind == "digitize" else []: x.retries += 1; x.status = "queued" if x.retries < MAX_RETRIES else "failed"
        s.commit()
RUN = dict(digitize=run_digitize, preview=run_preview)
def free_mb(): return next(int(l.split()[1]) for l in open("/proc/meminfo") if l.startswith("MemAvailable")) / 1024
def side_by_side():      # without a graphics card every simulation uses one processor core, so several fit next to each other; each needs up to 1 GB
    n = max(1, min(4, (os.cpu_count() or 1) // 4)); busy = {}; print(f"no graphics card in use: up to {n} try-ons at a time, 10 to 30 minutes each", file=sys.stderr, flush=True)
    with cf.ThreadPoolExecutor(n) as ex:
        while True:
            busy = {j: f for j, f in busy.items() if not f.done()}; jid = None
            if len(busy) < n and (not busy or free_mb() > 1800):
                with db.Session() as s: jid = claim(s, "preview")
            if jid: busy[jid] = ex.submit(run_preview, jid); time.sleep(20 if len(busy) > 1 else 5)      # let it take its memory before the next one is considered
            else: time.sleep(0.5)
def main(kind="digitize", once=False):
    db.init(); recover(kind)
    if kind == "preview": fits.tidy()
    if not once:
        def end(*_): stopped(kind).touch(); os._exit(0)
        for x in (signal.SIGTERM, signal.SIGINT): signal.signal(x, end)
        if kind == "preview" and device() == "cpu": side_by_side()
    while True:
        with db.Session() as s: jid = claim(s, kind)
        if jid: RUN[kind](jid)
        elif kind == "digitize" and next_person(): continue
        elif once: return
        else: time.sleep(0.5)
if __name__ == "__main__": main("preview" if "preview" in sys.argv else "digitize", "--once" in sys.argv)
