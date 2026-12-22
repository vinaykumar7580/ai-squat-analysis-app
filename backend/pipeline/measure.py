"""Step 7 — Measurements per rep.

Input:  pose.json (Step 3), reps.json (Step 5), bar.json (Step 6),
        rules.yaml (metric names, units and quality gates).
Output: measure.json — for every rep (and every partial movement whose bottom
        was seen) the metrics the rules need, each with a value, an
        uncertainty, the frames it came from and whether each input point was
        observed or estimated. No verdicts here: Step 8 applies the bands.

Conventions (match the `unit` strings in rules.yaml)
- Near side and facing direction come from the Step 5 segment. "Forward" =
  the direction the lifter faces. Image y grows downward.
- Scales: thigh length (hip-knee, px, Step 5) and foot length (heel to big
  toe, near side, median over the segment's usable frames).
- Midfoot = halfway between heel and big toe (ref p.8: "exactly halfway
  between either end of the sole"). It is measured near the moment it is
  needed, never assumed fixed across the set: the camera can move (D8).
- Bottom = the Step 5 bottom frame; values are the median over usable frames
  within BOTTOM_WINDOW_S of it.

Uncertainty (all origin: implementation)
- Each input point gets a position error: LM_SIGMA_THIGH x thigh when
  observed, twice that when estimated (score < min_landmark_visibility, a
  "held" frame, or inside the tracked plate circle — D4), or the point's
  measured frame-to-frame wobble in the segment if that is larger. The bar's error is
  the rep's jitter (Step 6). Midfoot gets MIDFOOT_SIGMA_THIGH (heel and toe
  are estimated through the shoe). The bar-over-midfoot offset also gets
  BAR_YAW_SIGMA_FOOT for the unknown rotation of the bar to the camera.
- uncertainty = sqrt(MC^2 + T^2): MC = standard deviation of the metric when
  the inputs are randomly moved by their errors (MC_SAMPLES draws), T = the
  standard deviation of the metric over the frames in the window (how much it
  depends on picking the exact frame).

When a metric cannot be measured it has value null and a reason from
rules.yaml reason_codes (low_visibility, bar_not_tracked, rep_incomplete).

Usage:
  python -m pipeline.measure <pose.json> <reps.json> <bar.json> <out.json>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.signal import savgol_filter

from pipeline.reps import _spread_ratio, load_gates

BOTTOM_WINDOW_S = 0.1     # median over usable frames within +/- this of the bottom
START_WINDOW_S = 0.2      # standing reference (heel height) around the rep start
LM_SIGMA_THIGH = 0.03     # position error of an observed landmark (~5 px on a 167 px thigh)
ESTIMATED_FACTOR = 2.0    # estimated landmarks: twice the error
MIDFOOT_SIGMA_THIGH = 0.03
# The near plate is ~0.5-0.7 m from the lifter's midline. If the bar is not
# exactly square to the camera, the plate shifts sideways in the image: 3 deg
# of rotation ~ 3 cm ~ 0.1 foot. The video cannot show this rotation, so it
# is added as a fixed error to the bar-over-midfoot offset.
BAR_YAW_SIGMA_FOOT = 0.10
# Back angle from hip to bar (used when the shoulder is hidden): the bar sits
# on the back a little behind/below the shoulder joint. Main video: hip-bar vs
# hip-shoulder differ by ~5 deg; facing-left by 11 deg.
BAR_TORSO_SIGMA_DEG = 6.0
# Heel and toe points are estimated through the shoe. At the bottom the heel
# point drifts up the shoe as the ankle bends: on the main video (heels
# visibly flat) the measured heel lift is 0.12-0.18 foot. Added as a fixed
# error so small "lifts" are not reported as faults.
HEEL_SYS_SIGMA_FOOT = 0.12
# Camera angle. The side-view ratio (left-right shoulder/hip spread / torso,
# Step 5) is ~FRONT_VIEW_RATIO for a camera facing the lifter, so
# sin(camera angle away from a true side view) ~ ratio / FRONT_VIEW_RATIO.
# Front views measured 0.51-0.58 (evidence/LANDMARK_CHECK.md). An angled
# camera shortens horizontal distances by cos(angle): angles in the body plane
# read steeper, and depth is scaled. Ratios divided by foot length (bar,
# knee) are unaffected because the foot shortens by the same factor.
FRONT_VIEW_RATIO = 0.55
MC_SAMPLES = 300
DWELL_TOL_THIGH = 0.04    # rules.yaml no_pause_at_bottom: hip within 4% of thigh of its lowest point
DWELL_SMOOTH_S = 0.4      # smoothing of the hip height before measuring the dwell
MIN_BAR_TRACKED = 0.8     # share of a rep's frames with a bar position for the path metric

RNG = np.random.default_rng(0)  # fixed seed: same input -> same output


def _p(lm, name):
    return np.array(lm[name][:2], dtype=float)


class Ctx:
    """Everything the metric functions need for one segment."""

    def __init__(self, seg, frames_by_i, gate_by_i, bar_by_i, bar_seg, gates):
        self.side = seg["side"]
        self.dir = 1.0 if seg["facing"] == "right" else -1.0
        self.thigh = seg["thigh_px"]
        self.f = frames_by_i
        self.g = gate_by_i
        self.bar = bar_by_i
        self.bar_seg = bar_seg
        self.min_vis = gates["min_landmark_visibility"]["value"] if isinstance(
            gates["min_landmark_visibility"], dict) else gates["min_landmark_visibility"]
        idx = [i for i in frames_by_i if seg["start_i"] <= i <= seg["end_i"]
               and gate_by_i.get(i, {}).get("usable") and frames_by_i[i]["lm"]]
        feet = [np.hypot(*(_p(self.f[i]["lm"], self.n("big_toe")) - _p(self.f[i]["lm"], self.n("heel"))))
                for i in idx]
        self.foot = float(np.median(feet)) if feet else float("nan")
        self._idx = sorted(idx)
        self._jitter = {}

    def n(self, part):
        return f"{self.side}_{part}"

    def status(self, i, part):
        """observed / estimated for one landmark in one frame (D4)."""
        f = self.f[i]
        x, y, s = f["lm"][self.n(part)]
        if s < self.min_vis or f.get("held"):
            return "estimated"
        b = self.bar.get(i)
        if b and b["bar"] and np.hypot(x - b["bar"][0], y - b["bar"][1]) < b["r"]:
            return "estimated"   # inside the plate: the model can only guess
        return "observed"

    def jitter(self, part):
        """How much this landmark wobbles frame to frame in this segment:
        90th percentile distance from a 5-frame moving average (px). A point
        the model is guessing (e.g. a shoulder behind the plate) wobbles
        more, and this catches it even when its score looks fine."""
        if part not in self._jitter:
            xy = np.array([_p(self.f[i]["lm"], self.n(part)) for i in self._idx])
            if len(xy) < 7:
                self._jitter[part] = 0.0
            else:
                sm = np.column_stack([np.convolve(np.pad(xy[:, d], 2, mode="edge"), np.ones(5) / 5,
                                                  mode="valid") for d in range(2)])
                self._jitter[part] = float(np.percentile(np.hypot(*(xy - sm).T), 90))
        return self._jitter[part]

    def sigma(self, i, part):
        s = LM_SIGMA_THIGH * self.thigh
        if self.status(i, part) == "estimated":
            s *= ESTIMATED_FACTOR
        return max(s, self.jitter(part))


def _window(ctx, rep_frames, t0, half):
    return [i for i in rep_frames
            if abs(ctx.f[i]["t"] - t0) <= half + 1e-6 and ctx.g[i]["usable"] and ctx.f[i]["lm"]]


def _measure(ctx, frames, parts, fn, extra_sigma=None):
    """Median of fn over `frames`, with uncertainty (MC on the middle frame +
    spread over the frames). fn(points: dict part->xy, i) -> float.
    extra_sigma(i) -> dict of name->(xy, sigma) for non-landmark inputs."""
    if not frames:
        return None
    vals = []
    for i in frames:
        pts = {p: _p(ctx.f[i]["lm"], ctx.n(p)) for p in parts}
        if extra_sigma:
            ex = extra_sigma(i)
            if ex is None:
                continue
            pts.update({k: v[0] for k, v in ex.items()})
        vals.append(fn(pts, i))
    vals = [v for v in vals if v is not None and np.isfinite(v)]
    if not vals:
        return None
    mid = frames[len(frames) // 2]
    base = {p: (_p(ctx.f[mid]["lm"], ctx.n(p)), ctx.sigma(mid, p)) for p in parts}
    if extra_sigma:
        ex = extra_sigma(mid)
        if ex is None:
            return None
        base.update(ex)
    draws = []
    for _ in range(MC_SAMPLES):
        pts = {k: xy + RNG.normal(0.0, s, 2) for k, (xy, s) in base.items()}
        v = fn(pts, mid)
        if v is not None and np.isfinite(v):
            draws.append(v)
    mc = float(np.std(draws)) if draws else 0.0
    t = float(np.std(vals)) if len(vals) > 1 else 0.0
    inputs = {p: ctx.status(mid, p) for p in parts}
    return {"value": float(np.median(vals)), "uncertainty": float(np.hypot(mc, t)),
            "frames": [ctx.f[i]["i"] for i in frames], "inputs": inputs}


def _back_angle(pts, _i=None):
    sh, hp = pts["shoulder"], pts["hip"]
    return float(np.degrees(np.arctan2(abs(hp[1] - sh[1]), abs(sh[0] - hp[0]) + 1e-9)))


def _torso_method(ctx, frames):
    """Which point marks the top of the torso line for these frames.
    'shoulder' when the shoulder is observed; otherwise 'bar' (the plate
    centre, which sits on the upper back) when the bar is tracked in every
    frame; otherwise the guessed shoulder ('shoulder_estimated').
    225 lb video: the guessed shoulder behind the plate gave 51-74 deg over
    5 reps, hip-to-bar 52-55 deg (evidence/MEASURE_CHECK.md)."""
    if not frames:
        return None
    mid = frames[len(frames) // 2]
    if ctx.status(mid, "shoulder") == "observed":
        return "shoulder"
    if ctx.bar_seg and ctx.bar_seg["bar_found"] and all(
            ctx.bar.get(i) and ctx.bar[i]["bar"] for i in frames):
        return "bar"
    return "shoulder_estimated"


def _torso_angle(ctx, frames, method, jitter_px):
    """Back angle (deg from horizontal) over `frames` with the given method."""
    if method == "bar":
        def ex(i):
            b = ctx.bar.get(i)
            if not b or not b["bar"]:
                return None
            return {"shoulder": (np.array(b["bar"], dtype=float), jitter_px)}
        r = _measure(ctx, frames, ["hip"], _back_angle, extra_sigma=ex)
        if r:
            r["inputs"]["bar"] = ctx.bar[frames[len(frames) // 2]]["source"]
    else:
        r = _measure(ctx, frames, ["shoulder", "hip"], _back_angle)
    if r:
        r["method"] = "hip_to_bar" if method == "bar" else "hip_to_shoulder"
    return r


def _midfoot(ctx, frames):
    """Midfoot x and foot length from usable frames (median), or None."""
    xs = []
    for i in frames:
        lm = ctx.f[i]["lm"]
        xs.append((lm[ctx.n("heel")][0] + lm[ctx.n("big_toe")][0]) / 2)
    return float(np.median(xs)) if xs else None


def _view_term(ctx, rep, metrics):
    """Estimate the camera angle for this rep and add the error it causes to
    angle and depth metrics (in place). Returns the view info for the output."""
    idx = [i for i in ctx.f if rep["start_i"] <= i <= rep["end_i"]
           and ctx.g.get(i, {}).get("usable") and ctx.f[i]["lm"]]
    if not idx:
        return None
    ratio = float(np.median([_spread_ratio(ctx.f[i]["lm"]) for i in idx]))
    theta = float(np.arcsin(min(1.0, ratio / FRONT_VIEW_RATIO)))
    c = np.cos(theta)

    def add(name, extra):
        m = metrics.get(name)
        if m and m.get("value") is not None:
            m["uncertainty"] = float(np.hypot(m["uncertainty"], extra))
            m["view_sigma"] = round(float(extra), 3)

    a = metrics.get("back_angle", {}).get("value")
    if a is not None:
        steeper = np.degrees(np.arctan(np.tan(np.radians(a)) / c)) - a
        add("back_angle", abs(steeper))
        add("early_ascent_back_angle_change", abs(steeper))
    d = metrics.get("depth_margin", {}).get("value")
    if d is not None:
        add("depth_margin", abs(d) * (1.0 / c - 1.0))
    return {"side_view_ratio": round(ratio, 3), "est_camera_angle_deg": round(float(np.degrees(theta)), 1)}


def measure_rep(ctx, rep, fps, depth_signal):
    rep_frames = sorted(i for i in ctx.f if rep["start_i"] <= i <= rep["end_i"])
    bottom_t = rep["bottom_t"]
    bot = _window(ctx, rep_frames, bottom_t, BOTTOM_WINDOW_S)
    out = {}

    def unavailable(reason):
        return {"value": None, "uncertainty": None, "reason": reason}

    bottom_ok = rep["bottom_in_view"] and bot
    whole_ok = rep["complete"] and rep["enough_tracking"]

    # --- bottom metrics -----------------------------------------------------
    if not bottom_ok:
        for m in ("depth_margin", "back_angle", "knee_toe_offset", "heel_lift", "bar_midfoot_offset"):
            # A partial movement whose bottom is cut off: rep_incomplete. A
            # complete rep whose bottom frames are unclear: low_visibility.
            out[m] = unavailable("rep_incomplete" if not (rep["complete"] or rep["bottom_in_view"])
                                 else "low_visibility")
    else:
        th, foot, d = ctx.thigh, ctx.foot, ctx.dir
        out["depth_margin"] = _measure(ctx, bot, ["hip", "knee"],
                                       lambda P, i: (P["hip"][1] - P["knee"][1]) / th)
        jit_px = (rep.get("_bar_jitter") or (ctx.bar_seg or {}).get("jitter_thigh") or 0.05) * th
        r = _torso_angle(ctx, bot, _torso_method(ctx, bot), jit_px)
        if r and r["method"] == "hip_to_bar":
            # the bar sits on the back, a little behind and below the
            # shoulder joint: the line differs from the torso line by a few deg
            r["uncertainty"] = float(np.hypot(r["uncertainty"], BAR_TORSO_SIGMA_DEG))
        out["back_angle"] = r
        out["knee_toe_offset"] = _measure(ctx, bot, ["knee", "big_toe"],
                                          lambda P, i: (P["knee"][0] - P["big_toe"][0]) * d / foot)
        # Heel lift: how much higher the heel sits relative to the big toe at
        # the bottom than at the standing start. Measured against the toe
        # (which stays on the floor), so a camera that moves or tilts during
        # the rep does not look like a heel lift (facing_left_1rep: the whole
        # foot moved 40 px up the image).
        start = _window(ctx, rep_frames, rep["start_t"], START_WINDOW_S)
        if rep["complete"] and start:
            rise0 = float(np.median([ctx.f[i]["lm"][ctx.n("big_toe")][1] - ctx.f[i]["lm"][ctx.n("heel")][1]
                                     for i in start]))
            s0 = float(np.hypot(ctx.sigma(start[len(start) // 2], "heel"),
                                ctx.sigma(start[len(start) // 2], "big_toe")))
            out["heel_lift"] = _measure(
                ctx, bot, ["heel", "big_toe"],
                lambda P, i: ((P["big_toe"][1] - P["heel"][1]) - P["rise0"][1]) / foot,
                extra_sigma=lambda i: {"rise0": (np.array([0.0, rise0]), s0)})
            if out["heel_lift"]:
                out["heel_lift"]["uncertainty"] = float(np.hypot(out["heel_lift"]["uncertainty"],
                                                                 HEEL_SYS_SIGMA_FOOT))
        else:
            out["heel_lift"] = unavailable("rep_incomplete")

        # Bar over midfoot at the bottom. Midfoot from the frames around the
        # bottom (feet are planted; camera may move between reps).
        mid_frames = _window(ctx, rep_frames, bottom_t, 0.3)
        mf = _midfoot(ctx, mid_frames)
        bar_seg = ctx.bar_seg
        if not bar_seg or not bar_seg["bar_found"]:
            out["bar_midfoot_offset"] = unavailable("bar_not_tracked")
        else:
            jit = (rep.get("_bar_jitter") or bar_seg.get("jitter_thigh") or 0.05) * th

            def bar_at(i):
                b = ctx.bar.get(i)
                if not b or not b["bar"]:
                    return None
                return {"bar": (np.array(b["bar"], dtype=float), jit),
                        "mid": (np.array([mf, 0.0]), MIDFOOT_SIGMA_THIGH * th)}
            bar_frames = [i for i in bot if bar_at(i) is not None]
            r = _measure(ctx, bar_frames, [], lambda P, i: (P["bar"][0] - P["mid"][0]) * d / foot,
                         extra_sigma=bar_at) if bar_frames else None
            if r:
                r["inputs"] = {"bar": ctx.bar[bar_frames[len(bar_frames) // 2]]["source"],
                               "heel": ctx.status(bar_frames[0], "heel"),
                               "big_toe": ctx.status(bar_frames[0], "big_toe")}
            if r:
                r["uncertainty"] = float(np.hypot(r["uncertainty"], BAR_YAW_SIGMA_FOOT))
            out["bar_midfoot_offset"] = r or unavailable("bar_not_tracked")
        for m in ("depth_margin", "back_angle", "knee_toe_offset"):
            if out[m] is None:
                out[m] = unavailable("low_visibility")

    # --- whole-rep metrics ----------------------------------------------------
    if not whole_ok:
        reason = "rep_incomplete" if not rep["complete"] else "low_visibility"
        for m in ("bar_horizontal_range", "early_ascent_back_angle_change", "bottom_dwell_seconds"):
            out[m] = unavailable(reason)
        return out

    th = ctx.thigh
    usable = [i for i in rep_frames if ctx.g[i]["usable"] and ctx.f[i]["lm"]]

    # Bar path: horizontal spread of (bar - midfoot) across the rep. Robust
    # range (5th-95th percentile) so one bad frame does not decide it.
    bar_seg = ctx.bar_seg
    have = [i for i in usable if ctx.bar.get(i) and ctx.bar[i]["bar"]]
    if not bar_seg or not bar_seg["bar_found"] or len(have) < MIN_BAR_TRACKED * len(rep_frames):
        out["bar_horizontal_range"] = unavailable("bar_not_tracked")
    else:
        mids = np.array([(ctx.f[i]["lm"][ctx.n("heel")][0] + ctx.f[i]["lm"][ctx.n("big_toe")][0]) / 2
                         for i in have])
        # feet are planted: a running median removes heel/toe jitter but
        # follows a camera pan
        k = 5
        mids_s = np.array([np.median(mids[max(0, j - k // 2):j + k // 2 + 1]) for j in range(len(mids))])
        rel = np.array([ctx.bar[i]["bar"][0] for i in have]) - mids_s
        rng = float(np.percentile(rel, 95) - np.percentile(rel, 5)) / ctx.foot
        jit = rep.get("_bar_jitter") or bar_seg.get("jitter_thigh") or 0.05
        unc = float(np.hypot(jit * th, MIDFOOT_SIGMA_THIGH * th)) / ctx.foot
        out["bar_horizontal_range"] = {
            "value": rng, "uncertainty": unc, "frames": [ctx.f[i]["i"] for i in have],
            "inputs": {"bar_observed_share": round(sum(ctx.bar[i]["source"] == "observed" for i in have) / len(have), 2)},
        }

    # Smoothed hip height over the rep (y down: larger = lower).
    t_all = np.array([ctx.f[i]["t"] for i in rep_frames])
    hip_y = np.array([ctx.f[i]["lm"][ctx.n("hip")][1] if (ctx.g[i]["usable"] and ctx.f[i]["lm"]) else np.nan
                      for i in rep_frames])
    ok = ~np.isnan(hip_y)
    hip_y = np.interp(np.arange(len(hip_y)), np.flatnonzero(ok), hip_y[ok])
    win = max(5, int(round(DWELL_SMOOTH_S * fps)) | 1)
    if len(hip_y) > win:
        hip_y = savgol_filter(hip_y, win, 2)
    kb = int(np.argmax(hip_y))  # lowest smoothed hip within the rep

    # Bottom dwell: contiguous time around the lowest point with the hip
    # within DWELL_TOL_THIGH of it.
    tol = DWELL_TOL_THIGH * th
    a = kb
    while a > 0 and hip_y[a - 1] >= hip_y[kb] - tol:
        a -= 1
    b = kb
    while b < len(hip_y) - 1 and hip_y[b + 1] >= hip_y[kb] - tol:
        b += 1
    dwell = float(t_all[b] - t_all[a]) + 1.0 / fps
    out["bottom_dwell_seconds"] = {
        "value": dwell, "uncertainty": 1.0 / fps,
        "frames": [ctx.f[rep_frames[a]]["i"], ctx.f[rep_frames[b]]["i"]],
        "inputs": {"hip": ctx.status(rep_frames[kb], "hip")},
    }

    # Hip drive: back angle when the hip has risen one third of the rep's
    # vertical range, minus back angle at the bottom (rules.yaml phase_definition).
    top = float(hip_y[-1])
    third = hip_y[kb] - (hip_y[kb] - top) / 3.0
    k3 = next((k for k in range(kb, len(hip_y)) if hip_y[k] <= third), None)
    if k3 is None:
        out["early_ascent_back_angle_change"] = unavailable("rep_incomplete")
    else:
        w_b = _window(ctx, rep_frames, ctx.f[rep_frames[kb]]["t"], BOTTOM_WINDOW_S)
        w_3 = _window(ctx, rep_frames, ctx.f[rep_frames[k3]]["t"], BOTTOM_WINDOW_S)
        # Same torso line at both moments, so a method switch cannot fake a change.
        method = _torso_method(ctx, w_b)
        if method == "bar" and _torso_method(ctx, w_3) not in ("bar", "shoulder"):
            method = "shoulder_estimated"
        if method == "bar" and not all(ctx.bar.get(i) and ctx.bar[i]["bar"] for i in w_3):
            method = "shoulder_estimated"
        jit_px = (rep.get("_bar_jitter") or (ctx.bar_seg or {}).get("jitter_thigh") or 0.05) * th
        a_b = _torso_angle(ctx, w_b, method, jit_px)
        a_3 = _torso_angle(ctx, w_3, method, jit_px)
        if not a_b or not a_3:
            out["early_ascent_back_angle_change"] = unavailable("low_visibility")
        else:
            key = "bar" if a_b["method"] == "hip_to_bar" else "shoulder"
            inputs = {f"{key}_bottom": a_b["inputs"][key], f"{key}_third": a_3["inputs"][key]}
            out["early_ascent_back_angle_change"] = {
                "value": a_3["value"] - a_b["value"],
                "uncertainty": float(np.hypot(a_b["uncertainty"], a_3["uncertainty"])),
                "frames": [ctx.f[rep_frames[kb]]["i"], ctx.f[rep_frames[k3]]["i"]],
                "method": a_b["method"],
                "inputs": inputs,
            }
    return out


def measure(pose: dict, reps: dict, bar: dict | None, gates: dict | None = None) -> dict:
    gates = gates or load_gates()
    fps = pose["analysis"]["fps"]
    frames_by_i = {f["i"]: f for f in pose["frames"]}
    gate_by_i = {g["i"]: g for g in reps["frames"]}
    bar_by_i = {f["i"]: f for f in (bar or {}).get("frames", [])}
    bar_segs = {s["segment"]: s for s in (bar or {}).get("segments", [])}
    bar_reps = {(r["rep"], r["partial_id"]): r for r in (bar or {}).get("reps", [])}
    segs = {s["segment"]: s for s in reps["segments"]}

    out_reps = []
    for rep in reps["reps"]:
        seg = segs[rep["segment"]]
        ctx = Ctx(seg, frames_by_i, gate_by_i, bar_by_i, bar_segs.get(rep["segment"]), gates)
        r = dict(rep)
        br = bar_reps.get((rep.get("rep"), rep.get("partial_id")))
        r["_bar_jitter"] = br.get("jitter_thigh") if br else None
        m = measure_rep(ctx, r, fps, seg["depth_signal"])
        view = _view_term(ctx, rep, m)
        for v in m.values():
            for k in ("value", "uncertainty"):
                if v.get(k) is not None:
                    v[k] = round(v[k], 3)
        out_reps.append({
            "rep": rep.get("rep"), "partial_id": rep.get("partial_id"),
            "complete": rep["complete"], "segment": rep["segment"],
            "start_t": rep["start_t"], "bottom_t": rep["bottom_t"], "end_t": rep["end_t"],
            "bottom_in_view": rep["bottom_in_view"],
            "scale": {"thigh_px": round(ctx.thigh, 1), "foot_px": round(ctx.foot, 1),
                      "foot_to_thigh": round(ctx.foot / ctx.thigh, 2)},
            "bar_found": bool(ctx.bar_seg and ctx.bar_seg["bar_found"]),
            "bar_jitter_thigh": r["_bar_jitter"],
            "view": view,
            "metrics": m,
        })
    return {
        "video": pose["video"],
        "method": {
            "lm_sigma_thigh": LM_SIGMA_THIGH, "estimated_factor": ESTIMATED_FACTOR,
            "midfoot_sigma_thigh": MIDFOOT_SIGMA_THIGH, "bar_yaw_sigma_foot": BAR_YAW_SIGMA_FOOT,
            "bar_torso_sigma_deg": BAR_TORSO_SIGMA_DEG, "heel_sys_sigma_foot": HEEL_SYS_SIGMA_FOOT,
            "bottom_window_s": BOTTOM_WINDOW_S,
            "dwell_tol_thigh": DWELL_TOL_THIGH, "mc_samples": MC_SAMPLES,
        },
        "reps": out_reps,
    }


UNITS = {"depth_margin": "thigh", "back_angle": "deg", "knee_toe_offset": "foot", "heel_lift": "foot",
         "bar_midfoot_offset": "foot", "bar_horizontal_range": "foot",
         "early_ascent_back_angle_change": "deg", "bottom_dwell_seconds": "s"}


def main() -> None:
    ap = argparse.ArgumentParser(description="Measure each rep.")
    ap.add_argument("pose"); ap.add_argument("reps"); ap.add_argument("bar"); ap.add_argument("out")
    a = ap.parse_args()
    pose = json.loads(Path(a.pose).read_text())
    reps = json.loads(Path(a.reps).read_text())
    bar = json.loads(Path(a.bar).read_text()) if Path(a.bar).exists() else None
    out = measure(pose, reps, bar)
    Path(a.out).write_text(json.dumps(out, indent=1))
    for r in out["reps"]:
        name = f"rep {r['rep']}" if r["rep"] else f"partial {r['partial_id']}"
        parts = []
        for k, v in r["metrics"].items():
            if v["value"] is None:
                parts.append(f"{k}=—({v['reason']})")
            else:
                est = [p for p, s in (v.get("inputs") or {}).items() if s in ("estimated", "interpolated")]
                parts.append(f"{k}={v['value']:+.2f} +/-{v['uncertainty']:.2f} {UNITS[k]}"
                             + (f"[est:{','.join(est)}]" if est else ""))
        print(f"  {name:9} bottom {r['bottom_t']:.1f}s foot/thigh={r['scale']['foot_to_thigh']}")
        for p in parts:
            print(f"      {p}")


if __name__ == "__main__":
    main()
