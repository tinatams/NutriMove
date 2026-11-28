"""Offline tests: fake classifiers, direct mode, throwaway database. Run with: python -m pytest -q"""
from datetime import date

import pytest

from nutrimove import agent, db, energy, nutrition, review
from nutrimove.config import USER
from nutrimove.events import food_event
from nutrimove.replay import FakeClassifiers, build_events
from nutrimove.scenarios import SCENARIOS

BASE = date(2026, 11, 16)


def run(name, tmp_path):
    conn = db.connect(tmp_path / f"{name}.db")
    for _, ev in build_events(name, BASE, FakeClassifiers()):
        agent.handle(conn, ev, auto_confirm=True)
    return conn


def alerts(conn):
    return [d for d in db.decisions(conn) if d["action"] in ("notify", "request_info")]


def test_energy_formulas():
    assert energy.bmr({"weight_kg": 60, "height_cm": 165, "age": 25, "sex": "F"}) == pytest.approx(1345.25)
    assert energy.kcal_burned("jogging", 1800, 60) == pytest.approx(210)      # 7 MET * 60 kg * 0.5 h
    assert energy.kcal_above_rest("sitting", 3600, 60) == pytest.approx(18)   # (1.3-1) * 60 * 1 h


def test_balance_floor_and_status():
    b = energy.daily_balance(1000, 0, USER, "gradual loss")
    assert b["target"] >= 1200
    assert energy.daily_balance(5000, 0, USER)["status"] == "over"
    assert energy.daily_balance(300, 0, USER)["status"] == "under"


def test_usda_parser():
    food = {"foodNutrients": [{"nutrientId": 1008, "value": 266}, {"nutrientId": 1003, "value": 11},
                              {"nutrientId": 1005, "value": 33}, {"nutrientId": 1004, "value": 10}]}
    assert nutrition.parse_usda(food) == {"kcal": 266.0, "protein_g": 11.0, "carbs_g": 33.0, "fat_g": 10.0}
    assert nutrition.parse_usda({"foodNutrients": []}) is None


def test_balanced_day_agent_stays_quiet(tmp_path):
    conn = run("balanced_day", tmp_path)
    assert alerts(conn) == []                                   # the "agent should NOT act" case
    assert any(d["action"] == "no_action" for d in db.decisions(conn))
    f = review.summarize_day(conn, BASE.isoformat())
    assert f["status"] == "on_track", f


def test_sedentary_day_agent_acts(tmp_path):
    conn = run("sedentary_no_meals", tmp_path)
    rules = {d["rule"] for d in alerts(conn)}
    assert {"inactivity", "meal_reminder", "daily_review"} <= rules


def test_low_confidence_meal_asks_user(tmp_path):
    conn = run("low_confidence_meal", tmp_path)
    asks = [d for d in alerts(conn) if d["action"] == "request_info"]
    assert len(asks) == 1 and "tacos" in asks[0]["message"]


def test_week_flags_pattern(tmp_path):
    conn = run("week", tmp_path)
    weekly = db.summaries(conn, "weekly")
    assert len(weekly) == 1
    assert len(db.summaries(conn, "daily")) == 7


def test_duplicate_delivery_ignored(tmp_path):
    conn = db.connect(tmp_path / "d.db")
    ev = food_event("pizza", 0.9, [], "", "2026-11-16T12:00:00")
    assert agent.handle(conn, ev) != []
    assert agent.handle(conn, ev) == []


def test_rejected_meal_not_counted(tmp_path):
    conn = db.connect(tmp_path / "r.db")
    ev = food_event("pizza", 0.9, [], "", "2026-11-16T12:00:00")
    agent.handle(conn, ev)
    agent.confirm_meal(conn, ev["id"], serving_g=200)
    assert review.summarize_day(conn, "2026-11-16")["intake"] > 0
    agent.reject_meal(conn, ev["id"])
    assert review.summarize_day(conn, "2026-11-16")["intake"] == 0
