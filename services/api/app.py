"""Phase 2 API: shops, products, sizes, pattern import, colour/print variants, asset validation, publishing.
Handlers only read/write rows and small files; drafting and validation run in worker.py."""
import csv, datetime, hashlib, hmac, io, json, pathlib, re, secrets, shutil, time
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from fastapi import Cookie, Depends, FastAPI, File, Header, HTTPException, Request, Response, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from PIL import Image
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import object_session
import db
from advice import advise, room
from db import FitPreview, Job, Login, Person, Product, Shop, Size, User, Variant, WearTest

ROOT = pathlib.Path(__file__).resolve().parents[2]
FABRICS = {p.stem: p for p in (ROOT / "phase1/fabrics").glob("*.json")}; DEFAULT_FABRIC = "woven_nonstretch_v2"
MAX_PATTERN, MAX_PRINT, MAX_PIXELS = 2_000_000, 10_000_000, 40_000_000
sha = lambda b: hashlib.sha256(b).hexdigest()

@asynccontextmanager
async def lifespan(_): db.init(); yield
app = FastAPI(title="Virtual fitting: garment management", version="0.2.0", lifespan=lifespan)

def session():
    with db.Session() as s: yield s
S = Annotated[db.sessionmaker, Depends(session)]
def current_user(s: S, vfp_login: Annotated[str, Cookie()] = ""):
    l = s.get(Login, sha(vfp_login.encode())) if vfp_login else None
    if not l or l.expires_at < db.now(): raise HTTPException(401, "please log in")
    return s.get(User, l.user_id)
LoggedIn = Annotated[User, Depends(current_user)]
def current_shop(s: S, x_shop_key: Annotated[str, Header()] = "", vfp_login: Annotated[str, Cookie()] = ""):
    if not x_shop_key and vfp_login:
        u = current_user(s, vfp_login)
        if u.role != "creator": raise HTTPException(403, "this is for creators; you are logged in as a customer")
        return s.get(Shop, u.tenant_id)
    shop = s.scalar(select(Shop).where(Shop.key_hash == sha(x_shop_key.encode())))
    if not shop: raise HTTPException(401, "missing or wrong X-Shop-Key")
    return shop
Me = Annotated[Shop, Depends(current_shop)]
def own(s, shop, pid):       # every lookup is tenant-scoped; another shop's product is indistinguishable from a missing one
    p = s.scalar(select(Product).where(Product.id == pid, Product.tenant_id == shop.id))
    if not p: raise HTTPException(404, "product not found")
    return p
def child(items, cid, what):
    x = next((i for i in items if i.id == cid), None)
    if not x: raise HTTPException(404, f"{what} not found")
    return x
def visible(shop): return {**{k: n for k, (n, _) in db.SAMPLES.items()}, **{x.id: x.name for x in shop.people}}      # bodies a shop may see: the samples and its own people, never a customer's
def commit(s, what):
    try: s.commit()
    except IntegrityError: s.rollback(); raise HTTPException(409, f"{what} already exists")
def construction_changed(p): p.construction_version += 1; p.status = "draft"    # old validation no longer applies

class In(BaseModel): model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
class ShopIn(In): name: str = Field(min_length=1, max_length=120)
class ProductIn(In):
    title: str = Field(min_length=1, max_length=160); description: str = Field("", max_length=4000)
    category: str = Field("t_shirt", pattern="^t_shirt$")
    price_cents: int = Field(0, ge=0, le=100_000_000); currency: str = Field("USD", pattern="^[A-Z]{3}$"); fabric: str = DEFAULT_FABRIC; sleeve: str = Field("short", pattern="^(short|long)$")
class ProductPatch(In):
    title: str | None = Field(None, min_length=1, max_length=160); description: str | None = Field(None, max_length=4000)
    price_cents: int | None = Field(None, ge=0, le=100_000_000); currency: str | None = Field(None, pattern="^[A-Z]{3}$"); fabric: str | None = None; sleeve: str | None = Field(None, pattern="^(short|long)$")
class BodyCm(In):            # user-facing centimetres, converted to metres here at the boundary
    stature: float = Field(ge=120, le=230); chest_circumference: float = Field(ge=60, le=160)
    waist_circumference: float = Field(ge=50, le=160); hip_circumference: float = Field(ge=60, le=170)
class PersonCm(BodyCm):
    underbust_circumference: float | None = Field(None, ge=50, le=150); shoulder_width: float | None = Field(None, ge=28, le=65); upper_arm_circumference: float | None = Field(None, ge=18, le=60)
    neck_circumference: float | None = Field(None, ge=24, le=60); back_length: float | None = Field(None, ge=28, le=60); arm_length: float | None = Field(None, ge=40, le=80); wrist_circumference: float | None = Field(None, ge=11, le=26)
    inseam: float | None = Field(None, ge=50, le=110); thigh_circumference: float | None = Field(None, ge=35, le=100); calf_circumference: float | None = Field(None, ge=22, le=65)
    @model_validator(mode="after")
    def sensible(self):
        if self.underbust_circumference and self.underbust_circumference >= self.chest_circumference: raise ValueError("underbust must be smaller than chest")
        if self.inseam and not .38 < self.inseam / self.stature < .54: raise ValueError("inseam does not match the height; measure from the crotch to the floor")
        if self.thigh_circumference and self.thigh_circumference > .75 * self.hip_circumference: raise ValueError("thigh is too large for the hip; measure one leg only")
        return self
