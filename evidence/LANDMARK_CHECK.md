# Step 4 — Landmark check

**What was checked:** whether the pose landmarks (RTMPose-m Halpe26 + YOLOX-s,
see `backend/pipeline/pose.py`) sit on the right body parts, on all three test
videos, by drawing them onto frames and looking.

**Tool:** `python -m tools.draw_landmarks <video> <pose.json> <out.jpg> --frames ... | --times ...`
(run from `backend/`). Green dot = score ≥ 0.5, red = score < 0.5, cyan =
near side, grey = far side, yellow box = person box (thick when the
detector ran on that frame).

| Image | Shows |
|---|---|
| `landmark_check/heavy_bottoms.jpg` | Bottom frame of each of the 5 reps (main video) |
| `landmark_check/heavy_phases.jpg` | Standing, descent, bottom, ascent, re-rack walk (main video) |
| `landmark_check/common_side.jpg` | 12 frames from the side-view stretches of the common sample |
| `landmark_check/common_hard.jpg` | Title cards, front views, close-ups, several people, talking head |
| `landmark_check/legs_only.jpg` | Unsuitable video, including the frames flagged as "2 people" |
| `pose_model_comparison.jpg` | Why MediaPipe was replaced (Step 3) |

## Main barbell video — landmarks are correct

- At all 5 rep bottoms (frames 192, 358, 574, 846, 1108) the near-side
  (right) **hip, knee, ankle, heel and big toe sit on the body**. Zoomed at
  full resolution: knee on the knee joint (top of the sleeve), hip inside
  the hip/buttock, ankle on the ankle, heel at the back of the shoe,
  big toe at the front.
- Through the movement (standing → descent → bottom → ascent) the skeleton
  follows the body with no flips or jumps. Hip height over time shows 5 clean
  dips (checked in Step 3).
- The **shoulder is hidden behind the plate** from mid-descent to mid-ascent.
  Its position is a plausible guess, and it is correctly low-confidence there.
  When standing, the shoulder is visible below the plate and scores 0.54+.
- 41–44 s is the walk back into the rack (lifter steps forward and bends
  into the hooks). Not a rep.

## Common sample

- **Side-view stretches** (80–88, 93–96, 127–130, 134–136, 141–144 s): the
  skeleton follows the body well, body score 0.70–0.83. Where the feet leave
  the bottom of the frame (80.5 s, 128 s) the foot points drop to red.
- **Title cards / black frames:** no person detected. Correct.
- **Front views:** the model is *confident* (body score 0.82–0.85), so the
  score cannot reveal a wrong camera angle.
- **Close-ups of knees, feet and thighs:** a partial skeleton on the visible
  limbs, some with confident scores.
- **Several people (104–124 s):** detected (2–3 people). The tracker stays on
  one person, but not always the biggest.
- **Talking head:** scattered points, body score 0.30.

## Unsuitable video (legs only)

- 0–4.9 s: no person (empty gym). 4.9–5.4 s: lifter walks in; 8 frames show
  a brief duplicate detection ("2 people").
- Afterwards hip and knee land on the legs with moderate confidence (~0.5),
  but the **shoulders are above the frame and the feet are off the bottom**
  (red). The score alone would not reject this video; the framing check must.

## Measured facts used by later steps

**1. Score does not cleanly separate observed from estimated.**
Main video, near side:

| Point | Deep frames (shoulder behind plate) | Standing frames |
|---|---|---|
| shoulder | 0.30 – 0.46 (100% < 0.5) | 0.54 – … (median 0.64) |
| hip | 0.43 – … (median 0.53, **28% < 0.5**) | median 0.73 |
| knee | median 0.60 | median 0.78 |
| ankle / heel / toe | median 0.60 – 0.63 | median 0.82 – 0.84 |

The hidden shoulder (≤ 0.46) and the clearly visible hip at depth (≥ 0.43)
overlap, so no single score threshold works.

**2. The view check works, but only over a stretch of frames.**
(left–right shoulder and hip spread) / torso length:

| Segment | Median | Max |
|---|---|---|
| Common sample, front views | 0.51 – 0.58 | up to 8.4 |
| Common sample, side views | 0.07 – 0.13 | 0.15 |
| Main barbell video (side) | 0.23 | **0.47** |

Single frames of the true side-view barbell video exceed the planned 0.35
threshold (both shoulders are guessed behind the plate), so judging frame by
frame would wrongly reject them. A ~1 s rolling median with 0.35 separates
all segments correctly.

**3. Depth on the main video will be borderline.**
At the bottom the hip point is 3–5 px *above* the knee point (thigh ≈ 167 px,
so −0.02 to −0.03 thigh lengths). With the Step 1 bands (meets ≥ +0.02,
fails ≤ −0.15) every rep lands in "cannot assess (borderline)". By eye the
hip crease looks slightly below the top of the knee. The knee landmark is the
joint centre and the top of the kneecap sits above it, so the conservative
band may be stricter than the document requires. Revisit in Step 8; do not
loosen it without evidence.

## Decisions for later steps

| # | Decision | Step |
|---|---|---|
| D1 | Choose the near side **per usable stretch**, not per video (the whole common sample says "left"; the side stretches must be checked individually). | 5 |
| D2 | A frame is usable only if: one person, side view (rolling-median spread ≤ 0.35), and shoulder, hip, knee, ankle, heel and toe all inside the frame. Only count reps inside usable stretches. | 5 |
| D3 | Exclude frames with more than one person instead of guessing which one is the lifter. | 5 |
| D4 | "Observed" vs "estimated": a point inside the tracked plate circle is **estimated** whatever its score; otherwise use score ≥ 0.4 (not 0.5). | 6 / 7 |
| D5 | The re-rack walk (and any walk-out) must not count as a rep: a rep needs a hip drop of a meaningful share of thigh length and a return to standing. | 5 |
| D6 | Depth band review with the knee-centre vs. top-of-patella offset in mind. | 8 |
