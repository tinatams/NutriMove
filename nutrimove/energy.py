"""Calorie maths. Small on purpose: every formula here is easy to explain at demo day."""
from . import config as C


def bmr(user: dict) -> float:
    """Resting energy per day, Mifflin-St Jeor equation (kcal/day)."""
    base = 10 * user["weight_kg"] + 6.25 * user["height_cm"] - 5 * user["age"]
    return base + (5 if user["sex"] == "M" else -161)


def met_for(activity: str) -> float:
    return C.MET.get(activity.lower(), 1.3)


def kcal_burned(activity: str, duration_s: float, weight_kg: float) -> float:
    """Total energy for the activity: MET x body weight (kg) x hours."""
    return met_for(activity) * weight_kg * duration_s / 3600


def kcal_above_rest(activity: str, duration_s: float, weight_kg: float) -> float:
    """Extra energy beyond resting (MET - 1). This is what gets ADDED on top of BMR, so rest is never double counted."""
    return (met_for(activity) - 1.0) * weight_kg * duration_s / 3600


def daily_balance(intake_kcal: float, extra_kcal: float, user: dict, goal: str = C.DEFAULT_GOAL) -> dict:
    """Does what you ate match how active you were?"""
    expenditure = bmr(user) + extra_kcal
    offset = C.GOALS.get(goal, 0)
    target = max(expenditure + offset, C.MIN_TARGET_KCAL)
    ratio = intake_kcal / target
    if ratio > 1 + C.BALANCE_BAND:
        status = "over"
    elif ratio < 1 - C.BALANCE_BAND:
        status = "under"
    else:
        status = "on_track"
    return {"bmr": round(bmr(user)), "extra": round(extra_kcal), "expenditure": round(expenditure),
            "goal": goal, "goal_offset": offset, "target": round(target),
            "intake": round(intake_kcal), "ratio": round(ratio, 2), "status": status}
