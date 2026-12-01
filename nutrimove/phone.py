"""
Live phone input: the Sensor Logger app pushes sensor data over HTTP, this turns it into NutriMove activity events.

  python -m nutrimove.phone serve              # publish events to the MQTT broker (agent must be running)
  python -m nutrimove.phone serve --direct     # no broker: write straight into the database (testing)
  python -m nutrimove.phone simulate walking   # pretend to be the phone (uses the held-out WISDM windows)

In Sensor Logger: Settings -> Data Streaming (Push) -> enable HTTP push, URL http://<laptop-ip>:8000/data
(the server prints the exact URL). Enable ONE accelerometer sensor (one that includes gravity), plus heart rate if
your setup has it. Phone and laptop must be on the same Wi-Fi.

Flow:  phone samples -> resample to 20 Hz -> 2 s windows -> same Random Forest as the replay -> majority vote
       over LIVE_EVENT_SECONDS -> one activity event (+ median heart rate if any) -> agent.
"""
import json
import re
import socket
import sys
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

from . import config as C
from .events import activity_event

# If several accelerometer streams are enabled, the first of these that appears is used (and the others ignored).
ACCEL_PRIORITY = ("totalacceleration", "accelerometeruncalibrated", "accelerometer")
G = 9.80665


# ---------- parsing ----------
def _norm(name) -> str:
    return re.sub(r"[^a-z]", "", str(name).lower())


def _seconds(t) -> float:
    """Sensor Logger sends epoch nanoseconds (as a string); be tolerant of us / ms / s."""
    t = float(t)
    for limit, div in ((1e17, 1e9), (1e14, 1e6), (1e11, 1e3)):
        if t > limit:
            return t / div
    return t


def _hr_value(values: dict):
    for k in ("bpm", "heartRate", "heart_rate", "heartrate", "value"):
        if k in values:
            return float(values[k])
    nums = [v for v in values.values() if isinstance(v, (int, float))]
    return float(nums[0]) if nums else None


def parse_payload(body: dict, accel_name: str | None = None):
    """
    One Sensor Logger POST -> (device_id, accel [(t, x, y, z)], hr [(t, bpm)], names_seen, accel_name_used).
    accel_name: stream already locked in for this device (None = choose by ACCEL_PRIORITY).
    """
    items = body.get("payload") or []
    names = {_norm(i.get("name", "")) for i in items}
    if accel_name is None:
        accel_name = next((n for n in ACCEL_PRIORITY if n in names), None)
    accel, hr = [], []
    for it in items:
        n, v = _norm(it.get("name", "")), it.get("values") or {}
        try:
            if n == accel_name and {"x", "y", "z"} <= set(v):
                accel.append((_seconds(it["time"]), float(v["x"]), float(v["y"]), float(v["z"])))
            elif "heart" in n:
                bpm = _hr_value(v)
                if bpm is not None and C.HR_VALID_RANGE[0] <= bpm <= C.HR_VALID_RANGE[1]:
                    hr.append((_seconds(it["time"]), bpm))
        except (KeyError, TypeError, ValueError):
            continue  # skip one malformed reading, keep the rest
    return str(body.get("deviceId", "phone")), accel, hr, names, accel_name


# ---------- signal -> activity ----------
def to_ms2(xyz: np.ndarray) -> np.ndarray:
    """WISDM is in m/s^2 (gravity ~ 9.8). iPhone streams are in g (gravity ~ 1.0): detect and convert."""
    return xyz * G if np.median(np.linalg.norm(xyz, axis=1)) < 3.0 else xyz


def make_windows(t: np.ndarray, xyz: np.ndarray) -> np.ndarray:
    """Irregular phone samples -> (n, T, 3) windows at LIVE_SAMPLE_HZ, 2 s long, 50% overlap (same as training)."""
    order = np.argsort(t)
    t, xyz = t[order], xyz[order]
    hz = C.LIVE_SAMPLE_HZ
    grid = np.arange(t[0], t[-1], 1 / hz)
    size = int(C.WINDOW_SECONDS * hz)
    hop = max(1, int(size * (1 - C.WINDOW_OVERLAP)))
    if len(grid) < size:
        return np.empty((0, size, 3))
    res = np.stack([np.interp(grid, t, xyz[:, i]) for i in range(3)], axis=1)
    return np.stack([res[i:i + size] for i in range(0, len(res) - size + 1, hop)])


def classify_windows(bundle: dict, windows: np.ndarray) -> tuple[str, float]:
    """Majority vote over windows; confidence = mean probability of the windows that voted for the winner."""
    from .activity import window_features
    proba = bundle["model"].predict_proba(np.stack([window_features(w) for w in windows]))
    votes = proba.argmax(axis=1)
    winner = np.bincount(votes).argmax()
    return str(bundle["model"].classes_[winner]).lower(), float(proba[votes == winner, winner].mean())


