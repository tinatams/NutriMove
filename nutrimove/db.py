"""SQLite storage shared by the agent, replay and dashboard."""
import json
import sqlite3
from pathlib import Path

from .config import DB_PATH, ENERGY_MODE, USER

SCHEMA = """
CREATE TABLE IF NOT EXISTS meals (
  id TEXT PRIMARY KEY, ts TEXT, day TEXT,
  predicted_label TEXT, label TEXT, confidence REAL, top3 TEXT, image TEXT,
  status TEXT DEFAULT 'pending',            -- pending | confirmed | rejected
  serving_g REAL, kcal REAL, protein REAL, carbs REAL, fat REAL
);
CREATE TABLE IF NOT EXISTS activities (
  id TEXT PRIMARY KEY, ts TEXT, day TEXT, activity TEXT, confidence REAL,
  duration_s REAL, met REAL, kcal_total REAL, kcal_extra REAL,
  hr_bpm REAL, kcal_extra_motion REAL, energy_source TEXT   -- added for heart rate
);
CREATE TABLE IF NOT EXISTS decisions (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, day TEXT, rule TEXT,
  action TEXT,                              -- notify | request_info | generate_summary | no_action
  message TEXT, reason TEXT, llm INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS summaries (
  id INTEGER PRIMARY KEY AUTOINCREMENT, kind TEXT, day TEXT, text TEXT, facts TEXT, llm INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
"""

MEAL_FIELDS = {"label", "status", "serving_g", "kcal", "protein", "carbs", "fat"}


def connect(path=None) -> sqlite3.Connection:
    path = Path(path or DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.executescript(SCHEMA)
    have = {r["name"] for r in conn.execute("PRAGMA table_info(activities)")}   # upgrade databases made before heart rate
    for col, typ in (("hr_bpm", "REAL"), ("kcal_extra_motion", "REAL"), ("energy_source", "TEXT")):
        if col not in have:
            conn.execute(f"ALTER TABLE activities ADD COLUMN {col} {typ}")
    conn.commit()
    return conn


# ---------- meals ----------
def insert_meal(conn, id, ts, label, confidence, top3, image, serving_g=None) -> bool:
    cur = conn.execute(
        "INSERT OR IGNORE INTO meals (id, ts, day, predicted_label, label, confidence, top3, image, serving_g) "
        "VALUES (?,?,?,?,?,?,?,?,?)",
        (id, ts, ts[:10], label, label, confidence, json.dumps(top3), image, serving_g))
    conn.commit()
    return cur.rowcount == 1


def update_meal(conn, id, **fields) -> None:
    assert set(fields) <= MEAL_FIELDS, f"unknown meal fields: {set(fields) - MEAL_FIELDS}"
    sets = ", ".join(f"{k}=?" for k in fields)
    conn.execute(f"UPDATE meals SET {sets} WHERE id=?", (*fields.values(), id))
    conn.commit()


def get_meal(conn, id):
    return conn.execute("SELECT * FROM meals WHERE id=?", (id,)).fetchone()


def meals_for_day(conn, day, statuses=None, upto=None):
    q, args = "SELECT * FROM meals WHERE day=?", [day]
    if statuses:
        q += f" AND status IN ({','.join('?' * len(statuses))})"
        args += list(statuses)
    if upto:
        q += " AND ts<=?"
        args.append(upto)
    return conn.execute(q + " ORDER BY ts", args).fetchall()


def pending_meals(conn, limit=20):
    return conn.execute("SELECT * FROM meals WHERE status='pending' ORDER BY ts DESC LIMIT ?", (limit,)).fetchall()


# ---------- activities ----------
def insert_activity(conn, id, ts, activity, confidence, duration_s, met, kcal_total, kcal_extra,
                    hr_bpm=None, kcal_extra_motion=None, energy_source="motion") -> bool:
    cur = conn.execute(
        "INSERT OR IGNORE INTO activities (id, ts, day, activity, confidence, duration_s, met, kcal_total, kcal_extra,"
        " hr_bpm, kcal_extra_motion, energy_source) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
        (id, ts, ts[:10], activity, confidence, duration_s, met, kcal_total, kcal_extra,
         hr_bpm, kcal_extra if kcal_extra_motion is None else kcal_extra_motion, energy_source))
    conn.commit()
    return cur.rowcount == 1


def activities_for_day(conn, day, upto=None):
    q, args = "SELECT * FROM activities WHERE day=?", [day]
    if upto:
        q += " AND ts<=?"
        args.append(upto)
    return conn.execute(q + " ORDER BY ts", args).fetchall()


# ---------- decisions / summaries / settings ----------
def add_decision(conn, ts, rule, action, message, reason, llm=False) -> None:
    conn.execute("INSERT INTO decisions (ts, day, rule, action, message, reason, llm) VALUES (?,?,?,?,?,?,?)",
                 (ts, ts[:10], rule, action, message, reason, int(llm)))
    conn.commit()


def decisions(conn, day=None, include_no_action=True):
    q, args = "SELECT * FROM decisions WHERE 1=1", []
    if day:
        q += " AND day=?"
        args.append(day)
    if not include_no_action:
        q += " AND action!='no_action'"
    return conn.execute(q + " ORDER BY ts, id", args).fetchall()


def add_summary(conn, kind, day, text, facts, llm=False) -> None:
    conn.execute("DELETE FROM summaries WHERE kind=? AND day=?", (kind, day))
    conn.execute("INSERT INTO summaries (kind, day, text, facts, llm) VALUES (?,?,?,?,?)",
                 (kind, day, text, json.dumps(facts), int(llm)))
    conn.commit()


def summaries(conn, kind=None):
    if kind:
        return conn.execute("SELECT * FROM summaries WHERE kind=? ORDER BY day DESC", (kind,)).fetchall()
    return conn.execute("SELECT * FROM summaries ORDER BY day DESC, kind").fetchall()


def get_setting(conn, key, default=None):
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    return row["value"] if row else default


def set_setting(conn, key, value) -> None:
    conn.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?,?)", (key, str(value)))
    conn.commit()


