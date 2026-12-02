"""
The agent: subscribes to events on the broker, stores them, applies rules, logs every decision.

  python -m nutrimove.agent run [--auto-confirm]   # main loop (leave running)
  python -m nutrimove.agent listen                 # prints notifications the agent publishes (the "phone")
"""
import sys
from datetime import datetime

from . import config as C, db, energy, llm, nutrition, review, rules
from .events import normalize_ts


# ---------- meal helpers (also used by the dashboard) ----------
def apply_nutrition(conn, meal_id: str, label: str, serving_g: float) -> None:
    n = nutrition.lookup(label)
    f = serving_g / 100
    db.update_meal(conn, meal_id, label=label, serving_g=serving_g, kcal=round(n["kcal"] * f, 1),
                   protein=round(n["protein_g"] * f, 1), carbs=round(n["carbs_g"] * f, 1), fat=round(n["fat_g"] * f, 1))


def confirm_meal(conn, meal_id: str, label: str | None = None, serving_g: float | None = None) -> None:
    m = db.get_meal(conn, meal_id)
    label = label or m["label"]
    serving = serving_g or m["serving_g"] or C.DEFAULT_SERVING_G.get(label, 150)
    apply_nutrition(conn, meal_id, label, serving)
    db.update_meal(conn, meal_id, status="confirmed")


def reject_meal(conn, meal_id: str) -> None:
    db.update_meal(conn, meal_id, status="rejected")


# ---------- decision logging ----------
def _log(conn, ts: str, d: dict, llm_used: bool = False) -> dict:
    db.add_decision(conn, ts, d["rule"], d["action"], d["message"], d["reason"], llm_used)
    return {**d, "ts": ts}


def _decide(conn, ts: str, found: list[dict]) -> list[dict]:
    if not found:
        return [_log(conn, ts, {"rule": "none", "action": "no_action", "message": "",
                                "reason": "no rule triggered"})]
    return [_log(conn, ts, d) for d in found]


# ---------- event handlers ----------
def handle_food(conn, event: dict, auto_confirm: bool) -> list[dict]:
    p, ts = event["payload"], normalize_ts(event["ts"])
    default = C.DEFAULT_SERVING_G.get(p["label"], 150)
    if not db.insert_meal(conn, event["id"], ts, p["label"], p["confidence"], p["top3"], p["image"], default):
        return []  # duplicate delivery
    apply_nutrition(conn, event["id"], p["label"], default)  # provisional numbers until the user confirms
    if auto_confirm:  # simulates the human verifying (and correcting) the camera's guess on the dashboard
        confirm_meal(conn, event["id"], label=p.get("user_label"), serving_g=p.get("user_serving_g"))
    return _decide(conn, ts, rules.rules_after_food(conn, datetime.fromisoformat(ts), p))


def handle_activity(conn, event: dict) -> list[dict]:
    p, ts = event["payload"], normalize_ts(event["ts"])
    hr = p.get("hr_bpm")  # optional: median heart rate over this event (live phone/watch only; replay has none)
    e = energy.estimate(p["activity"], p["duration_s"], db.get_user(conn), hr, db.get_energy_mode(conn))
    db.insert_activity(conn, event["id"], ts, p["activity"], p["confidence"], p["duration_s"], round(e["met"], 2),
                       round(e["total"], 2), round(e["extra"], 2), hr_bpm=hr,
                       kcal_extra_motion=round(e["extra_motion"], 2), energy_source=e["source"])
    return _decide(conn, ts, rules.rules_after_activity(conn, datetime.fromisoformat(ts)))


def recompute_activities(conn) -> int:
    """Re-estimate stored activity calories with the CURRENT profile and mode (calories are saved when an event arrives,
    so changing weight or mode in Settings only affects new events until you do this)."""
    user, mode = db.get_user(conn), db.get_energy_mode(conn)
    rows = conn.execute("SELECT id, activity, duration_s, hr_bpm FROM activities").fetchall()
    for r in rows:
        e = energy.estimate(r["activity"], r["duration_s"], user, r["hr_bpm"], mode)
        conn.execute("UPDATE activities SET met=?, kcal_total=?, kcal_extra=?, kcal_extra_motion=?, energy_source=? WHERE id=?",
                     (round(e["met"], 2), round(e["total"], 2), round(e["extra"], 2), round(e["extra_motion"], 2),
                      e["source"], r["id"]))
    conn.commit()
    return len(rows)


