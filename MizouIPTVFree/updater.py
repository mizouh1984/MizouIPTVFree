# -*- coding: utf-8 -*-
"""
updater.py - Pure-Python OTA updater for MizouIPTVFree via GitHub Releases API
with automatic fallback to raw version.json and version file on main branch.
"""
import json
import os
import re
import ssl
import subprocess
import urllib.request

from . import __version__

GITHUB_OWNER = "mizouh1984"
GITHUB_REPO = "MizouIPTVFree"
API_LATEST_URL = f"https://api.github.com/repos/{GITHUB_OWNER}/{GITHUB_REPO}/releases/latest"
RAW_VERSION_JSON = f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/main/version.json"
RAW_VERSION_TXT = f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/main/version"
HEADERS = {
    "User-Agent": f"MizouIPTVFree/{__version__} (Enigma2 OTA)",
    "Accept": "application/vnd.github+json, application/json, text/plain",
}


def _ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _parse_version(ver_str):
    nums = re.findall(r"\d+", str(ver_str or "0"))
    return tuple(int(n) for n in nums[:4]) if nums else (0,)


def _fallback_raw_check():
    """Fallback check via version.json or plain version file on main branch."""
    try:
        req = urllib.request.Request(RAW_VERSION_JSON, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=10, context=_ssl_context()) as resp:
            meta = json.loads(resp.read().decode("utf-8", errors="ignore"))
        tag = str(meta.get("version") or "").lstrip("vV").strip()
        ipk_url = str(meta.get("raw_ipk_url") or meta.get("ipk_url") or "").strip()
        if tag:
            return {
                "available": (_parse_version(tag) > _parse_version(__version__)) and bool(ipk_url),
                "current": __version__,
                "latest": tag,
                "ipk_url": ipk_url,
                "notes": "From main branch version.json",
                "error": "",
            }
    except Exception:
        pass

    try:
        req = urllib.request.Request(RAW_VERSION_TXT, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=10, context=_ssl_context()) as resp:
            tag = resp.read().decode("utf-8", errors="ignore").strip().lstrip("vV")
        if tag:
            ipk_url = (
                f"https://raw.githubusercontent.com/{GITHUB_OWNER}/{GITHUB_REPO}/main/"
                f"enigma2-plugin-extensions-mizouiptvfree_{tag}_all.ipk"
            )
            return {
                "available": _parse_version(tag) > _parse_version(__version__),
                "current": __version__,
                "latest": tag,
                "ipk_url": ipk_url,
                "notes": "From main branch version file",
                "error": "",
            }
    except Exception as exc:
        return {
            "available": False,
            "current": __version__,
            "latest": __version__,
            "ipk_url": "",
            "notes": "",
            "error": str(exc),
        }

    return {
        "available": False,
        "current": __version__,
        "latest": __version__,
        "ipk_url": "",
        "notes": "",
        "error": "No release or version file found on GitHub.",
    }


def check_for_update(timeout=12):
    """
    Returns dict:
      {"available": bool, "current": str, "latest": str, "ipk_url": str, "notes": str, "error": str}
    """
    try:
        req = urllib.request.Request(API_LATEST_URL, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="ignore"))
    except Exception:
        return _fallback_raw_check()

    tag = str(data.get("tag_name") or "").lstrip("vV").strip()
    notes = str(data.get("body") or "").strip()[:300]
    ipk_url = ""
    for asset in data.get("assets", []):
        name = str(asset.get("name") or "")
        if name.lower().endswith(".ipk"):
            ipk_url = str(asset.get("browser_download_url") or "")
            break

    if not ipk_url:
        return _fallback_raw_check()

    is_newer = _parse_version(tag) > _parse_version(__version__)
    return {
        "available": is_newer,
        "current": __version__,
        "latest": tag or __version__,
        "ipk_url": ipk_url,
        "notes": notes,
        "error": "",
    }


def download_and_install_ipk(ipk_url, timeout=60):
    """Download an .ipk asset to /tmp and install via opkg. Returns (ok, message)."""
    tmp_ipk = "/tmp/mizouiptvfree_update.ipk"
    try:
        req = urllib.request.Request(ipk_url, headers=HEADERS)
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            payload = resp.read()
        if not payload or len(payload) < 512:
            return False, "Downloaded IPK file is empty or invalid."

        with open(tmp_ipk, "wb") as f:
            f.write(payload)

        proc = subprocess.run(
            ["opkg", "install", "--force-reinstall", tmp_ipk],
            capture_output=True,
            text=True,
            timeout=90,
        )
        try:
            os.remove(tmp_ipk)
        except OSError:
            pass

        if proc.returncode == 0:
            return True, "Update installed successfully! Please restart Enigma2 GUI."
        err_out = (proc.stderr or proc.stdout or "").strip()[:240]
        return False, f"opkg install failed:\n{err_out}"
    except Exception as exc:
        return False, f"Update failed: {exc}"
