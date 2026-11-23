"""One event format shared by every part of the system."""
import uuid
from datetime import datetime, timezone


def make_event(event_type: str, payload: dict, ts: str | None = None, source: str = "replay") -> dict:
    """
    event_type: "food" | "activity"
    payload for food:     {"label", "confidence", "top3", "image", "status"}  status = pending|confirmed|rejected
    payload for activity: {"activity", "confidence", "duration_s"}
    """
    return {
        "id": str(uuid.uuid4()),
        "type": event_type,
        "ts": ts or datetime.now(timezone.utc).isoformat(),
        "source": source,
        "payload": payload,
    }


def food_event(label: str, confidence: float, top3: list, image: str, ts: str | None = None) -> dict:
    return make_event("food", {
        "label": label, "confidence": round(float(confidence), 4),
        "top3": top3, "image": image, "status": "pending",
    }, ts)


def activity_event(activity: str, confidence: float, duration_s: float, ts: str | None = None) -> dict:
    return make_event("activity", {
        "activity": activity, "confidence": round(float(confidence), 4),
        "duration_s": float(duration_s),
    }, ts)
