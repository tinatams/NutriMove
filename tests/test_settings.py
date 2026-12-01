"""Offline tests for the editable profile (stored in the database) and its effect on calories."""
import pytest

from nutrimove import agent, config as C, db, review
from nutrimove.events import activity_event


def walk(hr=None, ts="2026-11-30T10:00:00"):
    ev = activity_event("walking", 0.9, 600, ts)
    if hr:
        ev["payload"]["hr_bpm"] = hr
    return ev


def test_defaults_then_saved_values_win(tmp_path):
    conn = db.connect(tmp_path / "a.db")
    assert db.get_user(conn) == C.USER
    db.set_user(conn, weight_kg=52.5, age=20)
    got = db.get_user(db.connect(tmp_path / "a.db"))            # survives reconnecting
    assert got["weight_kg"] == 52.5 and got["age"] == 20 and got["height_cm"] == C.USER["height_cm"]


@pytest.mark.parametrize("bad", [{"age": 5}, {"weight_kg": 10}, {"height_cm": 300}, {"sex": "X"}, {"shoe_size": 7}])
def test_bad_values_rejected_and_nothing_saved(tmp_path, bad):
    conn = db.connect(tmp_path / "b.db")
    with pytest.raises(ValueError):
        db.set_user(conn, **bad)
    assert db.get_user(conn) == C.USER


def test_new_events_use_saved_weight(tmp_path):
    conn = db.connect(tmp_path / "c.db")
    agent.handle(conn, walk(ts="2026-11-30T10:00:00"))
    db.set_user(conn, weight_kg=C.USER["weight_kg"] * 2)
    agent.handle(conn, walk(ts="2026-11-30T11:00:00"))
    first, second = [r["kcal_total"] for r in conn.execute("SELECT kcal_total FROM activities ORDER BY ts")]
    assert second == pytest.approx(first * 2, rel=0.01)           # MET x kg x hours: double the weight, double the kcal


def test_energy_mode_saved_and_validated(tmp_path):
    conn = db.connect(tmp_path / "d.db")
    assert db.get_energy_mode(conn) == C.ENERGY_MODE
    db.set_energy_mode(conn, "motion")
    agent.handle(conn, walk(hr=140))
    assert conn.execute("SELECT energy_source FROM activities").fetchone()[0] == "motion"   # HR ignored in motion mode
    with pytest.raises(ValueError):
        db.set_energy_mode(conn, "magic")


def test_recompute_updates_past_events(tmp_path):
    conn = db.connect(tmp_path / "e.db")
    db.set_energy_mode(conn, "motion")
    agent.handle(conn, walk(hr=140))
    before = conn.execute("SELECT kcal_extra FROM activities").fetchone()[0]
    db.set_energy_mode(conn, "hybrid")
    assert conn.execute("SELECT kcal_extra FROM activities").fetchone()[0] == before        # old events keep old numbers
    assert agent.recompute_activities(conn) == 1
    row = conn.execute("SELECT kcal_extra, energy_source FROM activities").fetchone()
    assert row["energy_source"] == "heart_rate" and row["kcal_extra"] != before


def test_daily_summary_uses_saved_profile(tmp_path):
    conn = db.connect(tmp_path / "f.db")
    agent.handle(conn, walk())
    bmr_before = review.summarize_day(conn, "2026-11-30")["bmr"]
    db.set_user(conn, weight_kg=80)
    assert review.summarize_day(conn, "2026-11-30")["bmr"] > bmr_before
