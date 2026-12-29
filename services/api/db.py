"""Relational model for shops, products (garments), sizes, variants and jobs. Files live in STORAGE, only keys and checksums live here."""
import datetime, os, pathlib, shutil, time, uuid
from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint, create_engine, event, inspect, select, text
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, object_session, sessionmaker

DATA = pathlib.Path(os.environ.get("VFP_DATA") or pathlib.Path(__file__).resolve().parent / "data"); DATA.mkdir(parents=True, exist_ok=True)
STORAGE = DATA / "storage"; SAVED = DATA / "saved_fits"      # SAVED: the 3D files of saved fits, see fits.py
engine = create_engine(os.environ.get("DATABASE_URL") or f"sqlite:///{DATA / 'dev.db'}")
if engine.dialect.name == "sqlite":
    @event.listens_for(engine, "connect")
    def _pragmas(c, _): c.execute("PRAGMA foreign_keys=ON"); c.execute("PRAGMA journal_mode=WAL"); c.execute("PRAGMA busy_timeout=5000")
Session = sessionmaker(engine, expire_on_commit=False)
@event.listens_for(Session, "after_commit")
def _remove_files(s):      # the files of a saved fit go when its row is really gone, whatever deleted it: an edit, the size, the product, the shop or the person
    for i in s.info.pop("gone_fits", []): shutil.rmtree(SAVED / i, ignore_errors=True)
@event.listens_for(Session, "after_rollback")
def _keep_files(s): s.info.pop("gone_fits", None)
uid = lambda: uuid.uuid4().hex
now = lambda: datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")

# bodies every creator can try a product on: id -> (name, body shape). Measurements: phase1/sizes/
SAMPLES = dict(male_s=("Male S", "male"), male=("Male M", "male"), male_l=("Male L", "male"), female_s=("Female S", "female"), female=("Female M", "female"), female_l=("Female L", "female"))

class Base(DeclarativeBase): pass

class Shop(Base):
    __tablename__ = "tenants"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    name: Mapped[str] = mapped_column(String(120))
    key_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[str] = mapped_column(String(32), default=now)
    products: Mapped[list["Product"]] = relationship(cascade="all, delete-orphan")
    users: Mapped[list["User"]] = relationship(cascade="all, delete-orphan")
    people: Mapped[list["Person"]] = relationship(cascade="all, delete-orphan", order_by="Person.created_at")

class User(Base):
    """creator: owns a shop. customer: owns a private tenant that holds only their own body."""
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), unique=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(10))                              # creator | customer
    created_at: Mapped[str] = mapped_column(String(32), default=now)
    logins: Mapped[list["Login"]] = relationship(cascade="all, delete-orphan")
class Login(Base):
    __tablename__ = "logins"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    expires_at: Mapped[str] = mapped_column(String(32))