class GarmentCm(In):         # the garment itself, as a tailor measures it; see phase0/vfp/tailor.py. chest, waist, hip, hem, upper_sleeve and cuff are all the way round
    chest: float = Field(ge=50, le=200); length: float = Field(ge=35, le=130); shoulder_width: float = Field(ge=22, le=75); sleeve_length: float = Field(ge=8, le=85); hem: float = Field(ge=50, le=300)
    waist: float | None = Field(None, ge=45, le=200); waist_height: float | None = Field(None, ge=28, le=60); hip: float | None = Field(None, ge=50, le=220); hip_height: float | None = Field(None, ge=40, le=95)
    armhole_depth: float | None = Field(None, ge=14, le=45); upper_sleeve: float | None = Field(None, ge=20, le=80); cuff: float | None = Field(None, ge=13, le=80)
    neck_width: float | None = Field(None, ge=12, le=40); neck_depth: float | None = Field(None, ge=3, le=30); back_neck_depth: float | None = Field(None, ge=1, le=25)
def metres(m): return {k: round(v / 100, 4) for k, v in m.model_dump(exclude_none=True).items()} if m else None
class PersonIn(In): name: str = Field(min_length=1, max_length=60); build: str = Field(pattern="^(male|female)$"); body_cm: PersonCm
class FitIn(In): size_id: str = Field(pattern="^[0-9a-f]{32}$")
class PreviewIn(In): size_id: str | None = Field(None, pattern="^[0-9a-f]{32}$"); person_id: str | None = Field(None, pattern="^([0-9a-f]{32}|" + "|".join(db.SAMPLES) + ")$")      # a person or a sample body
class SizeForm(In):
    @model_validator(mode="before")
    @classmethod
    def not_a_body(cls, v):
        if isinstance(v, dict) and "body_cm" in v: raise ValueError("this page is out of date: reload it (F5), then enter the measurements of the garment")      # a tab opened before sizes were garment measurements
        return v
class SizeIn(SizeForm): label: str = Field(min_length=1, max_length=12, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ./+-]*$"); position: int = 0; garment_cm: GarmentCm | None = None      # none: a pattern is uploaded next
class SizePatch(SizeForm): label: str | None = Field(None, min_length=1, max_length=12, pattern=r"^[A-Za-z0-9][A-Za-z0-9 ./+-]*$"); garment_cm: GarmentCm | None = None      # measurements given here replace all earlier ones
class VariantIn(In): name: str = Field(min_length=1, max_length=80); colour: str = Field(pattern="^#[0-9A-Fa-f]{6}$")

class Placement(In):         # centimetres on the finished garment; x is to the right as seen by someone looking at that side
    side: str = Field("front", pattern="^(front|back)$"); width_cm: float = Field(25, ge=2, le=70)
    top_cm: float = Field(8, ge=0, le=70); x_cm: float = Field(0, ge=-35, le=35)       # top_cm: below the middle of the neckline
class VariantPatch(In):
    name: str | None = Field(None, min_length=1, max_length=80); colour: str | None = Field(None, pattern="^#[0-9A-Fa-f]{6}$"); print: Placement | None = None
def variant_out(v): return dict(id=v.id, name=v.name, colour=v.colour, has_print=bool(v.print_key), print=dict(v.print_placement or Placement().model_dump(), version=v.print_sha256[:12]) if v.print_key else None)

def blockers(p):
    b = []
    if p.price_cents <= 0: b.append("set a price")
    if not p.variants: b.append("add at least one colour")
    if not p.sizes: b.append("add at least one size")
    for z in p.sizes:
        if not z.garment_m and not z.body_m and not z.pattern_key: b.append(f"size {z.label}: give the garment's measurements or upload a pattern")
        elif z.validated_version != p.construction_version: b.append(f"size {z.label}: not checked yet")
        elif not z.report["ok"]: b.append(f"size {z.label}: " + "; ".join(z.report["errors"]))
    return b
def out(p, private=True):
    d = dict(id=p.id, title=p.title, description=p.description, category=p.category, price_cents=p.price_cents, currency=p.currency, fabric=p.fabric, sleeve=p.sleeve,
        sizes=[dict(id=z.id, label=z.label, garment_cm=(z.report or {}).get("garment_cm") if z.validated_version == p.construction_version else None) for z in p.sizes],
        variants=[variant_out(v) for v in p.variants])
    if private:
        seen = visible(object_session(p).get(Shop, p.tenant_id))
        d.update(status=p.status, construction_version=p.construction_version, blockers=blockers(p))
        for a, z in zip(d["sizes"], p.sizes):
            cur = z.validated_version == p.construction_version
            a.update(source="uploaded pattern" if z.pattern_key else "garment" if z.garment_m else "body" if z.body_m else "none", body_cm={k: round(v * 100, 1) for k, v in z.body_m.items()} if z.body_m else None, asked_cm={k: round(v * 100, 1) for k, v in (z.garment_m or {}).items()}, checked=cur, report=z.report if cur else None)
            a["fit"] = {f.body: dict(status=f.status, reason=f.reason) for f in p.previews if f.size_id == z.id and f.version == p.construction_version and f.body in seen}
        for name, kind in (("last_job", "digitize"), ("last_preview", "preview")):
            j = next((j for j in reversed(p.jobs) if j.kind == kind and j.version == p.construction_version and (j.person_id is None or j.person_id in seen)), None); d[name] = j and job_out(j)
    return d