class DeviceStream:
    """Buffers one phone's samples and emits an activity event every LIVE_EVENT_SECONDS of phone time."""

    def __init__(self, bundle):
        self.bundle, self.accel, self.hr, self.accel_name = bundle, [], [], None
        self.warned = False

    def add(self, body: dict):
        dev, accel, hr, names, self.accel_name = parse_payload(body, self.accel_name)
        self.accel += accel
        self.hr += hr
        return names

    def pop_events(self) -> list[dict]:
        events = []
        while self.accel and self.accel[-1][0] - min(a[0] for a in self.accel) >= C.LIVE_EVENT_SECONDS:
            a = np.array(sorted(self.accel))
            t0, t1 = a[0, 0], a[0, 0] + C.LIVE_EVENT_SECONDS
            chunk = a[(a[:, 0] >= t0) & (a[:, 0] < t1)]
            self.accel = [tuple(r) for r in a[a[:, 0] >= t1]]
            hr = [b for (ht, b) in self.hr if t0 <= ht < t1]
            self.hr = [(ht, b) for (ht, b) in self.hr if ht >= t1]
            xyz = to_ms2(chunk[:, 1:4])
            if np.median(np.linalg.norm(xyz, axis=1)) < 5 and not self.warned:
                print("WARNING: this accelerometer stream looks gravity-free (a still phone should read ~1 g). "
                      "Enable 'total acceleration' / the accelerometer that includes gravity in Sensor Logger.")
                self.warned = True
            windows = make_windows(chunk[:, 0], xyz)
            if not len(windows):
                continue
            label, conf = classify_windows(self.bundle, windows)
            ev = activity_event(label, conf, C.LIVE_EVENT_SECONDS,
                                datetime.fromtimestamp(t1).isoformat(timespec="seconds"))
            ev["source"] = "sensor_logger"
            if hr:
                ev["payload"]["hr_bpm"] = round(float(np.median(hr)), 1)
            events.append(ev)
        return events


# ---------- HTTP server ----------
def lan_ip() -> str:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; this just picks the outgoing interface
            return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"


def make_server(sink, bundle, port: int = C.PHONE_PORT) -> ThreadingHTTPServer:
    """sink(event) is called for every finished activity event."""
    streams, seen, lock = {}, set(), threading.Lock()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
            except ValueError:
                self.send_response(400); self.end_headers(); return
            with lock:
                st = streams.setdefault(str(body.get("deviceId", "phone")), DeviceStream(bundle))
                seen.update(st.add(body))
                events = st.pop_events()
            for ev in events:
                sink(ev)
            self.send_response(200); self.end_headers(); self.wfile.write(b"ok")

        def do_GET(self):  # open http://<laptop-ip>:8000/ in the phone browser to check the connection
            text = (f"NutriMove phone receiver is running.\ndevices: {len(streams)}\n"
                    f"sensors seen: {sorted(seen) or 'none yet'}\n"
                    f"heart rate stream: {'yes' if any('heart' in n for n in seen) else 'not seen'}\n")
            self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers()
            self.wfile.write(text.encode())

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer(("0.0.0.0", port), Handler)


def serve(direct: bool = False) -> None:
    from . import activity
    bundle = activity.load_model()
    if direct:
        from . import agent, db

        def sink(ev):
            conn = db.connect()
            try:
                agent.handle(conn, ev)
            finally:
                conn.close()
    else:
        from .mq import Publisher
        pub = Publisher()
        sink = lambda ev: pub.publish(C.TOPIC_ACTIVITY, ev)  # noqa: E731

    def printing_sink(ev):
        p = ev["payload"]
        hr = f", HR {p['hr_bpm']:.0f}" if "hr_bpm" in p else ""
        print(f"[{ev['ts'][11:19]}] {p['activity']} ({p['confidence']:.2f}){hr}")
        sink(ev)

    srv = make_server(printing_sink, bundle)
    print(f"Listening. In Sensor Logger set the push URL to  http://{lan_ip()}:{C.PHONE_PORT}/data   "
          f"(energy mode: {C.ENERGY_MODE}, {'direct to DB' if direct else 'via broker'})")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


# ---------- fake phone (testing without the app) ----------
def simulate(activity_name: str, windows: int = 40, hr: float | None = None, port: int = C.PHONE_PORT) -> None:
    """POSTs Sensor Logger-shaped JSON built from held-out WISDM windows, so the pipeline can be tested without a phone."""
    import time
    import urllib.request
    data = np.load(C.REPLAY_WINDOWS_PATH)
    if activity_name not in data:
        sys.exit(f"unknown activity; choose from {sorted(data.files)}")
    rng, t, msg = np.random.default_rng(0), time.time(), 0
    pool = data[activity_name]
    for _ in range(windows):
        w = pool[rng.integers(len(pool))]
        items = []
        for row in w:
            items.append({"name": "totalacceleration", "time": str(int(t * 1e9)),
                          "values": {"x": float(row[0]) / G, "y": float(row[1]) / G, "z": float(row[2]) / G}})  # in g, like an iPhone
            t += 1 / C.LIVE_SAMPLE_HZ
        if hr is not None:
            items.append({"name": "heartrate", "time": str(int(t * 1e9)), "values": {"bpm": hr}})
        body = json.dumps({"messageId": msg, "sessionId": "sim", "deviceId": f"simulated-{activity_name}-{int(time.time())}", "payload": items}).encode()
        urllib.request.urlopen(urllib.request.Request(f"http://127.0.0.1:{port}/data", body,
                                                      {"Content-Type": "application/json"}))
        msg += 1
    print(f"Sent {windows} windows of '{activity_name}' ({windows * C.WINDOW_SECONDS:.0f} s of fake phone data).")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "serve":
        serve(direct="--direct" in sys.argv)
    elif cmd == "simulate" and len(sys.argv) > 2:
        hr = float(sys.argv[sys.argv.index("--hr") + 1]) if "--hr" in sys.argv else None
        simulate(sys.argv[2], hr=hr)
    else:
        print(__doc__)
