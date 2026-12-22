# Step 9 — Feedback check

Code: `backend/pipeline/feedback.py`. Instructions to the model: `skill/SKILL.md`.

```
python -m pipeline.feedback <assess.json> <out.json> [--rules-only]
python -m pytest -q tests/test_feedback.py     # no network, ~9 s
```

## What it does

The verdicts (Step 8) are turned into text for the lifter. The output shape
is SKILL.md §3: `overall_summary`, `top_priority`, one `finding` per (rep,
rule), and `not_checked`. It can be written in two ways:

| Source | When | What |
|---|---|---|
| `rules` | always available; used when there is no key, on any error, or when the AI reply is rejected | Built from the verdicts and the feedback text in rules.yaml. Same input → same text. |
| `ai` (Gemini) | `GEMINI_API_KEY` is set in `backend/.env` (see `.env.example`) | The model gets SKILL.md as its instructions, plus rules.yaml and the verdicts, and writes friendlier text. |

We chose **Gemini** because its free tier needs no card. Claude API access
needs paid credits, and a Claude Pro plan doesn't include API use. The model
is a setting (`GEMINI_MODEL`, default `gemini-3.5-flash-lite`). Models tried with the project key:
- `gemini-flash-latest`: doesn't exist (404).
- `gemini-2.5-flash`: closed to new users.
- `gemini-3.5-flash`: timed out at 60 s, then answered 503 (busy).
- `gemini-3.5-flash-lite`: 12–29 s per video.

Busy (503) and rate-limit (429) answers are retried after 3 s and 10 s. Only the
verdicts and measurements are sent, never the video.

## The AI model only writes words

`validate()` rejects any reply that:
- changes a verdict, drops a (rep, rule) pair, or adds one, including made-up
  rule ids;
- gives a top priority that isn't a failed rule, or gives one when nothing
  failed;
- doesn't list exactly the 9 not-assessable rules;
- cites a page that doesn't belong to the rule it's talking about;
- uses a number that isn't in the input. A rounded given number is fine:
  "0.7 s" for 0.67.
- leaves out the measured value in a finding that has one;
- **uses the feedback text written for another verdict**. For example, the
  "meets" text "Hip crease dropped below the top of the knee" on a borderline
  depth rep is rejected. This was found on the first real run (see below).

A rejected reply gets **one retry**, with the problems listed. If it still
fails, the rules text is used. The output records `source`,
`fallback_reason` and `validation_problems`, so the UI and the AI-usage note
can show which path was used.

**Limits of the check:**
- Text written for another verdict is caught, but a contradiction in the
  model's own words isn't. For example, "your depth looked fine" on a
  borderline rep would still get through.
  The tie to the verdict is kept by the per-finding `result` field, which the
  UI displays, and by the instructions in SKILL.md.
- The allowed numbers are everything in the input plus everything in
  rules.yaml, so a wrong number that happens to appear in the rules file
  would pass.

## Results

| Video | Rules text (summary) |
|---|---|
| Main | 5 complete reps. Met on every rep: hip drive, no pause. Met where measurable: bar path, knees. Too close to call: depth, bar over midfoot, back angle, heels. Top priority: none. |
| Paused | Needs work: no stop at the bottom (reps 1, 2). Top priority: no_pause_at_bottom, with the ref p.32 feedback. |
| Common sample | Needs work: depth (partials C, D, E). Top priority: depth_below_parallel, with the document's causes from ref p.33 and p.35. |
| Legs only | No rep could be assessed. Main problems: body out of frame (66%), no lifter (11%). Advice: film from the side with the whole body in view. |

Files: `feedback/<video>.rules.feedback.json` (rules text) and
`feedback/<video>.ai.feedback.json` (Gemini).

**Gemini runs (gemini-3.5-flash-lite), 6 videos.**

*First run:* every reply passed the checks we had then, but reading them
showed a problem. On borderline findings the model copied the rule's
**"meets" feedback**. For example, main-video depth (−0.07 ± 0.05, too close
to call) got "Hip crease dropped below the top of the knee — full depth". The
model also left out measured values.

*Fix:*
- Two output rules were added to the prompt.
- The validator now rejects both problems. Run against the first-run
  replies, it flags 64 problems across 4 of the 6 videos.

*Second run:* all 6 videos used Gemini's text:
- 5 passed the checks on the first try;
- legs-only passed after one retry.

Spot-checked results:
- Borderline findings now say, for example, "Measured −0.07 ± 0.05 thigh
  lengths at 6.33 s, which falls into the borderline zone", with no feedback
  text.
- Fails keep the document's advice. Paused rep 1: "Measured 0.67 ± 0.07 s
  … inside our fails band", plus the ref p.32 quote.
- Top priorities are correct: `no_pause_at_bottom` for paused,
  `depth_below_parallel` for the common sample, none for the main video.

Live call checked with a fake key: Google returned `400 API key not valid`,
and the app fell back to the rules text with `fallback_reason:
provider_error`.

## Tests (`tests/test_feedback.py`, 25)

- The rules text passes the validator on all 7 evidence videos.
- Rules-text content: the paused video has the right top priority, the main
  video has none, and the no-rep video gets a "film from the side" message.
- A good AI reply is used. The prompt contains SKILL.md, rules.yaml and the
  measured values.
- 10 kinds of bad reply each fall back to the rules text after exactly one
  retry:
  - changed verdict, missing finding, unknown rule;
  - invented number, wrong page, missing measured value;
  - wrong top priority, missing not-checked rule;
  - "meets" text on a borderline finding, and "meets" text on a failed finding.
- A retry that fixes the reply is accepted. Rounded numbers are accepted.
- A provider error and a reply that isn't JSON both fall back; no key gives
  `no_api_key`. The `.env` file is read.