def refresh_daily_summary(conn, day: str) -> dict | None:
    """Rewrite the daily summary for `day` from the data as it is NOW (e.g. after you verified meals, which the
    automatic end-of-day review could not know about). Sends no new alert. Returns None if the day has no data."""
    facts = review.summarize_day(conn, day)
    if not facts["has_data"]:
        return None
    text, used = llm.explain("daily", facts)
    db.add_summary(conn, "daily", day, text, facts, used)
    return _log(conn, f"{day}T{datetime.now():%H:%M:%S}",
                {"rule": "daily_review", "action": "generate_summary", "message": text,
                 "reason": f"refreshed on request; intake {facts['intake']} vs target {facts['target']} kcal ({facts['status']})"}, used)


def handle_control(conn, event: dict) -> list[dict]:
    p, ts = event["payload"], normalize_ts(event["ts"])
    cmd, day = p["cmd"], p.get("day") or ts[:10]
    if cmd == "reset":
        db.reset(conn)
        return []
    if cmd == "end_of_day":
        facts = review.summarize_day(conn, day)
        if not facts["has_data"]:
            return [_log(conn, ts, {"rule": "daily_review", "action": "no_action", "message": "",
                                    "reason": "no data for this day"})]
        text, used = llm.explain("daily", facts)
        db.add_summary(conn, "daily", day, text, facts, used)
        out = [_log(conn, ts, {"rule": "daily_review", "action": "generate_summary", "message": text,
                               "reason": f"end of day; intake {facts['intake']} vs target {facts['target']} kcal ({facts['status']})"}, used)]
        if facts["status"] != "on_track" or facts["irregular"]:
            why = [f"intake {facts['status'].replace('_', ' ')} target"] if facts["status"] != "on_track" else []
            out.append(_log(conn, ts, {"rule": "daily_review", "action": "notify",
                                       "message": "Your day didn't quite match your activity level. Check today's summary.",
                                       "reason": "; ".join(why + facts["irregular"])}))
        else:
            out.append(_log(conn, ts, {"rule": "daily_review", "action": "no_action", "message": "",
                                       "reason": "day on track and regular: no alert needed"}))
        return out
    if cmd == "end_of_week":
        facts = review.summarize_week(conn, day)
        if not facts["days_with_data"]:
            return []
        text, used = llm.explain("weekly", facts)
        db.add_summary(conn, "weekly", day, text, facts, used)
        out = [_log(conn, ts, {"rule": "weekly_review", "action": "generate_summary", "message": text,
                               "reason": f"{facts['days_on_track']}/{facts['days_with_data']} days on track"}, used)]
        if facts["pattern_notes"]:
            out.append(_log(conn, ts, {"rule": "weekly_review", "action": "notify",
                                       "message": "Weekly pattern: " + "; ".join(facts["pattern_notes"]) + ".",
                                       "reason": "; ".join(facts["pattern_notes"])}))
        return out
    return []


def handle(conn, event: dict, auto_confirm: bool = False) -> list[dict]:
    """Single entry point used by the broker loop AND by direct (no-broker) replay."""
    kind = event["type"]
    if kind == "food":
        return handle_food(conn, event, auto_confirm)
    if kind == "activity":
        return handle_activity(conn, event)
    if kind == "control":
        return handle_control(conn, event)
    return []


# ---------- broker loops ----------
def run(auto_confirm: bool = False) -> None:
    from .mq import Publisher, subscribe
    pub = Publisher()
    print(f"Agent running (auto_confirm={auto_confirm}). Waiting for events...")

    def on_message(topic, event):
        conn = db.connect()
        try:
            decisions = handle(conn, event, auto_confirm)
        finally:
            conn.close()
        if event["type"] != "control":
            p = event["payload"]
            print(f"[{event['ts'][11:16]}] {event['type']}: {p.get('label') or p.get('activity')} ({p['confidence']:.2f})")
        for d in decisions:
            if d["action"] != "no_action":
                print(f"   -> {d['action'].upper()} [{d['rule']}] {d['message'][:110]}")
                pub.publish(C.TOPIC_ACTIONS, {"ts": d["ts"], "action": d["action"], "rule": d["rule"],
                                              "message": d["message"], "reason": d["reason"]})

    from .config import TOPIC_ACTIVITY, TOPIC_CONTROL, TOPIC_FOOD
    subscribe([TOPIC_FOOD, TOPIC_ACTIVITY, TOPIC_CONTROL], on_message)


def listen() -> None:
    from .mq import subscribe
    print("Listening for agent actions (simulated phone notifications)...")
    subscribe([C.TOPIC_ACTIONS], lambda t, e: print(f"[{e['ts'][11:16]}] {e['action'].upper()}: {e['message'][:140]}"))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "run":
        run(auto_confirm="--auto-confirm" in sys.argv)
    elif cmd == "listen":
        listen()
    else:
        print(__doc__)
