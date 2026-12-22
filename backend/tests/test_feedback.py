"""Tests for Step 9 (feedback). No network: the AI model is replaced by fakes."""
from __future__ import annotations

import copy
import json
from functools import lru_cache

import pytest

from pipeline import feedback as FB
from pipeline.assess import load_skill
from tests import test_measure as TM

SKILL = load_skill()
VIDEOS = ["barbell_side_heavy_5reps", "paused_backlit_3reps", "common_sample", "facing_left_1rep",
          "rack_occluded_225lb_5reps", "unsuitable_legs_only", "rack_cluttered_80kg_5reps"]


@lru_cache(maxsize=None)
def _assessment(name):
    return json.loads((TM.EVIDENCE / "assess" / f"{name}.assess.json").read_text(encoding="utf-8"))


def assessment(name):
    return copy.deepcopy(_assessment(name))


def fake(*replies):
    """Provider that returns the given replies in turn (dicts are sent as JSON)."""
    calls = []

    def call(system, user):
        calls.append((system, user))
        r = replies[min(len(calls), len(replies)) - 1]
        if isinstance(r, Exception):
            raise r
        return r if isinstance(r, str) else json.dumps(r, ensure_ascii=False)
    call.calls = calls
    return call


def good_reply(name):
    """A valid answer: the rules text reworded a little."""
    out = FB.rules_feedback(assessment(name), SKILL)
    out["overall_summary"] = "Nice work overall. " + out["overall_summary"]
    return out


# --- the rules text ---------------------------------------------------------------

@pytest.mark.parametrize("name", VIDEOS)
def test_rules_text_is_valid(name):
    a = assessment(name)
    out = FB.rules_feedback(a, SKILL)
    assert FB.validate(out, a, SKILL) == []
    assert len(out["findings"]) == sum(len(r["verdicts"]) for r in a["reps"])
    assert len(out["not_checked"]) == 9


def test_rules_text_content():
    out = FB.rules_feedback(assessment("paused_backlit_3reps"), SKILL)
    assert "No stop at the bottom" in out["overall_summary"] and "reps 1, 2" in out["overall_summary"]
    assert out["top_priority"]["rule_id"] == "no_pause_at_bottom"
    assert FB.rules_feedback(assessment(TM.MAIN), SKILL)["top_priority"] is None   # nothing failed
    s = FB.rules_feedback(assessment("unsuitable_legs_only"), SKILL)["overall_summary"]
    assert s.startswith("No rep could be assessed") and "out of frame" in s


# --- the AI path --------------------------------------------------------------------

def test_good_ai_reply_is_used():
    p = fake(good_reply("paused_backlit_3reps"))
    res = FB.write_feedback(assessment("paused_backlit_3reps"), SKILL, provider=p, model="fake")
    assert res["source"] == "ai" and res["attempts"] == 1
    assert res["overall_summary"].startswith("Nice work")
    system, user = p.calls[0]
    assert "Never change a verdict" in system            # SKILL.md is the instruction set
    assert "depth_below_parallel" in user and "0.67 ± 0.07 s" in user   # rules.yaml + verdicts


def _bad(name, change):
    out = good_reply(name)
    change(out)
    return out


@pytest.mark.parametrize("change,problem", [
    (lambda o: o["findings"][0].update(result="meets_standard"), "result changed"),
    (lambda o: o["findings"].pop(), "is missing"),
    (lambda o: o["findings"].append({**o["findings"][0], "rule_id": "squat_speed"}), "not in the input"),
    (lambda o: o.update(overall_summary="You squatted 140 kg with great form."), "number 140"),
    (lambda o: o["findings"][7].update(feedback="As the document says (ref p.30), never pause."), "ref p.30"),
    (lambda o: o.update(top_priority={"rule_id": "hip_drive", "why": "x"}), "top_priority"),
    (lambda o: o["not_checked"].pop(), "not_checked"),
    (lambda o: o["findings"][7].update(explanation="There was a pause at the bottom."), "must state the measured"),
    # rep 3 pause is borderline: the "meets" text would contradict it
    (lambda o: o["findings"][23].update(feedback="Turned around at the bottom without stopping, using the "
                                       "stretch reflex (ref p.16, p.32)."), "uses the 'meets' feedback"),
    # rep 1 pause failed: the "meets" text contradicts it
    (lambda o: o["findings"][7].update(feedback="Turned around at the bottom without stopping, using the "
                                      "stretch reflex (ref p.16)."), "uses the 'meets' feedback"),
])
def test_bad_ai_reply_falls_back(change, problem):
    name = "paused_backlit_3reps"
    p = fake(_bad(name, change))                 # same bad reply on the retry
    res = FB.write_feedback(assessment(name), SKILL, provider=p, model="fake")
    assert res["source"] == "rules" and res["fallback_reason"] == "invalid_output"
    assert any(problem in x for x in res["validation_problems"]), res["validation_problems"]
    assert len(p.calls) == 2                     # one retry, with the problems listed
    assert "rejected for these reasons" in p.calls[1][1]
    assert res["findings"] == FB.rules_feedback(assessment(name), SKILL)["findings"]


def test_retry_can_fix_the_reply():
    name = "paused_backlit_3reps"
    bad = _bad(name, lambda o: o["findings"][0].update(result="meets_standard"))
    res = FB.write_feedback(assessment(name), SKILL, provider=fake(bad, good_reply(name)), model="fake")
    assert res["source"] == "ai" and res["attempts"] == 2


def test_rounded_numbers_are_allowed():
    name = "paused_backlit_3reps"
    ok = _bad(name, lambda o: o.update(overall_summary="Your pause lasted about 0.7 s on rep 1 (0.67 measured)."))
    assert FB.write_feedback(assessment(name), SKILL, provider=fake(ok), model="fake")["source"] == "ai"


@pytest.mark.parametrize("reply,reason", [
    (RuntimeError("429 quota exceeded"), "provider_error"),
    ("Sorry, I can't help with that.", "invalid_output"),
])
def test_provider_errors_fall_back(reply, reason):
    res = FB.write_feedback(assessment(TM.MAIN), SKILL, provider=fake(reply), model="fake")
    assert res["source"] == "rules" and res["fallback_reason"] == reason


def test_no_key_uses_rules(monkeypatch, tmp_path):
    monkeypatch.setattr(FB, "ENV_FILE", tmp_path / "missing.env")
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("FEEDBACK_PROVIDER", raising=False)
    res = FB.write_feedback(assessment(TM.MAIN), SKILL)
    assert res["source"] == "rules" and res["fallback_reason"] == "no_api_key"


def test_env_file_is_read(monkeypatch, tmp_path):
    env = tmp_path / ".env"
    env.write_text('# comment\nGEMINI_MODEL="some-model"\n')
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    FB.load_env(env)
    import os
    assert os.environ["GEMINI_MODEL"] == "some-model"
    monkeypatch.delenv("GEMINI_MODEL")
