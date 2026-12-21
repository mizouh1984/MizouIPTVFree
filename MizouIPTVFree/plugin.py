# -*- coding: utf-8 -*-
"""
plugin.py - MizouIPTVFree Enigma2 Plugin (Full HD 1920x1080)
Automatically checks for updates on launch (showing a popup only when a newer
version exists), auto-discovers public open-source IPTV playlists, checks live
status in background threads, and exports directly to MizouIPTVBouquet,
JediMakerXtream, or XStreamity (with local M3U -> Xtream API bridge).
"""
import queue
import threading

from Components.ActionMap import ActionMap
from Components.Label import Label
from Components.MenuList import MenuList
from Components.MultiContent import MultiContentEntryText
from enigma import RT_HALIGN_LEFT, RT_HALIGN_RIGHT, RT_VALIGN_CENTER, eListboxPythonMultiContent, eTimer, gFont
from Plugins.Plugin import PluginDescriptor
from Screens.ChoiceBox import ChoiceBox
from Screens.MessageBox import MessageBox
from Screens.Screen import Screen

from . import __version__
from .checker import check_all
from .discovery import auto_discover_and_save
from .exporter import (
    XSTREAMITY_PLAYLISTS,
    append_to_playlists_txt,
    export_m3u_stub,
    export_to_custom_txt,
    export_to_jedi,
    export_to_mizou_bouquet,
    export_to_xstreamity,
)
from .fetcher import CONFIG_SOURCES_PATH, collect_servers, ensure_sources_file
from .updater import check_for_update, download_and_install_ipk
from .xtream_bridge import get_bridge_get_url, load_m3u_into_bridge, start_bridge_if_needed


class ServerListWidget(MenuList):
    def __init__(self, items=None):
        MenuList.__init__(self, items or [], enableWrapAround=True, content=eListboxPythonMultiContent)
        self.l.setFont(0, gFont("Regular", 26))
        self.l.setFont(1, gFont("Regular", 22))
        self.l.setItemHeight(64)

    def set_items(self, items):
        entries = []
        for item in items:
            online = item.get("online")
            if online is True:
                badge = "ONLINE"
                badge_color = 0x2ECC71
            elif online is False:
                badge = "OFFLINE"
                badge_color = 0xE74C3C
            else:
                badge = "PENDING"
                badge_color = 0xF39C12

            srv_type = str(item.get("type", "?")).upper()
            name = str(item.get("name") or item.get("host") or "Unknown")
            host = str(item.get("host") or "")
            latency = item.get("latency_ms", -1)
            lat_txt = f"{latency} ms" if latency >= 0 else "-"
            exp_txt = str(item.get("exp_date", "-"))

            if srv_type == "XTREAM":
                cons_txt = f"Cons: {item.get('active_cons', '-')}/{item.get('max_cons', '-')}"
            else:
                cons_txt = str(item.get("source", "M3U"))

            res = [
                item,
                MultiContentEntryText(
                    pos=(20, 8), size=(145, 48), font=0,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                    text=badge, color=badge_color, color_sel=badge_color,
                ),
                MultiContentEntryText(
                    pos=(175, 8), size=(115, 48), font=0,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                    text=srv_type, color=0x38BDF8, color_sel=0x7DD3FC,
                ),
                MultiContentEntryText(
                    pos=(300, 6), size=(730, 30), font=0,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                    text=name, color=0xF8FAFC, color_sel=0xFFFFFF,
                ),
                MultiContentEntryText(
                    pos=(300, 36), size=(730, 22), font=1,
                    flags=RT_HALIGN_LEFT | RT_VALIGN_CENTER,
                    text=f"{host}  |  {cons_txt}", color=0x94A3B8, color_sel=0xCBD5E1,
                ),
                MultiContentEntryText(
                    pos=(1050, 8), size=(210, 48), font=1,
                    flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER,
                    text=f"Exp: {exp_txt}", color=0xCBD5E1, color_sel=0xFFFFFF,
                ),
                MultiContentEntryText(
                    pos=(1280, 8), size=(130, 48), font=0,
                    flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER,
                    text=lat_txt, color=0xE2E8F0, color_sel=0xFFFFFF,
                ),
                MultiContentEntryText(
                    pos=(1430, 8), size=(250, 48), font=1,
                    flags=RT_HALIGN_RIGHT | RT_VALIGN_CENTER,
                    text=str(item.get("status", "Waiting")), color=0x94A3B8, color_sel=0xE2E8F0,
                ),
            ]
            entries.append(res)
        self.setList(entries)

    def get_current_server(self):
        cur = self.getCurrent()
        if cur and isinstance(cur, list) and len(cur) > 0:
            return cur[0]
        return None