def job_out(j): return dict(id=j.id, product_id=j.product_id, kind=j.kind, status=j.status, person_id=j.person_id, size_id=j.size_id, stage=j.stage, error_code=j.error_code, retries=j.retries, created_at=j.created_at, finished_at=j.finished_at)
def check_fabric(name, sleeve="short"):
    if name not in FABRICS: raise HTTPException(422, f"unknown fabric; choose one of {sorted(FABRICS)}")
    if sleeve == "long" and "max_stretch" not in json.loads(FABRICS[name].read_text()): raise HTTPException(422, "long sleeves are only available for stretch fabrics")
def read(f: UploadFile, limit):
    b = f.file.read(limit + 1)
    if len(b) > limit: raise HTTPException(413, f"file is larger than {limit // 1_000_000} MB")
    return b
def store(p, name, data):     # names are server-generated, never the client's file name
    key = f"{p.tenant_id}/{p.id}/uploads/{name}"; f = db.STORAGE / key; f.parent.mkdir(parents=True, exist_ok=True); f.write_bytes(data); return key

# ---- accounts
LOGIN_DAYS, FAILS = 30, {}      # FAILS: email -> times of recent wrong passwords (this process only)
def hash_pw(pw, salt=None): salt = salt or secrets.token_bytes(16); return salt.hex() + "$" + hashlib.scrypt(pw.encode(), salt=salt, n=2**14, r=8, p=5, maxmem=2**26).hex()
def pw_ok(pw, stored): return hmac.compare_digest(hash_pw(pw, bytes.fromhex(stored.split("$")[0])), stored)
NOBODY = hash_pw(secrets.token_hex(16))      # checked when the email is unknown, so both cases take the same time
class LoginIn(BaseModel):      # passwords are taken exactly as typed
    model_config = ConfigDict(extra="forbid"); email: str = Field(max_length=254, pattern=r"^\s*[^@\s]+@[^@\s]+\.[^@\s]+\s*$"); password: str = Field(min_length=8, max_length=128)
class SignupIn(LoginIn): role: Literal["creator", "customer"]; shop_name: str = Field("", max_length=120); shop_key: str = Field("", max_length=200)
class PasswordIn(BaseModel): password: str = Field(max_length=128)
def user_out(u, s): return dict(email=u.email, role=u.role, shop=s.get(Shop, u.tenant_id).name if u.role == "creator" else None)
def start_login(s, u, r: Response, req: Request):
    token = secrets.token_urlsafe(32); until = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(days=LOGIN_DAYS)
    for l in s.scalars(select(Login).where(Login.expires_at < db.now())): s.delete(l)
    s.add(Login(token_hash=sha(token.encode()), user_id=u.id, expires_at=until.isoformat(timespec="seconds"))); s.commit()
    r.set_cookie("vfp_login", token, max_age=LOGIN_DAYS * 86400, httponly=True, samesite="lax", secure=req.url.scheme == "https"); return user_out(u, s)
def check_pw(u, email, pw):
    recent = [t for t in FAILS.get(email, []) if t > time.time() - 900]
    if len(recent) >= 10: raise HTTPException(429, "too many wrong passwords; wait 15 minutes")
    if not pw_ok(pw, u.password_hash if u else NOBODY) or not u: FAILS[email] = recent + [time.time()]; raise HTTPException(401, "wrong email or password")
    FAILS.pop(email, None)
def site_version(): return format(max(f.stat().st_mtime_ns for f in (pathlib.Path(__file__).parent / "static").iterdir() if f.is_file()), "x")
@app.middleware("http")
async def same_site_only(req: Request, call_next):      # another website must not be able to act with the visitor's login cookie
    o = req.headers.get("origin")
    if o and req.method not in ("GET", "HEAD", "OPTIONS") and o.split("://")[-1] != req.headers.get("host"): return JSONResponse(dict(detail="request from another site"), 403)
    r = await call_next(req)
    if req.url.path.startswith("/v1/"): r.headers["X-Site-Version"] = site_version()      # an open tab reloads itself when this changes (lib.js)
    if req.method == "GET" and not req.url.path.startswith("/v1/"): r.headers.setdefault("Cache-Control", "no-cache")      # browsers must ask whether a page or script changed
    return r
@app.post("/v1/auth/signup", status_code=201)
def signup(b: SignupIn, s: S, r: Response, req: Request):
    email = b.email.strip().lower()
    if s.scalar(select(User).where(User.email == email)): raise HTTPException(409, "this email already has an account; log in instead")
    if b.role == "creator" and b.shop_key:      # a shop made before accounts existed
        shop = s.scalar(select(Shop).where(Shop.key_hash == sha(b.shop_key.strip().encode())))
        if not shop: raise HTTPException(422, "no shop has this key")
        if shop.users: raise HTTPException(409, "this shop already has an account")
    else:
        if b.role == "creator" and not b.shop_name.strip(): raise HTTPException(422, "give your shop a name")
        shop = Shop(name=b.shop_name.strip() if b.role == "creator" else "customer", key_hash=sha(secrets.token_bytes(32))); s.add(shop); s.flush()
    u = User(tenant_id=shop.id, email=email, password_hash=hash_pw(b.password), role=b.role); s.add(u); commit(s, "account"); return start_login(s, u, r, req)
