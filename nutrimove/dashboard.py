"""
NutriMove dashboard.   streamlit run nutrimove/dashboard.py
Verify what the camera saw, see whether your eating matches your activity, and read the agent's decisions.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # lets `streamlit run` find the package

import pandas as pd
import streamlit as st

from nutrimove import agent, config as C, db, review

st.set_page_config(page_title="NutriMove", page_icon="🥗", layout="wide")
conn = db.connect()

# ---------------- sidebar ----------------
st.sidebar.title("🥗 NutriMove")
days = db.days_with_data(conn)
day = st.sidebar.selectbox("Day", days[::-1] if days else [pd.Timestamp.today().date().isoformat()])
goals = list(C.GOALS)
goal = st.sidebar.selectbox("Lifestyle goal", goals, index=goals.index(db.get_setting(conn, "goal", C.DEFAULT_GOAL)),
                            help="Shifts today's calorie target. 'gradual' = about 250 kcal/day; the target never drops below "
                                 f"{C.MIN_TARGET_KCAL} kcal.")
if goal != db.get_setting(conn, "goal", C.DEFAULT_GOAL):
    db.set_setting(conn, "goal", goal)
st.sidebar.button("Refresh")
st.sidebar.caption("Calories are rough estimates from open datasets, not medical advice.")

facts = review.summarize_day(conn, day)

tab_today, tab_verify, tab_agent, tab_live = st.tabs(
    [f"📊 Today", f"✅ Verify meals ({len(db.pending_meals(conn))})", "🤖 Agent", "📷 Try it live"])

# ---------------- today ----------------
with tab_today:
    if not facts["has_data"]:
        st.info("No data yet. Start the agent and run a replay (see README).")
    else:
        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Eaten (confirmed)", f"{facts['intake']} kcal")
        c2.metric("Estimated energy use", f"{facts['expenditure']} kcal",
                  help=f"Resting {facts['bmr']} + activity {facts['extra']}")
        c3.metric("Target", f"{facts['target']} kcal", help=f"Goal: {facts['goal']}")
        c4.metric("Active minutes", facts["active_min"])
        pct = f"{facts['ratio']:.0%}"
        if facts["status"] == "on_track":
            st.success(f"✅ Your eating matches your activity: you ate {pct} of your target.")
        elif facts["status"] == "over":
            st.warning(f"⬆️ You ate {pct} of your target, more than your activity level suggests.")
        else:
            st.warning(f"⬇️ You ate {pct} of your target, less than your activity level suggests. "
                       "Check that every meal was logged.")
        if facts["unverified_meals"]:
            st.caption(f"{facts['unverified_meals']} meal(s) are not verified yet and are not counted.")
        for item in facts["irregular"]:
            st.caption(f"⚠️ {item}")

        left, right = st.columns(2)
        with left:
            st.subheader("Meals")
            meals = db.meals_for_day(conn, day)
            if meals:
                df = pd.DataFrame([{"time": m["ts"][11:16], "food": m["label"].replace("_", " "), "status": m["status"],
                                    "serving g": m["serving_g"], "kcal": m["kcal"], "protein": m["protein"],
                                    "carbs": m["carbs"], "fat": m["fat"]} for m in meals])
                st.dataframe(df, hide_index=True, width="stretch")
        with right:
            st.subheader("Activity (minutes)")
            if facts["minutes_by_activity"]:
                st.bar_chart(pd.Series(facts["minutes_by_activity"], name="minutes"))

# ---------------- verify ----------------
with tab_verify:
    pending = db.pending_meals(conn)
    if not pending:
        st.success("Nothing to verify.")
    st.caption("Confirm what the camera saw (and how much you ate) so the calories are counted.")
    for m in pending:
        top3 = json.loads(m["top3"] or "[]")
        options = [t["label"] for t in top3] + [f for f in C.DEFAULT_SERVING_G if f not in [t["label"] for t in top3]]
        with st.container(border=True):
            img_col, form_col = st.columns([1, 2])
            img = C.ROOT / m["image"] if m["image"] else None
            if img and img.exists():
                img_col.image(str(img), width="stretch")
            img_col.caption(f"{m['ts'].replace('T', ' ')}")
            guess = ", ".join(f"{t['label'].replace('_', ' ')} {t['score']:.0%}" for t in top3)
            form_col.markdown(f"**Camera guess:** {guess}")
            label = form_col.selectbox("What is it?", options, key=f"lab_{m['id']}",
                                       format_func=lambda x: x.replace("_", " "))
            serving = form_col.number_input("Serving size (g)", 10, 1500, int(m["serving_g"] or 150), 10,
                                            key=f"srv_{m['id']}")
            b1, b2 = form_col.columns(2)
            if b1.button("✅ Confirm", key=f"ok_{m['id']}", type="primary"):
                agent.confirm_meal(conn, m["id"], label, float(serving))
                st.rerun()
            if b2.button("🗑️ Not food / reject", key=f"no_{m['id']}"):
                agent.reject_meal(conn, m["id"])
                st.rerun()

# ---------------- agent ----------------
with tab_agent:
    st.subheader("Notifications and requests")
    shown = [d for d in db.decisions(conn, day, include_no_action=False) if d["action"] in ("notify", "request_info")]
    if not shown:
        st.info("The agent hasn't needed to bother you today.")
    for d in shown:
        icon = "❓" if d["action"] == "request_info" else "🔔"
        st.write(f"{icon} **{d['ts'][11:16]}**: {d['message']}")
        st.caption(f"rule: {d['rule']} · why: {d['reason']}")

    st.subheader("Summaries")
    for s in db.summaries(conn):
        with st.expander(f"{s['kind'].title()} · {s['day']} ({'LLM' if s['llm'] else 'template'})", expanded=(s["day"] == day)):
            st.write(s["text"])

    with st.expander("Full decision log (including 'no action')"):
        rows = db.decisions(conn, day)
        if rows:
            st.dataframe(pd.DataFrame([{"time": r["ts"][11:16], "rule": r["rule"], "action": r["action"],
                                        "reason": r["reason"]} for r in rows]), hide_index=True, width="stretch")

# ---------------- live ----------------
with tab_live:
    st.write("Take or upload a photo of food. It goes through the same classifier and event pipeline as the replay.")
    photo = st.camera_input("Take a photo") or st.file_uploader("...or upload one", type=["jpg", "jpeg", "png"])
    if photo is not None and st.button("Classify and log"):
        from PIL import Image

        from nutrimove.events import food_event
        from nutrimove.food import classify
        from nutrimove.mq import Publisher
        C.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
        img = Image.open(photo).convert("RGB")
        top = classify(img, top_k=3)
        path = C.UPLOADS_DIR / f"{pd.Timestamp.now():%Y%m%d_%H%M%S}.jpg"
        img.save(path)
        ev = food_event(top[0]["label"], top[0]["score"], top, str(path.relative_to(C.ROOT)))
        try:
            pub = Publisher()
            pub.publish(C.TOPIC_FOOD, ev)
            pub.close()
            st.success(f"Sent: {top[0]['label'].replace('_', ' ')} ({top[0]['score']:.0%}). Verify it in the Verify tab.")
        except Exception as e:
            st.error(f"Could not reach the broker ({e}). Is Mosquitto and the agent running?")