class Person(Base):
    """A body made from someone's measurements. Personal data: remove it only with erase_person, which also deletes the files and try-ons.
    A customer's body belongs to the customer's own tenant, so no shop can reach it."""
    __tablename__ = "people"; __table_args__ = (UniqueConstraint("tenant_id", "name"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    name: Mapped[str] = mapped_column(String(60))
    build: Mapped[str] = mapped_column(String(6))                              # male | female body shape
    body_m: Mapped[dict] = mapped_column(JSON)
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)   # queued processing ready failed
    retries: Mapped[int] = mapped_column(default=0)
    report: Mapped[dict | None] = mapped_column(JSON)                          # max_error_cm, measured_cm
    consent_at: Mapped[str | None] = mapped_column(String(32))                 # customers only
    created_at: Mapped[str] = mapped_column(String(40), default=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())

class Product(Base):
    __tablename__ = "garments"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(String(4000), default="")
    category: Mapped[str] = mapped_column(String(40), default="t_shirt")
    audience: Mapped[str | None] = mapped_column(String(8))                    # men | women | unisex; null = made before 2026-12-30, see audience_of in app.py
    price_cents: Mapped[int] = mapped_column(default=0)
    currency: Mapped[str] = mapped_column(String(3), default="USD")
    fabric: Mapped[str] = mapped_column(String(80))
    sleeve: Mapped[str] = mapped_column(String(8), default="short", server_default="short")      # short | long | straps (the last two: stretch fabrics only; straps: phase0/vfp/strappy.py)
    status: Mapped[str] = mapped_column(String(12), default="draft")           # draft | published
    construction_version: Mapped[int] = mapped_column(default=1)               # bumped by every size/pattern/fabric change
    created_at: Mapped[str] = mapped_column(String(32), default=now)
    sizes: Mapped[list["Size"]] = relationship(cascade="all, delete-orphan", order_by="Size.position")
    variants: Mapped[list["Variant"]] = relationship(cascade="all, delete-orphan", order_by="Variant.created_at")
    previews: Mapped[list["FitPreview"]] = relationship(cascade="all, delete-orphan")
    jobs: Mapped[list["Job"]] = relationship(cascade="all, delete-orphan", order_by="Job.created_at")
    wear_tests: Mapped[list["WearTest"]] = relationship(cascade="all, delete-orphan")

class Size(Base):
    __tablename__ = "garment_sizes"; __table_args__ = (UniqueConstraint("product_id", "label"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("garments.id"), index=True)
    label: Mapped[str] = mapped_column(String(12))
    position: Mapped[int] = mapped_column(default=0)
    body_m: Mapped[dict | None] = mapped_column(JSON)                          # only sizes made before 2026-12-29: the body they are drafted for
    garment_m: Mapped[dict | None] = mapped_column(JSON)                       # the measurements of the garment itself
    pattern_key: Mapped[str | None] = mapped_column(String(300))               # uploaded pattern (import source); wins over garment_m and body_m
    pattern_sha256: Mapped[str | None] = mapped_column(String(64))
    validated_version: Mapped[int | None] = mapped_column()                    # construction_version that `report` is about
    report: Mapped[dict | None] = mapped_column(JSON)
    fits: Mapped[list["SavedFit"]] = relationship(cascade="all, delete-orphan")

class Variant(Base):
    __tablename__ = "garment_variants"; __table_args__ = (UniqueConstraint("product_id", "name"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("garments.id"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    colour: Mapped[str] = mapped_column(String(7))
    print_key: Mapped[str | None] = mapped_column(String(300))
    print_sha256: Mapped[str | None] = mapped_column(String(64))
    print_placement: Mapped[dict | None] = mapped_column(JSON)                 # side, width_cm, top_cm, x_cm
    created_at: Mapped[str] = mapped_column(String(40), default=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())

class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("garments.id"), index=True)
    kind: Mapped[str] = mapped_column(String(20), default="digitize")
    person_id: Mapped[str | None] = mapped_column(String(32))                  # preview jobs: a Person, a key of SAMPLES, or null = male M and female M
    size_id: Mapped[str | None] = mapped_column(String(32))                    # preview jobs: only this size; null = every size
    version: Mapped[int] = mapped_column()
    status: Mapped[str] = mapped_column(String(12), default="queued", index=True)   # queued processing completed failed needs_review
    stage: Mapped[str] = mapped_column(String(80), default="")
    error_code: Mapped[str | None] = mapped_column(String(60))
    retries: Mapped[int] = mapped_column(default=0)
    progress: Mapped[int] = mapped_column(default=0, server_default="0")       # try-ons: percent done
    created_at: Mapped[str] = mapped_column(String(40), default=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())
    finished_at: Mapped[str | None] = mapped_column(String(32))

class SavedFit(Base):
    """The one finished result of a size on a body; see fits.py. Personal data if the body is a person's."""
    __tablename__ = "saved_fits"; __table_args__ = (UniqueConstraint("size_id", "body"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)      # also the name of its folder in SAVED
    size_id: Mapped[str] = mapped_column(ForeignKey("garment_sizes.id", ondelete="CASCADE"))
    body: Mapped[str] = mapped_column(String(32), index=True)                  # a key of SAMPLES | id of a Person
    input_key: Mapped[str] = mapped_column(String(64))                         # checksum of garment, fabric and body
    status: Mapped[str] = mapped_column(String(20))                            # fit report status: low_confidence completed does_not_fit failed
    reason: Mapped[str] = mapped_column(String(600), default="")
    report: Mapped[dict | None] = mapped_column(JSON, deferred=True)
    created_at: Mapped[str] = mapped_column(String(32), default=now)
@event.listens_for(SavedFit, "after_delete")
def _fit_deleted(_, __, f): object_session(f).info.setdefault("gone_fits", []).append(f.id)

class FitPreview(Base):
    """Only read once, by fits.tidy: results from before saved_fits existed (2026-12-30)."""
    __tablename__ = "fit_previews"; __table_args__ = (UniqueConstraint("size_id", "version", "body"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("garments.id"), index=True)
    size_id: Mapped[str] = mapped_column(ForeignKey("garment_sizes.id", ondelete="CASCADE"))
    version: Mapped[int] = mapped_column()
    body: Mapped[str] = mapped_column(String(32))                              # male | female | id of a Person
    status: Mapped[str] = mapped_column(String(20))                            # fit report status: low_confidence completed does_not_fit failed
    reason: Mapped[str] = mapped_column(String(600), default="")

class WearTest(Base):
    """How a real garment fitted a real person, next to what the site said at that time. `predicted` is a copy: editing the garment later must not change it."""
    __tablename__ = "wear_tests"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=uid)
    tenant_id: Mapped[str] = mapped_column(ForeignKey("tenants.id"), index=True)
    product_id: Mapped[str] = mapped_column(ForeignKey("garments.id"), index=True)
    size_id: Mapped[str] = mapped_column(String(32))                           # may have been removed since
    person_id: Mapped[str] = mapped_column(String(32), index=True)             # erase_person deletes these rows
    version: Mapped[int] = mapped_column()
    could_wear: Mapped[bool] = mapped_column()
    felt: Mapped[dict] = mapped_column(JSON)                                   # place -> what the wearer said
    preferred: Mapped[str | None] = mapped_column(String(12))                  # label of the size they liked best; "" = none of them; null = not compared
    note: Mapped[str] = mapped_column(String(600), default="")
    predicted: Mapped[dict] = mapped_column(JSON)                              # title, size, fabric, stretch, fit, recommended, girth_cm {place: [garment, body]}
    simulated: Mapped[str | None] = mapped_column(String(20))                  # status of the try-on of this version; the worker fills it in if it runs later
    created_at: Mapped[str] = mapped_column(String(40), default=lambda: datetime.datetime.now(datetime.timezone.utc).isoformat())

ADDED = [("jobs", "progress", "INTEGER NOT NULL DEFAULT 0"), ("garment_variants", "print_placement", "JSON"), ("garments", "sleeve", "VARCHAR(8) NOT NULL DEFAULT 'short'"), ("jobs", "person_id", "VARCHAR(32)"), ("jobs", "size_id", "VARCHAR(32)"), ("people", "consent_at", "VARCHAR(32)"), ("garment_sizes", "garment_m", "JSON"), ("garments", "audience", "VARCHAR(8)")]       # columns added after the first release; real migrations come with PostgreSQL
def erase_person(s, x):
    """Remove the measurements, the body, every try-on made with it, in every shop, and every real-life check of this person."""
    xid, tid = x.id, x.tenant_id
    for t in (FitPreview, SavedFit):
        for f in s.scalars(select(t).where(t.body == xid)): s.delete(f)
    for j in s.scalars(select(Job).where(Job.person_id == xid)): s.delete(j)
    for w in s.scalars(select(WearTest).where(WearTest.person_id == xid)): s.delete(w)
    s.delete(x); s.commit(); shutil.rmtree(STORAGE / tid / "people" / xid, ignore_errors=True)
    for f in list(STORAGE.glob(f"*/*/v*/preview/{xid}")): shutil.rmtree(f, ignore_errors=True)
def room(size, body_m):
    """Chest of the checked garment divided by the chest of the body; None if unknown."""
    cm = (size.report or {}).get("garment_cm") or {}; return cm["chest"] / 100 / body_m["chest_circumference"] if cm.get("chest") and body_m.get("chest_circumference") else None
def nearest_first(sizes, body_m, cut):
    """Sizes ordered by how near their chest is to the usual room for the fabric: 13% more than the body, 8% more for relaxed knits, 11% less for close-fitting stretch, 19% less for strap tops."""
    usual = dict(stretch=.89, relaxed=1.08, strappy=.81).get(cut, 1.13); return sorted(sizes, key=lambda z: abs(r - usual) if (r := room(z, body_m)) else 9)

def init():
    for left in range(20, -1, -1):                                 # API and workers start together: another one may create a table between our check and our CREATE
        try: Base.metadata.create_all(engine); break
        except OperationalError:
            if not left: raise
            time.sleep(0.1)
    have = set(inspect(engine).get_table_names())
    for table, col, kind in ADDED:
        if table not in have: continue
        if col not in {c["name"] for c in inspect(engine).get_columns(table)}:
            try:
                with engine.begin() as c: c.execute(text(f"ALTER TABLE {table} ADD COLUMN {col} {kind}"))
            except OperationalError:                               # API and workers start together: another one may have just added it
                if col not in {c["name"] for c in inspect(engine).get_columns(table)}: raise
