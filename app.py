"""Curio — short educational videos instead of doomscrolling.

Run:  python app.py      (then open the printed http://<lan-ip>:8000 on your phone)
"""
from __future__ import annotations

import os
import re
import socket
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def load_env(path: Path) -> None:
    """Minimal .env reader (KEY=VALUE lines). Real environment variables win."""
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("'\""))


load_env(ROOT / ".env")

from flask import Flask, abort, jsonify, make_response, request, send_from_directory  # noqa: E402

from discovery import ApiError, Discovery, MissingKey, QuotaExceeded  # noqa: E402
from topics import TOPIC_ORDER, TOPICS  # noqa: E402

PORT = int(os.environ.get("PORT", "8000"))
VIDEO_ID = re.compile(r"^[A-Za-z0-9_-]{11}$")

disc = Discovery(
    api_key=os.environ.get("YOUTUBE_API_KEY", ""),
    region=os.environ.get("REGION_CODE", "FR"),
    cache_dir=ROOT / "cache",
    ttl_hours=float(os.environ.get("CACHE_TTL_HOURS", "24")),
    daily_search_limit=int(os.environ.get("DAILY_SEARCH_LIMIT", "90")),
)

app = Flask(__name__, static_folder="static", static_url_path="/static")


@app.after_request
def no_cache(resp):
    # Personal LAN app: always serve the latest JS/CSS and data.
    resp.headers["Cache-Control"] = "no-store"
    return resp


@app.errorhandler(MissingKey)
def _missing_key(e):
    return jsonify(error="missing_api_key",
                   message="No YouTube API key. Put YOUTUBE_API_KEY=... in .env and restart the server."), 503


@app.errorhandler(QuotaExceeded)
def _quota(e):
    return jsonify(error="quota_exceeded", message=f"YouTube quota exhausted for today: {e}",
                   quota=disc.quota()), 429


@app.errorhandler(ApiError)
def _api_error(e):
    return jsonify(error="youtube_api_error", reason=e.reason, message=f"YouTube API: {e.message}"), 502


def topic_arg() -> str:
    tid = request.args.get("topic", "itsm")
    if tid not in TOPICS:
        abort(make_response(jsonify(error="unknown_topic", message=f"Unknown topic {tid!r}"), 404))
    return tid


@app.get("/")
def index():
    return send_from_directory(app.static_folder, "index.html")


@app.get("/api/topics")
def topics():
    return jsonify(topics=[{"id": t, "label": TOPICS[t]["label"]} for t in TOPIC_ORDER],
                   apiKey=bool(disc.api_key))


@app.get("/api/feed")
def feed():
    data = disc.feed(topic_arg())
    data["quota"] = disc.quota()
    return jsonify(data)


@app.post("/api/refresh")
def refresh():
    data = disc.refresh(topic_arg())
    data["quota"] = disc.quota()
    return jsonify(data)


@app.get("/api/videos")
def videos():
    ids = [i for i in request.args.get("ids", "").split(",") if VIDEO_ID.match(i)][:200]
    if not ids:
        return jsonify(videos=[], unavailable=[])
    return jsonify(disc.lookup(ids))


@app.post("/api/unavailable")
def unavailable():
    vid = (request.get_json(silent=True) or {}).get("id", "")
    if not VIDEO_ID.match(vid):
        return jsonify(error="bad_id"), 400
    disc.mark_dead(vid)
    return jsonify(ok=True)


@app.get("/api/status")
def status():
    return jsonify(disc.status())


def lan_addresses() -> list[str]:
    addrs = set()
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))  # no packet is sent; just picks the outbound interface
            addrs.add(s.getsockname()[0])
    except OSError:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            addrs.add(info[4][0])
    except OSError:
        pass
    return sorted(a for a in addrs if not a.startswith("127."))


if __name__ == "__main__":
    print("\n  Curio is running.")
    print(f"  On this computer:  http://localhost:{PORT}")
    for addr in lan_addresses():
        print(f"  On your phone:     http://{addr}:{PORT}   (same Wi-Fi)")
    if not disc.api_key:
        print("\n  !! YOUTUBE_API_KEY is missing: copy .env.example to .env and add your key.")
    print()
    app.run(host="0.0.0.0", port=PORT, threaded=True, debug=False)
