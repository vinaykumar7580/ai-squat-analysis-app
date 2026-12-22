# Step 5 — Rep detection check

Code: `backend/pipeline/reps.py` (gates read from `skill/rules.yaml →
quality_gates`). Plots: `backend/tools/plot_reps.py`.

```
python -m pipeline.reps <pose.json> <reps.json>
python -m tools.plot_reps <reps.json> <plot.png>
```

## How it works

1. **Frame checks:** each analysed frame is usable, or gets the first failing
   reason: `no_person`, `multiple_people`, `low_confidence`,
   `body_out_of_frame`, `hip_or_knee_hidden`, `not_upright`, `camera_cut`.
2. **Stretches:** runs of usable frames (gaps ≤ 0.3 s bridged, camera cuts
   split, < 1 s dropped). **The camera view is judged per stretch**: median
   left–right spread / torso length ≤ 0.35, else the whole stretch is
   `not_side_view`.
3. **Per stretch:** near side (higher leg-chain score), facing direction (toe
   vs heel), thigh length.
4. **Depth signal** = (knee height − hip height) / thigh length, near side,
   per frame: about +1 standing, 0 at parallel, negative with the hip below
   the knee.
5. **Reps:** minima of the depth signal that fall by ≥ 0.3. *Complete* = starts
   and finishes standing (signal ≥ 0.75) inside the stretch. Others are
   *partial movements* (labelled A, B, C…) with a reason, plus
   `bottom_in_view`: the lowest point was seen, with ≥ 0.3 s of usable video
   on both sides of it.
6. **Rejected:** a movement in which the foot travels > 0.5 thigh lengths
   (walk-out, unrack, stepping) is not a squat; it is listed under `rejected`
   with reason `feet_moved`.

Regression test: `cd backend && python -m pytest -q` (runs on the saved pose
files in `evidence/pose/`, about 10 s, no models needed).

## Results

| Video | Usable frames | Complete reps | Partial movements |
|---|---|---|---|
| Heavy 5 reps | 100% | **5** (bottoms at 6.3, 11.9, 19.2, 28.2, 36.9 s) | 0 |
| Legs only | 19% (64% body out of frame) | **0** | 1 (cut off) |
| Common sample | 22% | **0** | 8 |

Plots: `reps/barbell_side_heavy_5reps.png`, `reps/common_sample.png`,
`reps/unsuitable_legs_only.png`.

**Main video:** bottom frames match the ones picked by eye in Step 4 within
2 frames (190/358/576/846/1108 vs 192/358/574/846/1108). The re-rack at
~39 s is correctly not a rep. Bottom depth signal +0.01 to +0.08 (hip
centre just above knee centre), the same borderline-depth finding as Step 4.

**Common sample:** checked every partial movement by eye
(`evidence/landmark_check/` style frames, 18 frames):

| Partial | Time | What it really is | Detector says |
|---|---|---|---|
| A | 10.9–11.6 s | A **lunge** in the intro montage | cut off at end, bottom not in view |
| B | 80.8–88.7 s | Squat down from standing, **held at the bottom** until the shot cuts | cut off at end, bottom in view |
| C | 92.6–96.1 s | Held bottom, then stands up | cut off at start, bottom in view |
| D–H | 128–137 s | Half squats and pulses around parallel, never standing in between | did not start/finish standing |
| — | 140–144 s | Held bottom for the whole shot | no movement (correct) |

**Conclusion: the common sample contains no complete rep (standing → bottom
→ standing) inside one continuous full-body side-view shot.** It cuts
between camera angles mid-rep. Several partial movements do show a clear
bottom position.

## Problems found and fixed during this step

| # | Problem | Evidence | Fix |
|---|---|---|---|
| 1 | Main video split in two and rep 2 cut short by a 0.6 s "not side view" blip | Right after a detector run, the guessed far-side shoulder/hip jumped apart (spread 0.06 → 0.40) though the camera never moved | View is judged per stretch (median), not per frame |
| 2 | Push-up and lunge frames in the intro counted as reps | Hip below knee while "standing", knee at ankle height | `not_upright` frame check: shin roughly vertical, hip not > 0.5 thigh below knee |
| 3 | Half-squat "pulses" counted as full reps | Hip moved between 0.6 and 0.2 thigh above the knee, never standing | Rep must start and finish standing, else partial |
| 4 | **The clearest common-sample squat (80–89 s) was missed** | The camera zooms/pans during the squat: hip height in pixels barely moved (470 → 490 px) while the knee moved 170 px | Switched from hip height in pixels to the depth signal, which is unaffected by camera motion |
| 5 | A squat held until a camera cut was invisible to peak finding | No rise after the bottom inside the stretch | Signal padded at stretch edges; becomes a partial movement "cut off at end" |

## Second round: harder videos (added after review)

Four more side-view videos and two edited copies of the main video. Rep
counts and bottom times were first counted **by eye** on frame sheets
(every 0.6–1 s), then compared with the program.

