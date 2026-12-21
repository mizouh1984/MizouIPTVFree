# -*- coding: utf-8 -*-
"""
checker.py - Concurrent pure-Python health checker for Xtream Codes API
and M3U playlist URLs.
"""
import json
import ssl
import time
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime

HEADERS = {
    "User-Agent": "VLC/3.0.18 LibVLC/3.0.18",
    "Accept": "*/*",
}


def _ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _format_expiry(exp_ts):
    if exp_ts is None or str(exp_ts).strip() in ("", "0", "None", "null"):
        return "Unlimited"
    try:
        return datetime.fromtimestamp(int(exp_ts)).strftime("%Y-%m-%d")
    except Exception:
        return str(exp_ts)


def check_xtream(item, timeout=8):
    host = item.get("host", "").rstrip("/")
    user = urllib.parse.quote(str(item.get("username", "")))
    pwd = urllib.parse.quote(str(item.get("password", "")))
    api_url = f"{host}/player_api.php?username={user}&password={pwd}"

    t0 = time.monotonic()
    try:
        req = urllib.request.Request(api_url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            raw = resp.read().decode("utf-8", errors="ignore")
            data = json.loads(raw)
        latency_ms = int((time.monotonic() - t0) * 1000)

        user_info = data.get("user_info", {}) if isinstance(data, dict) else {}
        status = str(user_info.get("status", "Unknown"))
        is_active = status.lower() == "active"

        return {
            **item,
            "online": is_active,
            "status": status,
            "exp_date": _format_expiry(user_info.get("exp_date")),
            "active_cons": str(user_info.get("active_cons", "?")),
            "max_cons": str(user_info.get("max_connections", "?")),
            "latency_ms": latency_ms,
        }
    except Exception as exc:
        return {
            **item,
            "online": False,
            "status": f"Offline ({type(exc).__name__})",
            "exp_date": "-",
            "active_cons": "-",
            "max_cons": "-",
            "latency_ms": -1,
        }


def check_m3u(item, timeout=8):
    url = item.get("url", "").strip()
    t0 = time.monotonic()
    try:
        req = urllib.request.Request(url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            head = resp.read(1024).decode("utf-8", errors="ignore")
            status_code = getattr(resp, "status", 200)
        latency_ms = int((time.monotonic() - t0) * 1000)

        is_valid = ("#EXTM3U" in head.upper()) and (status_code == 200)
        return {
            **item,
            "online": is_valid,
            "status": "Active" if is_valid else "Invalid M3U",
            "exp_date": "N/A",
            "active_cons": "-",
            "max_cons": "-",
            "latency_ms": latency_ms,
        }
    except Exception as exc:
        return {
            **item,
            "online": False,
            "status": f"Offline ({type(exc).__name__})",
            "exp_date": "-",
            "active_cons": "-",
            "max_cons": "-",
            "latency_ms": -1,
        }


def check_single(item, timeout=8):
    if item.get("type") == "xtream":
        return check_xtream(item, timeout=timeout)
    return check_m3u(item, timeout=timeout)


def check_all(items, max_workers=6, timeout=8, cancel_event=None, on_progress=None):
    results = []
    total = len(items)
    if total == 0:
        return results

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        future_map = {
            pool.submit(check_single, item, timeout): item
            for item in items
        }
        for fut in as_completed(future_map):
            if cancel_event and cancel_event.is_set():
                break
            try:
                res = fut.result()
            except Exception as exc:
                src = future_map[fut]
                res = {
                    **src,
                    "online": False,
                    "status": f"Error ({type(exc).__name__})",
                    "exp_date": "-",
                    "active_cons": "-",
                    "max_cons": "-",
                    "latency_ms": -1,
                }
            results.append(res)
            if on_progress:
                on_progress(res, len(results), total)

    results.sort(
        key=lambda r: (
            not r.get("online", False),
            r.get("latency_ms", 999999) if r.get("latency_ms", -1) >= 0 else 999999,
        )
    )
    return results