@app.post("/v1/auth/login")
def login(b: LoginIn, s: S, r: Response, req: Request): email = b.email.strip().lower(); u = s.scalar(select(User).where(User.email == email)); check_pw(u, email, b.password); return start_login(s, u, r, req)
@app.post("/v1/auth/logout", status_code=204)
def logout(s: S, r: Response, vfp_login: Annotated[str, Cookie()] = ""):
    if l := s.get(Login, sha(vfp_login.encode())): s.delete(l); s.commit()
    r.delete_cookie("vfp_login")
@app.get("/v1/auth/me")
def whoami(u: LoggedIn, s: S): return user_out(u, s)
@app.post("/v1/auth/delete-account", status_code=204)
def delete_account(b: PasswordIn, u: LoggedIn, s: S, r: Response):      # creator: the shop and all products too
    check_pw(u, u.email, b.password); shop = s.get(Shop, u.tenant_id); i = shop.id
    for x in list(shop.people): db.erase_person(s, x)
    s.refresh(shop); s.delete(shop); s.commit(); shutil.rmtree(db.STORAGE / i, ignore_errors=True); r.delete_cookie("vfp_login")

@app.get("/v1/shop")
def get_shop(me: Me): return dict(id=me.id, name=me.name, created_at=me.created_at)
@app.patch("/v1/shop")
def rename_shop(b: ShopIn, me: Me, s: S): me.name = b.name; s.commit(); return dict(id=me.id, name=me.name)
@app.delete("/v1/shop", status_code=204)
def delete_shop(me: Me, s: S): i = me.id; s.delete(me); s.commit(); shutil.rmtree(db.STORAGE / i, ignore_errors=True)
@app.get("/v1/fabrics")
def fabrics():
    r = []
    for n, f in sorted(FABRICS.items()): d = json.loads(f.read_text()); r.append(dict(name=n, stretch=d.get("stretch", True), max_stretch=d.get("max_stretch"), calibrated=d["calibration"]["status"] == "calibrated"))
    return r

@app.post("/v1/products", status_code=201)
def create_product(b: ProductIn, me: Me, s: S): check_fabric(b.fabric, b.sleeve); p = Product(tenant_id=me.id, **b.model_dump()); s.add(p); s.commit(); return out(p)
@app.get("/v1/products")
def list_products(me: Me, s: S): return [out(p) for p in s.scalars(select(Product).where(Product.tenant_id == me.id).order_by(Product.created_at))]
@app.get("/v1/products/{pid}")
def get_product(pid: str, me: Me, s: S): return out(own(s, me, pid))
@app.patch("/v1/products/{pid}")
def patch_product(pid: str, b: ProductPatch, me: Me, s: S):
    p = own(s, me, pid); ch = b.model_dump(exclude_none=True)
    if "fabric" in ch or "sleeve" in ch:
        now = (ch.get("fabric", p.fabric), ch.get("sleeve", p.sleeve)); check_fabric(*now)
        if now != (p.fabric, p.sleeve): construction_changed(p)
    for k, v in ch.items(): setattr(p, k, v)
    if blockers(p): p.status = "draft"
    s.commit(); return out(p)
@app.delete("/v1/products/{pid}", status_code=204)
def delete_product(pid: str, me: Me, s: S): p = own(s, me, pid); s.delete(p); s.commit(); shutil.rmtree(db.STORAGE / me.id / pid, ignore_errors=True)

@app.post("/v1/products/{pid}/sizes", status_code=201)
def add_size(pid: str, b: SizeIn, me: Me, s: S):
    p = own(s, me, pid); p.sizes.append(Size(tenant_id=me.id, label=b.label, position=b.position or len(p.sizes), garment_m=metres(b.garment_cm)))
    construction_changed(p); commit(s, f"size {b.label}"); return out(p)
@app.patch("/v1/products/{pid}/sizes/{zid}")
def patch_size(pid: str, zid: str, b: SizePatch, me: Me, s: S):
    p = own(s, me, pid); z = child(p.sizes, zid, "size")
    if b.label: z.label = b.label
    if b.garment_cm: z.garment_m, z.body_m, z.pattern_key, z.pattern_sha256 = metres(b.garment_cm), None, None, None; construction_changed(p)      # replaces an uploaded pattern or an old body size
    commit(s, f"size {b.label}"); return out(p)
@app.delete("/v1/products/{pid}/sizes/{zid}")
def delete_size(pid: str, zid: str, me: Me, s: S): p = own(s, me, pid); p.sizes.remove(child(p.sizes, zid, "size")); construction_changed(p); s.commit(); return out(p)
@app.put("/v1/products/{pid}/sizes/{zid}/pattern")
def upload_pattern(pid: str, zid: str, me: Me, s: S, file: UploadFile = File()):
    p = own(s, me, pid); z = child(p.sizes, zid, "size"); raw = read(file, MAX_PATTERN)
    try: d = json.loads(raw); ok = d["schema_version"] == "1.0" and d["units"] == "m" and {"front", "back", "sleeve"} <= set(d["panels"])
    except (ValueError, KeyError, TypeError, RecursionError): ok = False
    if not ok: raise HTTPException(422, "not a pattern file: expected JSON with schema_version 1.0, units 'm' and panels front, back, sleeve")
    h = sha(raw); z.pattern_key, z.pattern_sha256 = store(p, f"pattern_{h[:16]}.json", raw), h; construction_changed(p); s.commit(); return out(p)