| Video | By eye | Before fixes | After fixes |
|---|---|---|---|
| `facing_left_1rep` (sXRmhSlDLRw), clean, faces left | 1 rep, bottom ~6 s | 1 ✅ | 1 ✅ (6.1 s) |
| `rack_occluded_225lb_5reps` (Guijz7yhJtA), plate hides head + torso at the bottom | 5 reps, ~10.8 / 14.6 / 18.4 / 23.6 / 29.3 s | 0 complete, 8 halves ❌ | **5** ✅ (10.7 / 14.3 / 18.4 / 23.6 / 29.1 s) |
| `paused_backlit_3reps` (Yb-L5XW-ZVI), paused reps, backlight, bag in view | 3 reps, pauses 2.4–4.2 / 10.2–11.4 / 19.8–21.6 s | 0 ❌ | **3** ✅ (3.1 / 10.9 / 20.4 s) |
| `rack_cluttered_80kg_5reps` (8xxdbR72Tl8), selfie, walk-in, unrack, rack parts | 5 reps, ~22 / 26 / 32 / 38 / 45.5 s | 0 ❌ | 0 complete, 10 halves, no bottom claimed, unrack rejected ⚠️ (honest "cannot assess") |
| `synth_midrep_cut`: main video from 5.6 s (halfway down rep 1) | 1 partial + 3 complete | — | ✅ |
| `synth_long_pause`: rep-2 bottom frame held 3 s | 5 reps, rep 2 holds the pause | — | ✅ rep 2 = 10.9–16.1 s |

The main video, legs-only video and common sample give the same results as
before the fixes.

### Problems found and fixed

| # | Problem | Evidence | Fix |
|---|---|---|---|
| 6 | 225 lb video: lifter lost at every bottom | The plate covers head and torso; YOLOX finds **no person** although the legs are clear | Step 3 (`pose.py`): if the detector misses but the pose model saw a confident body (score ≥ 0.35) in the previous frame, keep following the lifter (`held: true`) for at most 3 s after the last detection |
| 7 | A bag and rack parts counted as a second person, so the whole video was rejected | Detector boxes on a gym bag (Yb) and on 30–40 px rack hooks (8xxdb) | Step 3: boxes shorter than 15% of the frame are ignored; a second box counts as a person only if the pose model finds a confident body in it (score ≥ 0.5); a missed lifter is no longer replaced by whatever small box remains |
| 8 | Paused reps split in two at the bottom, marked "camera cut" | Near side flips left ↔ right at the bottom (both legs overlap); the cut check compared the left hip with the previous right hip | The camera-cut check compares the **same leg** as the previous frame |
| 9 | The **unrack counted as a rep** (8xxdb, 9.9–12.6 s) | Ducking under the bar lowers the hips; foot travel 1.47 thigh vs ≤ 0.09 in all 19 real reps | Movements with foot travel > 0.5 thigh are `rejected: feet_moved` |
| 10 | Half-rep pieces claimed their bottom was seen when the real bottom was hidden | 8xxdb: at 31.3 s the "bottom" was reported; by eye the hip is still descending until ~31.8 s, behind the plate | `hip_or_knee_hidden` frame check (near-side hip or knee score < `min_landmark_visibility` 0.4; good videos stay ≥ 0.43 at every bottom), and `bottom_in_view` needs ≥ 0.3 s of usable video on both sides |

### Remaining limits

- **8xxdb gets no assessable rep.** The plate and rack hide the hip at every
  bottom for 0.5–0.8 s. The app will say "cannot assess", which is the right
  answer for this recording.
- **Paused video is near the side-view limit:** median spread ratio 0.341
  against the 0.35 limit; the camera is slightly angled. Angle-based rules in
  Step 8 should report more uncertainty when the ratio is close to the limit.
- The pause test uses a frozen frame (perfectly still). The real paused
  video confirms pauses of ~1.2–1.8 s stay inside one rep.

## Decisions for later steps

| # | Decision | Step |
|---|---|---|
| D7 | Bottom-position rules (depth, back angle, knee vs toes, heels) may be assessed on **any movement with `bottom_in_view`**, including partial ones. Whole-rep rules (bar path, hip drive, pause at bottom) need a **complete** rep. | 8 |
| D8 | **The camera can move.** Never use raw pixel positions over time. Bar path and bar-over-midfoot must be measured **relative to the foot** (midfoot), which is fixed on the floor. | 6 / 7 |
| D9 | Report the common sample honestly: "0 complete reps; N partial movements; the video cuts between camera angles mid-rep". | 9 / 11 |
| D10 | Known limit: squats shallower than a ~0.3 change in the depth signal (very shallow quarter squats) are not detected as reps at all, so they cannot be flagged as too shallow. | Build note |
| D11 | `feet_moved`, `hip_or_knee_hidden` and `held` frames must be shown to the user as reasons (not silently dropped). Points on `held` frames are model estimates. | 10 / 11 |
