"""Regression test for Step 7 (measurements).

Runs pipeline.measure on the saved pose / reps / bar files in evidence/ (no
video, a few seconds). Checks are either physical facts seen by eye on the
bottom-frame sheets (evidence/measure/*.jpg, evidence/MEASURE_CHECK.md) or
repeatability: the two edited videos are re-encoded copies of the main video,
run through every step again, so the same rep must give the same numbers.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

import pytest

from pipeline.measure import measure

EVIDENCE = Path(__file__).resolve().parents[2] / "evidence"
METRICS = ["depth_margin", "back_angle", "knee_toe_offset", "heel_lift", "bar_midfoot_offset",
           "bar_horizontal_range", "early_ascent_back_angle_change", "bottom_dwell_seconds"]


@lru_cache(maxsize=None)
def run(name: str) -> dict:
    load = lambda p: json.loads(p.read_text()) if p.exists() else None  # noqa: E731
    pose = load(EVIDENCE / "pose" / f"{name}.pose.json")
    reps = load(EVIDENCE / "pose" / f"{name}.reps.json")
    if pose is None or reps is None:
        pytest.skip(f"missing pose/reps for {name}")
    return measure(pose, reps, load(EVIDENCE / "bar" / f"{name}.bar.json"))


def complete(name):
    return [r for r in run(name)["reps"] if r["rep"]]


def val(r, m):
    return r["metrics"][m]["value"]


def test_main_video_all_metrics_measured():
    reps = complete("barbell_side_heavy_5reps")
    assert len(reps) == 5
    for r in reps:
        for m in METRICS:
            assert val(r, m) is not None, m
            assert r["metrics"][m]["uncertainty"] > 0, m
        # Seen by eye: hip just above the knee centre (Step 4), torso ~60 deg,
        # no pause, bar ahead of midfoot at the bottom (zoomed feet check).
        assert -0.15 <= val(r, "depth_margin") <= 0.02
        assert 50 <= val(r, "back_angle") <= 70
        assert r["metrics"]["back_angle"]["method"] == "hip_to_bar"   # shoulder hidden by the plate
        assert val(r, "bottom_dwell_seconds") <= 0.35
        assert 0.2 <= val(r, "bar_midfoot_offset") <= 0.6


@pytest.mark.parametrize("copy,pairs", [
    ("synth_long_pause", [(1, 1), (3, 3), (4, 4), (5, 5)]),   # rep 2 is the edited one
    ("synth_midrep_cut", [(1, 2), (2, 3), (3, 4)]),           # starts mid rep 1
])
def test_same_rep_same_numbers(copy, pairs):
    main = {r["rep"]: r for r in complete("barbell_side_heavy_5reps")}
    other = {r["rep"]: r for r in complete(copy)}
    for c, m in pairs:
        for k in METRICS:
            if k == "bottom_dwell_seconds":
                continue
            a, b = other[c]["metrics"][k], main[m]["metrics"][k]
            tol = 1.5 * max(a["uncertainty"], b["uncertainty"])
            assert abs(a["value"] - b["value"]) <= tol, (copy, c, m, k, a["value"], b["value"])


def test_pause_measured():
    # Frozen 3 s bottom frame.
    assert 2.9 <= val(complete("synth_long_pause")[1], "bottom_dwell_seconds") <= 3.5
    # Real paused reps are longer than every bounce rep in the other videos.
    paused = [val(r, "bottom_dwell_seconds") for r in complete("paused_backlit_3reps")]
    bounce = [val(r, "bottom_dwell_seconds") for v in ("barbell_side_heavy_5reps", "rack_occluded_225lb_5reps")
              for r in complete(v)]
    assert min(paused) > max(bounce)
    assert all(0.45 <= p <= 0.8 for p in paused)


def test_moving_camera_is_not_a_heel_lift():
    # facing_left_1rep: the whole foot moves ~40 px up the image (camera
    # moved); heels are flat by eye.
    r = complete("facing_left_1rep")[0]
    assert abs(val(r, "heel_lift")) < 0.2


def test_hidden_shoulder_uses_bar():
    # 225 lb: guessed shoulder behind the plate gave 51-74 deg; hip-to-bar is steady.
    angles = [val(r, "back_angle") for r in complete("rack_occluded_225lb_5reps")]
    assert all(r["metrics"]["back_angle"]["method"] == "hip_to_bar" for r in complete("rack_occluded_225lb_5reps"))
    assert max(angles) - min(angles) < 6


def test_unavailable_reasons():
    # Paused video: bar not tracked (angled camera).
    for r in complete("paused_backlit_3reps"):
        assert r["metrics"]["bar_midfoot_offset"]["reason"] == "bar_not_tracked"
        assert val(r, "depth_margin") is not None
    # Common sample: partial movements, no bar; bottom metrics only where the bottom was seen.
    for r in run("common_sample")["reps"]:
        assert r["metrics"]["bar_midfoot_offset"]["value"] is None
        assert r["metrics"]["bottom_dwell_seconds"]["reason"] == "rep_incomplete"
        assert (val(r, "depth_margin") is not None) == r["bottom_in_view"]
    # Legs only / cluttered rack: nothing measurable.
    for v in ("unsuitable_legs_only", "rack_cluttered_80kg_5reps"):
        for r in run(v)["reps"]:
            assert all(val(r, m) is None for m in METRICS)


# --- Injected faults --------------------------------------------------------
# No usable side-view video of a real faulty squat was found (see
# evidence/MEASURE_CHECK.md). These tests move landmarks / the bar in a copy
# of the main video's data to make a known fault, and check the measurement
# sees it clearly (value outside the uncertainty). They test the measurement
# logic, not the pose model on a real bad squat.
import copy  # noqa: E402

import numpy as np  # noqa: E402

MAIN = "barbell_side_heavy_5reps"


def _load(name):
    return {k: json.loads((EVIDENCE / d / f"{name}.{k}.json").read_text())
            for k, d in (("pose", "pose"), ("reps", "pose"), ("bar", "bar"))}


def _taper(t, t0, half):
    """1 at t0, falls to 0 at +/- half (smooth, so it looks like movement)."""
    return max(0.0, 1.0 - abs(t - t0) / half) ** 0.5


def _rep(data, n):
    return next(r for r in data["reps"]["reps"] if r["rep"] == n)


def _faulted(fn):
    data = copy.deepcopy(_load(MAIN)) if (EVIDENCE / "bar" / f"{MAIN}.bar.json").exists() else pytest.skip()
    fn(data)
    return measure(data["pose"], data["reps"], data["bar"])


def _scale(key):
    return complete(MAIN)[0]["scale"][key]    # thigh_px / foot_px of the main video


def _metric(res, n, m):
    return next(r for r in res["reps"] if r["rep"] == n)["metrics"][m]


def test_injected_shallow_squat_is_seen():
    def raise_hip(d):
        r = _rep(d, 2)
        for f in d["pose"]["frames"]:
            w = _taper(f["t"], r["bottom_t"], 0.6)
            for s in ("left", "right"):
                f["lm"][f"{s}_hip"][1] -= 0.4 * w * _scale("thigh_px")   # 0.4 thigh higher
    m = _metric(_faulted(raise_hip), 2, "depth_margin")
    assert m["value"] + m["uncertainty"] <= -0.15        # rules.yaml fail band


def test_injected_heel_lift_is_seen():
    def lift_heel(d):
        r = _rep(d, 3)
        foot = _scale("foot_px")
        for f in d["pose"]["frames"]:
            f["lm"]["right_heel"][1] -= 0.3 * foot * _taper(f["t"], r["bottom_t"], 0.5)
    base = _metric(run(MAIN), 3, "heel_lift")
    m = _metric(_faulted(lift_heel), 3, "heel_lift")
    assert m["value"] - base["value"] == pytest.approx(0.3, abs=0.05)
    assert m["value"] - m["uncertainty"] >= 0.12         # rules.yaml fail band


def test_injected_bar_forward_is_seen():
    def push_bar(d):
        r = _rep(d, 3)
        foot = _scale("foot_px")
        for b in d["bar"]["frames"]:
            if b["bar"] and r["start_t"] <= b["t"] <= r["end_t"]:
                b["bar"][0] += 0.6 * foot
    base = _metric(run(MAIN), 3, "bar_midfoot_offset")
    m = _metric(_faulted(push_bar), 3, "bar_midfoot_offset")
    assert m["value"] - base["value"] == pytest.approx(0.6, abs=0.05)
    assert m["value"] - m["uncertainty"] >= 0.40         # rules.yaml fail band


@pytest.mark.parametrize("deg,check", [(30, lambda v, u: v - u >= 20),     # chest up first
                                       (-30, lambda v, u: v + u <= -20)])  # hips shoot up
def test_injected_hip_drive_fault_is_seen(deg, check):
    def rotate_torso(d):
        r = _rep(d, 4)
        t_b, t_e = r["bottom_t"], r["end_t"]
        hips = {f["i"]: np.array(f["lm"]["right_hip"][:2]) for f in d["pose"]["frames"]}
        for b in d["bar"]["frames"]:
            if not b["bar"] or not (t_b < b["t"] <= t_e) or b["i"] not in hips:
                continue
            ramp = min(1.0, (b["t"] - t_b) / (0.4 * (t_e - t_b)))   # full rotation early in the ascent
            v = np.array(b["bar"]) - hips[b["i"]]
            a = np.arctan2(-v[1], v[0]) + np.radians(deg * ramp)
            L = np.hypot(*v)
            b["bar"] = list(hips[b["i"]] + L * np.array([np.cos(a), -np.sin(a)]))
    m = _metric(_faulted(rotate_torso), 4, "early_ascent_back_angle_change")
    base = _metric(run(MAIN), 4, "early_ascent_back_angle_change")
    assert m["method"] == "hip_to_bar"
    assert check(m["value"], m["uncertainty"]), (base, m)
