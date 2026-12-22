# How I used AI

**Tools:**
- **Claude Code**, an agentic coding assistant in VS Code, did most of the
  building.
- **Gemini** runs inside the app to word the feedback.

**How the work was organised:**
- I split the work into 13 steps: skill, videos, pose, landmark check, reps,
  bar, measurements, rules, feedback, API, UI, run setup and docs.
- After every step the agent stopped, and I reviewed the step before the next
  one.
- Every step had to produce evidence (images, numbers, tests) as well as
  code.

## What I delegated

- **Turning the document into the skill.** The agent read the 35 reference
  pages and wrote:
  - `rules.yaml`, with 17 rules, page citations, side-view assessability and
    feedback text;
  - `SKILL.md`, the instructions for the agent.
- **Finding and screening test videos.** It looked at frames of candidate
  YouTube videos and kept the ones that were hard in different ways.
- **Writing the pipeline code:** pose, reps, bar tracking, measurements and
  the rule engine, with tests.
- **Writing the API, the job queue and the React UI.**
- **Writing the check tools:**
  - landmark and bar overlays on frames, and rep plots;
  - a Playwright browser check.
- **First drafts of the write-ups** in `evidence/` and these notes.

## What I inspected

- **The skill against the PDF.**
  - Each rule's page citation, using reference pages 1–35, not PDF pages.
  - That no rule claims a number the document doesn't contain. This is why
    every number in `rules.yaml` carries `origin: document` or
    `origin: implementation`.
- **Landmarks on real frames:** at every rep bottom of the main video, and
  on hard frames from the common sample. This is how MediaPipe was dropped
  for RTMPose: on the main video it drew the skeleton upside down (feet at
  the plate, shoulders at the knees), yet scored those points as visible.
  Its confidence scores alone would not have shown the problem.
- **The bar path, drawn over frames and plotted over time.** This led to the
  two-pass plate-size filter, after the tracker jumped to a spare plate behind
  the lifter.
- **Every verdict table across the 9 videos,** and whether each "cannot
  assess" had the right reason.
- **The AI feedback, read finding by finding** against its verdict and
  measurement. See the mistake below.
- **The UI in screenshots** at desktop and phone width, and by clicking
  through it on a real upload.

## A meaningful mistake I caught and corrected

**The AI feedback contradicted the verdicts, and it looked convincing.**

In the first real Gemini runs, every reply was valid JSON and read naturally.
Reading the findings one by one against their verdicts showed the problem.

- **The first problem:** on *borderline* findings (verdict "cannot assess",
  too close to call), the model had copied the rule's **"meets" feedback**.
  - Example: main-video depth, −0.07 ± 0.05 thigh lengths, borderline.
  - Gemini's text said: "Hip crease dropped below the top of the knee —
    full depth".
  - A user would have read that as a pass, even though the measurement
    couldn't support one.
- **The second problem:** it also left out the measured values.

**Fix** (`backend/pipeline/feedback.py`):
- **Two explicit output rules in the prompt:**
  - use the feedback text for the actual verdict only;
  - always state the measured value.
- **Two new validator checks:**
  - reject text that matches another verdict's feedback;
  - reject a missing measured value.

  These sit alongside the existing checks: the exact (rep, rule) pairs,
  unchanged results, allowed pages and numbers only, and the not-checked
  list.
- **Result:**
  - against the saved first-run replies, the new validator flags **64
    problems across 4 of 6 videos**;
  - on the rerun, all 6 videos passed: 5 on the first try, 1 after its
    single retry;
  - if a reply still fails, the app uses the rules-document text and labels
    it.

**The lesson:** the model's output was fluent and well-formed, and still
wrong in the way that matters most: it presented an uncertain result as a
pass. It is now caught by code, not by hoping the prompt is followed.
Details: `evidence/FEEDBACK_CHECK.md`.

## Other errors caught along the way

- **An over-confident write-up.** A draft of `RULES_CHECK.md` said
  re-encoded copies of a video gave "the same verdicts". Re-checking the
  numbers showed:
  - 10 of 63 verdicts move between decided and borderline;
  - 0 flip between meets and fails.

  I corrected the text and added a test for the property that actually holds.
- **A test that called the live API.** `load_env`'s default path was fixed
  when the module was loaded, so a "no key" test read the real `.env` and
  made a real Gemini call. I fixed it by resolving the path at call time.
- **A rep wrongly marked "cut off".** Clicking through the UI on an API run
  showed rep 5 as "rep cut off". The cause: one frame with the hip hidden,
  4 frames before the bottom, and a rule that demanded every nearby frame be
  usable.
  - The rule now needs the bottom frame plus 70% of the frames on each side.
  - Regression tests were added; the reps in the evidence videos are
    unchanged.
- **Out-of-date hosting advice.** The agent first recommended Hugging Face's
  free Docker Spaces. A check of Hugging Face's current docs showed that
  Docker Spaces now need a paid plan. I switched to a reproducible local
  launch and wrote down the constraint.
- **Hard-coded scales in fault tests.** Injected-fault tests used fixed
  thigh and foot lengths. They now use the scales measured on each video.

## Selected prompts

These are my instructions to the agent, quoted as typed:

- *"i want to build this step by step … start with step 1 and after complete
  stop . i will review everything"*
- *"is this step 5 working for correct and give exact output"*
- *"is step 7 corrected and complete"* / *"correct everything and then move
  on step 8"*
- *"frontend not looking robust ui like modern ui"*

The verification habit came from these review prompts. They made the agent
show outputs (frames, numbers, tables) instead of claiming success.
