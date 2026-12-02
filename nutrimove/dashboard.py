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
import streamlit.components.v1 as components

from nutrimove import agent, config as C, db, energy, live, review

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

tab_today, tab_verify, tab_agent, tab_live, tab_settings = st.tabs(
    [f"📊 Today", f"✅ Verify meals ({len(db.pending_meals(conn))})", "🤖 Agent", "📷 Try it live", "⚙️ Settings"])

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
        if facts["hr_min"]:
            st.caption(f"❤️ Heart rate was used for {facts['hr_min']} min of activity ({C.ENERGY_MODE} mode). Activity burn: "
                       f"{facts['extra']} kcal as counted vs {facts['extra_motion']} kcal if motion only.")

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
    st.button("🔄 Refresh")  # meals logged from the live camera appear after the page reruns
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
    st.caption("The daily summary is written automatically at the end of the day, so it can miss meals you verified "
               "afterwards. Regenerate it to use everything logged so far (this sends no new alert).")
    if st.button(f"🔄 Generate new summary for {day}"):
        if agent.refresh_daily_summary(conn, day) is None:
            st.warning("Nothing logged for this day yet.")
        else:
            st.rerun()
    for s in db.summaries(conn):
        with st.expander(f"{s['kind'].title()} · {s['day']} ({'LLM' if s['llm'] else 'template'})", expanded=(s["day"] == day)):
            st.write(s["text"])
            if s["kind"] == "daily":
                old, cur = json.loads(s["facts"]), review.summarize_day(conn, s["day"])
                if any(old.get(k) != cur.get(k) for k in ("n_meals", "intake", "extra", "target")):
                    st.warning("Out of date: meals, activity or your profile changed since this was written. "
                               "Use the button above to regenerate it (for the day selected in the sidebar).")

    with st.expander("Full decision log (including 'no action')"):
        rows = db.decisions(conn, day)
        if rows:
            st.dataframe(pd.DataFrame([{"time": r["ts"][11:16], "rule": r["rule"], "action": r["action"],
                                        "reason": r["reason"]} for r in rows]), hide_index=True, width="stretch")

# ---------------- live ----------------
with tab_live:
    st.subheader("Live camera")
    st.caption("Streams small frames to the food model and shows the best guess in the corner. The model knows 101 foods and "
               "labels the whole frame, so non-food shows as 'looking...'. 'Log this meal' sends it to the Verify tab.")
    urls = live.running()
    fps = st.select_slider("Frames per second (lower = lighter on your laptop)", options=[0.25, 0.5, 1.0, 2.0], value=1.0,
                           disabled=bool(urls))
    if "local" in urls:
        getattr(st, "iframe", components.iframe)(urls["local"], height=560)
        c1, c2, c3 = st.columns(3)
        c1.link_button("Open in its own tab", urls["local"])
        c2.button("🔄 Check for newly logged meals")
        if c3.button("■ Stop live camera"):
            live.stop("local")
            st.rerun()
        st.caption("If the camera stays black here, your browser blocked it inside the page: use 'Open in its own tab'.")
    elif st.button("▶ Start live camera (this laptop's webcam)"):
        try:
            with st.spinner("Loading the food model (the first time takes a while)..."):
                live.start(lan=False, fps=fps)
            st.rerun()
        except OSError as e:
            st.error(f"Could not start ({e}). Is `python -m nutrimove.live` still running in a terminal?")

    st.markdown("**Use your phone's camera instead**")
    if "lan" in urls:
        st.code(urls["lan"], language=None)
        st.warning("Open this link on your phone (same Wi-Fi). Your browser will warn about the certificate once because it is "
                   "self-made: choose Advanced / Show Details, then continue. Anyone on this network who has the link can use "
                   "it, so prefer your phone's hotspot over public Wi-Fi, and stop it when you are done.")
        if st.button("■ Stop phone camera"):
            live.stop("lan")
            st.rerun()
    elif st.button("▶ Start phone camera (HTTPS on this Wi-Fi)"):
        try:
            with st.spinner("Loading the food model and making a certificate..."):
                live.start(lan=True, fps=fps)
            st.rerun()
        except (OSError, FileNotFoundError) as e:
            st.error(f"Could not start ({e}).")

    st.divider()
    st.subheader("Or just take a photo")
    st.caption("On a phone over Wi-Fi the browser blocks the live camera inside this page (it needs HTTPS), so use the "
               "uploader below: 'Browse files' then 'Take Photo' opens your phone camera and works fine.")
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
        name = f"{top[0]['label'].replace('_', ' ')} ({top[0]['score']:.0%})"
        try:
            pub = Publisher()
            pub.publish(C.TOPIC_FOOD, ev)
            pub.close()
            st.success(f"Sent: {name}. Verify it in the Verify tab.")
        except Exception:
            agent.handle(conn, ev)  # no broker running: log it directly so the demo still works
            st.success(f"Logged: {name} (no broker running, so it was saved directly). Press 'Check for newly logged meals' above, then verify it.")

# ---------------- settings ----------------
MODE_HELP = {
    "motion": "Motion only: calories from the detected activity (walking, sitting...). Ignores heart rate.",
    "hybrid": f"Hybrid (recommended): heart rate when it is {C.HR_MIN_RELIABLE}+ bpm, otherwise motion.",
    "heartrate": "Heart rate only: below the reliable range, or with no heart rate, counts as resting.",
}
with tab_settings:
    if st.session_state.get("settings_msg"):
        st.success(st.session_state.pop("settings_msg"))
    user = db.get_user(conn)
    st.subheader("About you")
    st.caption("Used by the calorie formulas (resting energy and heart-rate burn). Saved only in your local database; "
               "the LLM never receives these numbers, only daily totals such as your calorie target.")
    with st.form("profile"):
        name = st.text_input("Name", user["name"])
        c1, c2 = st.columns(2)
        age = c1.number_input("Age", 10, 100, int(user["age"]), 1)
        sex = c2.selectbox("Sex used in the formulas", ["F", "M"], index=0 if user["sex"] == "F" else 1,
                           format_func=lambda x: {"F": "Female", "M": "Male"}[x])
        weight = c1.number_input("Weight (kg)", 30.0, 250.0, float(user["weight_kg"]), 0.5)
        height = c2.number_input("Height (cm)", 120.0, 230.0, float(user["height_cm"]), 1.0)
        modes = list(MODE_HELP)
        mode = st.selectbox("Calorie burn method", modes, index=modes.index(db.get_energy_mode(conn)),
                            format_func=lambda m: MODE_HELP[m])
        if st.form_submit_button("Save", type="primary"):
            try:
                db.set_user(conn, name=name, age=age, sex=sex, weight_kg=weight, height_cm=height)
                db.set_energy_mode(conn, mode)
                st.session_state["settings_msg"] = "Saved. New activity uses these numbers right away."
                st.rerun()
            except ValueError as e:
                st.error(str(e))
    st.metric("Resting energy (BMR) with these numbers", f"{round(energy.bmr(user))} kcal/day")

    st.subheader("Past activity")
    n_acts = conn.execute("SELECT COUNT(*) FROM activities").fetchone()[0]
    st.caption("Activity calories are worked out when each event arrives, so earlier events keep the old numbers. "
               "Recalculate them if you just changed your profile or the method.")
    if st.button(f"Recalculate all {n_acts} stored activity events", disabled=n_acts == 0):
        st.session_state["settings_msg"] = f"Recalculated {agent.recompute_activities(conn)} activity events."
        st.rerun()
