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


def kcal_per_min_hr(hr_bpm: float, user: dict) -> float:
    """Total energy per minute from heart rate (Keytel et al. 2005, formula gives kJ/min). Only trust it above ~90 bpm."""
    w, a = user["weight_kg"], user["age"]
    if user["sex"] == "M":
        kj = -55.0969 + 0.6309 * hr_bpm + 0.1988 * w + 0.2017 * a
    else:
        kj = -20.4022 + 0.4472 * hr_bpm - 0.1263 * w + 0.0740 * a
    return max(kj / 4.184, 0.0)


def estimate(activity: str, duration_s: float, user: dict, hr_bpm: float | None = None, mode: str | None = None) -> dict:
    """
    One activity event -> {"total", "extra", "met", "extra_motion", "source"}.
    extra = energy ABOVE resting (what gets added on top of BMR). extra_motion is always the MET-based value,
    kept so the dashboard can show how far heart rate and motion disagree.
    """
    mode = mode or C.ENERGY_MODE
    w = user["weight_kg"]
    motion_total = kcal_burned(activity, duration_s, w)
    motion_extra = kcal_above_rest(activity, duration_s, w)
    out = {"total": motion_total, "extra": motion_extra, "met": met_for(activity),
           "extra_motion": motion_extra, "source": "motion"}
    if mode == "motion":
        return out
    reliable = hr_bpm is not None and hr_bpm >= C.HR_MIN_RELIABLE
    if reliable:
        total = kcal_per_min_hr(hr_bpm, user) * duration_s / 60
        rest = bmr(user) / 1440 * duration_s / 60
        out.update(total=total, extra=max(total - rest, 0.0), met=total / (w * duration_s / 3600) if duration_s else 0.0,
                   source="heart_rate")
    elif mode == "heartrate" and hr_bpm is not None:
        rest = bmr(user) / 1440 * duration_s / 60      # HR present but low: resting-level, no extra
        out.update(total=rest, extra=0.0, met=1.0, source="heart_rate_low")
    # hybrid (or no HR at all): keep the motion estimate
    return out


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
