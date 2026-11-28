"""
Simulated days. Each step is ("HH:MM", kind, ...):
  ("08:00", "food", label, serving_g)            serving_g = what the simulated user confirms on the dashboard
  ("08:00", "food", label, serving_g, "degrade") a blurred photo (tests the low-confidence path)
  ("08:15", "activity", name, minutes)           one activity event is emitted every ACTIVITY_EVENT_MIN minutes
"""
from datetime import datetime, timedelta


def _t(hhmm: str) -> datetime:
    return datetime.strptime(hhmm, "%H:%M")


def cycle(start: str, end: str, sit: int = 40, move: int = 15, move_act: str = "walking") -> list:
    """Alternate `sit` minutes of sitting with `move` minutes of movement between start and end."""
    steps, t, end_t = [], _t(start), _t(end)
    while t < end_t:
        steps.append((t.strftime("%H:%M"), "activity", "sitting", sit))
        t += timedelta(minutes=sit)
        if t >= end_t:
            break
        steps.append((t.strftime("%H:%M"), "activity", move_act, move))
        t += timedelta(minutes=move)
    return steps


def balanced_day() -> list:
    return (
        [("07:30", "activity", "walking", 15), ("08:00", "food", "pancakes", 200)]
        + cycle("08:15", "12:15")
        + [("12:15", "activity", "walking", 10), ("12:30", "food", "bibimbap", 450),
           ("12:45", "activity", "walking", 10)]
        + cycle("13:00", "16:45")
        + [("17:00", "activity", "jogging", 30), ("17:35", "activity", "upstairs", 10),
           ("18:00", "food", "grilled_salmon", 180), ("18:05", "food", "fried_rice", 250)]
        + cycle("18:30", "19:45")
        + [("20:00", "food", "ice_cream", 150), ("20:10", "activity", "standing", 30)]
    )


def heavy_day() -> list:
    return balanced_day() + [("15:00", "food", "pizza", 240), ("15:30", "food", "donuts", 120),
                             ("16:00", "food", "french_fries", 200)]


def lazy_day() -> list:
    foods = [s for s in balanced_day() if s[1] == "food"] + [("15:00", "food", "pizza", 240)]
    return foods + cycle("07:30", "21:00", sit=45, move=5)


def sedentary_no_meals() -> list:
    return [("08:00", "activity", "sitting", 420), ("14:30", "food", "donuts", 60)]


def low_confidence_meal() -> list:
    return ([("08:00", "food", "pancakes", 150)] + cycle("08:15", "12:15")
            + [("12:30", "food", "tacos", 200, "degrade")] + cycle("12:45", "16:45")
            + [("18:00", "food", "grilled_salmon", 180), ("18:05", "food", "fried_rice", 250)])


SCENARIOS = {
    "balanced_day": {
        "description": "Regular meals, short walks between sitting blocks, a jog and stairs. Intake roughly matches activity.",
        "expect": "Agent should NOT notify or ask anything; it only logs no_action and writes an on-track daily summary.",
        "days": [balanced_day()], "weekly": False},
    "sedentary_no_meals": {
        "description": "Sitting from 08:00 to 15:00 with no meal until a single doughnut at 14:30.",
        "expect": "Meal reminder (no meal by 11:00 / long gap), repeated movement-break reminders, and an end-of-day alert for low intake and low activity.",
        "days": [sedentary_no_meals()], "weekly": False},
    "low_confidence_meal": {
        "description": "A normal day, but the lunch photo is blurred so the classifier should be unsure.",
        "expect": "Agent should ask the user to check the lunch (request_info). Other events: no action. "
                  "(Depends on the real classifier actually being unsure about the blurred photo.)",
        "days": [low_confidence_meal()], "weekly": False},
    "week": {
        "description": "Seven days: 3 balanced, 2 heavy-eating days, 1 lazy day, 1 more balanced day.",
        "expect": "Daily summaries each night; weekly summary flags that intake was above target on several days.",
        "days": [balanced_day(), balanced_day(), heavy_day(), lazy_day(), balanced_day(), heavy_day(), balanced_day()],
        "weekly": True},
}
