"""Step 5 — Usable frames, segments and repetitions.

Input:  pose.json (Step 3) + quality gates from skill/rules.yaml
Output: reps.json

1. Frame gating (decisions D2, D3 in evidence/LANDMARK_CHECK.md).
   Each analysed frame gets usable=True, or the FIRST failing reason:
     no_person          no person detected
     multiple_people    more than one person in frame (we do not guess who lifts)
     low_confidence     mean body score below min_frame_body_score
     body_out_of_frame  a near-side shoulder/hip/knee/ankle/heel/toe is outside
                        the image or scored below min_in_frame_score
     hip_or_knee_hidden near-side hip or knee scored below min_landmark_visibility:
                        the depth signal would be a guess (plate over the hip)
     not_upright        shin far from vertical or hip well below the knee
                        (push-ups, lying down, garbage poses); never true in a squat
     camera_cut         sudden jump in body position or scale (start of new shot)

2. Segments: runs of usable frames. Gaps up to MAX_GAP_S are bridged
   (interpolated); a camera cut always splits. Segments shorter than
   MIN_SEGMENT_S are dropped. The camera view is judged per segment: if the
   median left-right spread / torso length over the segment is above
   side_view_max_shoulder_width_ratio, the whole segment is not_side_view.
   (Judged per frame, guessed far-side points made a true side view fail.)

3. Per segment (D1): near side = side with the higher leg-chain score;
   facing = direction the toes point; thigh length (px) = scale.

4. Reps (D5): minima of the depth signal = (knee_y - hip_y) / thigh length on
   the near side (~1 standing, 0 at parallel, <0 hip below knee). It is
   per-frame and scale-free, so camera pan/zoom does not fake or hide reps
   (raw hip height did: the common sample's camera moves). A rep needs the
   signal to change by at least min_rep_depth_change. Start = last
   near-standing frame before the bottom, end = first near-standing frame
   after it. A rep is complete only if it starts AND finishes standing (thigh
   near vertical) inside the segment; otherwise it is kept with complete=False
   and an incomplete_reason. Whole-rep rules (bar path, hip drive, pause)
   need a complete rep; bottom-position rules only need bottom_in_view.
   A movement in which the near-side foot travels more than
   MAX_FOOT_MOVE_THIGH thigh lengths is not a squat (walk-out, unrack,
   stepping): it goes to "rejected" with reason feet_moved, not to "reps".

Usage:
  python -m pipeline.reps <pose.json> <out_reps.json>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import yaml
from scipy.signal import find_peaks, savgol_filter

RULES_PATH = Path(__file__).resolve().parents[2] / "skill" / "rules.yaml"

# Implementation constants (signal processing, not assessment rules).
MAX_GAP_S = 0.3          # bridge unusable gaps up to this long inside a segment
MIN_SEGMENT_S = 1.0      # ignore usable stretches shorter than this
SMOOTH_WINDOW_S = 0.4    # Savitzky-Golay window for the depth signal
CUT_JUMP_THIGH = 0.6     # hip moves > this many thigh lengths in one frame -> camera cut
CUT_SCALE_RATIO = 1.35   # thigh length changes by > 35% in one frame -> camera cut
STAND_TOL = 0.15         # "near standing" = within this share of the drop from the top
STANDING_THIGH_VERT = 0.75  # standing: depth signal >= this (thigh near vertical)
MIN_SHIN_VERT = 0.5      # upright: (ankle_y - knee_y) / shin length >= this
MAX_HIP_BELOW_KNEE = 0.5 # upright: hip at most this many thigh lengths below the knee
# In a squat the feet stay planted. Walking out, unracking or stepping under
# the bar also lowers the hips (8xxdbR72Tl8 counted its unrack as a rep).
# Measured foot travel: real reps <= 0.09 thigh, unrack 1.48-1.72 thigh.
MAX_FOOT_MOVE_THIGH = 0.5
# A bottom counts as seen only with this much usable video on BOTH sides of it
# inside the segment. Otherwise the real bottom may lie in the gap (8xxdbR72Tl8:
# the plate hides the lifter for ~0.5-0.8 s at every bottom, and the last frames
# before the gap looked like a bottom).
BOTTOM_CONTEXT_S = 0.3
BOTTOM_CONTEXT_SHARE = 0.7   # share of those frames that must be usable on each side

CHAIN = ["shoulder", "hip", "knee", "ankle", "heel", "big_toe"]
BODY = ["shoulder", "hip", "knee", "ankle"]


def load_gates(rules_path: Path = RULES_PATH) -> dict:
    rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))
    return {k: v["value"] for k, v in rules["quality_gates"].items()
            if isinstance(v, dict) and "value" in v}


def _pt(lm, name):
    return np.array(lm[name][:2], dtype=float)


def _side_scores(lm):
    return {s: sum(lm[f"{s}_{p}"][2] for p in CHAIN) for s in ("left", "right")}


def _spread_ratio(lm) -> float:
    sh = abs(lm["left_shoulder"][0] - lm["right_shoulder"][0])
    hp = abs(lm["left_hip"][0] - lm["right_hip"][0])
    smid = (_pt(lm, "left_shoulder") + _pt(lm, "right_shoulder")) / 2
    hmid = (_pt(lm, "left_hip") + _pt(lm, "right_hip")) / 2
    torso = float(np.hypot(*(smid - hmid)))
    return ((sh + hp) / 2) / max(torso, 1.0)


def gate_frames(pose: dict, gates: dict) -> list[dict]:
    frames = pose["frames"]
    W, H = pose["video"]["width"], pose["video"]["height"]
    out = []
    prev = None  # (hip_xy, thigh_px, side) of previous frame that had a person
    for k, f in enumerate(frames):
        g = {"i": f["i"], "t": f["t"], "usable": False, "reason": None, "side": None}
        lm = f["lm"]
        if not lm:
            g["reason"] = "no_person"
            out.append(g)
            prev = None
            continue

        scores = _side_scores(lm)
        side = max(scores, key=scores.get)
        g["side"] = side
        hip, knee = _pt(lm, f"{side}_hip"), _pt(lm, f"{side}_knee")
        ankle = _pt(lm, f"{side}_ankle")
        thigh = float(np.hypot(*(hip - knee)))
        shin = float(np.hypot(*(knee - ankle)))
        upright = ((ankle[1] - knee[1]) / max(shin, 1.0) >= MIN_SHIN_VERT
                   and (hip[1] - knee[1]) / max(thigh, 1.0) <= MAX_HIP_BELOW_KNEE)

        cut = False
        if prev is not None:
            # Compare the same leg as the previous frame: the near side can
            # flip between frames (both legs overlap at the bottom), and
            # left hip vs right hip would look like a jump (Yb-L5XW-ZVI).
            ps = prev[2]
            p_hip, p_knee = _pt(lm, f"{ps}_hip"), _pt(lm, f"{ps}_knee")
            p_thigh = float(np.hypot(*(p_hip - p_knee)))
            jump = float(np.hypot(*(p_hip - prev[0]))) / max(prev[1], 1.0)
            ratio = max(p_thigh, 1.0) / max(prev[1], 1.0)
            cut = jump > CUT_JUMP_THIGH or ratio > CUT_SCALE_RATIO or ratio < 1 / CUT_SCALE_RATIO
        prev = (hip, thigh, side)

        in_frame = all(
            0 <= lm[f"{side}_{p}"][0] < W and 0 <= lm[f"{side}_{p}"][1] < H
            and lm[f"{side}_{p}"][2] >= gates["min_in_frame_score"]
            for p in CHAIN
        )
        if f["n_people"] > 1:
            g["reason"] = "multiple_people"
        elif f.get("body_score", 0) < gates["min_frame_body_score"]:
            g["reason"] = "low_confidence"
        elif not in_frame:
            g["reason"] = "body_out_of_frame"
        elif min(lm[f"{side}_hip"][2], lm[f"{side}_knee"][2]) < gates["min_landmark_visibility"]:
            g["reason"] = "hip_or_knee_hidden"
        elif not upright:
            g["reason"] = "not_upright"
        elif cut:
            g["reason"] = "camera_cut"
        else:
            g["usable"] = True
        g["spread"] = round(_spread_ratio(lm), 3)
        out.append(g)
    return out


def find_segments(gated: list[dict], fps: float) -> list[tuple[int, int]]:
    """Return (start_k, end_k) index ranges into the analysed-frame list."""
    max_gap = int(round(MAX_GAP_S * fps))
    min_len = int(round(MIN_SEGMENT_S * fps))
    segs, start, gap = [], None, 0
    for k, g in enumerate(gated):
        if g["usable"]:
            if start is None:
                start = k
            gap = 0
            last = k
        elif start is not None:
            gap += 1
            if g["reason"] == "camera_cut" or gap > max_gap:
                segs.append((start, last))
                start, gap = None, 0
    if start is not None:
        segs.append((start, last))
    return [(a, b) for a, b in segs if b - a + 1 >= min_len]


def _interp(values: np.ndarray, ok: np.ndarray) -> np.ndarray:
    idx = np.arange(len(values))
    return np.interp(idx, idx[ok], values[ok])


def detect_reps(pose: dict, gates: dict | None = None) -> dict:
    gates = gates or load_gates()
    fps = pose["analysis"]["fps"]
    frames = pose["frames"]
    gated = gate_frames(pose, gates)
    segs = []
    for a, b in find_segments(gated, fps):
        spreads = [g["spread"] for g in gated[a:b + 1] if g["usable"]]
        if np.median(spreads) > gates["side_view_max_shoulder_width_ratio"]:
            for g in gated[a:b + 1]:
                if g["usable"]:
                    g["usable"], g["reason"] = False, "not_side_view"
        else:
            segs.append((a, b))

    segments, reps, rejected = [], [], []
    for s_no, (a, b) in enumerate(segs, start=1):
        seg_frames = frames[a:b + 1]
        seg_gate = gated[a:b + 1]
        usable = np.array([g["usable"] for g in seg_gate])

        sides = [g["side"] for g, u in zip(seg_gate, usable) if u]
        side = max(set(sides), key=sides.count)
        toe_dx = [f["lm"][f"{side}_big_toe"][0] - f["lm"][f"{side}_heel"][0]
                  for f, u in zip(seg_frames, usable) if u]
        facing = "right" if np.median(toe_dx) > 0 else "left"
        thigh = float(np.median([np.hypot(*(_pt(f["lm"], f"{side}_hip") - _pt(f["lm"], f"{side}_knee")))
                                 for f, u in zip(seg_frames, usable) if u]))

        # Depth signal: how far the hip is above the knee, in thigh lengths,
        # measured per frame. ~1 standing, 0 at parallel, < 0 hip below knee.
        # Unlike raw hip height in pixels, it is unaffected by camera pan/zoom
        # (the common sample's camera moves during squats).
        def _depth(f):
            if not f["lm"]:
                return np.nan
            hip, knee = _pt(f["lm"], f"{side}_hip"), _pt(f["lm"], f"{side}_knee")
            return (knee[1] - hip[1]) / max(float(np.hypot(*(hip - knee))), 1.0)
        sig = np.array([_depth(f) for f in seg_frames])
        sig = _interp(sig, usable & ~np.isnan(sig))
        win = max(5, int(round(SMOOTH_WINDOW_S * fps)) | 1)
        if len(sig) > win:
            sig = savgol_filter(sig, win, 2)
        standing = sig >= STANDING_THIGH_VERT

        segments.append({
            "segment": s_no,
            "start_i": seg_frames[0]["i"], "end_i": seg_frames[-1]["i"],
            "start_t": seg_frames[0]["t"], "end_t": seg_frames[-1]["t"],
            "side": side, "facing": facing, "thigh_px": round(thigh, 1),
            "depth_signal": [[f["i"], round(float(v), 3)] for f, v in zip(seg_frames, sig)],
        })

        # Bottoms = minima of the depth signal. Pad both ends with the
        # segment's most-standing value so a squat cut off by the segment edge
        # (e.g. a held bottom before a camera cut) still shows up.
        min_change = gates["min_rep_depth_change"]
        ctx = max(1, int(round(BOTTOM_CONTEXT_S * fps)))
        pad = max(1, int(0.5 * fps))
        padded = np.concatenate([np.full(pad, sig.max()), sig, np.full(pad, sig.max())])
        found, _ = find_peaks(-padded, prominence=min_change, distance=max(1, int(0.6 * fps)))
        peaks = [min(max(int(q) - pad, 0), len(sig) - 1) for q in found]
        for p_no, p in enumerate(peaks):
            lo = peaks[p_no - 1] if p_no > 0 else 0
            hi = peaks[p_no + 1] if p_no + 1 < len(peaks) else len(sig) - 1
            top_before = lo + int(np.argmax(sig[lo:p + 1]))
            top_after = p + int(np.argmax(sig[p:hi + 1]))
            down = sig[top_before] - sig[p]
            up = sig[top_after] - sig[p]
            if max(down, up) < min_change:
                continue

            # Start = last frame before the bottom that is still near the top.
            start = p
            while start > top_before and sig[start - 1] < sig[top_before] - STAND_TOL * down:
                start -= 1
            start = max(top_before, start - 1)
            end = p
            while end < top_after and sig[end + 1] < sig[top_after] - STAND_TOL * up:
                end += 1
            end = min(top_after, end + 1)

            # Complete = starts standing AND finishes standing inside the segment.
            why = []
            if down < min_change:
                why.append("cut_off_at_start")
            elif not standing[top_before]:
                why.append("did_not_start_standing")
            if up < min_change:
                why.append("cut_off_at_end")
            elif not standing[top_after]:
                why.append("did_not_finish_standing")
            tracked = float(np.mean(usable[start:end + 1]))
            foot_x = [(f["lm"][f"{side}_ankle"][0] + f["lm"][f"{side}_heel"][0]) / 2
                      for f, u in zip(seg_frames[start:end + 1], usable[start:end + 1])
                      if u and f["lm"]]
            foot_move = (max(foot_x) - min(foot_x)) / thigh if foot_x else 0.0
            if foot_move > MAX_FOOT_MOVE_THIGH:
                rejected.append({"segment": s_no, "reason": "feet_moved",
                                 "start_t": seg_frames[start]["t"],
                                 "bottom_t": seg_frames[p]["t"],
                                 "end_t": seg_frames[end]["t"],
                                 "foot_move_thigh": round(foot_move, 2)})
                continue
            reps.append({
                "rep": None,
                "segment": s_no,
                "side": side, "facing": facing,
                "start_i": seg_frames[start]["i"], "bottom_i": seg_frames[p]["i"],
                "end_i": seg_frames[end]["i"],
                "start_t": seg_frames[start]["t"], "bottom_t": seg_frames[p]["t"],
                "end_t": seg_frames[end]["t"],
                "bottom_depth_signal": round(float(sig[p]), 3),
                "depth_change": round(float(max(down, up)), 2),
                "complete": not why,
                # The lowest point itself was seen (not still descending when the
                # segment ended / already rising when it began). Bottom-position
                # rules can use it even when the whole rep is not visible.
                # One flickering frame next to the bottom must not discard
                # it: the bottom frame must be usable and most (70%) of the
                # frames on each side. A real cut removes a whole side.
                "bottom_in_view": bool(
                    usable[p]
                    and usable[max(0, p - ctx):p].sum() >= BOTTOM_CONTEXT_SHARE * ctx
                    and usable[p + 1:p + 1 + ctx].sum() >= BOTTOM_CONTEXT_SHARE * ctx),
                "incomplete_reason": why or None,
                "foot_move_thigh": round(foot_move, 2),
                "tracked_fraction": round(tracked, 2),
                "enough_tracking": tracked >= gates["min_tracked_fraction_per_rep"],
            })

    # Number complete reps 1..N (what the user sees as "rep 1, rep 2 ...");
    # incomplete movements get letters so they are never confused with reps.
    n_complete = 0
    for k, r in enumerate(reps):
        if r["complete"]:
            n_complete += 1
            r["rep"] = n_complete
        else:
            r["rep"] = None
            r["partial_id"] = chr(ord("A") + sum(1 for q in reps[:k] if not q["complete"]))

    reasons = {}
    for g in gated:
        key = "usable" if g["usable"] else g["reason"]
        reasons[key] = reasons.get(key, 0) + 1
    n = len(gated)
    return {
        "video": pose["video"],
        "analysis": pose["analysis"],
        "gates": gates,
        "summary": {
            "analysed_frames": n,
            "frame_status": {k: {"frames": v, "share": round(v / n, 3)} for k, v in
                             sorted(reasons.items(), key=lambda kv: -kv[1])},
            "segments": len(segments),
            "complete_reps": sum(r["complete"] for r in reps),
            "partial_movements": sum(not r["complete"] for r in reps),
            "rejected_movements": len(rejected),
        },
        "segments": segments,
        "reps": reps,
        "rejected": rejected,
        "frames": [{k: g[k] for k in ("i", "t", "usable", "reason", "side")} for g in gated],
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Find usable segments and reps.")
    ap.add_argument("pose")
    ap.add_argument("out")
    args = ap.parse_args()
    pose = json.loads(Path(args.pose).read_text())
    result = detect_reps(pose)
    Path(args.out).write_text(json.dumps(result, indent=1))
    s = result["summary"]
    print(f"  frames: " + ", ".join(f"{k} {v['share']:.0%}" for k, v in s["frame_status"].items()))
    for seg in result["segments"]:
        print(f"  segment {seg['segment']}: {seg['start_t']:.1f}-{seg['end_t']:.1f}s "
              f"side={seg['side']} facing={seg['facing']} thigh={seg['thigh_px']}px")
    for r in result["reps"]:
        name = f"rep {r['rep']}" if r["complete"] else f"partial {r['partial_id']}"
        print(f"  {name:9}: {r['start_t']:.1f}s -> bottom {r['bottom_t']:.1f}s (f{r['bottom_i']}) "
              f"-> {r['end_t']:.1f}s  bottom={r['bottom_depth_signal']:+.2f} change={r['depth_change']}  "
              f"complete={r['complete']}{'' if r['complete'] else ' ' + ','.join(r['incomplete_reason'])} "
              f"tracked={r['tracked_fraction']:.0%}")
    for r in result["rejected"]:
        print(f"  rejected : {r['start_t']:.1f}s -> bottom {r['bottom_t']:.1f}s -> {r['end_t']:.1f}s  "
              f"{r['reason']} ({r['foot_move_thigh']} thigh)")
    print(f"  => {s['complete_reps']} complete reps, {s['partial_movements']} partial movements, "
          f"{s['rejected_movements']} rejected, {s['segments']} segments")


if __name__ == "__main__":
    main()