@app.post("/v1/products/{pid}/variants", status_code=201)
def add_variant(pid: str, b: VariantIn, me: Me, s: S):     # visual only: never touches construction_version, so no re-validation or re-simulation
    p = own(s, me, pid); p.variants.append(Variant(tenant_id=me.id, name=b.name, colour=b.colour.upper())); commit(s, f"variant {b.name}"); return out(p)
@app.delete("/v1/products/{pid}/variants/{vid}")
def delete_variant(pid: str, vid: str, me: Me, s: S):
    p = own(s, me, pid); p.variants.remove(child(p.variants, vid, "variant"))
    if blockers(p): p.status = "draft"
    s.commit(); return out(p)
@app.patch("/v1/products/{pid}/variants/{vid}")
def patch_variant(pid: str, vid: str, b: VariantPatch, me: Me, s: S):
    p = own(s, me, pid); v = child(p.variants, vid, "variant")
    if b.name: v.name = b.name
    if b.colour: v.colour = b.colour.upper()
    if b.print:
        if not v.print_key: raise HTTPException(409, "upload a print first")
        v.print_placement = b.print.model_dump()
    commit(s, f"variant {b.name}"); return out(p)
@app.delete("/v1/products/{pid}/variants/{vid}/print")
def delete_print(pid: str, vid: str, me: Me, s: S):
    p = own(s, me, pid); v = child(p.variants, vid, "variant"); v.print_key = v.print_sha256 = v.print_placement = None; s.commit(); return out(p)
@app.put("/v1/products/{pid}/variants/{vid}/print")
def upload_print(pid: str, vid: str, me: Me, s: S, file: UploadFile = File()):
    p = own(s, me, pid); v = child(p.variants, vid, "variant"); raw = read(file, MAX_PRINT)
    try:
        im = Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"])
        if im.width * im.height > MAX_PIXELS: raise HTTPException(413, "image has too many pixels")
        buf = io.BytesIO(); im.convert("RGBA").save(buf, "PNG")          # re-encode: drops metadata and anything that is not an image
    except HTTPException: raise
    except Exception: raise HTTPException(422, "print must be a PNG or JPEG image")
    h = sha(buf.getvalue()); v.print_key, v.print_sha256 = store(p, f"print_{h[:16]}.png", buf.getvalue()), h; s.commit(); return out(p)
@app.get("/v1/products/{pid}/variants/{vid}/print")
def get_print(pid: str, vid: str, me: Me, s: S): return print_file(child(own(s, me, pid).variants, vid, "variant"))
def print_file(v):
    if not v.print_key: raise HTTPException(404, "no print")
    return FileResponse(db.STORAGE / v.print_key, media_type="image/png", headers={"X-Content-Type-Options": "nosniff"})

@app.post("/v1/products/{pid}/digitize", status_code=202)
def digitize(pid: str, me: Me, s: S):
    p = own(s, me, pid)
    if not p.sizes: raise HTTPException(409, "add at least one size first")
    return enqueue(s, p, "digitize")
def enqueue(s, p, kind, person=None, size=None):      # asking twice returns the job that is already waiting or running
    j = next((j for j in p.jobs if j.kind == kind and j.person_id == person and j.size_id in (size, None) and j.status in ("queued", "processing") and j.version == p.construction_version), None)
    if not j: j = Job(tenant_id=p.tenant_id, kind=kind, person_id=person, size_id=size, version=p.construction_version); p.jobs.append(j); s.commit()
    return job_out(j)
@app.post("/v1/products/{pid}/preview", status_code=202)
def preview(pid: str, me: Me, s: S, b: PreviewIn = PreviewIn()):      # on male M and female M, or on one body
    p = own(s, me, pid); who = b.person_id and b.person_id not in db.SAMPLES and own_person(s, me, b.person_id)
    if who and who.status != "ready": raise HTTPException(409, "this body is not ready yet")
    bad = [z.label for z in p.sizes if z.validated_version != p.construction_version or not z.report["ok"]]
    if not p.sizes or bad: raise HTTPException(409, "run a successful garment check first" + (f" (sizes: {', '.join(bad)})" if bad else ""))
    if b.size_id: child(p.sizes, b.size_id, "size")
    return enqueue(s, p, "preview", b.person_id, b.size_id)
@app.get("/v1/products/{pid}/preview/{body}/{path:path}")
def preview_file(pid: str, body: str, path: str, me: Me, s: S):      # exactly the files the 3D viewer needs, nothing else
    p = own(s, me, pid); names = visible(me); build = db.SAMPLES[body][1] if body in db.SAMPLES else next((x.build for x in me.people if x.id == body), None)
    if body not in names: raise HTTPException(404, "no preview")
    have = {f.body for f in p.previews if f.version == p.construction_version}
    return fit_file(p, body, path, build=build, bodies=[dict(id=b, name=n) for b, n in names.items() if b in have])
