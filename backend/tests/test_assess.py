"""Tests for Step 8 (rule engine): measurements -> verdicts.

Uses the saved Step 7 inputs in evidence/ (no video, a few seconds).
"""
from __future__ import annotations

import copy
import json
from functools import lru_cache

import pytest

from pipeline.assess import assess, decide, load_skill
from pipeline.measure import measure
from tests import test_measure as TM

SKILL = load_skill()
RULE = {r["id"]: r for r in SKILL["rules"]}
REP_RULES = [r["id"] for r in SKILL["rules"] if r["side_view"] != "not_assessable"]


@lru_cache(maxsize=None)
def run(name):
    reps = json.loads((TM.EVIDENCE / "pose" / f"{name}.reps.json").read_text())
    return assess(TM.run(name), reps, SKILL)


def verdicts(name, rule_id):
    return [(r, v) for r in run(name)["reps"] for v in r["verdicts"] if v["rule_id"] == rule_id]


# --- the interval rule (D15) ---------------------------------------------------

DEPTH = RULE["depth_below_parallel"]["assessment"]     # meets >= 0.02, fails <= -0.15


@pytest.mark.parametrize("value,unc,expected", [
    (0.10, 0.05, ("meets_standard", "meets", None)),            # [0.05, 0.15] inside meets
    (0.03, 0.05, ("cannot_assess", None, "meets")),            # straddles the meets edge
    (-0.30, 0.10, ("does_not_meet_standard", "above_parallel", None)),
    (-0.20, 0.10, ("cannot_assess", None, "above_parallel")),  # straddles the fails edge
    (-0.05, 0.01, ("cannot_assess", None, None)),              # in the gap
])
def test_interval_rule(value, unc, expected):
    assert decide(value, unc, DEPTH) == expected


def test_bands_come_from_rules_yaml():
    # Editing rules.yaml changes the verdict with no code change.
    skill = copy.deepcopy(SKILL)
    for r in skill["rules"]:
        if r["id"] == "depth_below_parallel":
            r["assessment"]["meets"]["min"] = -0.2
    reps = json.loads((TM.EVIDENCE / "pose" / f"{TM.MAIN}.reps.json").read_text())
    res = assess(TM.run(TM.MAIN), reps, skill)
    depth = [v for r in res["reps"] for v in r["verdicts"] if v["rule_id"] == "depth_below_parallel"]
    assert all(v["verdict"] == "meets_standard" for v in depth)


# --- every verdict is complete --------------------------------------------------

@pytest.mark.parametrize("name", ["barbell_side_heavy_5reps", "paused_backlit_3reps", "common_sample",
                                  "rack_occluded_225lb_5reps", "facing_left_1rep"])
def test_every_verdict_is_explained(name):
    res = run(name)
    for r in res["reps"]:
        assert [v["rule_id"] for v in r["verdicts"]] == REP_RULES
        for v in r["verdicts"]:
            assert v["ref_pages"] and v["standard"]
            assert v["timestamp_s"] is not None
            if v["verdict"] == "cannot_assess":
                assert v["reason"] in SKILL["reason_codes"] and v["feedback"] is None
            else:
                assert v["feedback"] == RULE[v["rule_id"]]["feedback"][v["label"]].strip()
            if v["measurement"]:
                m = v["measurement"]
                assert "±" in m["text"] and m["uncertainty_note"] and m["inputs"]
                assert "implementation" in v["bands"]["origin"]   # our numbers, never the document's
            if v["side_view"] == "partial":
                assert RULE[v["rule_id"]]["partial_reason"] in v["caveats"]
    assert {x["rule_id"] for x in res["not_assessable"]} == {
        r["id"] for r in SKILL["rules"] if r["side_view"] == "not_assessable"}


# --- expected outcomes on the evidence videos -----------------------------------

def test_main_video():
    res = run(TM.MAIN)
    assert res["summary"]["complete_reps"] == 5
    # Nothing on this clean set is called a fault.
    assert all(v["verdict"] != "does_not_meet_standard" for r in res["reps"] for v in r["verdicts"])
    # Hip just above the knee centre: too close to call (D17), never "meets".
    assert all(v["reason"] == "borderline" for _, v in verdicts(TM.MAIN, "depth_below_parallel"))
    for rule in ("hip_drive", "no_pause_at_bottom"):
        assert all(v["verdict"] == "meets_standard" for _, v in verdicts(TM.MAIN, rule))
    # Bar ahead of midfoot: borderline, with the light-load caveat where it leans forward.
    for _, v in verdicts(TM.MAIN, "bar_over_midfoot"):
        assert v["verdict"] == "cannot_assess"
        if v["leaning"] == "bar_forward":
            assert any("ref p.8" in c for c in v["caveats"])


