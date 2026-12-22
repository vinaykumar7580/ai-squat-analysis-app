"""Regression test for Step 5 (rep detection).

Runs detect_reps on the saved pose files in evidence/pose/ (no models, no
video needed, a few seconds). Every expected count and bottom time below was
confirmed by eye on frame sheets (evidence/REPS_CHECK.md), not copied from
the program's own output.

If a pose file is regenerated (pose model or Step 3 change), re-run
`python -m pipeline.reps` on it and re-check by eye before changing a number
here.

Run from backend/:  python -m pytest tests -q
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from pipeline.reps import detect_reps, load_gates

POSE_DIR = Path(__file__).resolve().parents[2] / "evidence" / "pose"
GATES = load_gates()


def run(name: str) -> dict:
    path = POSE_DIR / f"{name}.pose.json"
    if not path.exists():
        pytest.skip(f"missing {path}")
    return detect_reps(json.loads(path.read_text()), GATES)


def complete(r):
    return [m for m in r["reps"] if m["complete"]]


def partial(r):
    return [m for m in r["reps"] if not m["complete"]]


# name -> by-eye bottom times (s) of the complete reps, and tolerance (s).
# Tolerance = spacing of the frame sheet used for the eye check.
COMPLETE_REPS = {
    # 130 kg x 5, faces right. Bottoms checked at full resolution (Step 4).
    "barbell_side_heavy_5reps": ([6.3, 11.9, 19.2, 28.2, 36.9], 0.2),
    # Clean side view, faces left, one rep.
    "facing_left_1rep": ([6.0], 1.0),
    # 225 lb x 5, faces left; plate hides head+torso at every bottom.
    "rack_occluded_225lb_5reps": ([10.8, 14.6, 18.4, 23.6, 29.3], 0.75),
    # Paused low-bar x 3, backlit, a bag in view. Bottom = middle of each
    # pause seen by eye (2.4-4.2, 10.2-11.4, 19.8-21.6 s).
    "paused_backlit_3reps": ([3.3, 10.8, 20.7], 1.0),
    # Main video with rep-2 bottom frame held for 3 s: still 5 reps,
    # later bottoms shifted by 3 s.
    "synth_long_pause": ([6.3, 11.9, 22.2, 31.2, 39.9], 0.3),
    # Main video cut to 5.6-34.5 s: original reps 2-4 are complete.
    "synth_midrep_cut": ([11.9 - 5.6, 19.2 - 5.6, 28.2 - 5.6], 0.3),
}


@pytest.mark.parametrize("name", COMPLETE_REPS)
def test_complete_reps_match_eye(name):
    r = run(name)
    want, tol = COMPLETE_REPS[name]
    got = [m["bottom_t"] for m in complete(r)]
    assert len(got) == len(want), f"{name}: {len(got)} complete reps, expected {len(want)}: {got}"
    for g, w in zip(got, want):
        assert abs(g - w) <= tol, f"{name}: bottom {g:.2f}s, eye {w:.2f}s"
    assert all(m["bottom_in_view"] and m["enough_tracking"] for m in complete(r))
    assert not r["rejected"]


def test_main_video_exact_bottom_frames():
    r = run("barbell_side_heavy_5reps")
    assert [m["bottom_i"] for m in complete(r)] == [190, 358, 576, 846, 1108]
    assert partial(r) == []


def test_long_pause_is_inside_rep_2():
    # Frozen bottom frame spans 358/30 .. 448/30 s = 11.93 .. 14.93 s.
    rep2 = complete(run("synth_long_pause"))[1]
    assert rep2["start_t"] <= 11.93 and rep2["end_t"] >= 14.9


def test_midrep_start_is_partial():
    r = run("synth_midrep_cut")
    first = r["reps"][0]
    assert not first["complete"]
    assert "did_not_start_standing" in first["incomplete_reason"] or \
        "cut_off_at_start" in first["incomplete_reason"]
    assert abs(first["bottom_t"] - (6.3 - 5.6)) <= 0.3


def test_legs_only_has_no_reps():
    r = run("unsuitable_legs_only")
    assert complete(r) == []
    assert r["summary"]["frame_status"]["body_out_of_frame"]["share"] > 0.5


def test_cluttered_rack_no_false_reps():
    # 5 real reps (bottoms ~22, 26, 32, 38, 45.5 s by eye), but the plate and
    # rack hide the hip at every bottom. Honest result: no complete reps, no
    # bottom claimed as seen, and the unrack (9.9-12.6 s) rejected.
    r = run("rack_cluttered_80kg_5reps")
    assert complete(r) == []
    assert not any(m["bottom_in_view"] for m in r["reps"])
    assert [x["reason"] for x in r["rejected"]] == ["feet_moved"]
    assert 9 <= r["rejected"][0]["bottom_t"] <= 13.5
    status = r["summary"]["frame_status"]
    assert status.get("multiple_people", {"share": 0})["share"] < 0.05  # rack parts are not people


def test_common_sample():
    # No full side-view rep exists in the sample (D9). The 8 partial
    # movements A-H were checked by eye (evidence/REPS_CHECK.md).
    r = run("common_sample")
    assert complete(r) == []
    bottoms = [m["bottom_t"] for m in partial(r)]
    want = [11.6, 88.5, 93.9, 129.3, 133.8, 134.7, 135.7, 136.9]
    assert len(bottoms) == len(want), bottoms
    for g, w in zip(bottoms, want):
        assert abs(g - w) <= 0.5, (g, w)
    seen = [m["bottom_in_view"] for m in partial(r)]
    assert seen == [False, True, True, True, True, True, True, False]


def _main_with_hidden(frames_to_hide):
    """Main video pose with the near hip made unreadable on some frames."""
    path = POSE_DIR / "barbell_side_heavy_5reps.pose.json"
    if not path.exists():
        pytest.skip("missing main pose")
    pose = json.loads(path.read_text())
    for f in pose["frames"]:
        if f["i"] in frames_to_hide:
            f["lm"]["right_hip"][2] = 0.1        # below min_landmark_visibility
    return detect_reps(pose, GATES)


def test_one_unclear_frame_next_to_bottom_keeps_it():
    # Found through the API: the re-encoded main video had one frame with the
    # hip hidden 4 frames before rep 5's bottom, and all bottom metrics were lost.
    r = _main_with_hidden({1104})
    rep5 = complete(r)[4]
    assert rep5["bottom_i"] == 1108 and rep5["bottom_in_view"]


def test_unclear_side_of_bottom_drops_it():
    # Most of the 0.3 s before the bottom unreadable: the bottom is not trusted.
    r = _main_with_hidden({1100, 1102, 1104, 1106})
    assert not any(m["bottom_in_view"] for m in r["reps"] if abs(m["bottom_t"] - 36.93) < 0.5)
