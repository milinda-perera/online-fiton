# Status, 2026-12-29 (read this first; reasons are in DECISIONS.md, the plan in ../project.md)

## Where we are
| Phase | State |
|---|---|
| 0-1 body, T-shirt, viewer | Works. Fabric profiles are not calibrated against real cloth |
| 2 garments | Works. No DXF/SVG pattern import |
| 3 customer body, try-on | Works, with size recommendation (`services/api/advice.py`); only the chosen size is simulated |
| 4 SaaS | Started: accounts, creator and customer roles |
| 5 more garments | Stretch long sleeves and simple dresses work |

## Run and test
- Site: `services/api/run.sh`, then http://localhost:8000. Development only, listens on this computer only.
- Service tests (62 pass): `cd services/api && .venv/bin/python -m pytest -q tests` (run the test files side by side to save time). They use temporary data.
- Geometry tests: `cd phase1 && ../phase0/.venv/bin/python -m pytest -q tests ../phase0/tests/test_tailor.py ../phase0/tests/test_phase0.py ../phase0/tests/test_person_body.py`.
- Known failure: `test_wearable_sizes_do_not_stretch[female]` expects size S to be impossible on Female M; the simulation says it can be worn. The user has not decided which is right. Do not loosen the fit limits to change it.
- Try-on, one size alone: 52 and 59 s in two runs (82 s before the speed work).

## Take care
- The project is a local git repository since 2026-12-29, pushed to the user's **public** repository github.com/milinda-perera/online-fiton (public is the user's choice). `.gitignore` leaves out the data folder, installed software, `spikes/anny-src` (unmodified, commit 8f35dc2) and most generated results, some of which the tests read. Never commit customers' data or secrets.
- `services/api/data/dev.db` holds the user's real products and accounts: back it up before restarting with changes (`dev.backup-before-*.db`).
- Changes in `phase0/` and `phase1/` affect the running site at once; `app.py`, `db.py`, `advice.py` and `worker.py` need a restart. Check first that no job is queued or processing.
- Changing `vfp/anny_adapter.py`, `vfp/measure.py`, `vfp/fitcheck.py` or `s1_body/run_s1_s3.py` makes the cached sample bodies stale: refresh the `cache_key` files.
- Fits are saved (`services/api/fits.py`, `data/saved_fits/`) and not simulated again. If a change to the simulation in `phase0/` or `phase1/` makes old results wrong, raise `SIM_VERSION` in `fits.py` (`SOFT_VERSION` if only `phase0/vfp/soft.py` changed); otherwise the site keeps showing them.
- After changing shared page code, check the body form, fit-model form and garment form in a browser.

## Next: proposed, NOT yet approved by the user
1. Real-life check: the page is built (`/real-life`, for creators). Now 2-3 measured garments have to be worn by a few people; then set the limits in `advice.py` from the results (CSV download).
2. Rest of Phase 4: email confirmation and password reset (need an email service), hosting, quotas and billing, staff accounts, activity log, operations page.
3. Phase 5: sleeveless dresses, then skirts and trousers.

Other ideas offered: tight/loose colour map on the 3D view; clothes for the bare body before going public (added underwear was removed at the user's request because it squeezed the body).
