# Step 10 — API check

Code: `backend/app/` (`main.py` routes, `jobs.py` job runner, `config.py` limits).

```
cd backend
uvicorn app.main:app --port 8000
python -m pytest -q tests/test_api.py      # whole pipeline on a 3.5 s clip, ~20 s
```

## Endpoints

| Method | Path | What |
|---|---|---|
| GET | `/api/health` | Server is up; whether AI feedback is on, which model; upload limits |
| POST | `/api/jobs` | Upload a video (multipart field `file`) → 202, job status |
| GET | `/api/jobs/{id}` | `queued` (with queue position) / `running` (stage, label, progress 0–1, ETA) / `done` / `error` (code + message) |
| GET | `/api/jobs/{id}/result` | One JSON with everything the page shows: summary, verdicts, feedback, per-frame overlay points (observed/estimated) and bar |
| GET | `/api/jobs/{id}/video` | The prepared video (H.264 MP4), with seeking (HTTP Range) |
| POST | `/api/jobs/{id}/reassess?ai=false` | Re-run measure → rules → feedback from the saved pose and bar data (after a rules.yaml change) |
| DELETE | `/api/jobs/{id}` | Delete the upload and all results |

Every error has the same shape: `{"error": {"code", "message"}}`. The
message is written for the user. Technical details go to the job's `log.txt`.

## Design

- **No database.** Each job is a folder in `backend/jobs/` (gitignored). It
  holds `status.json` and one JSON per pipeline step.
- **One video at a time.** A single worker thread runs the jobs, because
  pose detection already uses every CPU core. Jobs waiting in line see their
  queue position.
- **Converted once.** Each upload is converted to H.264 MP4, at most 30 fps,
  long side at most 1280 px, with phone rotation applied. Both the analysis
  and the player use this file, so the overlay always lines up with the video.
- **Checked on upload, before queueing.** The upload is rejected right away if:
  - it isn't a video file type (415);
  - it's empty or missing (400);
  - it's over 200 MB (413);
  - it can't be read as a video, or is shorter than 1 s or longer than 180 s (422).

  Rejected files are deleted at once.
- **Privacy.** Uploads and results are deleted after 24 h
  (`JOB_TTL_HOURS`), checked at startup and on each upload.
- **Restarts.** If the server restarts during a job, that job shows as
  `interrupted`, with a message asking for the video again.
- **Size.** Responses are gzipped: the result goes from 480 KB to 87 KB.
  The video isn't compressed, so seeking still works.
- **Model loading.** The pose models are now loaded once per server, not
  once per video.

## Real run: main video (44.4 s), through uvicorn and curl, Gemini on

| Stage | Time |
|---|---|
| Prepare + first model load | ~14 s |
| Pose | 83 s |
| Bar | 24 s |
| Rules + Gemini feedback | ~20 s |
| **Total** | **141 s (~3.2× the video length)** |

- The progress bar only moved forward, through each stage, with an ETA.
- 5 complete reps were found. Gemini's text was accepted on the first try.
- **Compared with the evidence files:** the values move slightly, because
  the API re-encodes the video (depth −0.06 ± 0.04 vs −0.07 ± 0.05). 3 of 40
  verdicts changed between a decided verdict and borderline (values at a
  band edge). **None flipped between meets and fails.** This matches the
  re-encode test in RULES_CHECK.md.

## Tests (`tests/test_api.py`, 11)

- Health endpoint.
- **Full job on a phone-style MOV clip:**
  - status goes queued → running → done, progress never goes back, and the
    pose and bar stages are reported;
  - 1 rep is found, the verdicts are present, and the overlay has points
    marked observed or estimated, plus the bar;
  - the video plays (200) and seeks (206 on a byte range);
  - reassess returns the same summary;
  - delete works, and the job is gone afterwards (404).
- **Bad uploads:** a text file, an empty file, a fake .mp4, no file, too long,
  too large. Each gets the right code and a message, and nothing is kept on
  disk.
- **Unknown or invalid job ids,** including `../` paths: 404 in the same
  error format.
- **Restart:** a job that was running shows as `interrupted`.
