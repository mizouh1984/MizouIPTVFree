# MizouIPTVFree

![MizouIPTVFree Banner](plugin_banner.png)

**MizouIPTVFree** is a pure-Python Enigma2 plugin (Python 3 stdlib only, no `gcc` or `curl` required) that automatically discovers public open-source IPTV playlists (`IPTV-Org` & public GitHub `.m3u`/`.m3u8` repositories), checks their live status in parallel, updates itself via GitHub Releases (OTA), and exports selected servers to:

- **MizouIPTVBouquet** (writes directly into `/etc/enigma2/mizou_iptv_config.json`)
- **XStreamity** (direct Xtream Codes accounts, or M3U via the built-in local `127.0.0.1:8095` Xtream API bridge)
- **JediMakerXtream** (`/etc/enigma2/jediplaylists/playlists.txt`)
- **Custom TXT / M3U** files under `/etc/enigma2/`

## Quick Install (SSH / Telnet)

```sh
wget -qO- https://raw.githubusercontent.com/mizouh1984/MizouIPTVFree/main/install.sh | sh
```

## Remote Controls (Full HD 1920x1080)

| Button | Action |
| :--- | :--- |
| **OK / Green** | Export selected server (MizouIPTVBouquet, XStreamity Bridge, JediMakerXtream, TXT/M3U) |
| **Yellow** | Auto-discover public sources & re-check all |
| **Blue** | Cycle filter (`All` / `Online Only` / `Xtream Only` / `M3U Only`) |
| **INFO / 0** | Check GitHub for updates (OTA Auto-Update) |
| **MENU** | Additional options & sources file info |
| **Red / Exit** | Close plugin |

## Repository Structure

```text
MizouIPTVFree/
├── __init__.py
├── plugin.py          # Full HD 1920x1080 UI
├── discovery.py       # Auto-discovery (IPTV-Org & GitHub M3U)
├── fetcher.py         # Source parser & deduplicator
├── checker.py         # Multi-threaded live checker
├── exporter.py        # Direct MizouIPTVBouquet, XStreamity & Jedi export
├── xtream_bridge.py   # Optional local M3U -> Xtream API bridge (port 8095)
├── updater.py         # GitHub Releases OTA updater
├── sources.json       # Default configurable sources
└── plugin.png         # Plugin menu icon (220x124)
```

## Build `.ipk`

```sh
./build_ipk.sh 1.5.0
```
