"""
Replay: turns open datasets into live sensor events.

  python -m nutrimove.replay list
  python -m nutrimove.replay run balanced_day               # publish to the broker (agent must be running)
  python -m nutrimove.replay run week --reset --delay 0.02
  python -m nutrimove.replay run balanced_day --direct --auto-confirm   # no broker, in-process (testing)
  python -m nutrimove.replay decision-log                   # run every scenario and write docs/decision_log.md
Add --fake to skip the models/datasets (perfect labels) when you only want to test the plumbing or the UI.
"""
import argparse
import math
import random
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np

from . import agent, config as C, db
from .events import activity_event, food_event, make_event
from .scenarios import SCENARIOS


def _rel(path: Path) -> str:
    try:
        return str(path.relative_to(C.ROOT))
    except ValueError:
        return str(path)


# ---------- classifier back-ends ----------
class RealClassifiers:
    """Real models: Random Forest on held-out WISDM windows, ViT on held-out Food-101 test images."""

    def __init__(self, seed: int = 0):
        from . import activity
        self.rng = random.Random(seed)
        self.bundle = activity.load_model()
        if not C.REPLAY_WINDOWS_PATH.exists():
            activity.export_replay_windows()
        self.windows = dict(np.load(C.REPLAY_WINDOWS_PATH))

    def activity(self, name: str, ts: str, minutes: float) -> dict:
        from .activity import predict_window
        w = self.windows[name][self.rng.randrange(len(self.windows[name]))]
        label, conf = predict_window(self.bundle, w)
        return activity_event(label.lower(), conf, minutes * 60, ts)

    def food(self, label: str, ts: str, serving_g, degrade: bool = False) -> dict:
        from PIL import Image, ImageFilter
        from .food import classify
        imgs = sorted((C.FOOD_DEMO_DIR / label).glob("*.jpg"))
        path = self.rng.choice(imgs)
        img = Image.open(path).convert("RGB")
        if degrade:
            img = img.resize((64, 64)).filter(ImageFilter.GaussianBlur(6)).resize((224, 224))
        top = classify(img, top_k=3)
        ev = food_event(top[0]["label"], top[0]["score"], top, _rel(path), ts)
        ev["payload"].update({"user_label": label, "user_serving_g": serving_g})  # what the simulated user will confirm
        return ev


class FakeClassifiers:
    """Perfect labels, no models needed."""

    def __init__(self, seed: int = 0):
        self.rng = random.Random(seed)

    def activity(self, name: str, ts: str, minutes: float) -> dict:
        return activity_event(name, 0.9, minutes * 60, ts)

    def food(self, label: str, ts: str, serving_g, degrade: bool = False) -> dict:
        conf = 0.35 if degrade else 0.92
        others = [f for f in C.DEMO_FOODS if f != label][:2]
        top3 = [{"label": label, "score": conf}] + [{"label": o, "score": (1 - conf) / 2} for o in others]
        imgs = sorted((C.FOOD_DEMO_DIR / label).glob("*.jpg"))
        image = _rel(self.rng.choice(imgs)) if imgs else ""
        ev = food_event(label, conf, top3, image, ts)
        ev["payload"].update({"user_label": label, "user_serving_g": serving_g})
        return ev


# ---------- scenario -> time-ordered events ----------
def build_events(name: str, base_date: date, clf) -> list[tuple[str, dict]]:
    """Returns [(topic, event)] sorted by simulated time."""
    sc = SCENARIOS[name]
    out = []
    for i, steps in enumerate(sc["days"]):
        day = base_date + timedelta(days=i)
        day_events = []
        for step in steps:
            hhmm, kind = step[0], step[1]
            t0 = datetime.combine(day, datetime.strptime(hhmm, "%H:%M").time())
            if kind == "activity":
                act, minutes = step[2], step[3]
                for k in range(math.ceil(minutes / C.ACTIVITY_EVENT_MIN)):
                    chunk = min(C.ACTIVITY_EVENT_MIN, minutes - k * C.ACTIVITY_EVENT_MIN)
                    ts = (t0 + timedelta(minutes=k * C.ACTIVITY_EVENT_MIN)).isoformat(timespec="seconds")
                    day_events.append((ts, C.TOPIC_ACTIVITY, clf.activity(act, ts, chunk)))
            elif kind == "food":
                ts = t0.isoformat(timespec="seconds")
                degrade = len(step) > 4 and step[4] == "degrade"
                day_events.append((ts, C.TOPIC_FOOD, clf.food(step[2], ts, step[3], degrade)))
        day_events.sort(key=lambda x: x[0])
        out += [(topic, ev) for _, topic, ev in day_events]
        eod = f"{day.isoformat()}T23:00:00"
        out.append((C.TOPIC_CONTROL, make_event("control", {"cmd": "end_of_day", "day": day.isoformat()}, eod)))
    if sc["weekly"]:
        last = base_date + timedelta(days=len(sc["days"]) - 1)
        out.append((C.TOPIC_CONTROL, make_event(
            "control", {"cmd": "end_of_week", "day": last.isoformat()}, f"{last.isoformat()}T23:05:00")))
    return out


