# Step 8 — Rule engine check

Code: `backend/pipeline/assess.py`. Rules: `skill/rules.yaml` (read at run time).

```
python -m pipeline.assess <measure.json> <reps.json> <assess.json>
python -m pytest -q tests/test_assess.py      # saved files only, ~7 s
```

Outputs: `assess/<video>.assess.json`, one per evidence video. This is the
file Step 9 (Claude feedback) and Step 10 (API) read.

## How a verdict is made

For each rep and each of the 8 rules that can be judged from a side view:

| Situation | Verdict | Reason |
|---|---|---|
| Whole interval value ± uncertainty inside the **meets** band | meets_standard | — |
| Whole interval inside a **fails** band | does_not_meet_standard (with label, e.g. `paused`) | — |
| Interval crosses a band edge or lies in the gap | cannot_assess | `borderline` (+ `leaning` = band of the central value) |
| No measurement | cannot_assess | from Step 7: `rep_incomplete`, `low_visibility`, `bar_not_tracked` |

This is D15. A noisy measurement can't get a verdict that a clean one
wouldn't. The 9 rules that can't be judged from a side view are listed once
per video with their reason, a short "why", and a self-check tip.

Each verdict includes:
- the rule's standard and the timestamp (the bottom, or the frames used);
- the measurement as text (`+0.47 ± 0.15 foot lengths`), its interval, and
  the observed or estimated status of each input point;
- a plain-language list of where the ± comes from;
- the bands, marked **"implementation (our tolerance, not a number from the
  document)"**;
- feedback text and reference pages copied from rules.yaml;
- caveats:
  - the `partial_reason` for partial rules;
  - "leaning towards X" when the call is borderline;
  - the light-weight note from p.8 when the bar is forward.

Rep notes flag partial movements and a camera more than 30° off a true side view.

Video level:
- a headline and video issues (frame problems over 5% of the video, and
  skipped walk-outs);
- per rule: counts and an overall status. `meets_where_assessed` means
  some reps met the rule and the rest couldn't be judged, so it is not a
  full pass.

## Changes to rules.yaml

- **D16:** the `no_pause_at_bottom` fail band moves from ≥ 0.80 s to
  **≥ 0.50 s**. Measured: bounce reps take 0.13–0.33 s, real pauses
  0.53–0.67 s. The note is in the file.
- **New reason code `no_rep_assessed`**, for videos where no rep had its
  bottom in view.

## Results

| Video | Headline | Verdicts |
|---|---|---|
| Main (5 reps) | 5 complete reps assessed | **No fault on any rep.** Hip drive and no pause: meets 5/5. Knee–toe: meets 1, borderline 4. Bar path: meets 2, borderline 3 (r1 0.32, r4 0.36, r5 0.29 ± 0.1). Depth: borderline 5/5 (hip 0.04–0.10 thigh above the knee centre; see D17). Bar over midfoot: borderline 5/5 (+0.32…+0.47; r4 leans `bar_forward`, with the p.8 light-load caveat). Back angle: borderline 5/5 (58–62 ± 7, at the meets edge of 57). Heels: borderline 5/5 (heel-point drift, by design). |
| Paused (3 reps) | 3 complete reps assessed | **No pause: fails** on r1 (0.67 s) and r2 (0.60 s); r3 borderline (0.53 ± 0.07), leaning `paused`. Bar rules: `bar_not_tracked`. Knee–toe meets 3/3. Back angle, depth and hip drive borderline (camera ~46° off side, flagged). |
| Facing left (1 rep) | 1 complete rep assessed | **Depth meets** (+0.18 ± 0.07), **back angle meets** (43 ± 8), knee–toe meets. Bar path borderline leaning `bar_drift` (0.58 ± 0.13; real diagonal drift, seen by eye). Dwell 0.53 ± 0.07 borderline. |
| 225 lb occluded (5 reps) | 5 complete reps assessed | Bar rules cannot assess on all reps (uncertainty ±0.3–0.5 from tracker jitter). Knee–toe meets 4, no pause meets 4. Back angle borderline (±12–21, shoulder behind the plate). |
| Common sample | No complete rep; 6 partial movements assessed (bottom only) | **Depth fails on C, D, E** (`above_parallel`, −0.24…−0.27 ± 0.04–0.09); B, F, G borderline leaning `above_parallel`. Back angle meets on C, D. Whole-rep rules: `rep_incomplete`. Issues listed: body out of frame 34%, not side-on 18%, two people 10%. |
| Cluttered rack | No rep assessed: 10 movements seen, none with the bottom in view | All rules `no_rep_assessed`; walk-out at 9.9 s noted as skipped. |
| Legs only | No rep assessed: 1 movement seen | Body out of frame 66% of the video. |
| Synthetic copies | 5 reps / 3 + 1 partial | The 3 s frozen pause → **fails `paused`**. Other verdicts: see repeatability below. |

**Repeatability of verdicts.** The synthetic videos are re-encoded copies
of the main video, so the same rep was compared, excluding the edited pause:
- 63 rep-rule verdicts were compared.
- **None flips between meets and fails.**
- 10 change between a decided verdict and borderline. These values sit at a
  band edge: knee–toe +0.29…+0.34 against a 0.35 limit, bar path 0.29 against
  0.30, and hip drive.

A value close to a boundary can land on either side of "decided" from one
recording to the next. That is how the interval rule is meant to work: it
can move a verdict to cannot assess, but not to the opposite verdict.

**Common sample: "fails depth" vs the video's caption.** The caption says
"thighs parallel". The document's standard is stricter: the hip crease must
go below the top of the knee (ref p.2, p.15). By eye, the hip point sits
clearly about 0.2 thigh above the knee line, so following the document this
is a real `above_parallel`. The feedback cites the document's causes (ref
p.33, p.35).

## Tests (`tests/test_assess.py`, 23)

- **Interval rule:** 5 cases (inside meets, straddling meets, inside fails,
  straddling fails, in the gap).
- **Single source of truth:** loosening the depth band in a copy of the
  skill changes the verdicts, with no code change.
- **Each verdict is complete:** standard, timestamp, ref pages, feedback
  matching rules.yaml, ± text, uncertainty note, inputs, the
  "implementation" origin, the partial caveat, and all 9 not-assessable
  rules listed.
- **Expected outcomes:** the five video results above (main, paused, facing
  left, 225 lb, common sample) and the two no-rep videos.
- **Injected faults → fails with the right label:** hip raised →
  `above_parallel`, heel raised → `heels_up`, bar forward → `bar_forward`.
  In each case only the injected rep fails.
- **Repeatability:** the re-encoded copies never flip a verdict between meets and fails.
- **Mutation check:** judging the central value instead of the interval
  makes 6 tests fail.

## Known limits

- **No real faulty squat on video.** Faults are shown on the common sample
  (depth), the paused video (pause), and injected faults (heel, bar,
  depth, hip drive in Step 7). The pose model hasn't been checked on, for
  example, a real heel lift.
- **Heels on the main video are always borderline.** The ±0.12 foot
  heel-point drift is larger than the meets band (≤ 0.05), so `heels_down`
  can only give meets with a very clean heel point. Real lifts of more than
  about 0.3 foot still fail. This is deliberate: cannot assess is better
  than a false meets.
- **Overall status per rule** is a simple roll-up (any fail → fails).
  Step 9 phrases it for the user.
