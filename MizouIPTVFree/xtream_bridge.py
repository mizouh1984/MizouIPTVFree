# -*- coding: utf-8 -*-
"""
xtream_bridge.py - Lightweight local M3U -> Xtream Codes API bridge (pure Python stdlib).
Allows XStreamity to load plain M3U playlists by serving:
  - /player_api.php
  - /get.php
  - /live/<user>/<pass>/<id>.ts  (302 redirect to real stream URL)

Runs on http://127.0.0.1:8095 by default while Enigma2 is active.
"""
import json
import os
import re
import ssl
import threading
import time
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

BRIDGE_HOST = "127.0.0.1"
BRIDGE_PORT = 8095
BRIDGE_USER = "mizou"
BRIDGE_PASS = "free"
BRIDGE_STATE_FILE = "/etc/enigma2/mizou_xtream_bridge.json"

_state_lock = threading.Lock()
_server_instance = None
_cached_categories = []
_cached_streams = []
_cached_stream_urls = {}


def _ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _parse_m3u(m3u_text):
    categories = {}
    streams = []
    stream_urls = {}

    lines = m3u_text.splitlines()
    current_meta = None
    sid = 1

    for raw in lines:
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            grp_match = re.search(r'group-title="([^"]*)"', line, re.IGNORECASE)
            logo_match = re.search(r'tvg-logo="([^"]*)"', line, re.IGNORECASE)
            comma_idx = line.rfind(",")
            name = line[comma_idx + 1:].strip() if comma_idx != -1 else f"Channel {sid}"
            group = (grp_match.group(1).strip() if grp_match else "") or "General"
            logo = logo_match.group(1).strip() if logo_match else ""
            current_meta = {"name": name, "group": group, "logo": logo}
        elif not line.startswith("#") and current_meta:
            group = current_meta["group"]
            if group not in categories:
                categories[group] = str(len(categories) + 1)
            cid = categories[group]
            streams.append({
                "num": sid,
                "name": current_meta["name"],
                "stream_type": "live",
                "stream_id": sid,
                "stream_icon": current_meta["logo"],
                "epg_channel_id": "",
                "added": str(int(time.time())),
                "category_id": cid,
                "custom_sid": "",
                "tv_archive": 0,
                "direct_source": "",
                "tv_archive_duration": 0,
            })
            stream_urls[str(sid)] = line
            sid += 1
            current_meta = None

    cat_list = [{"category_id": cid, "category_name": cname, "parent_id": 0} for cname, cid in categories.items()]
    return cat_list, streams, stream_urls


def load_m3u_into_bridge(m3u_url, name="Mizou M3U"):
    """Fetch an M3U playlist URL and cache its parsed channels for the local Xtream bridge."""
    req = urllib.request.Request(m3u_url, headers={"User-Agent": "VLC/3.0.18"})
    with urllib.request.urlopen(req, timeout=20, context=_ssl_context()) as resp:
        text = resp.read().decode("utf-8", errors="ignore")

    cats, streams, urls = _parse_m3u(text)
    with _state_lock:
        global _cached_categories, _cached_streams, _cached_stream_urls
        _cached_categories = cats
        _cached_streams = streams
        _cached_stream_urls = urls

    try:
        with open(BRIDGE_STATE_FILE, "w", encoding="utf-8") as f:
            json.dump({"name": name, "m3u_url": m3u_url, "count": len(streams)}, f, indent=2)
    except Exception:
        pass

    return len(streams), len(cats)


def get_bridge_get_url():
    return (
        f"http://{BRIDGE_HOST}:{BRIDGE_PORT}/get.php"
        f"?username={BRIDGE_USER}&password={BRIDGE_PASS}&type=m3u_plus&output=ts"
    )


class _BridgeHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):
        pass

    def _send_json(self, obj, code=200):
        raw = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/player_api.php":
            action = (qs.get("action", [""])[0] or "").lower()
            with _state_lock:
                cats = list(_cached_categories)
                streams = list(_cached_streams)

            if action == "get_live_categories":
                return self._send_json(cats)
            if action == "get_live_streams":
                cat_id = qs.get("category_id", [None])[0]
                if cat_id:
                    streams = [s for s in streams if str(s.get("category_id")) == str(cat_id)]
                return self._send_json(streams)
            if action in ("get_vod_categories", "get_vod_streams", "get_series_categories", "get_series"):
                return self._send_json([])

            return self._send_json({
                "user_info": {
                    "username": BRIDGE_USER,
                    "password": BRIDGE_PASS,
                    "message": "MizouIPTVFree Local Bridge",
                    "auth": 1,
                    "status": "Active",
                    "exp_date": "1893456000",
                    "is_trial": "0",
                    "active_cons": "0",
                    "created_at": str(int(time.time())),
                    "max_connections": "5",
                    "allowed_output_formats": ["m3u8", "ts"],
                },
                "server_info": {
                    "url": BRIDGE_HOST,
                    "port": str(BRIDGE_PORT),
                    "https_port": str(BRIDGE_PORT),
                    "server_protocol": "http",
                    "rtmp_port": "0",
                    "timezone": "UTC",
                    "timestamp_now": int(time.time()),
                    "time_now": time.strftime("%Y-%m-%d %H:%M:%S"),
                },
            })

        if path == "/get.php":
            with _state_lock:
                cats_map = {c["category_id"]: c["category_name"] for c in _cached_categories}
                streams = list(_cached_streams)
                urls = dict(_cached_stream_urls)
            lines = ["#EXTM3U"]
            for s in streams:
                grp = cats_map.get(s["category_id"], "General")
                sid = str(s["stream_id"])
                lines.append(
                    f'#EXTINF:-1 tvg-logo="{s["stream_icon"]}" group-title="{grp}",{s["name"]}'
                )
                lines.append(f"http://{BRIDGE_HOST}:{BRIDGE_PORT}/live/{BRIDGE_USER}/{BRIDGE_PASS}/{sid}.ts")
            body = ("\n".join(lines) + "\n").encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "audio/x-mpegurl; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        m = re.match(r"^/live/[^/]+/[^/]+/(\d+)(?:\.\w+)?$", path)
        if m:
            sid = m.group(1)
            with _state_lock:
                target = _cached_stream_urls.get(sid)
            if target:
                self.send_response(302)
                self.send_header("Location", target)
                self.end_headers()
                return

        self.send_response(404)
        self.end_headers()


def start_bridge_if_needed():
    global _server_instance
    if _server_instance is not None:
        return True
    try:
        _server_instance = ThreadingHTTPServer((BRIDGE_HOST, BRIDGE_PORT), _BridgeHandler)
        t = threading.Thread(target=_server_instance.serve_forever, daemon=True)
        t.start()
        return True
    except OSError:
        # Port may already be running from an earlier screen open
        return True
    except Exception:
        return False


def stop_bridge():
    global _server_instance
    if _server_instance is not None:
        try:
            _server_instance.shutdown()
            _server_instance.server_close()
        except Exception:
            pass
        _server_instance = None
