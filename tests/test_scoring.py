"""Unit tests for the scoring and the escalation guardrail."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from warmline.scoring import score_checkin, silence_escalation  # noqa: E402

URGENT_FULL = {
    "heating": "none", "room_temp_c": 6, "temp_source": "measured",
    "answered_by": "resident", "food_today": "no", "meds_taken": "no",
    "mobility": "bedbound", "last_seen_days": 0, "power_hours_off": 9, "alone": "yes",
}
URGENT_THIN = {
    "heating": "blanket_only", "room_temp_c": None, "temp_source": "reported",
    "answered_by": "no_answer", "food_today": "unknown", "meds_taken": "unknown",
    "mobility": None, "last_seen_days": 4, "power_hours_off": None, "alone": "yes",
}
OK_FULL = {
    "heating": "electric", "room_temp_c": 21, "temp_source": "measured",
    "answered_by": "resident", "food_today": "yes", "meds_taken": "yes",
    "mobility": "independent", "last_seen_days": 0, "power_hours_off": 0, "alone": "yes",
}
OK_THIN = {
    "heating": "electric", "room_temp_c": None, "temp_source": "reported",
    "answered_by": "neighbour", "food_today": "yes", "meds_taken": "yes",
    "mobility": "independent", "last_seen_days": 2, "power_hours_off": 0, "alone": "yes",
}


def test_urgent_with_good_data_escalates_now():
    s = score_checkin(URGENT_FULL)
    assert s.band == "URGENT"
    assert s.confidence >= 0.5
    assert s.decision == "ESCALATE_NOW"


def test_urgent_with_thin_data_still_escalates():
    s = score_checkin(URGENT_THIN)
    assert s.band in {"URGENT", "WATCH"}
    assert s.decision == "ESCALATE_VERIFY"
    assert s.questions, "an escalation must tell the volunteer what to ask"


def test_low_risk_with_good_data_clears_itself():
    s = score_checkin(OK_FULL)
    assert s.band == "OK"
    assert s.confidence >= 0.75
    assert s.decision == "AUTO_CLEAR"


def test_low_risk_with_thin_data_never_clears_itself():
    s = score_checkin(OK_THIN)
    assert s.band == "OK"
    assert s.confidence < 0.75
    assert s.decision == "NEEDS_MORE_INFO"


def test_missing_signals_lower_confidence_and_are_named():
    full = score_checkin(OK_FULL)
    thin = score_checkin({**OK_FULL, "food_today": "unknown", "meds_taken": "unknown"})
    assert thin.confidence < full.confidence
    assert any("missing" in r for r in thin.reasons)


def test_second_hand_answers_lower_confidence():
    first = score_checkin(OK_FULL)
    second = score_checkin({**OK_FULL, "answered_by": "neighbour"})
    assert second.confidence < first.confidence
    assert any("second-hand" in r for r in second.reasons)


def test_risk_is_bounded():
    for answers in (URGENT_FULL, OK_FULL, URGENT_THIN, OK_THIN, {}):
        s = score_checkin(answers)
        assert 0 <= s.risk <= 100
        assert 0.05 <= s.confidence <= 0.97


def test_silence_rule():
    assert silence_escalation(2) is None
    watch = silence_escalation(3)
    assert watch and watch["priority"] == "WATCH"
    urgent = silence_escalation(6)
    assert urgent and urgent["priority"] == "URGENT"
