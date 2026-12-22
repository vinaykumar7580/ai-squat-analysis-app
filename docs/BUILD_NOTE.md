# Build note

## What it does

The app takes a side-view barbell squat video and runs it through these
steps:

1. **Find the lifter's joints** in every analysed frame.
2. **Track the bar** through the near plate.
3. **Find each rep** and its bottom.
4. **Measure** eight things and give each one a ± uncertainty.
5. **Judge** each rep against the rules taken from the reference document.
6. **Word the feedback.**

The result page shows:
- the video with a synchronised overlay of joints and bar path;
- a timeline of the reps;
- a rules × reps grid;
- one card per finding, with the verdict, timestamp, measurement ± and
  explanation, feedback and page references.

The upload → analysis → annotation → feedback flow runs end to end on a newly
uploaded video. Nothing is mocked.

## Architecture

```
React (Vite, TS, Tailwind) ──HTTP──► FastAPI ──► job folder on disk (no DB)
   upload with progress               │ single worker thread, queue position + ETA
   polls status every 1 s             ▼
   result page + canvas overlay   prepare  ffmpeg: H.264, ≤ 30 fps, ≤ 1280 px, rotation applied
                                  pose     RTMPose-m (Halpe-26) + YOLOX-s, ONNX on CPU
                                  reps     per-frame quality gates → stretches → depth signal → reps
                                  bar      Hough circles on the near plate + Viterbi smoothing
                                  measure  8 metrics, Monte Carlo ± view-angle uncertainty
                                  assess   rule engine reading skill/rules.yaml (interval logic)
                                  feedback Gemini, given SKILL.md + rules, with a strict validator;
                                           falls back to rules.yaml text
```

### The skill

The reference document became a skill in two files under `skill/`. Both are
inspectable and can be updated without touching code.

- **`skill/rules.yaml`** is the single source of truth. It holds 17 rules:
  - 8 can be checked from a side view;
  - 9 cannot, and always return "cannot assess", each with a self-check tip.

  Each rule records:
  - reference pages (1–35);
  - the document's wording;
  - the measurement used;
  - the decision bands;
  - feedback text for each outcome.

  Every number is tagged:
  - `origin: document` when the number is in the text (e.g. ~45° back angle,
    ref p.22);
  - `origin: implementation` when it is our own measurement tolerance.

  The UI and the feedback never present a tolerance as a document
  requirement.
- **`skill/SKILL.md`** holds the instructions for the AI agent and is its
  system prompt. It covers how to word findings and what it must never do:
  change a verdict, invent a number, or cite a page that isn't given.

The engine reloads `rules.yaml` for every job. Editing a band or a feedback
line therefore changes the next result, with no restart. To re-judge an
existing job from its saved pose and bar data:

```
POST /api/jobs/<id>/reassess?ai=false
```

### How verdicts are decided

The decision uses the measured value **and its ± uncertainty**:
- **Meets** or **does not meet** only when the whole interval lies inside
  one band.
- **Cannot assess** in every other case, with a reason:
  - `borderline`, together with the side it leans to;
  - `low_visibility`, `bar_not_tracked`, `not_side_view` or
    `rep_incomplete`.

This is how the brief's "unassessable rather than invented precision" is put
into practice.

### Observed vs estimated

Every landmark and bar position is labelled observed or estimated. A point is
estimated when:
- its score is low;
- the frame is held;
- it sits inside the plate;
- the bar is interpolated across a gap of 0.3 s or less.

The overlay draws estimated points hollow and dashed. Each measurement lists
which of its inputs were estimated, and estimated inputs widen its ±.

## Model and tool choices

| Choice | Why | Instead of |
|---|---|---|
| RTMPose-m Halpe-26 + YOLOX-s (rtmlib, ONNX Runtime, CPU) | Heel and big-toe points, which midfoot and heel-lift need; good on side views; runs on CPU | MediaPipe Pose: tried in Step 3; on the main video it put the skeleton upside down (feet at the plate, shoulders at the knees) while marking those points visible (`evidence/pose_model_comparison.jpg`) |
| Plate tracking with Hough circles + Viterbi | In a side view the bar points at the camera, so the plate centre is the bar. No training data needed | A trained bar detector: no labelled data within the time box |
| Rules engine in Python + LLM only for wording | Verdicts and numbers are deterministic and testable. The LLM can't change them; a validator checks every reply | LLM judging the video or the numbers: not verifiable, and the brief warns against generic model advice |
| Gemini `gemini-3.5-flash-lite` | Free tier available. No Claude API credits on this account | Claude API: preferred, but not available on this plan |
| FastAPI + one worker + job folders | The smallest setup that gives progress, ETA, refresh-safe links and 24 h cleanup | Celery, Redis or a database: not needed for one machine |
| React + canvas overlay over the real video | Overlay synchronised with the playing video; toggles; observed vs estimated visible | Rendering an annotated MP4: slower, and fixed |
| 2D overlay, not 3D | The data is 2D from one camera; a 3D figure would show depth that was never measured | — |

## Time spent

