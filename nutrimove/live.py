"""
Live food camera: the camera sees food, a corner overlay shows what the model thinks, "Log this" sends it to the agent.

  python -m nutrimove.live                 # laptop webcam, only reachable from this laptop (http://localhost:8001)
  python -m nutrimove.live --lan           # phone camera: serves HTTPS on your Wi-Fi with a secret token in the URL
  python -m nutrimove.live --fps 0.5       # lighter: one frame every 2 s (default 1)
  python -m nutrimove.live --direct        # "Log this" writes straight to the database (no broker/agent needed)

How it works: the page grabs a small frame every 1/fps seconds, POSTs it here, the Food-101 model classifies it,
and the answer is drawn in the corner. The page waits for each answer before sending the next frame, so a slow
laptop just lowers the frame rate instead of building a backlog.

The dashboard's "Live camera" tab starts and stops the same server for you (laptop webcam embedded in the tab, or an
HTTPS link for your phone), so you normally don't need the commands above.

Limits: the model only knows 101 foods. It will always guess *some* food, even for a hand or a laptop, so low
confidence is shown as "looking...". It does not find several dishes at once; it labels the whole frame.
"""
import json
import secrets
import ssl
import subprocess
import sys
import tempfile
import threading
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import config as C
from .events import food_event

LIVE_PORT = 8001
MIN_SHOW_CONF = 0.45      # below this the overlay says "looking..." instead of naming a food
SMOOTH_FRAMES = 4         # the overlay averages the last few answers so the label doesn't flicker

PAGE = """<!doctype html><html><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>NutriMove live</title>
<style>
html,body{margin:0;height:100%;background:#000;color:#fff;font-family:-apple-system,system-ui,sans-serif;overflow:hidden}
video{position:fixed;inset:0;width:100%;height:100%;object-fit:cover}
#card{position:fixed;top:calc(env(safe-area-inset-top,0px) + 12px);left:12px;min-width:170px;max-width:60vw;padding:10px 12px;
 border-radius:12px;background:rgba(0,0,0,.6);backdrop-filter:blur(6px)}
#name{font-size:20px;font-weight:600;text-transform:capitalize}
#bar{height:6px;border-radius:3px;background:rgba(255,255,255,.25);margin:6px 0}
#fill{height:100%;width:0;border-radius:3px;background:#4ade80;transition:width .3s}
#alts{font-size:12px;opacity:.8;line-height:1.5}
#status{font-size:11px;opacity:.6;margin-top:4px}
#log{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(env(safe-area-inset-bottom,0px) + 22px);
 padding:14px 28px;font-size:17px;font-weight:600;border:0;border-radius:30px;background:#4ade80;color:#052e16}
#log:disabled{opacity:.4}
#toast{position:fixed;left:50%;transform:translateX(-50%);bottom:calc(env(safe-area-inset-bottom,0px) + 90px);
 padding:8px 14px;border-radius:10px;background:rgba(0,0,0,.7);font-size:14px;opacity:0;transition:opacity .3s}
</style></head><body>
<video id="v" playsinline muted autoplay></video>
<div id="card"><div id="name">Starting camera...</div><div id="bar"><div id="fill"></div></div>
<div id="alts"></div><div id="status"></div></div>
<button id="log" disabled>Log this meal</button><div id="toast"></div>
<script>
const q = new URLSearchParams(location.search), T = q.get('t') || '';
const FPS = Math.max(0.1, parseFloat(q.get('fps') || '1')), MIN = __MIN__, KEEP = __KEEP__;
const $ = id => document.getElementById(id), v = $('v'), c = document.createElement('canvas');
let recent = [], last = null;
const pretty = s => s.replace(/_/g, ' ');

function show(top) {
  recent.push(top); if (recent.length > KEEP) recent.shift();
  const sum = {}; recent.forEach(r => r.forEach(x => sum[x.label] = (sum[x.label] || 0) + x.score / recent.length));
  const ranked = Object.entries(sum).sort((a, b) => b[1] - a[1]).slice(0, 3);
  const [best, score] = ranked[0];
  last = score >= MIN ? best : null;
  $('name').textContent = last ? pretty(best) : 'looking...';
  $('fill').style.width = Math.round(score * 100) + '%';
  $('alts').textContent = ranked.map(([l, s]) => pretty(l) + ' ' + Math.round(s * 100) + '%').join('  ·  ');
  $('log').disabled = !last;
}

async function loop() {
  const t0 = performance.now();
  try {
    c.width = 320; c.height = Math.round(320 * v.videoHeight / v.videoWidth) || 240;
    c.getContext('2d').drawImage(v, 0, 0, c.width, c.height);
    const blob = await new Promise(r => c.toBlob(r, 'image/jpeg', 0.7));
    const res = await fetch('/frame?t=' + encodeURIComponent(T), {method: 'POST', body: blob});
    if (!res.ok) throw new Error('server said ' + res.status);
    show((await res.json()).top);
    $('status').textContent = 'live · ' + FPS + ' fps max · ' + Math.round(performance.now() - t0) + ' ms';
  } catch (e) { $('status').textContent = 'error: ' + e.message; }
  setTimeout(loop, Math.max(0, 1000 / FPS - (performance.now() - t0)));
}

$('log').onclick = async () => {
  const res = await fetch('/log?t=' + encodeURIComponent(T), {method: 'POST'});
  const j = await res.json().catch(() => ({}));
  $('toast').textContent = res.ok ? 'Logged ' + pretty(j.label) + '. Confirm it in the dashboard Verify tab.' : 'Could not log';
  $('toast').style.opacity = 1; setTimeout(() => $('toast').style.opacity = 0, 3500);
};

(async () => {
  if (!navigator.mediaDevices) {
    $('name').textContent = 'Camera blocked';
    $('alts').textContent = 'Browsers only allow the camera on localhost or HTTPS. Use --lan for a phone.'; return;
  }
  try {
    v.srcObject = await navigator.mediaDevices.getUserMedia({video: {facingMode: {ideal: 'environment'}, width: {ideal: 640}}, audio: false});
    await v.play(); $('name').textContent = 'looking...'; loop();
  } catch (e) { $('name').textContent = 'No camera access'; $('alts').textContent = String(e.message || e); }
})();
</script></body></html>
""".replace("__MIN__", str(MIN_SHOW_CONF)).replace("__KEEP__", str(SMOOTH_FRAMES))


