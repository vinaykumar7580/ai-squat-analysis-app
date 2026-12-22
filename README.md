# Squat Check

Upload a side-view barbell back squat video. The app:

- finds the lifter's joints and tracks the bar;
- finds each rep and its bottom;
- checks every rep against the reference document *The Squat*.

Each rule gets a verdict: **meets**, **does not meet**, or **cannot assess**.
Every verdict comes with its timestamp, the measurement ± uncertainty,
feedback, and page citations.

> **Hosting:** the app runs on a local machine and is shown live. Free
> Hugging Face accounts can no longer create Docker Spaces, and the other free
> hosts have too little memory for the pose models. Any machine with Python
> and Node can run it with one command, below.

## Run it

**You need:**
- Python 3.12;
- Node.js 20 or newer;
- Git Bash on Windows, or any bash on macOS or Linux.

```bash
bash start.sh
```

Then open **http://localhost:8000**.

On the first run the script sets everything up:
- creates `backend/.venv` and installs the Python packages;
- downloads the pose models (~92 MB);
- builds the frontend.

Later runs start in a few seconds. Use `bash start.sh --rebuild` after you
change the frontend, and `PORT=9000 bash start.sh` to use another port.

**AI-worded feedback is optional.**
1. Copy `backend/.env.example` to `backend/.env`.
2. Set `GEMINI_API_KEY`. The Gemini free tier is enough.

Without a key, the feedback text comes straight from the rules document. Either
way, the verdicts and numbers come from the measurements. `.env` is
git-ignored.

### Developing

Use two terminals.

```bash
# terminal 1: the API, on :8000
cd backend && source .venv/Scripts/activate   # macOS/Linux: .venv/bin/activate
uvicorn app.main:app --port 8000 --reload

# terminal 2: the UI with hot reload, on :5173 (/api is proxied to :8000)
cd frontend && npm run dev
```

**Tests:**

```bash
cd backend && .venv/Scripts/python -m pytest -q
```

That runs the unit and API tests. For the browser check:

```bash
pip install -r requirements-dev.txt
playwright install msedge
python -m tools.ui_check http://localhost:8000 <short.mp4> <out_dir>
```

## Demo script (about 5 minutes)

1. **Upload.** Open `http://localhost:8000`.
   - Drop in `evidence/videos/barbell_side_heavy_5reps.mp4`. (Get the test
     videos with `bash evidence/download_videos.sh`.)
   - Point out the checks done before uploading: type, size and length.
2. **Progress.** Show the stage list and the time-left estimate. A 45 s video
   takes about 2–3 minutes on a laptop CPU.
   - Refreshing the page keeps the progress.
3. **Results.**
   - **Overlay:** play the video.
     - Solid joints were seen; hollow and dashed ones were estimated.
     - The plate hides the near shoulder, so the shoulder is estimated.
     - The bar path is drawn for each rep.
   - **Timeline:** hatched stretches could not be analysed; hover to see why.
     Click a rep to jump to it.
   - **Every rule, every rep:** click a cell to open that rep. The video
     jumps to the bottom of the rep.
   - **Rule card:** the band chart shows why a verdict is "too close to call":
     the value ± its uncertainty overlaps a band edge.
     - Open "How sure is this?" for the source of the ± and which points
       were estimated.
   - **Not checked from this video:** the rules a side view cannot judge, each
     with a tip to check it yourself.
4. **A hard video.** Show one of these:
   - `unsuitable_legs_only.mp4`: no torso or bar in view, so it says
     "cannot assess" with the reason;
   - `paused_backlit_3reps.mp4`: real pauses are flagged by "No pause at
     bottom".

## Repository

| Path | What |
|---|---|
| `skill/` | The reference document turned into a reusable agent skill: rules, measurable checks, page citations |
| `backend/pipeline/` | Pose → reps → bar → measurements → rule engine → feedback |
| `backend/app/` | FastAPI: upload, job queue, status, results, video; also serves the built UI |
| `frontend/` | React + TypeScript + Tailwind UI |
| `evidence/` | One write-up per step, with outputs on the common sample and the hard videos |
| `docs/BUILD_NOTE.md` | Architecture, model and tool choices, time, costs, trade-offs, limitations |
| `docs/AI_USAGE.md` | How AI was used: what was delegated, what was checked, mistakes caught |

## Environment variables

All of these go in `backend/.env`, which is git-ignored; there is a template
in `backend/.env.example`. All are optional.

| Name | Purpose |
|---|---|
| `GEMINI_API_KEY` | Turns on AI-worded feedback. Without it, the rules-document text is used |
| `GEMINI_MODEL` | Default `gemini-3.5-flash-lite` |
| `GEMINI_TIMEOUT_S` | Default 180 |
| `FEEDBACK_PROVIDER` | `gemini` (default) or `rules` to never call the AI model |

Server settings (`backend/app/config.py`) can also be set as environment
variables: `JOBS_DIR`, `MAX_UPLOAD_MB` (200), `MAX_DURATION_S` (180) and
`JOB_TTL_HOURS` (24).

## During the review: change a rule

1. Edit a band or a feedback line in `skill/rules.yaml`.
2. Upload a video again, or re-judge an existing job from its saved pose and
   bar data:

   ```
   curl -X POST "http://localhost:8000/api/jobs/<job_id>/reassess?ai=false"
   ```

3. Reload the result page. No restart is needed: the rules are read for every
   job.