def test_paused_video():
    vs = verdicts("paused_backlit_3reps", "no_pause_at_bottom")
    assert sum(v["label"] == "paused" for _, v in vs) >= 2
    assert all(v["label"] == "paused" or v["leaning"] == "paused" for _, v in vs)
    for rule in ("bar_over_midfoot", "bar_path_vertical"):
        assert all(v["reason"] == "bar_not_tracked" for _, v in verdicts("paused_backlit_3reps", rule))
    # Angled camera is flagged on each rep.
    assert all(any("off a true side view" in n for n in r["notes"]) for r in run("paused_backlit_3reps")["reps"])


def test_facing_left_deep_rep():
    (_, depth), = verdicts("facing_left_1rep", "depth_below_parallel")
    assert depth["verdict"] == "meets_standard"


def test_noisy_bar_is_not_judged():
    for rule in ("bar_over_midfoot", "bar_path_vertical"):
        assert all(v["verdict"] == "cannot_assess" for _, v in verdicts("rack_occluded_225lb_5reps", rule))


def test_partial_movements_bottom_only():
    res = run("common_sample")
    assert res["summary"]["complete_reps"] == 0 and res["summary"]["partial_movements_assessed"] >= 1
    for r in res["reps"]:
        assert not r["complete"] and r["notes"]
        for v in r["verdicts"]:
            if RULE[v["rule_id"]]["assessment"]["phase"] != "bottom":
                assert v["reason"] == "rep_incomplete"


@pytest.mark.parametrize("name", ["unsuitable_legs_only", "rack_cluttered_80kg_5reps"])
def test_no_rep_videos(name):
    res = run(name)
    assert res["reps"] == []
    assert res["summary"]["headline"].startswith("No rep could be assessed")
    assert res["summary"]["video_issues"]
    for s in res["rules"]:
        assert s["overall"] == "cannot_assess" and s["cannot_assess_reasons"] == {"no_rep_assessed": 1}


# --- injected faults (see test_measure.py) -> fails with the right label ---------

def _assess_faulted(fn):
    data = copy.deepcopy(TM._load(TM.MAIN))
    fn(data)
    return assess(measure(data["pose"], data["reps"], data["bar"]), data["reps"], SKILL)


def _shift(key, part=None, axis=1, amount=0.0, rep=2, half=0.6):
    def fn(d):
        r = TM._rep(d, rep)
        if part:
            for f in d["pose"]["frames"]:
                w = TM._taper(f["t"], r["bottom_t"], half)
                for name in part:
                    f["lm"][name][axis] += amount * w * TM._scale(key)
        else:
            for b in d["bar"]["frames"]:
                if b["bar"] and r["start_t"] <= b["t"] <= r["end_t"]:
                    b["bar"][axis] += amount * TM._scale(key)
    return fn


@pytest.mark.parametrize("fn,rep,rule,label", [
    (_shift("thigh_px", ["left_hip", "right_hip"], 1, -0.4, rep=2), 2, "depth_below_parallel", "above_parallel"),
    (_shift("foot_px", ["right_heel"], 1, -0.3, rep=3, half=0.5), 3, "heels_down", "heels_up"),
    (_shift("foot_px", None, 0, 0.6, rep=3), 3, "bar_over_midfoot", "bar_forward"),
])
def test_injected_fault_fails(fn, rep, rule, label):
    res = _assess_faulted(fn)
    v = next(v for r in res["reps"] if r["rep"] == rep for v in r["verdicts"] if v["rule_id"] == rule)
    assert (v["verdict"], v["label"]) == ("does_not_meet_standard", label)
    s = next(s for s in res["rules"] if s["rule_id"] == rule)
    assert s["overall"] == "does_not_meet_standard" and s["failed_reps"] == [f"rep {rep}"]


@pytest.mark.parametrize("copy_name,pairs", [
    ("synth_long_pause", [(1, 1), (2, 2), (3, 3), (4, 4), (5, 5)]),
    ("synth_midrep_cut", [(1, 2), (2, 3), (3, 4)]),
])
def test_copies_never_flip_meets_and_fails(copy_name, pairs):
    # Same rep, re-encoded: a verdict may move to/from borderline at a band
    # edge, but never from meets to fails or back.
    def by_rep(name):
        return {r["rep"]: {v["rule_id"]: v for v in r["verdicts"]} for r in run(name)["reps"] if r["rep"]}
    a, b = by_rep(copy_name), by_rep(TM.MAIN)
    decided = {"meets_standard", "does_not_meet_standard"}
    for c, m in pairs:
        for rule, va in a[c].items():
            if copy_name == "synth_long_pause" and c == 2 and rule == "no_pause_at_bottom":
                assert va["label"] == "paused"      # the edited rep
                continue
            vb = b[m][rule]
            if va["verdict"] in decided and vb["verdict"] in decided:
                assert va["verdict"] == vb["verdict"], (copy_name, c, rule)