def make_server(classify, sink, token: str, host: str = "127.0.0.1", port: int = LIVE_PORT) -> ThreadingHTTPServer:
    """classify(PIL image) -> [{'label','score'},...] best first.  sink(food_event) is called by 'Log this'."""
    state = {"frame": None, "top": None}
    gate = threading.Lock()  # one classification at a time

    class Handler(BaseHTTPRequestHandler):
        def _ok(self) -> bool:
            if parse_qs(urlparse(self.path).query).get("t", [""])[0] == token:
                return True
            self.send_response(403); self.end_headers()
            return False

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if urlparse(self.path).path != "/":
                return self._send(404, b"", "text/plain")
            if self._ok():
                self._send(200, PAGE.encode(), "text/html; charset=utf-8")

        def do_POST(self):
            if not self._ok():
                return
            path = urlparse(self.path).path
            if path == "/frame":
                from PIL import Image
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                try:
                    img = Image.open(BytesIO(raw)).convert("RGB")
                except Exception:
                    return self._send(400, b'{"error":"bad image"}', "application/json")
                with gate:
                    top = classify(img)
                state["frame"], state["top"] = raw, top
                self._send(200, json.dumps({"top": top}).encode(), "application/json")
            elif path == "/log":
                if not state["top"]:
                    return self._send(409, b'{"error":"no frame yet"}', "application/json")
                C.UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
                img_path = C.UPLOADS_DIR / f"live_{datetime.now():%Y%m%d_%H%M%S}.jpg"
                img_path.write_bytes(state["frame"])
                top = state["top"]
                try:
                    rel = str(img_path.relative_to(C.ROOT))
                except ValueError:
                    rel = str(img_path)
                sink(food_event(top[0]["label"], top[0]["score"], top, rel))
                self._send(200, json.dumps({"label": top[0]["label"]}).encode(), "application/json")
            else:
                self._send(404, b"", "text/plain")

        def log_message(self, *a):
            pass

    return ThreadingHTTPServer((host, port), Handler)


