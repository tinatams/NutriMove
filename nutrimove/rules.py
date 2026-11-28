"""
Python decision rules: these decide WHETHER the agent acts. (The LLM only writes explanations.)
Each check returns None (nothing to do) or {"rule", "action", "message", "reason"}.
"""
from datetime import datetime, timedelta

from . import config as C, db


def _decision(rule, action, message, reason):
    return {"rule": rule, "action": action, "message": message, "reason": reason}


def _recent_alert(conn, rule: str, now: datetime, minutes: int) -> bool:
    """Cooldown: has this rule already alerted the user recently?"""
    since = (now - timedelta(minutes=minutes)).isoformat(timespec="seconds")
    row = conn.execute(
        "SELECT 1 FROM decisions WHERE rule=? AND action IN ('notify','request_info') AND ts>=? LIMIT 1",
        (rule, since)).fetchone()
    return row is not None


def check_food_confidence(payload: dict) -> dict | None:
    conf = payload["confidence"]
    if conf < C.FOOD_LOW_CONF:
        return _decision(
            "low_confidence_food", "request_info",
            f"I'm only {conf:.0%} sure this is {payload['label'].replace('_', ' ')}. Please check it on the dashboard.",
            f"food confidence {conf:.2f} < threshold {C.FOOD_LOW_CONF}")
    return None


def check_inactivity(conn, now: datetime) -> dict | None:
    """Trailing run of 'sitting' events at the end of today's activity."""
    iso = now.isoformat(timespec="seconds")
    acts = db.activities_for_day(conn, iso[:10], upto=iso)
    run_s = 0.0
    for a in reversed(acts):
        if a["activity"].lower() in C.SEDENTARY:
            run_s += a["duration_s"]
        else:
            break
    minutes = run_s / 60
    if minutes >= C.INACTIVE_MIN and not _recent_alert(conn, "inactivity", now, C.INACTIVE_COOLDOWN_MIN):
        return _decision("inactivity", "notify",
                         f"You've been sitting for about {minutes:.0f} minutes. Time for a short movement break?",
                         f"sitting {minutes:.0f} min >= limit {C.INACTIVE_MIN} min")
    return None


def check_meals(conn, now: datetime) -> dict | None:
    """No meal logged by mid-morning, or too long since the last one (waking hours only)."""
    if not (C.WAKING_START <= now.hour < C.WAKING_END):
        return None
    iso = now.isoformat(timespec="seconds")
    meals = [m for m in db.meals_for_day(conn, iso[:10], upto=iso) if m["status"] != "rejected"]
    if not meals:
        if now.hour >= C.FIRST_MEAL_BY_HOUR and not _recent_alert(conn, "meal_reminder", now, C.MEAL_COOLDOWN_MIN):
            return _decision("meal_reminder", "notify",
                             "No meal logged yet today. Remember to log what you eat.",
                             f"no meal logged by {C.FIRST_MEAL_BY_HOUR}:00")
        return None
    gap_h = (now - datetime.fromisoformat(meals[-1]["ts"])).total_seconds() / 3600
    if gap_h >= C.MEAL_GAP_H and now.hour < C.LAST_MEAL_REMINDER_HOUR \
            and not _recent_alert(conn, "meal_reminder", now, C.MEAL_COOLDOWN_MIN):
        return _decision("meal_reminder", "notify",
                         f"It's been {gap_h:.0f} hours since your last logged meal. Did you eat? Log it if so.",
                         f"{gap_h:.1f} h since last meal >= {C.MEAL_GAP_H} h")
    return None


def rules_after_food(conn, now: datetime, payload: dict) -> list[dict]:
    return [d for d in (check_food_confidence(payload), check_meals(conn, now)) if d]


def rules_after_activity(conn, now: datetime) -> list[dict]:
    return [d for d in (check_inactivity(conn, now), check_meals(conn, now)) if d]