# ---------- running ----------
def run_scenario(name: str, base_date: date, fake=False, direct=False, auto_confirm=False,
                 delay=0.02, reset=False, conn=None) -> None:
    clf = FakeClassifiers() if fake else RealClassifiers()
    events = build_events(name, base_date, clf)
    print(f"Scenario '{name}': {len(events)} events")
    if direct:
        conn = conn or db.connect()
        if reset:
            db.reset(conn)
        for _, ev in events:
            agent.handle(conn, ev, auto_confirm)
        return
    from .mq import Publisher
    pub = Publisher()
    if reset:
        pub.publish(C.TOPIC_CONTROL, make_event("control", {"cmd": "reset"}))
        time.sleep(0.3)
    for i, (topic, ev) in enumerate(events):
        pub.publish(topic, ev)
        time.sleep(delay)
        if i % 50 == 0:
            print(f"  published {i}/{len(events)}")
    pub.close()
    print("Done.")


def _scenario_section(name: str, conn) -> str:
    sc = SCENARIOS[name]
    rows = db.decisions(conn, include_no_action=False)
    quiet = [d for d in db.decisions(conn) if d["action"] == "no_action"]
    acts = [d for d in rows if d["action"] in ("notify", "request_info")]
    md = [f"## Scenario: `{name}`", "", f"**Setup:** {sc['description']}", "",
          f"**Expected:** {sc['expect']}", ""]
    md += ["| Time | Rule | Action | Message | Why |", "|---|---|---|---|---|"]
    for d in rows:
        msg = d["message"].replace("|", "/").replace("\n", " ")
        msg = msg if len(msg) < 140 else msg[:137] + "..."
        md.append(f"| {d['ts'].replace('T', ' ')} | {d['rule']} | {d['action']} | {msg} | {d['reason']} |")
    md += ["", f"**Alerts to the user (notify / request_info):** {len(acts)}  ",
           f"**Explicit no-action decisions:** {len(quiet)}"]
    reasons = sorted({d["reason"] for d in quiet})
    if reasons:
        md.append(f"(reasons: {'; '.join(reasons)})")
    for s in db.summaries(conn):
        md += ["", f"**{s['kind'].title()} summary {s['day']}** ({'LLM' if s['llm'] else 'template'}): {s['text']}"]
    return "\n".join(md) + "\n"


def decision_log(fake: bool, path: Path) -> None:
    base = date(2026, 11, 16)
    out_dir = C.DATA_DIR / "log_runs"
    sections = ["# Agent Decision Log", "",
                f"Generated by `python -m nutrimove.replay decision-log` ({'FAKE perfect classifiers' if fake else 'real models'}).",
                "The simulated user confirms every meal and corrects the label to the true food, as they would on the dashboard.",
                "Activity labels come straight from the classifier, so its mistakes affect the numbers.", ""]
    for name in SCENARIOS:
        dbfile = out_dir / f"{name}.db"
        if dbfile.exists():
            dbfile.unlink()
        conn = db.connect(dbfile)
        run_scenario(name, base, fake=fake, direct=True, auto_confirm=True, conn=conn)
        sections.append(_scenario_section(name, conn))
        conn.close()
    path.parent.mkdir(exist_ok=True)
    path.write_text("\n".join(sections))
    print(f"Wrote {path}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd")
    sub.add_parser("list")
    r = sub.add_parser("run")
    r.add_argument("scenario", choices=list(SCENARIOS))
    r.add_argument("--date", default=date.today().isoformat(), help="first simulated day (default: today)")
    r.add_argument("--delay", type=float, default=0.02)
    for flag in ("--direct", "--fake", "--auto-confirm", "--reset"):
        r.add_argument(flag, action="store_true")
    d = sub.add_parser("decision-log")
    d.add_argument("--fake", action="store_true")
    d.add_argument("--out", default=str(C.ROOT / "docs" / "decision_log.md"))
    a = ap.parse_args()
    if a.cmd == "list":
        for n, sc in SCENARIOS.items():
            print(f"{n:22s} {sc['description']}")
    elif a.cmd == "run":
        run_scenario(a.scenario, date.fromisoformat(a.date), a.fake, a.direct, a.auto_confirm, a.delay, a.reset)
    elif a.cmd == "decision-log":
        decision_log(a.fake, Path(a.out))
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
