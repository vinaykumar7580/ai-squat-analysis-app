# Step 6 — Barbell tracking check

Code: `backend/pipeline/bar.py`. Images: `backend/tools/draw_bar.py` (overlay
sheets), `backend/tools/plot_bar.py` (x/y over time).

```
python -m pipeline.bar <video> <pose.json> <reps.json> <bar.json>
python -m tools.draw_bar <video> <bar.json> <pose.json> <sheet.jpg> --times ...
python -m tools.plot_bar <bar.json> <plot.png>
python -m pytest -q          # includes tests/test_bar.py (needs the videos)
```

## What is tracked

In a side view the bar points at the camera, so **the bar = the centre of the
near plate**. The tracker reports per analysed frame the centre (pixels), the
plate radius and a source: `observed` (a circle was seen in this frame),
`interpolated` (gap ≤ 0.3 s, estimated from neighbours) or `none`.

## How it works

1. **Search window** around the near-side shoulder (the bar sits on the
   upper back), rescaled so one thigh = 80 px. Only frames inside usable
   segments from Step 5 are searched.
2. **Circle candidates** with `cv2.HoughCircles`, in two passes: pass 1
   finds the plate's size in this camera shot; pass 2 only accepts circles
   of that size ±15%. This removed jumps to the small plate stored behind
   the lifter, the elbow and other round shapes.
3. **Smooth path:** a Viterbi pass picks one candidate (or none) per frame:
   realistic bar speed (≤ 2.5 thigh/s) is free, jumps, size changes and
   distance from the shoulder cost. Single-frame jumps (> 0.12 thigh from
   the running median of 5) are dropped.
4. **Is it really a bar?** Per segment: found in ≥ 60% of frames, near the
   shoulder (≤ 1.3 thigh, loose because the shoulder itself is hidden by
   the plate and guessed low), and moves up/down with the shoulder
   (correlation ≥ 0.6). Otherwise `bar_found=false` with a reason and no
   positions are output.
5. **Uncertainty:** `jitter` = 90th percentile distance of observed centres
   from a 5-frame moving average, per segment and per rep, in thigh lengths.

## Results

| Video | Bar found | Observed / interpolated | Jitter (thigh) | Moves with shoulder (corr) |
|---|---|---|---|---|
| Main 130 kg × 5 | ✅ | 93% / 3% (each rep 97–100%) | 0.05 (~8 px) | 0.99 |
| Facing left | ✅ | 87% / 6% (rep 97%) | 0.06 | 0.99 |
| Edit: mid-rep start | ✅ | 98% / 2% | 0.05 | 0.96 |
| Edit: 3 s pause | ✅ | 94% / 3% | 0.05 | 0.99 |
| 225 lb, rack occluded | ✅ | 60% / 32% | **0.25** (0.21–0.34 per rep) | 0.96 |
| 80 kg, cluttered rack | ✅ 5 of 8 segments | 60–98% | 0.06–0.24 | 0.93–0.99 |
| Paused, angled camera | ❌ `bar_not_visible` | 9% | — | — |
| Legs only | ❌ `bar_not_visible` (bar out of frame) | 0% | — | — |
| Common sample | ❌ `bar_not_visible` (no barbell) | 0–29% | — | — |

Images: `bar/<video>.jpg` (overlay sheets, green = observed, orange =
interpolated, cyan = shoulder, white = path) and `bar/<video>.png` (x/y
over time).

**Checked by eye** on the overlay sheets: on the main, facing-left, 225 lb
and 80 kg videos the circle sits on the plate and the centre on the sleeve
at standing, mid-descent, bottom and ascent of every rep shown. The main
video's path is a near-vertical line.

## Problems found and fixed

| # | Problem | Fix |
|---|---|---|
| 1 | Tracker skipped about every third frame | "No bar" frames reset the movement cost, so skipping was cheaper than following. Normal bar speed is now free; only jumps cost. |
| 2 | False bars on legs-only and the common sample (no bar visible) | Pass 2 only accepts the plate's size; with no stable plate, the segment fails the ≥ 60% check. An edge-strength check was tried first and did **not** separate them (0.36 vs 0.33–0.61), so it was removed. |
| 3 | Main video, standing: jumps to the small blue plate behind the lifter and to the elbow | Two-pass plate size (above). |
| 4 | Main video rejected as "not at shoulder" | The shoulder is hidden by the plate and the model places it at the plate's lower edge (1.15 thigh from the centre). Limit loosened to 1.3; the shoulder-correlation test does the real work. |

## Limits

- **Angled camera (paused video):** the near plate appears ~1.5 thigh from
  the body. The tracker does not search that far on purpose: with an angled
  camera, "bar over midfoot" measured from the plate would be wrong by a
  large amount. Result: bar rules "cannot assess".
- **Plate behind a rack upright (225 lb):** the centre scatters ±40 px when
  standing. The bottom positions look right, but the jitter is reported so
  Step 8 can widen the uncertainty or refuse path rules.
- **Plate cut by the frame top:** when the centre leaves the frame (paused
  video standing, end of the facing-left video) there is no observation.
- The camera can move (main video: bar x drifts 260 → 330 px over the set).
  As decided in D8, Step 7 measures the bar relative to the midfoot, never
  raw pixels over time.

## Decisions for later steps

| # | Decision | Step |
|---|---|---|
| D12 | Bar measurements use only `observed` or `interpolated` frames, and carry the rep's `jitter_thigh` as uncertainty. Bar rules return cannot_assess (reason: bar_not_visible) when the segment has `bar_found=false` or the rep's `tracked_share` < 0.8. | 7 / 8 |
| D13 | A jitter cut-off for `bar_path_vertical` (whole-rep horizontal range) is needed; the 225 lb video (0.25 thigh) should probably be "cannot assess" for path, while bar-over-midfoot at the bottom may still be assessable. Decide with the measured values in Step 7. | 7 / 8 |
| D14 | Show interpolated bar points differently from observed ones in the UI (observed vs estimated, as the assignment asks). | 11 |