def fit_file(p, body, path, **extra):
    done = {f.size_id for f in p.previews if f.body == body and f.version == p.construction_version}
    if path == "summary.json" and done: return dict(sizes={z.id: {} for z in p.sizes if z.id in done}, labels={z.id: z.label for z in p.sizes}, variants=[variant_out(v) for v in p.variants], **extra)
    m = re.fullmatch(r"size_([0-9a-f]{32})/(fit_report\.json|fitted/fit_phase0\.glb|body/body_fitted\.glb)", path)
    f = db.STORAGE / p.tenant_id / p.id / f"v{p.construction_version}" / "preview" / body / path if m and m[1] in done else None
    if not f or not f.is_file(): raise HTTPException(404, "no preview")
    if f.suffix == ".json": r = json.loads(f.read_text()); r.pop("artifacts", None); return JSONResponse(r)      # drop local paths
    return FileResponse(f, media_type="model/gltf-binary", headers={"Cache-Control": "private, no-cache"})

def own_person(s, shop, xid):
    x = s.scalar(select(Person).where(Person.id == xid, Person.tenant_id == shop.id))
    if not x: raise HTTPException(404, "person not found")
    return x
def person_out(x): return dict(id=x.id, name=x.name, build=x.build, body_cm={k: round(v * 100, 1) for k, v in x.body_m.items()}, status=x.status, report=x.report)
@app.get("/v1/people")
def people(me: Me): return [person_out(x) for x in me.people]
@app.post("/v1/people", status_code=201)
def add_person(b: PersonIn, me: Me, s: S):
    if len(me.people) >= 50: raise HTTPException(409, "at most 50 people; delete one first")
    x = Person(tenant_id=me.id, name=b.name, build=b.build, body_m={k: round(v / 100, 4) for k, v in b.body_cm.model_dump(exclude_none=True).items()}); s.add(x); commit(s, f"person {b.name}"); return person_out(x)
@app.delete("/v1/people/{xid}", status_code=204)
def delete_person(xid: str, me: Me, s: S): db.erase_person(s, own_person(s, me, xid))
@app.get("/v1/people/{xid}/view/{path:path}")
def person_file(xid: str, path: str, me: Me, s: S): return body_file(own_person(s, me, xid), path)
def body_file(x, path, name=None):      # what the 3D viewer needs to show the body alone
    f = db.STORAGE / x.tenant_id / "people" / x.id / "_body/body/body_fitted.glb"
    if x.status != "ready" or not f.is_file(): raise HTTPException(404, "no body yet")
    if path == "summary.json": return dict(sizes=dict(body={}), labels=dict(body=name or x.name), build=x.build)
    if path == "size_body/fit_report.json": return dict(status="body_only", asked_cm=person_out(x)["body_cm"], **x.report)
    if path == "size_body/body/body_fitted.glb": return FileResponse(f, media_type="model/gltf-binary", headers={"Cache-Control": "private, no-cache"})
    raise HTTPException(404, "not found")

# real-life checks: how a real garment fitted a real person, next to what the site said
Felt = Literal["too tight", "snug", "right", "roomy", "too loose"]; PLACES = ("Chest", "Waist", "Hips", "Upper arm")
class WearTestIn(In):
    product_id: str; size_id: str; person_id: str; could_wear: bool; felt: dict[Literal[PLACES], Felt] = {}
    preferred: str | None = None      # size id, "none", or null when they did not compare sizes
    note: str = Field("", max_length=600)
def wear_out(w, names): return dict(id=w.id, product_id=w.product_id, person_id=w.person_id, person=names.get(w.person_id, ""), could_wear=w.could_wear, felt=w.felt, preferred=w.preferred, note=w.note, predicted=w.predicted, simulated=w.simulated, created_at=w.created_at)
def wear_tests_of(s, shop): return s.scalars(select(WearTest).where(WearTest.tenant_id == shop.id).order_by(WearTest.created_at.desc())).all()
@app.get("/v1/wear-tests")
def wear_tests(me: Me, s: S): names = visible(me); return [wear_out(w, names) for w in wear_tests_of(s, me)]
@app.post("/v1/wear-tests", status_code=201)
def add_wear_test(b: WearTestIn, me: Me, s: S):
    p = own(s, me, b.product_id); z = child(p.sizes, b.size_id, "size"); x = own_person(s, me, b.person_id); best = child(p.sizes, b.preferred, "preferred size").label if b.preferred and b.preferred != "none" else "" if b.preferred else None
    if x.status != "ready": raise HTTPException(409, "this body is not ready yet")
    if z.validated_version != p.construction_version or not z.report["ok"]: raise HTTPException(409, "run a successful garment check first")
    sizes, body, stretch = advice_inputs(p, x); a = advise(sizes, body, stretch); q = a["sizes"].get(z.id)      # the estimate alone: the simulation is compared separately
    if not q: raise HTTPException(409, "this size has no chest measurement to compare with")
    girth = {"Hips" if k == "Hem" else k: [round(g, 1), round(y, 1)] for k, (g, y) in room(dict(sizes)[z.id], body).items()}      # a hem above the hips is what goes round them
    done = next((f.status for f in p.previews if f.size_id == z.id and f.body == x.id and f.version == p.construction_version), None)
    w = WearTest(tenant_id=me.id, size_id=z.id, person_id=x.id, version=p.construction_version, could_wear=b.could_wear, felt=b.felt, preferred=best, note=b.note, simulated=done,
        predicted=dict(title=p.title, size=z.label, fabric=p.fabric, stretch=bool(stretch), fit=q["fit"], recommended=next((y.label for y in p.sizes if y.id == a["recommended"]), None), girth_cm=girth))
    p.wear_tests.append(w); s.commit(); return wear_out(w, visible(me))
