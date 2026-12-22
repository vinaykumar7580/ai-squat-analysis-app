# Step 11 — Frontend check

Code: `frontend/` (React 19 + Vite 8 + TypeScript + Tailwind 4). Browser check: `backend/tools/ui_check.py`.

```
cd frontend && npm install && npm run dev      # dev: http://localhost:5173, /api proxied to :8000
npm run build                                  # production: FastAPI serves frontend/dist at /
python -m tools.ui_check http://localhost:8000 <short.mp4> <out_dir> [--job <id>]   # from backend/
```

## Screens

| Screen | What it does |
|---|---|
| Upload (`#/`) | Drag-and-drop or pick a file. The browser checks the type, size and length before uploading (server limits come from `/api/health`). Preview of the chosen video. Upload progress with cancel. Filming tips. Says whether feedback is AI-worded. Link to your last analysis. |
| Progress (`#/job/<id>`) | Queue position, then each server stage with a tick, progress bar and time left. The page can be bookmarked or refreshed and picks up where it was. If the connection drops it retries with growing waits and says it's reconnecting. |
| Results | See below. |
| Errors | Unreadable, too long, interrupted, unknown job: each shows the server's message and an "upload a video" button. A rendering bug shows a message (error boundary), never a blank page. |

### Results page

- **Video with a 2D overlay.**
  - The joints: filled dots and solid bones where **seen**, hollow dots
    and dashed bones where **estimated**, so the difference shows without
    colour.
  - The side facing the camera is bright and the far side faint.
  - The bar: the plate outline (dashed when filled in between frames) and
    the path it traced during the current rep.
  - Frames that couldn't be analysed say why.
  - Joints and bar path can each be turned off.
- **Timeline:**
  - analysed and not-analysed stretches (hatched; hover for the reason);
  - the reps, with a line at each bottom;
  - a playhead. Click to seek; the rep blocks are keyboard buttons.
- **Summary:** the AI-worded or rules text, labelled with its source; the
  top priority; video problems; counts.
- **Every rule, every rep:** a grid of icon cells. A cell opens that rep,
  scrolls to the rule and seeks the video to the bottom.
- **One card per rule for the selected rep:**
  - the verdict chip (icon + word);
  - the measurement ± and its time (click to seek);
  - the **band chart**: green meets band, red fault bands, the gap, and the
    value with ± whiskers;
  - the explanation and advice;
  - "How sure is this?": where the ± comes from, which points were seen or
    estimated, the bands (labelled as our tolerances), and caveats;
  - the page references.
- **Not checked from this video:** the 9 rules a side view can't judge, each
  with a self-check tip.
- **How to read this:** seen vs estimated, the verdict rule, and the sources.

### Look and feel

- Dark theme with soft background glows, glass cards and pill buttons; Inter
  font; Lucide icons.
- **Upload:** a hero with an animated 2D squat figure. Its bar stays over
  midfoot, and "Depth" lights up when the hip passes the knee. Below it are a
  three-step "how it works" strip and filming-tip cards.
- **Progress:** a circular progress ring, plus a connected list of stages,
  each with its own icon.
- **Results:**
  - KPI tiles: reps found, plus meets / needs work / can't tell, each with
    its icon. A zero count is shown in grey.
  - On desktop the video column stays in view while you scroll.
  - Joints and bar path are switch toggles.
  - Rep tabs are segmented pills; a red dot marks a rep that needs work.
  - Each rule card has its own icon.
- Cards fade in as they appear. All motion is off under reduced motion; so is
  the figure animation, which shows the bottom position instead.

### Why 2D, not 3D

The pose model gives 2D points from one side camera. A 3D figure would show
depth that was never measured, which goes against the brief's "prefer
cannot assess over invented precision". The 2D overlay on the real video
shows exactly what was measured, and where.

### Visual rules (dataviz skill)

- **Colour:**
  - status colours are the skill's validated status palette (good `#0aac23`,
    critical `#dc3c3d`), always paired with an icon and a word;
  - "cannot assess" is neutral grey, not a warning colour;
  - overlay colours are categorical slots 2 and 3 (orange bar, aqua joints).
- **Marks:** 2 px lines, dots 8 px or more with a surface ring, bands as
  washes.
- **Text versions of the charts:** each band chart has the measurement as
  text next to it and an `aria-label`; the grid is a real table with
  labelled buttons.
- **Contrast:** button fill `#1d67c4` with white text (5.4:1); keyboard focus
  rings; reduced motion respected.

## Browser check (`tools/ui_check.py`, Playwright + installed Edge): 24/24

1. **Upload flow (desktop):** choose a 3.5 s clip, analyse; the progress
   stages are shown and the page lands on the results.
2. **Results (that clip; the main video at 1440 px; the main video on an
   iPhone 13 at 390 px):**
   - no sideways scrolling;
   - the overlay draws pixels on the video;
   - a matrix cell opens the right rep, highlights the finding and seeks the
     video to the bottom;
   - the overlay draws at that frame.
3. **Unknown job:** shows a friendly message.
4. **No console errors.**

Screenshots: `ui/desktop.jpg`, `ui/phone.jpg`, `ui/upload-chosen.jpg`, `ui/progress.jpg`.

**Looked at by eye:** the overlay sits on the lifter and the plate on a real
frame. The band charts show why each verdict is what it is: for example
depth −0.06 ± 0.04 straddles the gap between above-parallel and meets.

## Bug found through the UI (fixed in Step 5 code)

On the API run (re-encoded main video), rep 5 showed "rep cut off" on all its
bottom rules. Cause: one frame, 4 frames before the bottom, had the hip below
the visibility gate, and `bottom_in_view` needed **every** frame within
0.3 s to be usable.

Fixes:
- **`reps.py`:** the bottom frame must be usable, plus 70% of the frames on
  each side. A real cut still fails, because it removes a whole side.
- **`measure.py`:** a complete rep with an unclear bottom now says
  `low_visibility`, not `rep_incomplete`.

The evidence videos' reps are unchanged by this. Two regression tests were
added to `test_reps.py`.

## Fixed after looking at the screenshots

- The "Can't tell" chip wrapped onto two lines.
- Borderline text was said twice, and unavailable reasons were repeated.
- Rule names were cut off in the grid; short names are used there now.
- The selected column ring was too heavy.
- Timeline rep numbers sat on the bottom-marker lines.
- The duration read "3 min 0 s".
- "Done 100%" showed while the results were still loading.
- Redesign:
  - the logo rendered as a white square;
  - the hero figure's bar drifted forward of midfoot;
  - labels overlapped;
  - a red "0" under "Needs work" looked like a problem.
