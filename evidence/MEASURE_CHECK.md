# Step 7 — Measurement check

Code: `backend/pipeline/measure.py`. Check sheets: `backend/tools/draw_measure.py`.

```
python -m pipeline.measure <pose.json> <reps.json> <bar.json> <measure.json>
python -m tools.draw_measure <video> <pose.json> <measure.json> <bar.json> <sheet.jpg>
python -m pytest -q tests/test_measure.py      # saved files only, ~5 s
```

Step 7 produces numbers only. Verdicts (meets / does not meet / cannot assess)
are Step 8.

## What is measured

| Metric (rules.yaml) | Phase | Definition | Needs |
|---|---|---|---|
| `depth_margin` | bottom | (hip y − knee y) / thigh; + = hip below knee | bottom seen |
| `back_angle` | bottom | torso line vs horizontal (deg). Torso line = hip→shoulder if the shoulder is observed, else hip→bar | bottom seen |
| `knee_toe_offset` | bottom | (knee x − big-toe x) × facing / foot length | bottom seen |
| `heel_lift` | bottom | rise of the heel **relative to the big toe**, bottom vs standing start / foot length | complete rep |
| `bar_midfoot_offset` | bottom | (bar x − midfoot x) × facing / foot length; midfoot = halfway heel–toe near the bottom | bottom seen + bar |
| `bar_horizontal_range` | whole rep | 5th–95th percentile spread of (bar x − midfoot x) / foot length | complete rep + bar in ≥ 80% of frames |
| `early_ascent_back_angle_change` | early ascent | back angle when the hip has risen ⅓ of the way, minus at the bottom (same torso line at both moments) | complete rep |
| `bottom_dwell_seconds` | bottom | time the smoothed hip stays within **4%** of thigh of its lowest point | complete rep |

Scales: thigh length (Step 5) and foot length (heel to big toe, median per
segment; foot/thigh = 0.6–0.8 on every video, as expected).

**Observed vs estimated.** Every value lists its input points as observed or
estimated (score < 0.4, a held frame, or inside the plate circle — D4), and
the bar as observed or interpolated.

**Uncertainty** = √(MC² + T²).
- MC: inputs moved randomly by their errors (300 draws, fixed seed).
  - Landmarks: 0.03 thigh (~5 px) when observed, double when estimated, or
    the point's measured frame-to-frame wobble if that is larger.
  - Bar: the rep's jitter (Step 6).
- T: spread over the frames within ±0.1 s of the bottom.
- Fixed extra terms for errors the video cannot show:
  - bar rotation to the camera: ±0.10 foot (bar over midfoot)
  - bar vs torso line: ±6° (back angle from hip→bar)
  - heel point drifting up the shoe: ±0.12 foot (heel lift)
  - camera angle (view term, see below): back angle, hip drive, depth

**View term.** The side-view ratio from Step 5 (left–right spread of the
shoulders and hips over torso length) is about 0.55 for a camera facing the
lifter. The camera's angle from a true side view is estimated as
θ = asin(ratio / 0.55), using the median over the rep's usable frames. An
angled camera shortens horizontal distances by cos θ, so:
- angles in the body plane read steeper: error = |atan(tan a / cos θ) − a|;
- depth is scaled: error = |depth| · (1/cos θ − 1);
- bar and knee offsets need no term, because they are divided by foot
  length, which shortens by the same factor.

Each rep reports `view.side_view_ratio` and `view.est_camera_angle_deg`.

| Video | Est. camera angle | Back-angle view error |
|---|---|---|
| Common, facing left | 9–16° | < 1° |
| Main | 27–32° | 3–4° |
| Paused | 45–47° | 8.5–9.4° |

## Results (value ± uncertainty)

