# Test videos

The video files are not committed (third-party content). Re-create them with
`bash evidence/download_videos.sh`. Downloaded 2026-12-22.

| File | Source | Length | Role | What makes it easy / hard |
|---|---|---|---|---|
| `common_sample.mp4` | [YaXPRqUwItQ](https://www.youtube.com/watch?v=YaXPRqUwItQ) "How To Do Perfect SQUAT" | 161.8 s, 1280×720, 25 fps | **Common sample (required)** | Not a barbell squat; see findings below. |
| `barbell_side_heavy_5reps.mp4` | [Xl0UPu31eM8](https://www.youtube.com/shorts/Xl0UPu31eM8) "Squat form work 130kg/286lbs x 5, side view" (Short) | 44.4 s, 608×1080 (vertical), 30 fps | **Main barbell test** | One continuous true side view, 5 reps at 130 kg, feet to hips always in frame, steady camera. The large yellow plate is easy to track (plate centre = bar). Heavy load means the bar should sit precisely over the midfoot (ref p.8). Hard parts: the plate hides the head, near shoulder and upper back, so the shoulder (and the back angle) is estimated, not observed; the plate's top edge leaves the frame at the top of each rep; a text caption appears around 3 s; ends with the walk back into the rack (41–44 s). |
| `unsuitable_legs_only.mp4` | [Uc8ZzUfS7dE](https://www.youtube.com/watch?v=Uc8ZzUfS7dE) "Squat form check - side view" | 39.3 s, 1280×720, 24 fps | **Unsuitable recording** | The camera only shows hips and legs; torso, bar and head are out of frame. Expected: "cannot assess" for the bar and back-angle rules, with a clear framing message. |

Frame overviews: `common_sample_contact_sheet.jpg` (every 4 s),
`common_sample_side_segments.jpg` (every 1 s, 76–100 s and 124–148 s),
`barbell_side_heavy_5reps_contact_sheet.jpg` (16 frames).

Other candidates I checked and dropped (single-rep, multi-rep with background
people, phone video inside a rack, an edited montage Short) are not needed for
the required evidence.

## Findings about the common sample

Checked by inspecting frames every 4 s, then every 1 s around the side views.

1. **There is no barbell.** It is a bodyweight squat tutorial with arms held
   straight forward. The source document is about the low-bar *barbell* back
   squat, so for this video:
   - `bar_over_midfoot` and `bar_path_vertical` → cannot assess (no bar to track).
   - Arms forward moves the body's balance point compared with a bar on the
     back, so the document's ~45° back angle (ref p.22) does not strictly apply.
     The app should flag this, not mark it as a failure.
2. **Several camera angles.** It switches between front views, side views,
   close-ups of the knees/feet and a talking head, with title cards and text
   overlays. Full-body side-view stretches are only about 80–88 s, 93–96 s,
   127–130 s, 134–136 s and 141–144 s.
3. **Several people.** 104–124 s shows two or three people squatting side by side.
4. **Longer than a typical upload** (162 s).

### Implications for the app (decide in later steps)

- The pipeline must judge **each frame** as usable or not (side view? one
  full-body person?) and only count reps inside usable stretches, instead of
  accepting or rejecting the whole video.
- "No barbell detected" must be a normal outcome: bar rules → cannot assess,
  body rules still assessed.
- The duration limit must allow the full common sample (≥ 3 min), or the
  required run on it is impossible.
