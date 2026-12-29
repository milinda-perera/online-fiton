# Decisions
## 2026-12-28 Phase 2, first slice (services/api)
- **FastAPI + SQLAlchemy modular monolith, separate worker process**, as project.md §4.2. Handlers never draft or mesh.
- **SQLite and a jobs table for development** instead of PostgreSQL + Celery/Redis (§4.1, §12). Reason: nothing to install, small job volume. `DATABASE_URL` switches database but **PostgreSQL has not been tested**, there are no migrations yet, and only one worker may run. Revisit before hosting.
- **Per-shop secret key** (stored as SHA-256) scopes every query to its tenant. This is not user login; users and roles are Phase 4. Creating a shop is open, so the API binds to localhost only.
- **Construction and visuals are separate** (§8): size, pattern and fabric edits bump `construction_version`, un-publish and require re-validation; colours and prints do not.
- **Pattern import accepts only our panel JSON** (as written by `draft_tshirt.mjs`). DXF and SVG import are not built.
- **Dashboard is one plain HTML page**, not React yet.
- **Validation is geometric** (panels mesh, sewn edges match, plausible sizes). It does not simulate the product or approve fit.
## 2026-12-28 Phase 2, second slice: try-on preview
- Simulates the exact pattern files that passed the garment check, on two fixed test bodies, in its own worker (`worker.py preview`). GPU when available, CPU otherwise (`VFP_DEVICE` overrides), so the product still runs without a GPU.
- **Does not block publishing**: a size that does not fit these two bodies may be right for someone else. The owner sees the verdict and decides.
- 3D files are served by the API behind the shop key; the viewer only accepts known result locations because it writes report text into the page.
## 2026-12-28 Phase 2, third slice: prints in 3D
- The garment GLB is split per pattern panel with UVs in metres on the flat panel, so a print has a real size in centimetres, follows folds and needs no re-simulation when moved.
- A print sits on the front **or** the back panel and is cut off at the seams. Sleeve prints, all-over patterns and prints crossing a seam are not supported.
## 2026-12-28 Experiment: stretch top
- Style3D can hold a garment cut smaller than the body (median stretch 15%), settled and without penetration, so no other simulator is needed for that. See `phase1/experiments/stretch_top/README.md`.
## 2026-12-28 Stretch T-shirts and bodies from measurements
- Shops choose no-stretch (loose cut) or stretch (fitted cut, short or long sleeves) per product. The no-stretch rule is unchanged. A stretch size is IMPOSSIBLE when any girth needs more than the fabric's `max_stretch`, or when over 1% of the simulated cloth exceeds it.
- `fit_person` replaces the old body fit, which pushed weight, muscle and proportions to their limits and gave boxy bodies. It starts from a natural build and spreads the change over many small controls. Underbust, shoulder width and upper arm are optional; for women a missing underbust is estimated as 84% of the chest.
- People belong to one shop. Deleting a person removes measurements, body files and all try-ons with them.
- The two built-in test bodies were rebuilt this way, so their earlier results were replaced.
## 2026-12-29 Phase 3: store page for shoppers
- **No shopper accounts.** A random key kept in the browser (stored as SHA-256) opens one body at one shop. Real accounts, several bodies per shopper and use across shops are not built.
- Shopper bodies are rows in `people` with `key_hash` set. **Every owner-facing query must leave them out** (`mine()`, `own_person()`, `out()`, `get_job()`); `tests/test_store.py` checks this. Whoever runs the server can still read the files: storage is not encrypted.
- Consent is required and its time is stored. Bodies are erased 30 days after creation, because a shopper who loses the key cannot delete them. 30 days is our choice, not legal advice.
- A try-on simulates all sizes and is reused until the garment's construction changes. "Closest" compares chest, waist and hip with the body each size was drafted for, among the sizes that can be worn. It is not a comfort claim.
- At most 20 unfinished bodies and 20 unfinished try-ons per shop. This is not real rate limiting, so the server still binds to localhost only.
- Fixed: on a brand-new database the API and workers could collide while creating tables, which killed a worker.
- Open before going public: the 3D body is shown without underwear; HTTPS, rate limits, encrypted storage, access log.
## 2026-12-29 Phase 4, first slice: accounts with two roles
- **creator** owns one shop; **customer** has one body and can try on published products of every shop. Staff accounts and finer roles are not built.
- Email + password (scrypt), 30-day login cookie (HttpOnly, SameSite=Lax), requests from other websites refused, 10 wrong passwords lock an email for 15 minutes (counted in memory). Emails are **not verified** and there is **no password reset**: both need an email service.
- This **replaces** the store page's browser key and its 30-day expiry: customers can log in again and delete their data, so it is kept until they do.
- Each customer is their own tenant, so the existing tenant checks keep shops away from customers' bodies. Bodies a shop may see are listed in `visible()`.
- Old shop keys still open their shop through the API. An old shop is attached to an account by giving its key at sign-up.
- Six sample bodies (male/female S, M, L), all within 1 cm. The first female L (waist 88, no underbust given) was 4 cm off, because the underbust estimate (84% of chest) was too small for fuller bodies; it has an explicit underbust. The cause is fixed, see "measurements and new interface" below.
- Underwear in the 3D view was tried and **removed** at the user's request: smoothing the covered skin made bodies look squeezed. The body is shown bare again; revisit before going public.
## 2026-12-29 More measurements and new interface
- Ten optional body measurements: neck, shoulder width, underbust, back length, upper arm, arm length, wrist, inside leg, thigh, calf. All change the 3D body; the ones a T-shirt pattern uses also change the drafted size. Definitions are in `phase0/vfp/measure.py` and `anny_adapter.py`; the guide in `services/api/static/guide/` is generated from the same definitions by `build_guide.py`, so rerun it if they change.
- A missing underbust is no longer always 84% of the chest: 84, 89 and 93% are tried until the body is within 5 mm.
- Creators can ask for finished garment sizes (chest, hem, length, sleeve length, neckline depth). The check refuses a size that misses a request by more than 1 cm. T-shirt dress lengths work. No-stretch sleeves longer than 25 cm are refused.
- Mesh slicing was rewritten and is about 8 times faster; a test compares it with trimesh.
- The website is one page (`static/index.html` + `app.js`), plain JavaScript without a build step. `store.html` is gone, its addresses still work.
- Known limit: a snug no-stretch size can end as "No result" because cloth snags in the simulation (size M on the Female L body, 1.5% of the cloth over the 3% stretch limit). This happens with the standard cut too. The limit was not loosened.
## 2026-12-29 Garment sizes come from the garment, not from a body
- At the user's request a creator enters only measurements of the garment itself, like a tailor (`GarmentCm`). Body measurements are only for customers and fit models. This replaces "finished garment sizes" above, which still started from a body.
- `phase0/vfp/tailor.py` drafts the pieces directly: chest, length, shoulder width, sleeve length and hem are needed; waist, hips, armhole, sleeve and neckline are optional and get typical values. The sleeve cap is solved to be as long as the armhole. With the numbers of the old size S it simulates like the old pattern.
- Sizes saved earlier from body measurements still work and are redrafted the old way until somebody edits them.
- "Closest to you" now compares the garment's chest with the customer's chest (usual room: +13%, stretch fabric -11%).
- The hem check measured into the gap between the legs and refused normal T-shirts of about 62 cm; a hem now spans that gap.
- Known limits: always two sleeves, no darts, no openings. Without darts, a close-fitting no-stretch dress (chest 100, waist 90 on a 90/74 body) pulls across the bust and is refused or gives no result; 106/96 works. The limit was not loosened.
## 2026-12-29 Faster try-ons (one dress alone: 82 s before, 52 and 59 s in two runs after, on the RTX 3050 laptop card)
- The fit stage stops when the cloth has settled: under 1.5 mm movement in 10 frames and a steady share of stretched cloth, twice in a row. Within 0.7-1.4% stretched (the limit is 1%) it always runs all 240 frames. `VFP_SETTLE=0` switches this off.
- The drape stage is **not** shortened: the cloth still moves by centimetres near its end.
- The drape stage gets ready while the fit stage runs. Meshing, measuring and export run inside `fit.py`. Inside/outside of the body comes from the surface normal (`phase0/vfp/distance.py`), rays only for unclear points.
- Compared on 9 garment/body pairs, old against new: same verdict in all, stretched share of the no-stretch garments within 0.1 percentage points.
- For one body the likeliest size runs alone first, then the others two at a time. Measured in the browser with a four-size T-shirt: first result after 66 s, all four after 191 s (one run; the old version was not timed this way).
## 2026-12-29 Open tabs update themselves
- The site is one page that never reloads, so a tab left open kept showing an old size form (with body measurements) after an update. Every `/v1` answer now carries `X-Site-Version`; a tab running older files reloads at the next page change or when the visitor returns to it, but not while a form is open. The size endpoints answer old forms with "reload the page".
## 2026-12-29 Size recommendation first, then only the chosen size is simulated
- `services/api/advice.py` recommends a size at once from the customer's and the garment's measurements (chest, waist, hips or hem, upper arm at matching heights). A finished try-on that did not fit overrules it. This replaces "Closest to you" and the earlier rule that a customer's try-on simulates every size.
- The limits are ordinary cutting allowances. Checked against the stored simulations: no size it called too small could be worn; the upper-arm limit rests on one size that failed at the sleeves.
- `POST .../fit` needs `size_id`; creators may choose one size or all.
## 2026-12-29 Centimetres instead of "Tight" and "Loose"
- The shop page shows the room or stretch in centimetres; those words need wear tests first (project.md section 11). "Too small" stays, because it means the cloth cannot go round the body, or a try-on failed. "Recommended" stays and still rests on ordinary cutting allowances.
- `advice.py` still uses `tight` and `loose` internally and in the API answer to rank sizes; the page does not show them.
## 2026-12-29 Real-life checks
- Creators record on `/real-life` how a real garment fitted one of their fit models: could it be worn, how each place felt, which size they liked best. The form does not show the prediction; it appears after saving.
- `wear_tests` keeps a copy of the size estimate, so later garment edits do not change old records. The estimate is stored without the simulation, and both are scored separately. A try-on of the same garment version that runs later is filled in by the worker.
- Records are deleted with the person, the product or the shop. The CSV leaves out names, but it holds body measurements and notes.
- Nothing in `advice.py` changes by itself: the limits are to be set by hand from the results.