| Video, rep | depth (thigh) | back (°) | knee–toe (foot) | heel (foot) | bar–midfoot (foot) | bar range (foot) | hip drive (°) | dwell (s) |
|---|---|---|---|---|---|---|---|---|
| Main r1 | −0.07 ± 0.05 | 62 ± 7 | +0.27 ± 0.07 | +0.13 ± 0.15 | +0.32 ± 0.14 | 0.32 ± 0.10 | +4 ± 3 | 0.20 |
| Main r2 | −0.04 ± 0.05 | 60 ± 8 | +0.29 ± 0.07 | +0.13 ± 0.16 | +0.36 ± 0.15 | 0.17 ± 0.11 | +3 ± 3 | 0.20 |
| Main r3 | −0.04 ± 0.05 | 61 ± 6 | +0.34 ± 0.09 | +0.12 ± 0.17 | +0.38 ± 0.15 | 0.15 ± 0.10 | +4 ± 3 | 0.20 |
| Main r4 | −0.04 ± 0.05 | 58 ± 7 | +0.28 ± 0.07 | +0.16 ± 0.16 | +0.47 ± 0.15 | 0.36 ± 0.11 | +3 ± 3 | 0.20 |
| Main r5 | −0.10 ± 0.05 | 61 ± 7 | +0.31 ± 0.08 | +0.15 ± 0.16 | +0.38 ± 0.13 | 0.29 ± 0.09 | +2 ± 3 | 0.20 |
| 225 lb r1–r5 | −0.10 … 0.00 | 52–55 ± 12–21 | +0.03 … +0.13 | −0.02 … +0.04 | +0.17 … +0.31 ± 0.36–0.52 | 0.28–0.65 ± 0.32–0.53 | −8 … +18 ± 16–23 | 0.20–0.33 |
| Facing left r1 | +0.18 ± 0.07 | 43 ± 8 | +0.12 ± 0.11 | +0.09 ± 0.16 | +0.23 ± 0.16 | 0.58 ± 0.13 | +9 ± 7 | 0.53 |
| Paused r1–r3 | −0.08 … +0.02 ± 0.07 | 55–57 ± 9–10 | +0.09 … +0.17 | +0.09 … +0.14 | bar not tracked | bar not tracked | −2 … +6 ± 6 | **0.53–0.67** |
| Common sample B–G (partial) | −0.27 … −0.17 | 55–58 | −0.12 … −0.10 | rep incomplete | no bar | rep incomplete | rep incomplete | rep incomplete |
| Legs only, cluttered rack | nothing measurable (no bottom seen) | | | | | | | |

Full values: `measure/<video>.measure.json`. Bottom-frame sheets:
`measure/<video>.jpg` (heel blue, toe red, midfoot white line, bar green
line, torso line yellow, knee level magenta).

**Repeatability.** The two edited videos are re-encoded copies of the main
video, run through every step from scratch. The same rep gives the same
numbers within the stated uncertainty, for example:

| Rep | Main video | Edited copy |
|---|---|---|
| Rep 1 back angle | 62.2° | 61.5° |
| Rep 1 bar–midfoot | 0.32 | 0.34 |
| Rep 3 depth | −0.04 | −0.05 |

The test checks every metric for 7 rep pairs.

**Calibration of the uncertainty (test–retest).** For each pair,
z = |difference| / √(u₁² + u₂²). If the stated uncertainty were exactly one
standard deviation of random error, the median z would be about 0.67.

| Metric | Median \|diff\| | Max \|diff\| | Median z | Max z |
|---|---|---|---|---|
| depth | 0.008 | 0.039 | 0.12 | 0.55 |
| back angle | 0.8° | 1.8° | 0.08 | 0.17 |
| knee–toe | 0.036 | 0.098 | 0.36 | 0.89 |
| heel lift | 0.014 | 0.057 | 0.06 | 0.25 |
| bar–midfoot | 0.016 | 0.023 | 0.08 | 0.12 |
| bar range | 0.022 | 0.096 | 0.15 | 0.68 |
| hip drive | 0.7° | 2.5° | 0.12 | 0.37 |

All 49 values of z are below 1, so the uncertainties are not too small.
They are generous for random noise. Part of that is by design: the fixed
terms (bar rotation, heel drift, bar vs torso line, camera angle) are errors
that both copies share, so a retest cannot see them. Checking those needs
ground truth, such as a marker or a second camera, which we don't have. The
stated values are therefore a cautious upper bound, which suits the
"cannot assess before guessing" rule: borderline values go to cannot assess
rather than to a false verdict.

## Injected faults

No usable side-view video of a real faulty squat was found:
- qkb_8Bnim6k is too occluded, so everything comes out cannot assess;
- gccWAi1uqcY is a front/oblique view with edits.

`test_measure.py` therefore injects known faults into a copy of the main
video's pose and bar data, and checks that the measurement shows them clearly,
with the whole ± interval inside the rules.yaml fail band:

| Injected fault | Base value | After injection | Fail band |
|---|---|---|---|
| Hip 0.4 thigh higher around the rep-2 bottom | −0.035 ± 0.05 | −0.41 ± 0.09 | ≤ −0.15 |
| Heel 0.3 foot higher around the rep-3 bottom | +0.13 ± 0.17 | +0.43 ± 0.17 | ≥ 0.12 |
| Bar 0.6 foot forward over rep 3 | +0.38 ± 0.15 | +0.87 ± 0.15 | ≥ 0.40 |
| Torso turned 30° toward vertical early in the rep-4 ascent | +3 ± 5° | +29 ± 5° | ≥ 20 |
| Torso turned 30° toward horizontal early in the rep-4 ascent | +3 ± 5° | −26 ± 5° | ≤ −20 |
| Frozen 3 s bottom (synth_long_pause video) | 0.20 s | 3.2 s | pause |

