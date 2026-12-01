"""Daily and weekly reviews: turn raw events into facts the agent (and the LLM) can reason about."""
import math
from collections import defaultdict
from datetime import date, datetime, timedelta

from . import config as C, db, energy


def summarize_day(conn, day: str) -> dict:
    goal = db.get_setting(conn, "goal", C.DEFAULT_GOAL)
    all_meals = db.meals_for_day(conn, day)
    meals = [m for m in all_meals if m["status"] == "confirmed"]
    acts = db.activities_for_day(conn, day)

    intake = sum(m["kcal"] or 0 for m in meals)
    minutes = defaultdict(float)
    extra = extra_motion = hr_s = 0.0
    for a in acts:
        minutes[a["activity"].lower()] += a["duration_s"] / 60
        extra += a["kcal_extra"]
        extra_motion += a["kcal_extra"] if a["kcal_extra_motion"] is None else a["kcal_extra_motion"]
        hr_s += a["duration_s"] if a["energy_source"] == "heart_rate" else 0.0
    active_min = sum(minutes[k] for k in C.ACTIVE)
    sedentary_min = sum(minutes[k] for k in C.SEDENTARY)

    irregular = []
    if len(meals) < 2:
        irregular.append(f"only {len(meals)} meal(s) logged")
    for prev, nxt in zip(meals, meals[1:]):
        gap = (datetime.fromisoformat(nxt["ts"]) - datetime.fromisoformat(prev["ts"])).total_seconds() / 3600
        if gap > C.REVIEW_MEAL_GAP_H:
            irregular.append(f"{gap:.1f} h gap between meals")
    if acts and active_min < C.ACTIVE_MIN_TARGET:
        irregular.append(f"only {active_min:.0f} active minutes (aim for {C.ACTIVE_MIN_TARGET}+)")

    facts = energy.daily_balance(intake, extra, db.get_user(conn), goal)
    facts.update({
        "day": day, "n_meals": len(meals), "meals": [f"{m['label']} ({m['kcal']:.0f} kcal)" for m in meals],
        "unverified_meals": sum(m["status"] == "pending" for m in all_meals),
        "active_min": round(active_min), "sedentary_min": round(sedentary_min),
        "minutes_by_activity": {k: round(v) for k, v in minutes.items()},
        "irregular": irregular, "has_data": bool(all_meals or acts),
        "extra_motion": round(extra_motion), "hr_min": round(hr_s / 60, 1),   # for the heart-rate vs motion comparison
    })
    return facts


def summarize_week(conn, end_day: str) -> dict:
    end = date.fromisoformat(end_day)
    days = [(end - timedelta(days=i)).isoformat() for i in range(6, -1, -1)]
    daily = [d for d in (summarize_day(conn, x) for x in days) if d["has_data"]]
    n = len(daily)
    counts = {s: sum(d["status"] == s for d in daily) for s in ("on_track", "over", "under")}
    avg_intake = sum(d["intake"] for d in daily) / n if n else 0
    avg_active = sum(d["active_min"] for d in daily) / n if n else 0

    notes = []
    if counts["over"] >= 3:
        notes.append(f"intake was above target on {counts['over']} of {n} days")
    if counts["under"] >= 3:
        notes.append(f"intake was below target on {counts['under']} of {n} days")
    if n and avg_active < C.ACTIVE_MIN_TARGET:
        notes.append(f"average active time was {avg_active:.0f} min/day (aim for {C.ACTIVE_MIN_TARGET}+)")
    irregular_days = sum(bool(d["irregular"]) for d in daily)
    if irregular_days >= 3:
        notes.append(f"{irregular_days} days had irregular eating or activity")
    sustainable = n > 0 and counts["on_track"] >= math.ceil(n / 2) and not notes

    return {"week_ending": end_day, "days_with_data": n, **{f"days_{k}": v for k, v in counts.items()},
            "avg_intake": round(avg_intake), "avg_active_min": round(avg_active),
            "pattern_notes": notes, "looks_sustainable": sustainable,
            "per_day": [{"day": d["day"], "intake": d["intake"], "target": d["target"], "status": d["status"],
                         "active_min": d["active_min"]} for d in daily]}