class MizouIPTVFreeScreen(Screen):
    skin = """
    <screen name="MizouIPTVFreeScreen" position="0,0" size="1920,1080" title="MizouIPTVFree" flags="wfNoBorder" backgroundColor="#0B1120">
        <!-- Header Bar -->
        <eLabel position="0,0" size="1920,100" backgroundColor="#111C33" zPosition="-1" />
        <eLabel position="0,100" size="1920,3" backgroundColor="#0EA5E9" zPosition="0" />
        <widget name="title_label" position="60,20" size="980,60" font="Regular;40" foregroundColor="#F8FAFC" backgroundColor="#111C33" valign="center" transparent="1" />
        <widget name="filter_label" position="1200,26" size="660,48" font="Regular;28" foregroundColor="#38BDF8" backgroundColor="#111C33" halign="right" valign="center" transparent="1" />

        <!-- Status Strip -->
        <widget name="status_label" position="60,122" size="1800,44" font="Regular;26" foregroundColor="#CBD5E1" backgroundColor="#0B1120" valign="center" transparent="1" />

        <!-- Table Header -->
        <eLabel position="60,178" size="1800,48" backgroundColor="#1E293B" zPosition="-1" />
        <eLabel text="STATUS" position="80,182" size="145,40" font="Regular;22" foregroundColor="#94A3B8" valign="center" transparent="1" />
        <eLabel text="TYPE" position="235,182" size="115,40" font="Regular;22" foregroundColor="#94A3B8" valign="center" transparent="1" />
        <eLabel text="SERVER / PLAYLIST" position="360,182" size="730,40" font="Regular;22" foregroundColor="#94A3B8" valign="center" transparent="1" />
        <eLabel text="EXPIRY" position="1110,182" size="210,40" font="Regular;22" foregroundColor="#94A3B8" halign="right" valign="center" transparent="1" />
        <eLabel text="PING" position="1340,182" size="130,40" font="Regular;22" foregroundColor="#94A3B8" halign="right" valign="center" transparent="1" />
        <eLabel text="DETAILS" position="1490,182" size="250,40" font="Regular;22" foregroundColor="#94A3B8" halign="right" valign="center" transparent="1" />

        <!-- Server List -->
        <widget name="server_list" position="60,232" size="1800,720" backgroundColor="#0F172A" backgroundColorSelected="#1D4ED8" scrollbarMode="showOnDemand" enableWrapAround="1" />

        <!-- Bottom Color & Utility Buttons -->
        <eLabel position="0,980" size="1920,100" backgroundColor="#111C33" zPosition="-1" />
        <eLabel position="0,977" size="1920,3" backgroundColor="#1E293B" zPosition="0" />

        <eLabel position="60,1012" size="26,32" backgroundColor="#EF4444" />
        <eLabel text="Close" position="96,1006" size="150,44" font="Regular;26" foregroundColor="#F8FAFC" valign="center" transparent="1" />

        <eLabel position="270,1012" size="26,32" backgroundColor="#22C55E" />
        <eLabel text="Export (OK)" position="306,1006" size="220,44" font="Regular;26" foregroundColor="#F8FAFC" valign="center" transparent="1" />

        <eLabel position="555,1012" size="26,32" backgroundColor="#EAB308" />
        <eLabel text="Search &amp; Check" position="591,1006" size="270,44" font="Regular;26" foregroundColor="#F8FAFC" valign="center" transparent="1" />

        <eLabel position="890,1012" size="26,32" backgroundColor="#3B82F6" />
        <eLabel text="Filter" position="926,1006" size="140,44" font="Regular;26" foregroundColor="#F8FAFC" valign="center" transparent="1" />

        <eLabel position="1120,1008" size="110,40" text="INFO/0" font="Regular;20" foregroundColor="#0B1120" backgroundColor="#38BDF8" halign="center" valign="center" />
        <eLabel text="Auto-Update" position="1244,1006" size="240,44" font="Regular;26" foregroundColor="#38BDF8" valign="center" transparent="1" />

        <eLabel position="1520,1008" size="100,40" text="MENU" font="Regular;20" foregroundColor="#F8FAFC" backgroundColor="#334155" halign="center" valign="center" />
        <eLabel text="Options" position="1634,1006" size="220,44" font="Regular;26" foregroundColor="#CBD5E1" valign="center" transparent="1" />
    </screen>
    """

    FILTERS = [
        ("all", "Filter: All"),
        ("online", "Filter: Online Only"),
        ("xtream", "Filter: Xtream Only"),
        ("m3u", "Filter: M3U Only"),
    ]

    def __init__(self, session):
        Screen.__init__(self, session)
        ensure_sources_file(CONFIG_SOURCES_PATH)

        self.all_servers = []
        self.filtered_servers = []
        self.filter_idx = 0
        self.is_running = False
        self.ota_popup_shown = False
        self.cancel_event = threading.Event()
        self.ui_queue = queue.Queue()

        self["title_label"] = Label(f"MizouIPTVFree  v{__version__}")
        self["filter_label"] = Label(self.FILTERS[0][1])
        self["status_label"] = Label("Initializing...")
        self["server_list"] = ServerListWidget([])

        self["actions"] = ActionMap(
            ["OkCancelActions", "ColorActions", "MenuActions", "InfoActions", "NumberActions"],
            {
                "cancel": self.exit_plugin,
                "red": self.exit_plugin,
                "ok": self.prompt_export,
                "green": self.prompt_export,
                "yellow": lambda: self.start_refresh(auto_discover=True),
                "blue": self.cycle_filter,
                "menu": self.open_menu,
                "info": lambda: self.start_ota_check(silent=False),
                "0": lambda: self.start_ota_check(silent=False),
            },
            -1,
        )

        self.poll_timer = eTimer()
        try:
            self.poll_timer.callback.append(self._process_ui_queue)
        except AttributeError:
            self.poll_timer_conn = self.poll_timer.timeout.connect(self._process_ui_queue)

        self.onFirstExecBegin.append(self._on_first_open)

    def _on_first_open(self):
        # 1. Start silent automatic update check immediately on open
        self.start_ota_check(silent=True)
        # 2. Start source discovery and health check
        self.start_refresh(auto_discover=True)

    def _ensure_timer(self):
        if not self.poll_timer.isActive():
            self.poll_timer.start(250, False)

    def _process_ui_queue(self):
        updated = False
        while True:
            try:
                msg = self.ui_queue.get_nowait()
            except queue.Empty:
                break

            kind = msg[0]
            if kind == "status":
                self["status_label"].setText(msg[1])
            elif kind == "list":
                self.all_servers = msg[1]
                updated = True
            elif kind == "done":
                self.all_servers = msg[1]
                self.is_running = False
                online_count = sum(1 for x in self.all_servers if x.get("online"))
                self["status_label"].setText(
                    f"Done: {online_count} online / {len(self.all_servers)} total. Press OK/Green to export."
                )
                updated = True
            elif kind == "msg":
                text, is_ok = msg[1], msg[2]
                mtype = MessageBox.TYPE_INFO if is_ok else MessageBox.TYPE_WARNING
                self.session.open(MessageBox, text, mtype, timeout=8)
            elif kind == "ota_result":
                res, silent = msg[1], msg[2]
                self._handle_ota_result(res, silent=silent)
            elif kind == "ota_done":
                ok, text = msg[1], msg[2]
                mtype = MessageBox.TYPE_INFO if ok else MessageBox.TYPE_ERROR
                self.session.open(MessageBox, text, mtype, timeout=10)

        if updated:
            self._apply_filter()

    def _apply_filter(self):
        mode = self.FILTERS[self.filter_idx][0]
        if mode == "online":
            self.filtered_servers = [s for s in self.all_servers if s.get("online")]
        elif mode == "xtream":
            self.filtered_servers = [s for s in self.all_servers if s.get("type") == "xtream"]
        elif mode == "m3u":
            self.filtered_servers = [s for s in self.all_servers if s.get("type") == "m3u"]
        else:
            self.filtered_servers = list(self.all_servers)

        self["filter_label"].setText(f"{self.FILTERS[self.filter_idx][1]} ({len(self.filtered_servers)})")
        self["server_list"].set_items(self.filtered_servers)

    def cycle_filter(self):
        self.filter_idx = (self.filter_idx + 1) % len(self.FILTERS)
        self._apply_filter()

    def start_refresh(self, auto_discover=True):
        if self.is_running:
            self.session.open(MessageBox, "Search/check is already running. Please wait.", MessageBox.TYPE_INFO, timeout=3)
            return

        self.cancel_event.clear()
        self.is_running = True
        self["status_label"].setText("Starting auto-discovery..." if auto_discover else "Loading sources...")
        self._ensure_timer()

        worker = threading.Thread(target=self._worker_pipeline, args=(auto_discover,), daemon=True)
        worker.start()

    def _worker_pipeline(self, auto_discover):
        try:
            if auto_discover and not self.cancel_event.is_set():
                def on_disc(txt):
                    self.ui_queue.put(("status", txt))

                added, total_src = auto_discover_and_save(
                    CONFIG_SOURCES_PATH,
                    use_github=True,
                    on_status=on_disc,
                )
                self.ui_queue.put(("status", f"Sources ready: {total_src} total (+{added} newly discovered). Collecting..."))

            servers = collect_servers(CONFIG_SOURCES_PATH, cancel_event=self.cancel_event)
            if not servers:
                self.ui_queue.put(("done", []))
                self.ui_queue.put(("status", f"No servers found. Check internet or edit {CONFIG_SOURCES_PATH}."))
                return

            self.ui_queue.put(("list", servers))
            self.ui_queue.put(("status", f"Found {len(servers)} playlists/servers. Checking live status..."))

            def on_progress(_item, done, total):
                self.ui_queue.put(("status", f"Checking servers... ({done}/{total})"))

            checked = check_all(
                servers,
                max_workers=6,
                timeout=8,
                cancel_event=self.cancel_event,
                on_progress=on_progress,
            )
            self.ui_queue.put(("done", checked))
        except Exception as exc:
            self.ui_queue.put(("done", []))
            self.ui_queue.put(("status", f"Error: {exc}"))

    def prompt_export(self):
        srv = self["server_list"].get_current_server()
        if not srv:
            self.session.open(MessageBox, "No server selected.", MessageBox.TYPE_INFO, timeout=3)
            return

        choices = [
            ("Send to MizouIPTVBouquet (Recommended)", "mizou_bouquet"),
            ("Inject to XStreamity via Local Bridge (M3U -> Xtream)", "xstreamity_bridge"),
            ("Send to XStreamity (Direct Xtream only)", "xstreamity"),
            ("Send to JediMakerXtream (playlists.txt)", "jedi"),
            ("Append to Custom TXT (/etc/enigma2/mizou_iptv_export.txt)", "custom_txt"),
            ("Save as M3U File (/etc/enigma2/mizou_*.m3u)", "m3u_file"),
        ]
        title = f"Export: {srv.get('name', 'Server')}"
        self.session.openWithCallback(
            lambda sel: self._handle_export(srv, sel),
            ChoiceBox,
            title=title,
            list=choices,
        )

    def _handle_export(self, srv, selection):
        if not selection:
            return
        target = selection[1]
        if target == "mizou_bouquet":
            ok, msg = export_to_mizou_bouquet(srv)
        elif target == "xstreamity_bridge":
            self["status_label"].setText("Starting local M3U -> Xtream bridge for XStreamity...")
            self._ensure_timer()
            threading.Thread(target=self._worker_bridge_inject, args=(srv,), daemon=True).start()
            return
        elif target == "xstreamity":
            ok, msg = export_to_xstreamity(srv)
        elif target == "jedi":
            ok, msg = export_to_jedi(srv)
        elif target == "custom_txt":
            ok, msg = export_to_custom_txt(srv)
        elif target == "m3u_file":
            ok, msg = export_m3u_stub(srv)
        else:
            return

        msg_type = MessageBox.TYPE_INFO if ok else MessageBox.TYPE_WARNING
        self.session.open(MessageBox, msg, msg_type, timeout=7)

    def _worker_bridge_inject(self, srv):
        try:
            url = srv.get("url", "").strip()
            name = srv.get("name", "Mizou M3U")
            if srv.get("type") == "xtream":
                ok, msg = export_to_xstreamity(srv)
                self.ui_queue.put(("msg", msg, ok))
                return

            if not start_bridge_if_needed():
                self.ui_queue.put(("msg", "Failed to start local Xtream bridge on port 8095.", False))
                return

            user_key, ch_count, cat_count, total_bridge = load_m3u_into_bridge(url, name=name)
            bridge_url = get_bridge_get_url(user_key)
            fake_item = {"type": "m3u", "url": bridge_url}
            ok, msg = append_to_playlists_txt(fake_item, XSTREAMITY_PLAYLISTS)
            summary = (
                f"Local Xtream Bridge Active ({total_bridge} server(s) loaded)!\n"
                f"Server: {name} ({user_key})\n"
                f"Channels: {ch_count} in {cat_count} categories\n"
                f"XStreamity status: {msg}\n\n"
                "Open XStreamity now (previous servers are kept!)."
            )
            self.ui_queue.put(("status", f"Bridge active: {total_bridge} server(s) | +{name} ({ch_count} ch)."))
            self.ui_queue.put(("msg", summary, True))
        except Exception as exc:
            self.ui_queue.put(("msg", f"Bridge inject failed: {exc}", False))

    def start_ota_check(self, silent=False):
        if not silent:
            self["status_label"].setText("Checking GitHub for MizouIPTVFree updates...")
        self._ensure_timer()
        threading.Thread(target=self._worker_ota_check, args=(silent,), daemon=True).start()

    def _worker_ota_check(self, silent):
        res = check_for_update()
        self.ui_queue.put(("ota_result", res, silent))

    def _handle_ota_result(self, res, silent=False):
        if res.get("error"):
            if not silent:
                self["status_label"].setText(f"Update check: {res['error']}")
                self.session.open(
                    MessageBox,
                    f"Could not check updates:\n{res['error']}\n\nCurrent version: v{res['current']}",
                    MessageBox.TYPE_WARNING,
                    timeout=6,
                )
            return

        if not res.get("available"):
            if not silent:
                self["status_label"].setText(f"MizouIPTVFree v{res['current']} is up to date.")
                self.session.open(
                    MessageBox,
                    f"You already have the latest version: v{res['current']}",
                    MessageBox.TYPE_INFO,
                    timeout=5,
                )
            return

        if silent and self.ota_popup_shown:
            return
        self.ota_popup_shown = True

        notes = res.get("notes") or ""
        prompt = (
            f"New version available: v{res['latest']} (current: v{res['current']})\n\n"
            f"{notes}\n\nDownload and install now?"
        )
        self.session.openWithCallback(
            lambda confirmed: self._confirm_ota_install(confirmed, res["ipk_url"], res["latest"]),
            MessageBox,
            prompt,
            MessageBox.TYPE_YESNO,
        )

    def _confirm_ota_install(self, confirmed, ipk_url, target_ver):
        if not confirmed:
            return
        self["status_label"].setText(f"Downloading and installing v{target_ver}...")
        self._ensure_timer()
        threading.Thread(target=self._worker_ota_install, args=(ipk_url, target_ver), daemon=True).start()

    def _worker_ota_install(self, ipk_url, target_ver):
        ok, msg = download_and_install_ipk(ipk_url, expected_version=target_ver)
        self.ui_queue.put(("ota_done", ok, msg))

    def open_menu(self):
        choices = [
            ("Auto-Discover Public Sources + Check", "discover"),
            ("Re-check Saved Sources Only", "recheck"),
            ("Check for Updates (GitHub OTA)", "ota"),
            ("Sources File Info", "info"),
        ]
        self.session.openWithCallback(self._handle_menu, ChoiceBox, title="MizouIPTVFree Options", list=choices)

    def _handle_menu(self, selection):
        if not selection:
            return
        action = selection[1]
        if action == "discover":
            self.start_refresh(auto_discover=True)
        elif action == "recheck":
            self.start_refresh(auto_discover=False)
        elif action == "ota":
            self.start_ota_check(silent=False)
        elif action == "info":
            text = (
                f"Sources config file:\n{CONFIG_SOURCES_PATH}\n\n"
                "Auto-discovery fetches open-source public playlists from:\n"
                "- IPTV-Org (countries, Arabic, categories)\n"
                "- Public GitHub repositories (*.m3u / *.m3u8)\n\n"
                "Updates are checked automatically on launch.\n"
                "Press INFO or 0 anytime to re-check manually."
            )
            self.session.open(MessageBox, text, MessageBox.TYPE_INFO)

    def exit_plugin(self):
        self.cancel_event.set()
        self.poll_timer.stop()
        self.close()


def main(session, **kwargs):
    session.open(MizouIPTVFreeScreen)


def Plugins(**kwargs):
    return [
        PluginDescriptor(
            name="MizouIPTVFree",
            description="Auto-discover, check, update, and export Xtream & M3U playlists",
            icon="plugin.png",
            where=[
                PluginDescriptor.WHERE_PLUGINMENU,
                PluginDescriptor.WHERE_EXTENSIONSMENU,
            ],
            fnc=main,
        )
    ]
