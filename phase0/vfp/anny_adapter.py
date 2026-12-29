"""BodyModelAdapter implementation for Anny (project.md §9). Only this file imports anny/torch."""
import numpy as np, torch
import anny
from . import measure as M

# Anny native: Z-up, character front = -Y, +X = character's left.  Platform: Y-up, front +Z.
_R = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]], dtype=np.float64)   # det=+1

LOCAL_PREFIX = "local:"
# Anny local shape controls (range [-1, 1]) that act almost only on one target circumference
# (measured in phase0/s1_body/sweep_local.py: each moves its own circumference ~10-19 cm, others < 0.5 cm, stature 0).
LOCAL_FOR_TARGET = {"chest_circumference": "measure-bust-circ-incr",
                    "waist_circumference": "measure-waist-circ-incr",
                    "hip_circumference": "measure-hips-circ-incr"}


NAVEL = 4105                       # vertex in the middle of the belly button; it moves with the body, so the belly is measured at the right height on everyone

class AnnyAdapter:
    name = "anny"
    PARAMS = ["gender", "age", "muscle", "weight", "height", "proportions", "cupsize", "firmness"]
    OPTIONAL = ("belly_circumference", "underbust_circumference", "shoulder_width", "upper_arm_circumference", "neck_circumference", "back_length", "arm_length", "wrist_circumference", "inseam", "thigh_circumference", "calf_circumference")      # extra shape measurements a person may give

    def __init__(self):
        self.model = anny.Anny(local_changes="default", phenotypes="all").to(dtype=torch.float32)
        self.version = anny.__version__ if hasattr(anny, "__version__") else "0.6.2"
        self._faces = self.model.get_triangular_faces().numpy().astype(np.int64)
        self._pose = torch.eye(4)[None, None].repeat(1, self.model.bone_count, 1, 1)

    @property
    def faces(self):
        return self._faces

    def _forward(self, params):
        ph = {k: float(params.get(k, 0.5)) for k in self.PARAMS}
        loc = {k[len(LOCAL_PREFIX):]: float(v) for k, v in params.items() if k.startswith(LOCAL_PREFIX)}
        with torch.no_grad():
            return self.model(pose_parameters=self._pose, phenotype_kwargs=ph, local_changes_kwargs=loc or None)

    def generate(self, params):
        v = self._forward(params)["rest_vertices"][0].numpy().astype(np.float64) @ _R.T
        self._y0 = v[:, 1].min()
        v[:, 1] -= self._y0               # feet on y=0
        return v

    def landmarks(self, params):
        """Skeleton joint positions (platform frame, metres) for the given params."""
        o = self._forward(params)
        h = o["rest_bone_heads"][0].numpy().astype(np.float64) @ _R.T
        v = o["rest_vertices"][0].numpy().astype(np.float64) @ _R.T
        h[:, 1] -= v[:, 1].min()
        L = {l: h[i] for i, l in enumerate(self.model.bone_labels)}
        pick = {"shoulder_L": "upperarm01.L", "elbow_L": "lowerarm01.L", "wrist_L": "wrist.L",
                "shoulder_R": "upperarm01.R", "elbow_R": "lowerarm01.R", "wrist_R": "wrist.R",
                "waist_back": "spine03", "neck_base": "neck01", "head": "head", "pelvis": "root"}
        return {k: L[b].tolist() for k, b in pick.items()} | dict(navel=[0.0, float(v[NAVEL, 1] - v[:, 1].min()), float(v[NAVEL, 2])])

    def _solve(self, targets, weights, base, keys, lo, hi, maxiter, reg=None):
        """Bounded least squares on `keys`; residuals in cm, plus optional regularisation residuals."""
        from scipy.optimize import least_squares
        hist = []
        def build(x):
            p = dict(base); p.update({k: float(xi) for k, xi in zip(keys, x)}); return p
        def resid(x):
            m = M.measure(self.generate(build(x)), self._faces)
            r = [np.sqrt(weights[k]) * (m[k]["value"] - targets[k]) / 0.01 for k in targets]
            if reg:   # pull each regularised parameter toward 0 (Anny neutral)
                r += [reg[k] * xi for k, xi in zip(keys, x) if k in reg]
            r = np.nan_to_num(np.array(r), nan=100.0); hist.append(float((r ** 2).sum())); return r
        x0 = np.clip([base.get(k, 0.0) for k in keys], lo, hi)
        res = least_squares(resid, x0, bounds=(lo, hi), diff_step=0.03, max_nfev=maxiter, x_scale=0.2)
        return build(res.x), hist

    def _gauss_newton(self, targets, weights, base, keys, lo, hi, reg, iters=6, fd=0.15, tol_cm=0.2):
        """Damped Gauss-Newton with a large finite-difference step: robust to small measurement noise.
        Works well here because each local control mainly drives one circumference."""
        hist = []
        def build(x):
            p = dict(base); p.update({k: float(xi) for k, xi in zip(keys, x)}); return p
        def meas_res(x):
            m = M.measure(self.generate(build(x)), self._faces)
            return np.nan_to_num(np.array([np.sqrt(weights[k]) * (m[k]["value"] - targets[k]) / 0.01 for k in targets]), nan=100.0)
        R = np.diag([reg.get(k, 0.0) for k in keys])
        x = np.clip(np.array([base.get(k, 0.0) for k in keys], float), lo, hi)
        r = meas_res(x); hist.append(float((r ** 2).sum()))
        for _ in range(iters):
            if np.abs(r).max() < tol_cm: break
            J = np.zeros((len(r), len(x)))
            for j in range(len(x)):   # central-ish difference that stays inside the bounds
                h = fd if x[j] + fd <= hi[j] else -fd
                xp = x.copy(); xp[j] += h; J[:, j] = (meas_res(xp) - r) / h
            A = np.vstack([J, R]); b = -np.concatenate([r, R @ x])
            dx = np.linalg.lstsq(A, b, rcond=None)[0]
            for step in (1.0, 0.5, 0.25):  # backtracking on the measurement residual
                xn = np.clip(x + step * dx, lo, hi); rn = meas_res(xn)
                if (rn ** 2).sum() < (r ** 2).sum(): break
            else:
                break
            x, r = xn, rn; hist.append(float((r ** 2).sum()))
        return build(x), hist

    def measure_all(self, params, extra=(), hip_top=.57):
        """Mesh measurements, plus the optional ones asked for. shoulder_width = distance between the outer sides of the upper arms at the
        shoulder joints (joint distance + one upper-arm thickness), close to a tape across the back from shoulder tip to shoulder tip."""
        import trimesh
        from .fitcheck import _arm_circumference
        v = self.generate(params); m = M.measure(v, self._faces, hip_top)
        if not extra: return m
        t = trimesh.Trimesh(v, self._faces, process=False); lm = {k: np.array(x) for k, x in self.landmarks(params).items()}
        add = lambda k, x, how: m.__setitem__(k, dict(value=float(x), unit="m", method=how))
        arm = np.mean([_arm_circumference(t, lm["shoulder_" + s], lm["elbow_" + s], [0.12]) for s in "LR"])
        add("upper_arm_circumference", arm, "arm perimeter 12 cm below the shoulder joint"); add("shoulder_width", lm["shoulder_L"][0] - lm["shoulder_R"][0] + arm / np.pi, "joint distance + upper arm thickness")
        H = m["stature"]["value"]; yc = m["hip_circumference"]["crotch_level_m"]
        if "belly_circumference" in extra: y = float(v[NAVEL, 1]); add("belly_circumference", M.circumference(t, y, hull=True), "torso perimeter level with the belly button, tape spanning hollows"); m["belly_circumference"]["level_m"] = y
        if "neck_circumference" in extra:
            loops = [_arm_circumference(t, lm["neck_base"], lm["head"], [f * np.linalg.norm(lm["head"] - lm["neck_base"])]) for f in (.2, .3, .4, .5)]; add("neck_circumference", min([x for x in loops if x > 0] or [np.nan]), "smallest perimeter square to the neck, below the jaw")
        if "back_length" in extra: add("back_length", lm["neck_base"][1] - lm["waist_back"][1] + .015, "neck base joint to waist joint, plus 1.5 cm for the curve of the back")
        if "arm_length" in extra: add("arm_length", np.mean([np.linalg.norm(lm["shoulder_" + s] - lm["elbow_" + s]) + np.linalg.norm(lm["elbow_" + s] - lm["wrist_" + s]) for s in "LR"]) + arm / (2 * np.pi), "shoulder joint to elbow to wrist joint, plus the arm's radius up to the shoulder tip")
        if "wrist_circumference" in extra: add("wrist_circumference", np.mean([_arm_circumference(t, lm["elbow_" + s], lm["wrist_" + s], [np.linalg.norm(lm["wrist_" + s] - lm["elbow_" + s]) - .015]) for s in "LR"]), "arm perimeter 1.5 cm above the wrist joint")
        if "inseam" in extra:                              # finer than the slices crotch_level looks at
            lo, hi = yc - .004 * H, yc
            for _ in range(6): y = (lo + hi) / 2; lo, hi = (lo, y) if M.torso_loop(t, y) is not None else (y, hi)
            yc = hi; add("inseam", yc, "height of the crotch above the floor")
        if "thigh_circumference" in extra: add("thigh_circumference", M.leg_circumference(t, yc - .03 * H), "leg perimeter 3% of the height below the crotch")
        if "calf_circumference" in extra: add("calf_circumference", max(M.leg_circumference(t, f * H) for f in np.arange(.17, .245, .015)), "largest leg perimeter below the knee")
        if "underbust_circumference" not in extra: return m
        c = m["chest_circumference"]["level_m"]; ub = [M.circumference(t, c - d) for d in np.arange(0.05, 0.081, 0.01)]
        add("underbust_circumference", np.nanmin(ub), "smallest torso perimeter 5-8 cm below the chest line"); return m

    def fit_person(self, targets, gender=0.0, iters=14):
        """Body from a person's measurements: the shape closest to a natural build that matches them. More controls than measurements share the
        change, so none is pushed to its limit unless the person really is far from average. A woman without an underbust measurement gets one
        estimated from the chest. Returns params, measurements, errors (m), history."""
        if float(gender) <= 0.5 or "underbust_circumference" in targets: return self._fit_goal(targets, dict(targets), gender, iters)
        best = None
        for share in (0.84, 0.89, 0.93):                   # fuller women have fuller ribs: if the usual share does not lead to a match, try the next
            r = self._fit_goal(targets, dict(targets, underbust_circumference=share * targets["chest_circumference"]), gender, iters); worst = max(abs(e) for e in r[2].values())
            if best is None or worst < best[0]: best = (worst, r)
            if worst < 0.005: break
        return best[1]

    def _fit_goal(self, targets, goal, gender, iters):
        """One fit; with a belly that is hard to reach, a second one from another starting shape, and the better of the two."""
        r = self._fit_from(targets, goal, gender, iters, True); miss = lambda r: sum((r[1][k]["value"] - goal[k]) ** 2 * (16 if k == "stature" else 1) for k in goal)
        if "belly_circumference" not in goal or max(abs(r[1][k]["value"] - goal[k]) for k in goal) < .01: return r
        return min(r, self._fit_from(targets, goal, gender, iters, False), key=miss)

    def _fit_from(self, targets, goal, gender, iters, round_belly):
        g = float(gender)
        extra = [k for k in goal if k in self.OPTIONAL]; names = list(goal); hist = []; top = .54 if "belly_circumference" in goal else .57
        base = dict({k: 0.5 for k in self.PARAMS}, gender=g, proportions=0.7, firmness=0.65)
        lo_w, hi_w = 0.0, 1.0                              # overall build: the weight whose waist + hip are closest at the right height
        for _ in range(6):
            p = dict(base, weight=(lo_w + hi_w) / 2)
            for _ in range(2):
                m = self.measure_all(p, hip_top=top); p["height"] = float(np.clip(p["height"] + (goal["stature"] - m["stature"]["value"]) / 0.9, 0, 1))
            if sum(m[k]["value"] - goal[k] for k in ("waist_circumference", "hip_circumference")) > 0: hi_w = p["weight"]
            else: lo_w = p["weight"]
        base = p; L = LOCAL_PREFIX
        # control: (lower, upper, cost of moving it; larger = used less)
        ctl = {"height": (0, 1, .1), "weight": (0, 1, 1), "muscle": (.2, 1, 2), L + "measure-waist-circ-incr": (-1, 1, 1), L + "measure-hips-circ-incr": (-1, 1, 1), L + "measure-bust-circ-incr": (-1, 1, 1.5),
               L + "measure-underbust-circ-incr": (-1, 1, 1), L + "torso-scale-horiz-incr": (-1, 1, 1.5), L + "torso-scale-depth-incr": (-1, 1, 1.5), L + "stomach-tone-incr": (-1, 1, 1.5)}
        if g > 0.5:                                        # a bigger bust-underbust difference means a fuller bust, not a wider back
            ctl["cupsize"] = (0.0, 1.0, .15); ctl[L + "measure-bust-circ-incr"] = (-1, 1, 8); ctl[L + "torso-scale-horiz-incr"] = ctl[L + "torso-scale-depth-incr"] = (-1, 1, 5)
        if "belly_circumference" in goal and g > .5: ctl["cupsize"] = (.48, 1.0, .15)      # a big belly must not be paid for with the bust
        if "belly_circumference" in goal: ctl.update({L + "stomach-pregnant-incr": (-1, 1, 1.5), L + "stomach-tone-incr": (-1, 1, .3)})      # a belly of its own, apart from the waist above it
        if "shoulder_width" in goal: ctl[L + "measure-shoulder-dist-incr"] = (-1, 1, .3)
        if "upper_arm_circumference" in goal: ctl[L + "measure-upperarm-circ-incr"] = (-1, 1, .3)
        for k, c in dict(neck_circumference="neck-circ", back_length="napetowaist-dist", arm_length=("upperarm-length", "lowerarm-length"), wrist_circumference="wrist-circ", inseam=("upperleg-height", "lowerleg-height"), thigh_circumference="thigh-circ", calf_circumference="calf-circ").items():
            if k in goal: ctl.update({f"{L}measure-{x}-incr": (-1, 1, .3) for x in ([c] if isinstance(c, str) else c)})
        have = set(self.model.local_change_labels); keys = [k for k in ctl if not k.startswith(L) or k[len(L):] in have]
        lo, hi, w = (np.array([ctl[k][i] for k in keys], float) for i in range(3)); x0 = np.array([base.get(k, 0.0) for k in keys]); x = np.clip(x0, lo, hi); R = np.diag(0.0015 * w)
        W = np.array([4.0 if top < .57 and k == "stature" else 1.0 for k in names])      # a belly that is too big for this body model must not be bought with extra height
        if top < .57 and round_belly: x[keys.index(L + "stomach-pregnant-incr")] = np.clip((goal["belly_circumference"] - goal["waist_circumference"] - .05) / .12, -.5, .9)      # start with about the right belly
        put = lambda x: dict(base, **{k: float(v) for k, v in zip(keys, x)})
        def err(x):
            m = self.measure_all(put(x), extra, top); return np.nan_to_num(np.array([m[k]["value"] - goal[k] for k in names]), nan=1.0) * W
        cost = lambda r, x: float(r @ r + ((R @ (x - x0)) ** 2).sum())
        def jac(x, r):
            J = np.zeros((len(r), len(x)))
            for j in range(len(x)):
                h = 0.12 if x[j] + 0.12 <= hi[j] else -0.12; y = x.copy(); y[j] += h; J[:, j] = (err(y) - r) / h
            return J
        r = err(x); hist.append(float(r @ r)); J = jac(x, r); fresh = True
        for it in range(iters):
            if np.abs(r).max() < 0.002: break
            free = np.ones(len(x), bool); dx = np.zeros(len(x))
            for _ in range(len(x)):                        # bounded step: controls that would leave their range are pinned and the rest take over
                b = r + J[:, ~free] @ dx[~free]; q = np.linalg.lstsq(np.vstack([J[:, free], R[:, free]]), -np.concatenate([b, R @ (x - x0) + R[:, ~free] @ dx[~free]]), rcond=None)[0]
                dx[free] = q; out = free & ((x + dx < lo - 1e-9) | (x + dx > hi + 1e-9))
                if not out.any(): break
                dx[out] = np.clip(x + dx, lo, hi)[out] - x[out]; free &= ~out
                if not free.any(): break
            for step in (1.0, 0.5, 0.25, 0.1):
                xn = np.clip(x + step * dx, lo, hi); rn = err(xn)
                if cost(rn, xn) < cost(r, x) - 1e-9: break
            else:
                if fresh: break
                J = jac(x, r); fresh = True; continue      # the running estimate went stale: measure again once
            s = xn - x; J += np.outer(rn - r - J @ s, s) / (s @ s); x, r = xn, rn; fresh = False; hist.append(float(r @ r))
        p = put(x); m = self.measure_all(p, self.OPTIONAL, top); return p, m, {k: float(m[k]["value"] - targets[k]) for k in targets}, hist

    def fit_measurements(self, targets, weights=None, free=("weight", "height", "proportions", "muscle"),
                         init=None, maxiter=60, local_reg_cm=0.3):
        """Two-stage fit.
        Stage 1: global phenotypes in [0,1] (overall build/stature).
        Stage 2: add the local circumference controls in [-1,1] for each targeted circumference, plus `height`,
                 with a light penalty (`local_reg_cm` cm of residual per unit of slider) to keep the body near Anny's
                 shape space.  Returns params, measurements, errors (m), history (stage1+stage2)."""
        weights = weights or {k: 1.0 for k in targets}
        base = {k: 0.5 for k in self.PARAMS}; base.update(init or {})
        keys1 = list(free)
        p1, h1 = self._solve(targets, weights, base, keys1, np.zeros(len(keys1)), np.ones(len(keys1)), maxiter)
        locs = [LOCAL_PREFIX + LOCAL_FOR_TARGET[t] for t in targets if t in LOCAL_FOR_TARGET]
        keys2 = ["height"] + locs
        p2, h2 = self._gauss_newton(targets, weights, p1, keys2, np.array([0.0] + [-1.0] * len(locs)),
                                    np.ones(len(keys2)), reg={k: local_reg_cm for k in locs})
        m = M.measure(self.generate(p2), self._faces)
        e = {k: m[k]["value"] - targets[k] for k in targets}
        return p2, m, e, h1 + h2
