"""Step 6 — Barbell tracking.

In a side view the bar points at the camera, so the bar is the centre of the
near plate (the sleeve end). We track that centre.

Input:  video + pose.json (Step 3) + reps.json (Step 5: segments, near side,
        thigh length). Only frames inside usable segments are searched:
        outside them nothing is assessed anyway.
Output: bar.json

Method
1. Candidates. In each analysed frame, search a window around the near-side
   shoulder (the bar sits on the upper back, so the plate covers the
   shoulder). The window is rescaled so one thigh = SCALE_PX, then
   cv2.HoughCircles returns up to MAX_CANDIDATES circles. Two passes: pass 1
   allows radius R_MIN..R_MAX thigh lengths and finds the plate's size in
   this camera shot (median radius of the best path); pass 2 only allows
   that size +/- RADIUS_TOL. The plate's inner rings share its centre, so a
   ring is also fine.
2. Path. A single frame's best circle can be wrong (rack parts, a logo). A
   Viterbi pass picks one candidate (or "none") per frame so that the centre
   moves smoothly, stays near the shoulder and keeps a steady size.
   Single-frame jumps (far from the running median) are dropped.
3. Gaps up to MAX_INTERP_S are filled by linear interpolation and marked
   "interpolated" (estimated, not observed). Longer gaps stay empty.
4. Bar present? Per segment, the tracked centre must (a) be found in at
   least MIN_FOUND_SHARE of frames, (b) stay near the shoulder (median
   distance <= MAX_SHOULDER_DIST thigh) and (c) move up and down with the
   shoulder (correlation >= MIN_SHOULDER_CORR) when the shoulder moves at all.
   Otherwise the segment gets bar_found=false and a reason; bar rules then
   return "cannot assess" (bar_tracking_required_for in rules.yaml).

Uncertainty: "jitter" = 90th percentile distance of observed centres from a
5-frame moving average, per segment and per rep (thigh lengths).

Frame entry: {"i", "t", "bar": [x, y] | null, "r": px | null,
              "source": "observed" | "interpolated" | "none"}
x/y are pixels in the original frame. "observed" = a circle was seen in this
frame; "interpolated" = estimated from neighbours.

Usage:
  python -m pipeline.bar <video> <pose.json> <reps.json> <out_bar.json>
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np

SCALE_PX = 80.0          # thigh length in the rescaled search window
WIN_SIDE = 1.5           # search window: shoulder +/- this many thighs horizontally
WIN_UP, WIN_DOWN = 1.5, 1.0
R_MIN, R_MAX = 0.3, 1.05  # plate (or ring) radius, thigh lengths
MAX_CANDIDATES = 6
RADIUS_TOL = 0.15        # pass 2 searches radius = segment plate radius +/- 15%
HOUGH_PARAM1 = 120       # Canny high threshold
HOUGH_PARAM2 = 40        # accumulator threshold (lower = more circles)

# Viterbi costs (all in thigh lengths per analysed frame unless noted)
COST_NONE = 1.2          # choosing "no bar" in a frame
COST_MOVE = 4.0          # per thigh moved between consecutive frames, beyond FREE_MOVE
FREE_MOVE_PER_S = 2.5    # thighs/s the bar can really move (~1 m/s): free of cost
COST_RADIUS = 3.0        # per unit change in log radius
COST_SHOULDER = 1.0      # per thigh of distance from the shoulder beyond 0.5
COST_RANK = 0.15         # per Hough rank position (0 = strongest)

MAX_INTERP_S = 0.3
OUTLIER_WINDOW = 5       # frames for the running median
OUTLIER_THIGH = 0.12     # centre further than this from the running median -> dropped
MIN_FOUND_SHARE = 0.6
MAX_SHOULDER_DIST = 1.3  # the shoulder itself is often hidden by the plate and guessed low
MIN_SHOULDER_CORR = 0.6
MIN_SHOULDER_MOVE = 0.3  # thighs of vertical shoulder travel needed to test correlation


def _candidates(frame, shoulder, thigh, r_min, r_max):
    """Up to MAX_CANDIDATES circles (x, y, r in frame pixels) near the shoulder.
    r_min / r_max are in thigh lengths."""
    H, W = frame.shape[:2]
    x0 = int(max(0, shoulder[0] - WIN_SIDE * thigh)); x1 = int(min(W, shoulder[0] + WIN_SIDE * thigh))
    y0 = int(max(0, shoulder[1] - WIN_UP * thigh)); y1 = int(min(H, shoulder[1] + WIN_DOWN * thigh))
    if x1 - x0 < 10 or y1 - y0 < 10:
        return []
    k = SCALE_PX / thigh
    small = cv2.resize(frame[y0:y1, x0:x1], None, fx=k, fy=k, interpolation=cv2.INTER_AREA)
    gray = cv2.GaussianBlur(cv2.cvtColor(small, cv2.COLOR_BGR2GRAY), (5, 5), 1.2)
    found = cv2.HoughCircles(gray, cv2.HOUGH_GRADIENT, 1.5, SCALE_PX * 0.25,
                             param1=HOUGH_PARAM1, param2=HOUGH_PARAM2,
                             minRadius=int(r_min * SCALE_PX), maxRadius=int(np.ceil(r_max * SCALE_PX)))
    if found is None:
        return []
    return [(x0 + float(c[0]) / k, y0 + float(c[1]) / k, float(c[2]) / k)
            for c in found[0][:MAX_CANDIDATES]]


def _collect(video_path, wanted, by_i, seg_of, radius_range, progress=None):
    """Read the video once; candidates for every wanted analysed frame.
    radius_range[segment] = (r_min, r_max) in thigh lengths."""
    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        raise ValueError(f"Could not open video: {video_path}")
    cands, i, done = {}, -1, 0
    while True:
        ok, frame = cap.read()
        if not ok:
            break
        i += 1
        if i not in wanted:
            continue
        f, s = by_i[i], seg_of[i]
        lo, hi = radius_range[s["segment"]]
        cands[i] = (_candidates(frame, f["lm"][f"{s['side']}_shoulder"], s["thigh_px"], lo, hi)
                    if f["lm"] else [])
        done += 1
        if progress:
            progress(done, len(wanted))
    cap.release()
    return cands


def _viterbi(cands, shoulders, thighs, free_move):
    """cands[t] = list of (x, y, r); returns chosen index per frame or -1."""
    n = len(cands)
    if n == 0:
        return []
    states = [list(c) + [None] for c in cands]   # None = no bar

    def unary(t, s):
        c = states[t][s]
        if c is None:
            return COST_NONE
        th = thighs[t]
        d = np.hypot(c[0] - shoulders[t][0], c[1] - shoulders[t][1]) / th
        return COST_RANK * s + COST_SHOULDER * max(0.0, d - 0.5)

    def pair(t, a, b):  # from state a at t-1 to state b at t
        ca, cb = states[t - 1][a], states[t][b]
        if ca is None or cb is None:
            return 0.0
        th = thighs[t]
        move = np.hypot(cb[0] - ca[0], cb[1] - ca[1]) / th
        return (COST_MOVE * max(0.0, move - free_move)
                + COST_RADIUS * abs(np.log(cb[2] / ca[2])))

    cost = [unary(0, s) for s in range(len(states[0]))]
    back = []
    for t in range(1, n):
        new, ptr = [], []
        for b in range(len(states[t])):
            opts = [cost[a] + pair(t, a, b) for a in range(len(states[t - 1]))]
            a = int(np.argmin(opts))
            new.append(opts[a] + unary(t, b)); ptr.append(a)
        cost, back = new, back + [ptr]
    s = int(np.argmin(cost))
    path = [s]
    for t in range(n - 1, 0, -1):
        s = back[t - 1][s]
        path.append(s)
    path.reverse()
    return [-1 if states[t][s] is None else s for t, s in enumerate(path)]


def track_bar(video_path, pose: dict, reps: dict, progress=None, verify: bool = True) -> dict:
    fps = pose["analysis"]["fps"]
    by_i = {f["i"]: f for f in pose["frames"]}
    segs = reps["segments"]
    seg_of = {}
    for s in segs:
        for f in pose["frames"]:
            if s["start_i"] <= f["i"] <= s["end_i"]:
                seg_of[f["i"]] = s
    wanted = set(seg_of)

    started = time.perf_counter()

    def shoulders(s):
        idx = [f["i"] for f in pose["frames"] if s["start_i"] <= f["i"] <= s["end_i"]]
        sh = np.array([by_i[i]["lm"][f"{s['side']}_shoulder"][:2] if by_i[i]["lm"]
                       else [np.nan, np.nan] for i in idx], dtype=float)
        # Fill missing shoulders so the Viterbi has a reference everywhere.
        for d in range(2):
            ok = ~np.isnan(sh[:, d])
            if ok.any():
                sh[:, d] = np.interp(np.arange(len(sh)), np.flatnonzero(ok), sh[ok, d])
        return idx, sh

    def best_path(s, cands):
        idx, sh = shoulders(s)
        th = s["thigh_px"]
        return idx, sh, _viterbi([cands.get(i, []) for i in idx], sh, [th] * len(idx),
                                 FREE_MOVE_PER_S / fps)

    # Pass 1: any plausible plate size. The plate's size in the image is
    # fixed within a segment (same camera shot), so take the median radius of
    # the best path...
    wide = {s["segment"]: (R_MIN, R_MAX) for s in segs}
    # progress: pass 1 is the first half, pass 2 the second
    p1 = (lambda d, t: progress(d, 2 * t)) if progress else None
    p2 = (lambda d, t: progress(t + d, 2 * t)) if progress else None
    cands = _collect(video_path, wanted, by_i, seg_of, wide, p1)
    narrow = {}
    for s in segs:
        idx, _, choice = best_path(s, cands)
        radii = [cands[i][c][2] for i, c in zip(idx, choice) if c >= 0]
        if radii:
            r = float(np.median(radii)) / s["thigh_px"]
            narrow[s["segment"]] = (r * (1 - RADIUS_TOL), r * (1 + RADIUS_TOL))
        else:
            narrow[s["segment"]] = (R_MIN, R_MAX)
    # ...pass 2: only circles of that size. Removes small plates behind the
    # lifter, elbows and other round things that pass 1 sometimes jumped to.
    cands = _collect(video_path, wanted, by_i, seg_of, narrow, p2)

    frames_out, seg_out = [], []
    resid_of = {}  # analysed frame -> jitter residual (thigh lengths)
    for s in segs:
        th = s["thigh_px"]
        idx, sh, choice = best_path(s, cands)

        xy = np.full((len(idx), 2), np.nan); rr = np.full(len(idx), np.nan)
        for k, (i, c) in enumerate(zip(idx, choice)):
            if c >= 0:
                x, y, r = cands[i][c]
                xy[k] = (x, y); rr[k] = r
        # Drop single-frame jumps (rack upright across the plate, a wrong
        # circle for one frame): far from the running median of neighbours.
        have0 = ~np.isnan(xy[:, 0])
        if have0.sum() >= OUTLIER_WINDOW:
            pts = np.flatnonzero(have0)
            h = OUTLIER_WINDOW // 2
            for n, k in enumerate(pts):
                nb = pts[max(0, n - h):n + h + 1]
                med = np.median(xy[nb], axis=0)
                if np.hypot(*(xy[k] - med)) / th > OUTLIER_THIGH:
                    xy[k] = np.nan; rr[k] = np.nan
        observed = ~np.isnan(xy[:, 0])
        # Jitter = how far observed centres scatter around a smoothed path.
        # Reported as the bar's position uncertainty for this segment.
        jitter = None
        resid = np.full(len(idx), np.nan)
        if observed.sum() >= 7:
            pts = np.flatnonzero(observed)
            sm = np.column_stack([np.convolve(np.pad(xy[pts, d], 2, mode="edge"),
                                              np.ones(5) / 5, mode="valid") for d in range(2)])
            resid[pts] = np.hypot(*(xy[pts] - sm).T)
            jitter = float(np.percentile(resid[pts], 90))
        source = np.where(observed, "observed", "none").astype(object)

        # Interpolate short gaps only.
        max_gap = int(round(MAX_INTERP_S * fps))
        k = 0
        while k < len(idx):
            if observed[k]:
                k += 1
                continue
            j = k
            while j < len(idx) and not observed[j]:
                j += 1
            if k > 0 and j < len(idx) and j - k <= max_gap:
                for m in range(k, j):
                    w = (m - k + 1) / (j - k + 1)
                    xy[m] = (1 - w) * xy[k - 1] + w * xy[j]
                    rr[m] = (1 - w) * rr[k - 1] + w * rr[j]
                    source[m] = "interpolated"
            k = j

        # Is this really a bar?
        found_share = float(observed.mean()) if len(idx) else 0.0
        have = ~np.isnan(xy[:, 0])
        reason, corr, dist = None, None, None
        if found_share < MIN_FOUND_SHARE:
            reason = "bar_not_visible"
        else:
            dist = float(np.median(np.hypot(*(xy[have] - sh[have]).T)) / th)
            sh_move = (np.nanpercentile(sh[have, 1], 95) - np.nanpercentile(sh[have, 1], 5)) / th
            if sh_move >= MIN_SHOULDER_MOVE and have.sum() > 3:
                corr = float(np.corrcoef(xy[have, 1], sh[have, 1])[0, 1])
            if dist > MAX_SHOULDER_DIST:
                reason = "circle_not_at_shoulder"
            elif corr is not None and corr < MIN_SHOULDER_CORR:
                reason = "circle_does_not_move_with_lifter"
        found = reason is None or not verify
        if not found:
            source[:] = "none"

        for k, i in enumerate(idx):
            ok = found and source[k] != "none"
            resid_of[i] = (resid[k] / th) if found else np.nan
            frames_out.append({
                "i": i, "t": by_i[i]["t"], "segment": s["segment"],
                "bar": [round(float(xy[k, 0]), 1), round(float(xy[k, 1]), 1)] if ok else None,
                "r": round(float(rr[k]), 1) if ok else None,
                "source": source[k] if ok else "none",
            })
        seg_out.append({
            "segment": s["segment"], "bar_found": found, "reason": reason,
            "observed_share": round(found_share, 3),
            "interpolated_share": round(float((source == "interpolated").mean()) if found and len(idx) else 0.0, 3),
            "median_radius_thigh": round(float(np.nanmedian(rr) / th), 2) if have.any() else None,
            "median_dist_to_shoulder_thigh": round(dist, 2) if dist is not None else None,
            "corr_with_shoulder_y": round(corr, 2) if corr is not None else None,
            # 90th percentile distance of observed centres from a 5-frame
            # moving average: the bar-position uncertainty for this segment.
            "jitter_px": round(jitter, 1) if jitter is not None else None,
            "jitter_thigh": round(jitter / th, 3) if jitter is not None else None,
        })

    # Per rep: share of the rep's frames with a bar position.
    by_frame = {f["i"]: f for f in frames_out}
    rep_out = []
    for r in reps["reps"]:
        fr = [by_frame[i] for i in by_frame if r["start_i"] <= i <= r["end_i"]]
        n = len(fr) or 1
        res = [resid_of[i] for i in resid_of if r["start_i"] <= i <= r["end_i"]]
        res = [x for x in res if not np.isnan(x)]
        rep_out.append({
            "rep": r.get("rep"), "partial_id": r.get("partial_id"),
            "jitter_thigh": round(float(np.percentile(res, 90)), 3) if len(res) >= 3 else None,
            "observed_share": round(sum(f["source"] == "observed" for f in fr) / n, 2),
            "tracked_share": round(sum(f["source"] != "none" for f in fr) / n, 2),
        })

    return {
        "video": pose["video"], "analysis": pose["analysis"],
        "method": {"detector": "cv2.HoughCircles + Viterbi path", "search": "around near-side shoulder",
                   "max_interp_s": MAX_INTERP_S},
        "summary": {
            "segments_with_bar": sum(s["bar_found"] for s in seg_out),
            "segments": len(seg_out),
            "processing_s": round(time.perf_counter() - started, 1),
        },
        "segments": seg_out,
        "reps": rep_out,
        "frames": frames_out,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Track the barbell (plate centre).")
    ap.add_argument("video"); ap.add_argument("pose"); ap.add_argument("reps"); ap.add_argument("out")
    ap.add_argument("--no-verify", action="store_true", help="debug: keep the track even if the bar checks fail")
    a = ap.parse_args()
    pose = json.loads(Path(a.pose).read_text())
    reps = json.loads(Path(a.reps).read_text())
    out = track_bar(a.video, pose, reps, verify=not a.no_verify)
    Path(a.out).write_text(json.dumps(out, separators=(",", ":")))
    for s in out["segments"]:
        print(f"  segment {s['segment']}: bar_found={s['bar_found']} reason={s['reason']} "
              f"observed={s['observed_share']:.0%} interp={s['interpolated_share']:.0%} "
              f"r={s['median_radius_thigh']} dist={s['median_dist_to_shoulder_thigh']} "
              f"corr={s['corr_with_shoulder_y']} jitter={s['jitter_thigh']} thigh")
    for r in out["reps"]:
        name = f"rep {r['rep']}" if r["rep"] else f"partial {r['partial_id']}"
        print(f"  {name:9}: bar observed {r['observed_share']:.0%}, tracked {r['tracked_share']:.0%}, "
              f"jitter {r['jitter_thigh']} thigh")
    print(f"  => {out['summary']['segments_with_bar']}/{out['summary']['segments']} segments with a bar, "
          f"{out['summary']['processing_s']} s")


if __name__ == "__main__":
    main()