**About 6 hours** of build time on 22 Dec 2026. Commit times run from 17:30
(initial commit) to 23:25 (Step 11), followed by the run script and these
notes. That is at the top of the 4–6 h box. It includes the evidence work:
9 test videos, check images and 95 automated tests.

## Costs

| | Cost |
|---|---|
| Build: AI assistant | Claude Code on a Claude Pro subscription (flat monthly fee). No per-token API spend |
| Build: AI feedback during development | Gemini free tier: $0 |
| Hosting | $0: runs locally (see below) |
| **Per video: compute** | CPU only. About **3.2× the video length** on a laptop. The 44 s main video took 141 s: pose 83 s, bar 24 s |
| **Per video: LLM** | One Gemini call of about **18k input + 4k output tokens**; a second call only if the first reply fails validation. $0 on the free tier. On a paid tier it is that token count × Google's current Flash-Lite price |

### Hosting constraint

Free Hugging Face accounts can no longer create Docker Spaces; a paid plan is
required. Free hosts with 512 MB of memory are too small for the pose models.
The app is therefore a **reproducible local launch**:
- `bash start.sh` sets up Python, the models and the frontend, then serves
  everything on one port;
- it runs with or without a Gemini key.

## Key trade-offs

- **Honest "cannot assess" over coverage.** On the main video:
  - 13 of 40 rep-rule checks are decided (meets); 27 are cannot assess;
  - the plate hides the shoulder, so the back angle rests on an estimated
    point;
  - several values sit near a band edge.

  More verdicts would have needed invented precision.
- **Our tolerances are explicit.** The document gives few numbers. The bands
  are labelled as our measurement tolerances, and they are kept in one file
  so they can be tuned.
- **Per-frame quality gates instead of rejecting a video.** The common
  sample:
  - has no barbell;
  - switches camera angles;
  - has several people in some shots.

  So each frame is judged usable or not, and only usable stretches are
  analysed.
- **The LLM only words the feedback.** It never makes a decision. If Gemini
  is down, slow or wrong, the rules text is used and the page says which
  source was used.
- **One worker, CPU only.** Simple and predictable. Jobs queue rather than
  compete for the CPU.

## Behaviour when information is missing

| Situation | What happens |
|---|---|
| Rule can't be seen from the side (gaze, stance width, knees out, grip, …) | Always "cannot assess", listed under *Not checked from this video* with a self-check tip and page refs |
| No barbell (common sample) | Bar rules: cannot assess (`bar_not_tracked`). Body rules are still assessed |
| Joints hidden or low-confidence at the bottom | `low_visibility`. Estimated points widen the ± |
| Camera not side-on | Stretch marked `not_side_view`; the view-angle term widens angle and depth uncertainty |
| Rep cut off by the clip | Partial movement; only bottom-only metrics if the bottom was seen |
| Value near a band edge | `borderline`, with the leaning direction |
| Nothing usable (legs-only video) | "No rep could be assessed", plus the main frame problems and filming advice |
| Unreadable file, too long, too short | Clear error before or after upload; nothing is half-shown |

## Known limitations

- **No real faulty squat was verified on video.**
  - Faults are shown on the common sample (depth), the paused video (pause)
    and injected faults.
  - The pose model hasn't been checked against a ground-truth set, only by
    eye on frames (`evidence/LANDMARK_CHECK.md`).
- **The shoulder is often hidden by the plate** in a true side view. The
  back angle then falls back to the hip→bar line and carries more
  uncertainty.
- **The tolerances are judgement calls.** They are tuned on a handful of
  videos and not validated against coaches.
- **Single camera, 2D.** Out-of-plane error is estimated from the view angle,
  not measured.
- **Speed.** About 3× real time on a laptop CPU; videos are limited to 180 s.
- **AI text checks catch structural errors, not every contradiction.** For
  example, "depth looked fine" on a borderline rep could get through. The
  verdict shown always comes from the engine, not from the text.
- **Testing.** Tested in Edge (Chromium) on desktop and at phone width, not
  in Safari or Firefox.
- **Local hosting only.**

## Evidence

All under `evidence/`, one write-up per step:

| What | File |
|---|---|
| Test videos and why each is hard | `VIDEOS.md` |
| Landmark placement, checked on frames | `LANDMARK_CHECK.md`, `landmark_check/*.jpg` |
| Rep detection | `REPS_CHECK.md` |
| Bar path | `BAR_CHECK.md` |
| Measurements and uncertainty, including injected faults | `MEASURE_CHECK.md` |
| Rule engine and source grounding | `RULES_CHECK.md` |
| Final feedback, AI and rules text, with the validator | `FEEDBACK_CHECK.md` |
| API, timings and a real run | `API_CHECK.md` |
| UI browser checks and screenshots | `UI_CHECK.md` |

The verdict outputs for every video are in `assess/` and `feedback/`. They
include the **common sample** and the difficult or unsuitable videos:
- `unsuitable_legs_only`;
- `rack_cluttered_80kg_5reps`;
- `rack_occluded_225lb_5reps`;
- `paused_backlit_3reps`.
