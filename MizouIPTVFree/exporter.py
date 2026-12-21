# -*- coding: utf-8 -*-
"""
exporter.py - Export a selected Xtream or M3U server to Enigma2 IPTV plugins:
- MizouIPTVBouquet (writes directly into /etc/enigma2/mizou_iptv_config.json -> "sources")
- XStreamity (playlists.txt, uncomments '#'-disabled URLs automatically)
- JediMakerXtream (playlists.txt)
- Custom TXT / M3U file
"""
import json
import os
import re

XSTREAMITY_PLAYLISTS = "/etc/enigma2/xstreamity/playlists.txt"
JEDI_PLAYLISTS = "/etc/enigma2/jediplaylists/playlists.txt"
MIZOU_BOUQUET_CONFIG = "/etc/enigma2/mizou_iptv_config.json"
CUSTOM_EXPORT_TXT = "/etc/enigma2/mizou_iptv_export.txt"


def build_export_url(item):
    if item.get("type") == "xtream":
        host = item.get("host", "").rstrip("/")
        user = item.get("username", "")
        pwd = item.get("password", "")
        return f"{host}/get.php?username={user}&password={pwd}&type=m3u_plus&output=ts"
    return item.get("url", "").strip()


def _sanitize_slug(name):
    cleaned = re.sub(r"[^a-z0-9]+", "_", str(name or "iptv").lower()).strip("_")
    return cleaned[:32] or "iptv_server"


def _sanitize_filename(name):
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", str(name or "playlist")).strip("_")
    return cleaned or "playlist"


def append_to_playlists_txt(item, target_path):
    """
    Append URL line-by-line to playlists.txt.
    If the exact URL exists commented out with '#' (which XStreamity does on delete),
    automatically uncomment it instead of skipping it!
    """
    url = build_export_url(item)
    if not url:
        return False, "Empty URL - nothing exported."

    try:
        parent = os.path.dirname(target_path)
        if parent:
            os.makedirs(parent, exist_ok=True)

        lines = []
        if os.path.exists(target_path):
            with open(target_path, "r", encoding="utf-8", errors="ignore") as f:
                lines = f.read().splitlines()

        found_active = False
        uncommented = False
        new_lines = []

        for raw in lines:
            stripped = raw.strip()
            if stripped == url:
                found_active = True
                new_lines.append(raw)
            elif stripped.startswith("#") and stripped.lstrip("#").strip() == url:
                if not found_active and not uncommented:
                    new_lines.append(url)
                    uncommented = True
                else:
                    new_lines.append(raw)
            else:
                new_lines.append(raw)

        if found_active:
            return False, f"Already active in:\n{target_path}"

        if uncommented:
            with open(target_path, "w", encoding="utf-8") as f:
                f.write("\n".join(new_lines) + "\n")
            return True, f"Re-enabled (removed '#') in:\n{target_path}"

        new_lines.append(url)
        with open(target_path, "w", encoding="utf-8") as f:
            f.write("\n".join(new_lines) + "\n")

        return True, f"Exported successfully to:\n{target_path}"
    except Exception as exc:
        return False, f"Export failed: {exc}"


def export_to_xstreamity(item):
    if item.get("type") != "xtream":
        return (
            False,
            "XStreamity supports Xtream Codes (get.php) accounts only.\n"
            "Plain M3U playlists will NOT appear in XStreamity.\n\n"
            "Please export this M3U playlist to Mizou-IPTV-Bouquet or use the Local Bridge option.",
        )

    ok, msg = append_to_playlists_txt(item, XSTREAMITY_PLAYLISTS)
    if ok:
        msg += (
            "\n\nTip: Restart XStreamity or check Menu -> Settings -> "
            "Playlist Location (/etc/enigma2/xstreamity/)."
        )
    return ok, msg


def export_to_jedi(item):
    return append_to_playlists_txt(item, JEDI_PLAYLISTS)


def _find_bouquet_list_key(cfg):
    """Use confirmed 'sources' key in mizou_iptv_config.json first."""
    if "sources" in cfg and isinstance(cfg["sources"], list):
        return "sources"
    for key, val in cfg.items():
        if isinstance(val, list) and val:
            first = val[0]
            if isinstance(first, dict) and ("m3u_url" in first or "mode" in first or "selected_categories" in first):
                return key
    for candidate in ("playlists", "servers", "accounts", "items"):
        if candidate in cfg and isinstance(cfg[candidate], list):
            return candidate
    return "sources"


def export_to_mizou_bouquet(item):
    """
    Append an Xtream or M3U server directly into /etc/enigma2/mizou_iptv_config.json
    matching MizouIPTVBouquet's exact schema and preserving all existing settings.
    """
    url = build_export_url(item)
    if not url:
        return False, "Empty URL - nothing exported."

    try:
        cfg = {}
        if os.path.exists(MIZOU_BOUQUET_CONFIG):
            with open(MIZOU_BOUQUET_CONFIG, "r", encoding="utf-8") as f:
                cfg = json.load(f)
            if not isinstance(cfg, dict):
                return False, f"Unexpected JSON format in {MIZOU_BOUQUET_CONFIG}"
        else:
            os.makedirs(os.path.dirname(MIZOU_BOUQUET_CONFIG), exist_ok=True)

        list_key = _find_bouquet_list_key(cfg)
        entries = cfg.setdefault(list_key, [])

        for existing in entries:
            if isinstance(existing, dict) and str(existing.get("m3u_url", "")).strip() == url:
                return False, f"Already present in Mizou-IPTV-Bouquet ({list_key}):\n{MIZOU_BOUQUET_CONFIG}"

        existing_ids = {str(e.get("id", "")) for e in entries if isinstance(e, dict)}
        base_id = _sanitize_slug(item.get("name") or item.get("host") or "iptv_server")
        unique_id = base_id
        counter = 2
        while unique_id in existing_ids:
            unique_id = f"{base_id}_{counter}"
            counter += 1

        display_name = str(item.get("name") or item.get("host") or unique_id).strip()
        new_entry = {
            "id": unique_id,
            "name": display_name,
            "mode": "m3u_url",
            "server": "",
            "username": "",
            "password": "",
            "output": "ts",
            "m3u_url": url,
            "last_updated": "",
            "channel_count": 0,
            "selected_categories": [],
        }

        entries.append(new_entry)

        tmp_path = MIZOU_BOUQUET_CONFIG + ".tmp"
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, MIZOU_BOUQUET_CONFIG)

        return True, (
            f"Added '{display_name}' to Mizou-IPTV-Bouquet!\n"
            f"Total sources: {len(entries)}\n"
            f"File: {MIZOU_BOUQUET_CONFIG}\n\n"
            "Open Mizou-IPTV-Bouquet and refresh/update to load channels."
        )
    except Exception as exc:
        return False, f"Export to Mizou-IPTV-Bouquet failed: {exc}"


def export_to_custom_txt(item):
    return append_to_playlists_txt(item, CUSTOM_EXPORT_TXT)


def export_m3u_stub(item):
    """Save a small .m3u reference file inside /etc/enigma2/."""
    name = _sanitize_filename(item.get("name") or item.get("host") or "iptv")
    target = f"/etc/enigma2/mizou_{name}.m3u"
    url = build_export_url(item)
    try:
        with open(target, "w", encoding="utf-8") as f:
            f.write("#EXTM3U\n")
            f.write(f"#EXTINF:-1,{item.get('name', 'IPTV Server')}\n")
            f.write(f"{url}\n")
        return True, f"Saved M3U reference file:\n{target}"
    except Exception as exc:
        return False, f"Export failed: {exc}"