**Limitation.** These tests cover the measurement and threshold logic. They
don't show that the pose model places points correctly on a real bad squat.
That is checked only on the videos above (none showing a clear fault), and
this is stated in the build note.

## Checked by eye

- **Knee vs toe:** drawn on 8 bottoms (main, 225 lb, facing left, paused).
  The knee sits ahead of the big toe by the measured amount in every case.
- **Bar path range:** the bar x minus the midfoot x was plotted over each rep:
  - Main r3 is close to vertical (0.15).
  - Main r4 drifts forward on the way up (0.36).
  - Facing left drifts diagonally from −0.4 to +0.25 foot (0.58). The drift
    is real.
  - The 225 lb path is mostly tracker noise, and its uncertainty of
    0.32–0.53 covers that.
- **Common sample depth:** on movement B the hip point is clearly about
  0.2 thigh above the knee line. The video's caption says "thighs parallel".
  The document's standard is stricter: the hip crease must go below the top
  of the knee (ref p.2, p.15). Our measurement follows the document, so these
  partial bottoms read as above parallel.

- **Bar ahead of midfoot on the main video is real.** At full resolution:
  - The heel and big-toe points sit at the back and front of the shoe, so
    midfoot is right to within a few pixels.
  - At each bottom the bar line passes about 30 px (~0.3 foot) ahead of it.
  - Standing, it is slightly behind.
- **Depth on the main video:** the hip sits just above the knee-centre line
  on all 5 bottoms (same as Step 4).
- **Paused reps:** the hip-height plot shows a flat bottom of about
  0.5–0.7 s; bounce reps are V-shaped. The earlier by-eye "1.2–1.8 s" was
  read from frames 0.6 s apart and included the slow approach.

## Problems found and fixed

| # | Problem | Evidence | Fix |
|---|---|---|---|
| 1 | Back angle wrong when the plate hides the shoulder | 225 lb: guessed shoulder sits *behind* the bar; 51–74° over 5 similar reps | Torso line to the bar centre (on the upper back) when the shoulder is not observed: 52–55°. Main video 46–62° → 58–62°. ±6° added for the bar not lying exactly on the torso line. |
| 2 | Hip drive noise ±10° on the main video | Same cause (guessed shoulder) | Same torso line at both moments: +2…+4 ± 3°. |
| 3 | Heel lift 0.32 foot on flat feet | facing-left: the whole foot moved 40 px up the image (camera moved) | Heel measured relative to the big toe: 0.09. |
| 4 | Heel lift 0.12–0.18 foot on the main video though heels are flat | The heel point drifts up the shoe as the ankle bends | ±0.12 foot fixed error added, so this cannot be reported as a fault. |
| 5 | Real pauses measured as 0.27–0.53 s | 2% of thigh is ~3 px, below the landmark noise | Band widened to 4% (rules.yaml updated): paused 0.53–0.67 s, bounce 0.13–0.33 s, frozen 3.2 s. |
| 6 | Bar rotation to the camera not counted | Plate is 0.5–0.7 m from the midline; 3° → ~3 cm | ±0.10 foot fixed error on bar over midfoot. |
| 7 | Angled camera not counted | Paused video: side-view ratio 0.39, about 46° off a true side view | View term added (above): paused back angle ± 3–4 → ± 9–10. |

## Decisions for Step 8

| # | Decision |
|---|---|
| D15 | A verdict needs the whole uncertainty interval on one side: **meets** if value ± uncertainty lies inside the meets band, **fails** if it lies inside a fail band, otherwise **cannot assess (borderline)**. This uses the per-value uncertainty instead of a fixed gap. |
| D16 | `no_pause_at_bottom` bands: the measured gap is bounce ≤ 0.33 s vs real pause ≥ 0.53 s. The current fail band (≥ 0.80 s) would call the real paused reps "borderline". Proposal: fails at ≥ 0.50 s. |
| D17 | Expected outcomes with D15: main-video depth → cannot assess (borderline, −0.04 ± 0.05 straddles the gap); main bar over midfoot → borderline or fails (+0.32…+0.47 ± 0.14); 225 lb bar rules → cannot assess (uncertainty too large). |
| D18 | Done: the view term is part of the uncertainty (fix 7). Step 8 also shows the estimated camera angle when it is over 30°. |