# ---------- user profile + energy mode (edited on the dashboard Settings tab) ----------
USER_LIMITS = {"age": (10, 100), "weight_kg": (30, 250), "height_cm": (120, 230)}
ENERGY_MODES = ("motion", "hybrid", "heartrate")


def get_user(conn) -> dict:
    """Profile used by every calorie formula: config.USER (or data/user.json) overridden by what was saved in Settings."""
    saved = json.loads(get_setting(conn, "user", "{}") or "{}")
    return {**USER, **{k: v for k, v in saved.items() if k in USER}}


def set_user(conn, **fields) -> dict:
    """Validate and save profile fields (name, age, sex, weight_kg, height_cm). Raises ValueError on bad input."""
    user = get_user(conn)
    for k, v in fields.items():
        if k not in USER:
            raise ValueError(f"unknown profile field: {k}")
        user[k] = v
    if user["sex"] not in ("F", "M"):
        raise ValueError("sex must be F or M")
    for k, (lo, hi) in USER_LIMITS.items():
        user[k] = float(user[k])
        if not lo <= user[k] <= hi:
            raise ValueError(f"{k} must be between {lo} and {hi}")
    user["age"] = int(user["age"])
    user["name"] = str(user["name"]).strip() or USER["name"]
    set_setting(conn, "user", json.dumps(user))
    return user


def get_energy_mode(conn) -> str:
    mode = get_setting(conn, "energy_mode", ENERGY_MODE)
    return mode if mode in ENERGY_MODES else ENERGY_MODE


def set_energy_mode(conn, mode: str) -> None:
    if mode not in ENERGY_MODES:
        raise ValueError(f"mode must be one of {ENERGY_MODES}")
    set_setting(conn, "energy_mode", mode)


def days_with_data(conn) -> list[str]:
    rows = conn.execute("SELECT day FROM meals UNION SELECT day FROM activities ORDER BY day").fetchall()
    return [r["day"] for r in rows]


def reset(conn) -> None:
    for t in ("meals", "activities", "decisions", "summaries"):
        conn.execute(f"DELETE FROM {t}")
    conn.commit()
