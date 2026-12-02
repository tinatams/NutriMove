"""Offline tests for the live food camera server (stub classifier, no model, no camera)."""
import json
import threading
import urllib.error
import urllib.request
from io import BytesIO

import pytest
from PIL import Image

from nutrimove import agent, db, live


@pytest.fixture
def server(tmp_path, monkeypatch):
    monkeypatch.setattr(live.C, "UPLOADS_DIR", tmp_path / "uploads")
    got = []

    def sink(ev):  # like production: a fresh connection per call, because requests run on server threads
        got.append(ev)
        conn = db.connect(tmp_path / "live.db")
        try:
            agent.handle(conn, ev)
        finally:
            conn.close()

    classify = lambda img: [{"label": "pizza", "score": 0.9}, {"label": "tacos", "score": 0.05}]  # noqa: E731
    srv = live.make_server(classify, sink, token="secret", port=0)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_address[1]}", got, tmp_path / "live.db"
    srv.shutdown(); srv.server_close()


def jpeg() -> bytes:
    buf = BytesIO()
    Image.new("RGB", (64, 48), (200, 120, 40)).save(buf, "JPEG")
    return buf.getvalue()


def post(url, data=b""):
    return urllib.request.urlopen(urllib.request.Request(url, data, method="POST"))


def test_token_required(server):
    base, _, _ = server
    for method_url in (f"{base}/", f"{base}/?t=wrong"):
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(method_url)
        assert e.value.code == 403
    with pytest.raises(urllib.error.HTTPError) as e:
        post(f"{base}/frame", jpeg())
    assert e.value.code == 403
    assert b"NutriMove live" in urllib.request.urlopen(f"{base}/?t=secret").read()


def test_frame_returns_predictions_and_rejects_garbage(server):
    base, _, _ = server
    out = json.loads(post(f"{base}/frame?t=secret", jpeg()).read())
    assert out["top"][0]["label"] == "pizza"
    with pytest.raises(urllib.error.HTTPError) as e:
        post(f"{base}/frame?t=secret", b"not an image")
    assert e.value.code == 400


def test_log_before_any_frame_is_refused_then_works(server):
    base, got, dbfile = server
    with pytest.raises(urllib.error.HTTPError) as e:
        post(f"{base}/log?t=secret")
    assert e.value.code == 409
    post(f"{base}/frame?t=secret", jpeg())
    assert json.loads(post(f"{base}/log?t=secret").read())["label"] == "pizza"
    assert len(got) == 1 and got[0]["payload"]["status"] == "pending"
    meal = db.connect(dbfile).execute("SELECT * FROM meals").fetchone()
    assert meal["label"] == "pizza" and meal["status"] == "pending"   # waits for the user in the Verify tab


def _free_port():
    import socket
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_start_stop_from_dashboard_helpers(tmp_path):
    stub = lambda img: [{"label": "ramen", "score": 0.8}]  # noqa: E731
    port = _free_port()
    url = live.start(classify=stub, sink=lambda ev: None, port=port)
    try:
        assert live.running() == {"local": url} and live.start(classify=stub, port=port) == url   # idempotent
        assert b"NutriMove live" in urllib.request.urlopen(url).read()
        with pytest.raises(OSError):                                                              # port taken -> clear error
            live.make_server(stub, lambda e: None, "x", port=port)
    finally:
        live.stop()
    assert live.running() == {}
    with pytest.raises(urllib.error.URLError):
        urllib.request.urlopen(url, timeout=2)


def test_phone_mode_uses_https_and_a_token():
    import shutil
    import ssl
    if not shutil.which("openssl"):
        pytest.skip("openssl not installed")
    stub = lambda img: [{"label": "sushi", "score": 0.7}]  # noqa: E731
    port = _free_port()
    url = live.start(lan=True, classify=stub, sink=lambda ev: None, port=port)
    try:
        assert url.startswith("https://") and "t=" in url and live.running() == {"lan": url}
        ctx = ssl.create_default_context()
        ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE        # the certificate is self-made
        assert b"NutriMove live" in urllib.request.urlopen(f"https://127.0.0.1:{port}/?t={url.split('t=')[1].split('&')[0]}", context=ctx).read()
    finally:
        live.stop()
    assert live.running() == {}
