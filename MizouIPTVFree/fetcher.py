# -*- coding: utf-8 -*-
"""
fetcher.py - Load configurable public/authorized IPTV sources and extract
Xtream Codes (get.php / JSON) and M3U playlist URLs using pure Python stdlib.
"""
import json
import os
import re
import shutil
import ssl
import urllib.request
from urllib.parse import parse_qs, urlparse

CONFIG_SOURCES_PATH = "/etc/enigma2/iptv_sources.json"
PLUGIN_DEFAULT_SOURCES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "sources.json")

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Enigma2; MizouIPTVFree/1.4)",
    "Accept": "*/*",
}

M3U_REGEX = re.compile(
    r"https?://[^\s\"'<>]+\.m3u8?(?:\?[^\s\"'<>]*)?",
    re.IGNORECASE,
)
XTREAM_GET_REGEX = re.compile(
    r"https?://[^\s\"'<>]+/get\.php\?[^\s\"'<>]*username=[^&\s\"'<>]+[^\s\"'<>]*password=[^&\s\"'<>]+[^\s\"'<>]*",
    re.IGNORECASE,
)


def _ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def ensure_sources_file(path=CONFIG_SOURCES_PATH):
    if not os.path.exists(path):
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.exists(PLUGIN_DEFAULT_SOURCES):
                shutil.copy2(PLUGIN_DEFAULT_SOURCES, path)
            else:
                with open(path, "w", encoding="utf-8") as f:
                    json.dump({"sources": []}, f, indent=2)
        except Exception:
            pass
    return path


def parse_xtream_url(url, default_name=None):
    try:
        parsed = urlparse(url.strip())
        qs = parse_qs(parsed.query)
        user = qs.get("username", [None])[0]
        pwd = qs.get("password", [None])[0]
        if user and pwd and parsed.netloc:
            host = f"{parsed.scheme}://{parsed.netloc}"
            return {
                "type": "xtream",
                "name": default_name or parsed.netloc,
                "host": host,
                "username": user,
                "password": pwd,
                "url": f"{host}/get.php?username={user}&password={pwd}&type=m3u_plus&output=ts",
            }
    except Exception:
        pass
    return None


def fetch_text(url, timeout=12):
    if url.startswith("file://"):
        local_path = url[7:]
        with open(local_path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()
    if os.path.exists(url):
        with open(url, "r", encoding="utf-8", errors="ignore") as f:
            return f.read()

    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
        return resp.read().decode("utf-8", errors="ignore")


def _make_key(item):
    if item.get("type") == "xtream":
        return f"xtream|{item.get('host', '').rstrip('/').lower()}|{item.get('username', '')}|{item.get('password', '')}"
    return f"m3u|{item.get('url', '').strip()}"


def load_sources(sources_path=CONFIG_SOURCES_PATH):
    ensure_sources_file(sources_path)
    try:
        with open(sources_path, "r", encoding="utf-8") as f:
            data = json.load(f)
            return data.get("sources", [])
    except Exception:
        return []


def collect_servers(sources_path=CONFIG_SOURCES_PATH, cancel_event=None, timeout=12):
    """Return a deduplicated list of server dicts from enabled sources."""
    sources = load_sources(sources_path)
    results = []
    seen = set()

    for src in sources:
        if cancel_event and cancel_event.is_set():
            break
        if not src.get("enabled", True):
            continue

        src_url = (src.get("url") or "").strip()
        src_name = (src.get("name") or src_url).strip()
        src_type = (src.get("type") or "auto").strip().lower()
        if not src_url:
            continue

        # Direct M3U playlist URL
        if src_type == "m3u_url":
            item = {
                "type": "m3u",
                "name": src_name,
                "host": urlparse(src_url).netloc or src_name,
                "url": src_url,
                "source": src_name,
            }
            key = _make_key(item)
            if key not in seen:
                seen.add(key)
                results.append(item)
            continue

        # Direct Xtream entry in sources.json
        if src_type == "xtream":
            parsed_entry = parse_xtream_url(src_url, default_name=src_name)
            if parsed_entry:
                parsed_entry["source"] = src_name
                key = _make_key(parsed_entry)
                if key not in seen:
                    seen.add(key)
                    results.append(parsed_entry)
            continue

        # Fetch remote/local feed content
        try:
            body = fetch_text(src_url, timeout=timeout)
        except Exception:
            continue

        # Structured JSON feed
        if src_type == "json":
            try:
                payload = json.loads(body)
                items = payload.get("servers", payload) if isinstance(payload, dict) else payload
                if isinstance(items, list):
                    for raw in items:
                        if not isinstance(raw, dict):
                            continue
                        item_type = (raw.get("type") or "").lower()
                        if item_type == "xtream" or (raw.get("host") and raw.get("username") and raw.get("password")):
                            host = raw["host"].rstrip("/")
                            user = str(raw["username"])
                            pwd = str(raw["password"])
                            item = {
                                "type": "xtream",
                                "name": raw.get("name") or urlparse(host).netloc or host,
                                "host": host,
                                "username": user,
                                "password": pwd,
                                "url": f"{host}/get.php?username={user}&password={pwd}&type=m3u_plus&output=ts",
                                "source": src_name,
                            }
                        elif raw.get("url"):
                            m_url = str(raw["url"]).strip()
                            item = {
                                "type": "m3u",
                                "name": raw.get("name") or urlparse(m_url).netloc or src_name,
                                "host": urlparse(m_url).netloc or src_name,
                                "url": m_url,
                                "source": src_name,
                            }
                        else:
                            continue

                        key = _make_key(item)
                        if key not in seen:
                            seen.add(key)
                            results.append(item)
                    continue
            except Exception:
                pass

        # Generic text/auto extraction for Xtream get.php and M3U links
        for match in XTREAM_GET_REGEX.findall(body):
            entry = parse_xtream_url(match)
            if entry:
                entry["source"] = src_name
                key = _make_key(entry)
                if key not in seen:
                    seen.add(key)
                    results.append(entry)

        for m_url in M3U_REGEX.findall(body):
            item = {
                "type": "m3u",
                "name": urlparse(m_url).netloc or src_name,
                "host": urlparse(m_url).netloc or src_name,
                "url": m_url,
                "source": src_name,
            }
            key = _make_key(item)
            if key not in seen:
                seen.add(key)
                results.append(item)

    return results
