"""Offline tests for heart-rate energy and the Sensor Logger receiver. Run with: python -m pytest -q"""
import numpy as np
import pytest

from nutrimove import agent, config as C, db, energy, phone
from nutrimove.events import activity_event

U = {"weight_kg": 60, "height_cm": 165, "age": 25, "sex": "F"}


def test_keytel_value():
    # (-20.4022 + 0.4472*120 - 0.1263*60 + 0.074*25) kJ/min / 4.184
    assert energy.kcal_per_min_hr(120, U) == pytest.approx(6.58, abs=0.01)
    assert energy.kcal_per_min_hr(10, U) >= 0  # never negative


def test_modes():
    walk = ("walking", 600, U)
    assert energy.estimate(*walk, hr_bpm=140, mode="motion")["source"] == "motion"
    assert energy.estimate(*walk, hr_bpm=140, mode="hybrid")["source"] == "heart_rate"
    assert energy.estimate(*walk, hr_bpm=75, mode="hybrid")["source"] == "motion"       # too low to trust: use MET
    assert energy.estimate(*walk, hr_bpm=None, mode="hybrid")["source"] == "motion"     # no HR: use MET
    low = energy.estimate(*walk, hr_bpm=75, mode="heartrate")
    assert low["source"] == "heart_rate_low" and low["extra"] == 0
    for hr in (60, 95, 130, 180):
        assert energy.estimate("sitting", 300, U, hr, "hybrid")["extra"] >= 0


def test_heart_rate_reaches_database(tmp_path):
    conn = db.connect(tmp_path / "hr.db")
    agent.handle(conn, {**activity_event("walking", 0.9, 300, "2026-11-30T10:00:00"),
                        "payload": {"activity": "walking", "confidence": 0.9, "duration_s": 300, "hr_bpm": 130}})
    row = conn.execute("SELECT * FROM activities").fetchone()
    assert row["hr_bpm"] == 130 and row["energy_source"] == "heart_rate" and row["kcal_extra"] > row["kcal_extra_motion"]


def test_old_database_is_upgraded(tmp_path):
    import sqlite3
    path = tmp_path / "old.db"
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE activities (id TEXT PRIMARY KEY, ts TEXT, day TEXT, activity TEXT, confidence REAL, "
              "duration_s REAL, met REAL, kcal_total REAL, kcal_extra REAL)")
    c.commit(); c.close()
    cols = {r["name"] for r in db.connect(path).execute("PRAGMA table_info(activities)")}
    assert {"hr_bpm", "kcal_extra_motion", "energy_source"} <= cols


# ---------- Sensor Logger ----------
def body(n_per_s=50, seconds=70, g=True, hr=None, name="totalacceleration"):
    t0, items = 1_700_000_000.0, []
    for i in range(n_per_s * seconds):
        t = t0 + i / n_per_s
        z = (1.0 if g else 9.81) + 0.01 * np.sin(i)
        items.append({"name": name, "time": str(int(t * 1e9)), "values": {"x": 0.0, "y": 0.0, "z": z}})
        if hr and i % n_per_s == 0:
            items.append({"name": "heartrate", "time": str(int(t * 1e9)), "values": {"bpm": hr}})
    return {"messageId": 1, "sessionId": "s", "deviceId": "d", "payload": items}


def test_parse_payload_formats():
    dev, accel, hr, names, used = phone.parse_payload(body(seconds=1, hr=120))
    assert dev == "d" and used == "totalacceleration" and len(accel) == 50 and len(hr) == 1
    assert accel[0][0] == pytest.approx(1_700_000_000.0)             # nanoseconds -> seconds
    assert phone.parse_payload({"payload": [{"name": "heartrate", "time": "1700000000", "values": {"bpm": 500}}]})[2] == []  # glitch dropped


def test_units_and_windows():
    xyz = np.tile([0.0, 0.0, 1.0], (100, 1))
    assert phone.to_ms2(xyz)[0, 2] == pytest.approx(9.80665)          # g -> m/s^2
    assert phone.to_ms2(xyz * 9.8)[0, 2] == pytest.approx(9.8)        # already m/s^2
    t = np.arange(0, 10, 1 / 37)                                       # irregular rate is fine
    w = phone.make_windows(t, np.zeros((len(t), 3)))
    assert w.shape[1:] == (40, 3) and len(w) == 9                      # 2 s windows, 1 s hop over 10 s


class StubModel:
    classes_ = np.array(["sitting", "walking"])

    def predict_proba(self, X):
        return np.tile([0.2, 0.8], (len(X), 1))


def test_stream_emits_event_with_heart_rate():
    st = phone.DeviceStream({"model": StubModel()})
    st.add(body(hr=120))
    events = st.pop_events()
    assert len(events) == 2                                            # 70 s of data -> two 30 s events, 10 s left over
    p = events[0]["payload"]
    assert p["activity"] == "walking" and p["duration_s"] == C.LIVE_EVENT_SECONDS and p["hr_bpm"] == 120
    assert events[0]["source"] == "sensor_logger"
