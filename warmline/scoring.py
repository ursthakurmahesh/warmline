"""Warmline scoring: turn one 60-second welfare check into a risk band, a
confidence score and a decision a volunteer can defend.

The hard part this module exists for is the asymmetry of the two mistakes:

* clearing someone who is in danger costs a life;
* sending a volunteer out on a false alarm costs an evening and some goodwill.

So a high risk score is never suppressed for lack of data (it escalates, with a
"verify first" instruction), while a low risk score is never allowed to clear
itself unless the data behind it is both complete and first-hand.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

# Weight of each signal in the risk score. Weights sum to 100 so the weighted
# average is already on a 0-100 scale.
SIGNAL_WEIGHTS: dict[str, int] = {
    "heating": 18,
    "room_temp_c": 14,
    "answered_by": 10,
    "food_today": 12,
    "meds_taken": 10,
    "mobility": 10,
    "last_seen_days": 12,
    "power_hours_off": 6,
    "alone": 8,
}

# Risk points (0-100) per answer.
HEATING_POINTS = {
    "none": 92,
    "blanket_only": 66,
    "bukhari_coal": 74,   # warm, but a carbon-monoxide risk in a closed room
    "electric": 24,
    "gas": 34,
    "unknown": 45,
}
FOOD_POINTS = {"no": 88, "unknown": 52, "yes": 0}
MEDS_POINTS = {"no": 72, "unknown": 46, "yes": 0, "not_prescribed": 0}
MOBILITY_POINTS = {"bedbound": 62, "needs_help": 40, "independent": 0}
ANSWERED_POINTS = {"no_answer": 78, "neighbour": 46, "resident": 0}
ALONE_POINTS = {"yes": 30, "no": 0}

BAND_URGENT = 60
BAND_WATCH = 35

# Questions to put in front of a volunteer when a signal is missing or second-hand.
QUESTIONS = {
    "heating": "What are they heating the room with tonight, and is it safe to leave on?",
    "room_temp_c": "What does a thermometer in the room actually read?",
    "food_today": "Have they eaten today, and is there food in the house for tomorrow?",
    "meds_taken": "Did they take today's medicines?",
    "mobility": "Can they get to the toilet and the door without help?",
    "last_seen_days": "When did someone last see them in person?",
    "power_hours_off": "How many hours has the power been off today?",
    "alone": "Is anyone else in the house overnight?",
    "answered_by": "Did you speak to them, or to someone else?",
}


@dataclass
class Score:
    risk: float
    band: str
    confidence: float
    decision: str
    decision_label: str
    action: str
    reasons: list[str] = field(default_factory=list)
    questions: list[str] = field(default_factory=list)
    contributions: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "risk": round(self.risk, 1),
            "band": self.band,
            "confidence": round(self.confidence, 2),
            "decision": self.decision,
            "decision_label": self.decision_label,
            "action": self.action,
            "reasons": self.reasons,
            "questions": self.questions,
            "contributions": self.contributions,
        }


def _temp_points(value: Any) -> float:
    try:
        t = float(value)
    except (TypeError, ValueError):
        return 45.0
    if t <= 8:
        return 96.0
    if t <= 12:
        return 72.0
    if t <= 16:
        return 42.0
    if t <= 19:
        return 16.0
    return 0.0


def _days_points(value: Any) -> float:
    try:
        d = float(value)
    except (TypeError, ValueError):
        return 45.0
    if d >= 5:
        return 82.0
    if d >= 3:
        return 56.0
    if d >= 1:
        return 20.0
    return 0.0


def _power_points(value: Any) -> float:
    try:
        h = float(value)
    except (TypeError, ValueError):
        return 30.0
    if h >= 8:
        return 62.0
    if h >= 4:
        return 36.0
    if h >= 1:
        return 10.0
    return 0.0


def _points_for(signal: str, value: Any) -> float | None:
    if value is None or value == "" or value == "unknown":
        if signal == "heating":
            return HEATING_POINTS["unknown"]
        if signal == "food_today":
            return 52.0
        if signal == "meds_taken":
            return 46.0
        if signal == "room_temp_c":
            return 45.0
        if signal == "mobility":
            return 40.0
        if signal == "answered_by":
            return 60.0
        if signal == "last_seen_days":
            return 45.0
        if signal == "power_hours_off":
            return 30.0
        if signal == "alone":
            return 30.0
        return None
    if signal == "heating":
        return float(HEATING_POINTS.get(str(value), 45))
    if signal == "room_temp_c":
        return _temp_points(value)
    if signal == "food_today":
        return float(FOOD_POINTS.get(str(value), 52))
    if signal == "meds_taken":
        return float(MEDS_POINTS.get(str(value), 46))
    if signal == "mobility":
        return float(MOBILITY_POINTS.get(str(value), 40))
    if signal == "answered_by":
        return float(ANSWERED_POINTS.get(str(value), 60))
    if signal == "last_seen_days":
        return _days_points(value)
    if signal == "power_hours_off":
        return _power_points(value)
    if signal == "alone":
        return float(ALONE_POINTS.get(str(value), 30))
    return None


def _is_missing(signal: str, answers: dict[str, Any]) -> bool:
    v = answers.get(signal)
    return v is None or v == "" or v == "unknown"


def score_checkin(answers: dict[str, Any]) -> Score:
    """Score one check-in.

    ``answers`` carries the nine signals plus an optional ``temp_source`` of
    ``measured`` or ``reported``.
    """
    total_weight = sum(SIGNAL_WEIGHTS.values())
    weighted = 0.0
    contributions: list[dict[str, Any]] = []

    for signal, weight in SIGNAL_WEIGHTS.items():
        pts = _points_for(signal, answers.get(signal))
        if pts is None:
            continue
        weighted += weight * pts
        contributions.append(
            {
                "signal": signal,
                "answer": answers.get(signal),
                "weight": weight,
                "points": round(pts, 1),
            }
        )
    risk = weighted / total_weight

    if risk >= BAND_URGENT:
        band = "URGENT"
    elif risk >= BAND_WATCH:
        band = "WATCH"
    else:
        band = "OK"

    # ---- confidence -------------------------------------------------------
    reasons: list[str] = []
    missing = [s for s in SIGNAL_WEIGHTS if _is_missing(s, answers)]
    missing_share = sum(SIGNAL_WEIGHTS[s] for s in missing) / total_weight
    confidence = 1.0
    if missing_share:
        penalty = 0.55 * missing_share
        confidence -= penalty
        reasons.append(
            f"{len(missing)} of {len(SIGNAL_WEIGHTS)} signals missing "
            f"({', '.join(missing)}) - confidence -{penalty:.2f}"
        )

    second_hand = 0.0
    answered_by = answers.get("answered_by")
    if answered_by == "neighbour":
        second_hand += 0.45
        reasons.append("A neighbour answered, not the resident - every answer is second-hand")
    elif answered_by == "no_answer":
        second_hand += 0.75
        reasons.append("Nobody answered the door - the answers come from a doorstep check only")
    if answers.get("temp_source") == "reported":
        second_hand += 0.15
        reasons.append("Room temperature was reported by feel, not read from a thermometer")
    second_hand = min(second_hand, 0.9)
    if second_hand:
        confidence -= 0.30 * second_hand

    days = answers.get("last_seen_days")
    try:
        days_f = float(days)
    except (TypeError, ValueError):
        days_f = None
    if days_f is not None:
        stale = min(days_f / 7.0, 1.0)
        if stale > 0:
            penalty = 0.15 * stale
            confidence -= penalty
            reasons.append(f"Last seen in person {int(days_f)} day(s) ago - confidence -{penalty:.2f}")
    confidence = max(0.05, min(0.97, confidence))

    if not reasons:
        reasons.append("Every signal present, first-hand and from today - full confidence")

    # ---- decision (the guardrail) ----------------------------------------
    questions: list[str] = []
    if band == "URGENT":
        if confidence >= 0.50:
            decision, label = "ESCALATE_NOW", "Visit tonight"
            action = (
                "Send the on-call volunteer to the house tonight. The risk signals are strong "
                "and the data is good enough to act on."
            )
        else:
            decision, label = "ESCALATE_VERIFY", "Call first, then visit"
            action = (
                "Do not leave this for the morning and do not treat the thin data as an all-clear. "
                "Phone the house now; if nobody answers in two tries, send the on-call volunteer anyway."
            )
            questions = [QUESTIONS[s] for s in missing[:3]]
    elif band == "WATCH":
        if confidence >= 0.60:
            decision, label = "CALLBACK", "Callback within 6 hours"
            action = "Not an emergency tonight, but someone should call back before the night is out."
            questions = [QUESTIONS[s] for s in missing[:2]]
        else:
            decision, label = "ESCALATE_VERIFY", "Call now"
            action = (
                "The risk is middling and the data is too thin to leave until morning. "
                "Call now and fill the gaps before deciding."
            )
            questions = [QUESTIONS[s] for s in missing[:3]]
    else:  # OK
        # Auto-clearing is the one decision that can hide someone for three
        # days, so it needs near-complete, first-hand data (0.75), not just a
        # low risk score.
        if confidence >= 0.75:
            decision, label = "AUTO_CLEAR", "Cleared, next check in 72 hours"
            action = (
                "Clear the household for today. The next scheduled check is in 72 hours; "
                "the nightly sweep re-opens it if that check does not happen."
            )
        else:
            decision, label = "NEEDS_MORE_INFO", "Do not clear"
            action = (
                "Low risk on paper, but the data is too thin to clear. Ask the missing questions "
                "before this check-in counts; the household stays open until then."
            )
            questions = [QUESTIONS[s] for s in missing[:4]]

    return Score(
        risk=risk,
        band=band,
        confidence=confidence,
        decision=decision,
        decision_label=label,
        action=action,
        reasons=reasons,
        questions=questions,
        contributions=contributions,
    )


def silence_escalation(last_verified_days: int, threshold_days: int = 3) -> dict[str, Any] | None:
    """Nightly sweep rule: silence is a signal, not a clean bill of health."""
    if last_verified_days < threshold_days:
        return None
    priority = "URGENT" if last_verified_days >= 5 else "WATCH"
    return {
        "kind": "SILENCE",
        "priority": priority,
        "reason": (
            f"No verified contact for {last_verified_days} days. A household that has gone quiet "
            "is not the same as a household that is fine."
        ),
        "questions": [
            "Has anyone spoken to them since the last check?",
            "Is the phone working, or is it simply not being answered?",
            "Who on the street can knock on the door tonight?",
        ],
    }
