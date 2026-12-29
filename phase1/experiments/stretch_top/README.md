# Experiment: fitted long-sleeve top in stretch fabric (finished)
It worked and is now part of the normal pipeline: `phase0/vfp/fitted.py` (cut and placement), `phase1/fabrics/stretch_knit_v0.json`, `fit.py --fabric ... --sleeve short|long`.

- What mattered: 3 mm cloth thickness (6 mm over-stretched the sleeves), a flatter sleeve cap, narrower shoulders, starting the sleeve cap outside the torso, and spreading an over-long sleeve along the arm (this also gives natural wrinkles at the wrist).
- `max_stretch` (50%) and all stiffness values are guesses until a real sample is measured.
