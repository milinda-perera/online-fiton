# Phase 0 license review (verified 2026-12-28, from installed packages / source)

| Component | Version | License | Notes |
|---|---|---|---|
| Anny (naver/anny) | 0.6.2, commit 8f35dc2 | Apache-2.0 (code) | Shape data: MPFB2/MakeHuman CC0, Face Units CC0, SOMA-X Apache-2.0. `LICENSE_THINGS` is listed in pyproject but absent from the clone: ask upstream. |
| Anny SMPL/SMPL-X topology | - | **Non-commercial only** | NOT used. `~/.cache/anny/noncommercial` was never created. Never call `topology="smplx"/"smpl"` or `anny[smpl]`. |
| FreeSewing core / teagan / config / plugin-transform | 4.10.2 | MIT | Packaging gaps: `core-plugins` imports `@freesewing/plugin-transform` and `plugin-annotations`/`models` import `@freesewing/config`, none declared. Install explicitly and pin. |
| Newton | 1.9.0 | Apache-2.0 | Uses Warp 1.20.1 (Apache-2.0). |
| PyTorch (CPU) | 2.16.0 | BSD-style | |
| trimesh MIT, shapely BSD-3, scipy BSD, numpy BSD, roma BSD-3, rtree MIT, three.js MIT | | | |

Note: Anny's body mesh is anatomically nude (minor edits only). A product needs a neutral mannequin/underwear layer.