@app.delete("/v1/wear-tests/{wid}", status_code=204)
def delete_wear_test(wid: str, me: Me, s: S):
    w = s.scalar(select(WearTest).where(WearTest.id == wid, WearTest.tenant_id == me.id))
    if not w: raise HTTPException(404, "not found")
    s.delete(w); s.commit()
@app.get("/v1/wear-tests.csv")
def wear_tests_csv(me: Me, s: S):      # for setting the limits in advice.py; without the wearer's name
    f = io.StringIO(); c = csv.writer(f); text = lambda v: "'" + v if v[:1] in tuple("=+-@\t\r") else v      # a spreadsheet must not run a title or note as a formula
    c.writerow(["date", "garment", "size", "fabric", "could_wear", "estimate", "simulation", "recommended", "preferred", *(f"{k} {y}" for k in PLACES for y in ("garment_cm", "body_cm", "felt")), "note"])
    for w in wear_tests_of(s, me):
        q = w.predicted; c.writerow([w.created_at[:10], text(q["title"]), text(q["size"]), q["fabric"], "yes" if w.could_wear else "no", q["fit"], w.simulated or "", text(q["recommended"] or "none"), "" if w.preferred is None else text(w.preferred or "none"), *(v for k in PLACES for v in (*q["girth_cm"].get(k, ("", "")), w.felt.get(k, ""))), text(w.note)])
    return Response(f.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="real-life-checks.csv"'})
@app.get("/v1/jobs/{jid}")
def get_job(jid: str, me: Me, s: S):
    j = s.scalar(select(Job).where(Job.id == jid, Job.tenant_id == me.id))
    if not j or (j.person_id and j.person_id not in visible(me)): raise HTTPException(404, "job not found")
    return job_out(j)
@app.post("/v1/products/{pid}/publish")
def publish(pid: str, me: Me, s: S):
    p = own(s, me, pid); b = blockers(p)
    if b: raise HTTPException(409, dict(message="not ready to publish", blockers=b))
    p.status = "published"; s.commit(); return out(p)
@app.post("/v1/products/{pid}/unpublish")
def unpublish(pid: str, me: Me, s: S): p = own(s, me, pid); p.status = "draft"; s.commit(); return out(p)

@app.get("/v1/catalog/{shop_id}")
def catalog(shop_id: str, s: S): return [out(p, private=False) for p in s.scalars(select(Product).where(Product.tenant_id == shop_id, Product.status == "published"))]
# ---- shopping: anyone may look at published products; a logged-in customer has one body and can try them on
MAX_WAITING = 20      # over all customers: unfinished bodies, and unfinished try-ons
def current_customer(u: LoggedIn, s: S):
    if u.role != "customer": raise HTTPException(403, "log in as a customer to try products on your own body")
    return s.get(Shop, u.tenant_id)
Customer = Annotated[Shop, Depends(current_customer)]
def current_body(me: Customer):
    if not me.people: raise HTTPException(404, "create your body first")
    return me.people[0]
Body = Annotated[Person, Depends(current_body)]
def on_sale(pid: str, s: S):
    p = s.get(Product, pid)
    if not p or p.status != "published": raise HTTPException(404, "product not found")
    return p
OnSale = Annotated[Product, Depends(on_sale)]
class MyBodyIn(In): build: str = Field(pattern="^(male|female)$"); body_cm: PersonCm; consent: Literal[True]; replace: bool = False
def fitting_out(p, x):
    fit = {f.size_id: dict(status=f.status, reason=f.reason) for f in p.previews if f.body == x.id and f.version == p.construction_version}
    js = [j for j in p.jobs if j.person_id == x.id and j.version == p.construction_version]; open_ = [j for j in js if j.status in ("queued", "processing")]; j = (open_ or js[-1:] or [None])[0]
    return dict(product_id=p.id, status=j.status if j else "none", error_code=j and j.error_code, sizes=fit, waiting={z: j.status for j in open_ for z in ([j.size_id] if j.size_id else [z.id for z in p.sizes if z.id not in fit])})
def size_advice(p, x):
    """The size to recommend, known before anything is simulated; see advice.py."""
    return advise(*advice_inputs(p, x), {f.size_id: f.status for f in p.previews if f.body == x.id and f.version == p.construction_version})
def advice_inputs(p, x):      # garment sizes, body and the fabric's stretch limit
    body = dict((x.report or {}).get("measured_cm") or {}, **{k: v * 100 for k, v in x.body_m.items()})
    return [(z.id, dict((z.report or {}).get("garment_cm") or {}, **{k: v * 100 for k, v in (z.garment_m or {}).items()})) for z in p.sizes], body, json.loads(FABRICS[p.fabric].read_text()).get("max_stretch")
def busy(s, model, *cond):
    if s.scalar(select(func.count()).select_from(model).where(model.status.in_(("queued", "processing")), *cond)) >= MAX_WAITING: raise HTTPException(429, "too many people are waiting right now; try again in a few minutes")
CUSTOMERS = select(User.tenant_id).where(User.role == "customer")

@app.get("/v1/shopping/products")
def shopping(s: S, shop: str | None = None):
    q = select(Product, Shop.name).join(Shop, Shop.id == Product.tenant_id).where(Product.status == "published").order_by(Product.created_at.desc())
    return [dict(out(p, private=False), shop=n, shop_id=p.tenant_id) for p, n in s.execute(q.where(Product.tenant_id == shop) if shop else q)]
@app.get("/v1/shopping/products/{pid}")
def shopping_product(p: OnSale, s: S): return dict(out(p, private=False), shop=s.get(Shop, p.tenant_id).name, shop_id=p.tenant_id)
@app.get("/v1/shopping/products/{pid}/variants/{vid}/print")
def shopping_print(p: OnSale, vid: str): return print_file(child(p.variants, vid, "variant"))
@app.get("/v1/shopping/body")
def my_body(x: Body, s: S):      # everything stored about the body; also the "download my data" file
    d = person_out(x); d.pop("name"); ps = s.scalars(select(Product).join(Job, Job.product_id == Product.id).where(Job.person_id == x.id, Product.status == "published").distinct())
    return dict(d, consent_at=x.consent_at, created_at=x.created_at, fittings=[f for p in ps if (f := fitting_out(p, x))["status"] != "none"])
@app.post("/v1/shopping/body", status_code=201)
def create_my_body(b: MyBodyIn, me: Customer, s: S):
    if me.people and not b.replace: raise HTTPException(409, "you already have a body; delete it first")
    busy(s, Person, Person.tenant_id.in_(CUSTOMERS))
    if me.people: db.erase_person(s, me.people[0]); s.refresh(me)
    x = Person(tenant_id=me.id, name="me", build=b.build, body_m={k: round(v / 100, 4) for k, v in b.body_cm.model_dump(exclude_none=True).items()}, consent_at=db.now()); s.add(x); commit(s, "body"); s.refresh(me); return my_body(x, s)
@app.delete("/v1/shopping/body", status_code=204)
def delete_my_body(x: Body, s: S): db.erase_person(s, x)
@app.get("/v1/shopping/body/view/{path:path}")
def my_body_file(x: Body, path: str): return body_file(x, path, "You")
@app.post("/v1/shopping/products/{pid}/fit", status_code=202)
def my_fit(b: FitIn, p: OnSale, x: Body, s: S):      # one size, the one the customer chose
    if x.status != "ready": raise HTTPException(409, "your body is not ready yet")
    child(p.sizes, b.size_id, "size"); now = fitting_out(p, x)
    if b.size_id not in now["waiting"] and now["sizes"].get(b.size_id, {}).get("status", "failed") == "failed":      # else it is running, or already known: never simulated twice
        busy(s, Job, Job.person_id.in_(select(Person.id).where(Person.tenant_id.in_(CUSTOMERS)))); enqueue(s, p, "preview", x.id, b.size_id)
    return get_my_fit(p, x)
@app.get("/v1/shopping/products/{pid}/fit")
def get_my_fit(p: OnSale, x: Body): return dict(fitting_out(p, x), advice=size_advice(p, x))
@app.get("/v1/shopping/products/{pid}/fit/{path:path}")
def my_fit_file(p: OnSale, x: Body, path: str): return fit_file(p, x.id, path, build=x.build)
@app.get("/static-size-chart", include_in_schema=False)
def size_chart(fabric: str = DEFAULT_FABRIC):     # a starting set of T-shirt sizes, garment measurements in centimetres
    keys = ("chest", "length", "shoulder_width", "sleeve_length", "hem"); check_fabric(fabric)
    rows = ((82, 62, 31, 23, 82), (89, 64, 32.5, 24, 89), (96, 66, 34, 25, 96), (103, 68, 35.5, 26, 104)) if "max_stretch" in json.loads(FABRICS[fabric].read_text()) else ((103, 66, 43.5, 21, 104), (111, 68, 45, 22, 112), (119, 70, 46.5, 23, 120), (128, 72, 48, 24, 129))
    return {n: dict(zip(keys, r)) for n, r in zip(("S", "M", "L", "XL"), rows)}
app.mount("/static", StaticFiles(directory=pathlib.Path(__file__).parent / "static"))
app.mount("/phase1/viewer", StaticFiles(directory=ROOT / "phase1/viewer", html=True))
app.mount("/phase0/s8_viewer/node_modules/three", StaticFiles(directory=ROOT / "phase0/s8_viewer/node_modules/three"))
@app.get("/", include_in_schema=False)
@app.get("/{page}", include_in_schema=False)
@app.get("/{page}/{pid}", include_in_schema=False)
def website(page: str = "", pid: str = ""):      # one page for all addresses; static/app.js shows the right screen
    if page not in ("", "login", "signup", "account", "store", "item", "my-body", "studio", "models", "real-life"): raise HTTPException(404, "not found")
    return FileResponse(pathlib.Path(__file__).parent / "static/index.html")
