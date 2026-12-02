"""The end-of-day summary is written before the user verifies meals; refreshing must pick the meals up."""
import json

from nutrimove import agent, db
from nutrimove.events import activity_event, food_event, make_event


def day_with_unverified_meal(tmp_path):
    conn = db.connect(tmp_path / "r.db")
    agent.handle(conn, food_event("pizza", 0.9, [{"label": "pizza", "score": 0.9}], "x.jpg", "2026-11-30T12:00:00"))
    agent.handle(conn, activity_event("walking", 0.9, 1800, "2026-11-30T15:00:00"))
    agent.handle(conn, make_event("control", {"cmd": "end_of_day", "day": "2026-11-30"}, "2026-11-30T23:00:00"))
    return conn


def test_summary_written_before_verifying_misses_the_meal_and_says_why(tmp_path):
    conn = day_with_unverified_meal(tmp_path)
    s = db.summaries(conn, "daily")[0]
    assert json.loads(s["facts"])["n_meals"] == 0
    assert "waiting for you to verify" in s["text"]


def test_refresh_picks_up_verified_meals_without_a_new_alert(tmp_path):
    conn = day_with_unverified_meal(tmp_path)
    notifications = lambda: conn.execute("SELECT COUNT(*) FROM decisions WHERE action='notify'").fetchone()[0]  # noqa: E731
    before = notifications()
    meal_id = conn.execute("SELECT id FROM meals").fetchone()[0]
    agent.confirm_meal(conn, meal_id)
    assert agent.refresh_daily_summary(conn, "2026-11-30") is not None
    summaries = db.summaries(conn, "daily")
    assert len(summaries) == 1                                    # replaced, not duplicated
    facts = json.loads(summaries[0]["facts"])
    assert facts["n_meals"] == 1 and facts["intake"] > 0 and "waiting for you" not in summaries[0]["text"]
    assert notifications() == before


def test_refresh_on_empty_day_returns_none(tmp_path):
    assert agent.refresh_daily_summary(db.connect(tmp_path / "e.db"), "2026-01-01") is None