def _self_signed(dirpath: Path) -> tuple[str, str]:
    cert, key = dirpath / "cert.pem", dirpath / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", str(key), "-out", str(cert),
                    "-days", "7", "-subj", "/CN=nutrimove-live"], check=True, capture_output=True)
    return str(cert), str(key)


def _make_sink(direct: bool):
    if direct:
        from . import agent, db

        def sink(ev):
            conn = db.connect()
            try:
                agent.handle(conn, ev)
            finally:
                conn.close()
        return sink
    from .mq import Publisher
    pub = Publisher()
    return lambda ev: pub.publish(C.TOPIC_FOOD, ev)


_running: dict = {}          # "local" / "lan" -> {"srv", "url", "tmp"}; lives as long as the Python process
_lock = threading.Lock()
PORTS = {"local": LIVE_PORT, "lan": LIVE_PORT + 1}


def default_classifier():
    """Loads the Food-101 model (slow the first time) and returns a classify(image) function."""
    from .food import _get_pipe, classify
    _get_pipe()
    return lambda im: classify(im, top_k=3)


def running() -> dict:
    """{"local": url, "lan": url} for the servers currently up."""
    with _lock:
        return {k: v["url"] for k, v in _running.items()}


def start(lan: bool = False, fps: float = 1.0, direct: bool = True, classify=None, sink=None, port: int | None = None) -> str:
    """
    Start the live camera server in a background thread and return its URL (idempotent per mode).
    lan=False: http://localhost, reachable only from this laptop (the webcam).
    lan=True:  https on your Wi-Fi, for a phone; the URL carries a secret token. Phones only allow cameras over HTTPS.
    Raises OSError if the port is already taken (e.g. another live camera is running).
    """
    key = "lan" if lan else "local"
    with _lock:
        if key in _running:
            return _running[key]["url"]
    classify = classify or default_classifier()
    token = secrets.token_urlsafe(8)
    port = port or PORTS[key]
    srv = make_server(classify, sink or _make_sink(direct), token, host="0.0.0.0" if lan else "127.0.0.1", port=port)
    tmp = None
    if lan:
        tmp = tempfile.TemporaryDirectory()
        cert, keyfile = _self_signed(Path(tmp.name))
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.load_cert_chain(cert, keyfile)
        srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
        from .phone import lan_ip
        url = f"https://{lan_ip()}:{port}/?t={token}&fps={fps}"
    else:
        url = f"http://localhost:{port}/?t={token}&fps={fps}"
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    with _lock:
        _running[key] = {"srv": srv, "url": url, "tmp": tmp}
    return url


def stop(which: str | None = None) -> None:
    """Stop one server ("local" / "lan") or all of them."""
    with _lock:
        keys = [which] if which else list(_running)
        items = [(k, _running.pop(k)) for k in keys if k in _running]
    for _, r in items:
        r["srv"].shutdown()
        r["srv"].server_close()
        if r["tmp"]:
            r["tmp"].cleanup()


def main(argv: list[str]) -> None:
    if "-h" in argv or "--help" in argv:
        return print(__doc__)
    lan, direct = "--lan" in argv, "--direct" in argv
    fps = float(argv[argv.index("--fps") + 1]) if "--fps" in argv else 1.0
    print("Loading the food model (first run downloads it)...")
    url = start(lan=lan, fps=fps, direct=direct, port=LIVE_PORT)
    if lan:
        print(f"Open this on your phone:\n  {url}\nSafari/Chrome will warn about the certificate (it is self-made): "
              "tap Advanced / Show Details, then continue. Then allow the camera.")
    else:
        print(f"Open on this laptop:\n  {url}")
    print(f"({'direct to database' if direct else 'via broker'}). Ctrl+C to stop.")
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        stop()


if __name__ == "__main__":
    main(sys.argv[1:])
