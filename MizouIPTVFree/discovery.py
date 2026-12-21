# -*- coding: utf-8 -*-
"""
discovery.py - Automatically discover public, open-source IPTV M3U playlists
from IPTV-Org indexes and public GitHub repositories using pure Python stdlib.
Does NOT scrape pirated/leaked credential forums or unauthorized Xtream accounts.
"""
import json
import os
import ssl
import urllib.parse
import urllib.request

from .fetcher import CONFIG_SOURCES_PATH, ensure_sources_file

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Enigma2; MizouIPTVFree/1.4)",
    "Accept": "application/vnd.github+json, application/json, */*",
}


def _ssl_context():
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def _get_json(url, timeout=12):
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
        return json.loads(resp.read().decode("utf-8", errors="ignore"))


def discover_iptv_org_feeds(max_categories=8):
    """Discover official open-source IPTV-Org country, language, and category playlists."""
    discovered = []

    # Curated core public regional & language lists (always valid structure)
    core_feeds = [
        ("IPTV-Org Algeria", "https://iptv-org.github.io/iptv/countries/dz.m3u"),
        ("IPTV-Org Arabic", "https://iptv-org.github.io/iptv/languages/ara.m3u"),
        ("IPTV-Org France", "https://iptv-org.github.io/iptv/countries/fr.m3u"),
        ("IPTV-Org Morocco", "https://iptv-org.github.io/iptv/countries/ma.m3u"),
        ("IPTV-Org Tunisia", "https://iptv-org.github.io/iptv/countries/tn.m3u"),
        ("IPTV-Org Egypt", "https://iptv-org.github.io/iptv/countries/eg.m3u"),
        ("IPTV-Org Saudi Arabia", "https://iptv-org.github.io/iptv/countries/sa.m3u"),
        ("IPTV-Org Global Index", "https://iptv-org.github.io/iptv/index.m3u"),
    ]
    for name, url in core_feeds:
        discovered.append({"name": name, "type": "m3u_url", "url": url, "enabled": True})

    # Dynamically pull live category playlists from IPTV-Org public API
    try:
        cats = _get_json("https://iptv-org.github.io/api/categories.json", timeout=10)
        if isinstance(cats, list):
            preferred = {"sports", "movies", "news", "documentary", "kids", "music", "entertainment", "science"}
            added = 0
            for cat in cats:
                cat_id = str(cat.get("id", "")).strip().lower()
                cat_name = str(cat.get("name", cat_id)).strip()
                if not cat_id or cat_id not in preferred:
                    continue
                discovered.append({
                    "name": f"IPTV-Org {cat_name}",
                    "type": "m3u_url",
                    "url": f"https://iptv-org.github.io/iptv/categories/{cat_id}.m3u",
                    "enabled": True,
                })
                added += 1
                if added >= max_categories:
                    break
    except Exception:
        pass

    return discovered


def discover_github_m3u_repos(query="free iptv m3u playlist", max_repos=6, max_files_per_repo=2):
    """Search public GitHub repositories for open M3U/M3U8 playlist files."""
    discovered = []
    q = urllib.parse.quote(query)
    search_url = f"https://api.github.com/search/repositories?q={q}&sort=updated&order=desc&per_page={max_repos}"

    try:
        data = _get_json(search_url, timeout=12)
    except Exception:
        return discovered

    for repo in data.get("items", [])[:max_repos]:
        full_name = repo.get("full_name", "")
        branch = repo.get("default_branch", "main")
        if not full_name:
            continue

        # Avoid duplicating iptv-org/iptv (handled in discover_iptv_org_feeds)
        if full_name.lower() == "iptv-org/iptv":
            continue

        contents_url = f"https://api.github.com/repos/{full_name}/contents"
        try:
            entries = _get_json(contents_url, timeout=10)
        except Exception:
            continue

        if not isinstance(entries, list):
            continue

        found_in_repo = 0
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            fname = str(entry.get("name", ""))
            ftype = entry.get("type", "")
            dl_url = entry.get("download_url") or ""
            if ftype == "file" and fname.lower().endswith((".m3u", ".m3u8")) and dl_url:
                discovered.append({
                    "name": f"GH: {full_name} / {fname}",
                    "type": "m3u_url",
                    "url": dl_url,
                    "enabled": True,
                })
                found_in_repo += 1
                if found_in_repo >= max_files_per_repo:
                    break

    return discovered


def auto_discover_and_save(sources_path=CONFIG_SOURCES_PATH, use_github=True, on_status=None):
    """
    Discover public IPTV sources, merge them into sources.json without duplicates,
    and return (added_count, total_count).
    """
    ensure_sources_file(sources_path)

    existing_sources = []
    try:
        with open(sources_path, "r", encoding="utf-8") as f:
            existing_sources = json.load(f).get("sources", [])
    except Exception:
        existing_sources = []

    seen_urls = {str(s.get("url", "")).strip() for s in existing_sources if s.get("url")}
    new_items = []

    if on_status:
        on_status("Auto-discovering IPTV-Org public feeds...")
    new_items.extend(discover_iptv_org_feeds())

    if use_github:
        if on_status:
            on_status("Searching public GitHub repositories for M3U playlists...")
        new_items.extend(discover_github_m3u_repos(query="free iptv m3u playlist", max_repos=6))

    added = 0
    for item in new_items:
        url = str(item.get("url", "")).strip()
        if url and url not in seen_urls:
            seen_urls.add(url)
            existing_sources.append(item)
            added += 1

    try:
        os.makedirs(os.path.dirname(sources_path), exist_ok=True)
        with open(sources_path, "w", encoding="utf-8") as f:
            json.dump({"sources": existing_sources}, f, indent=2, ensure_ascii=False)
    except Exception:
        pass

    return added, len(existing_sources)
