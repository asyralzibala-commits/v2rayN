import datetime
import os
import subprocess
import sys
import threading
import time
import urllib.request
from tkinter import filedialog, messagebox, Menu

import customtkinter as ctk
from PIL import Image

try:
    import pystray
except ImportError:
    pystray = None

from core.admin import elevate, is_admin
from core.i18n import get_language, set_language, tr
from core.paths import get_base_dir, get_data_dir
from core.ping import ping_servers, tcp_ping
from core.subscription import (
    fetch_subscription,
    get_combined_servers,
    load_servers,
    save_servers,
)
from core.updater import AutoUpdater, CURRENT_VERSION
from core.vpn import VPNManager

# Brand palette matching Anita VPN v2.6.0
BG_DARK = "#111318"
SURFACE_COLOR = "#1a1d24"
SURFACE_ELEVATED = "#222630"
ACCENT_YELLOW = "#D4A30A"
ACCENT_YELLOW_HOVER = "#E8B614"
ACCENT_GREEN = "#2ecc71"
ACCENT_RED = "#e74c3c"
TEXT_MUTED = "#8e95a5"
TEXT_DARK = "#000000"

CHECK_ENDPOINTS = [
    "http://cp.cloudflare.com/generate_204",
    "http://www.google.com/generate_204",
    "https://api.ipify.org?format=json",
]

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


class AnitaVPNApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.data = load_servers()
        self.settings = self.data.get("settings", {})
        set_language(self.settings.get("language", "fa"))

        self.vpn = VPNManager()
        self.updater = AutoUpdater(on_status_callback=self.on_updater_status)

        self.is_connected = False
        self.is_connecting = False
        self._abort_connecting = False
        self.low_speed_mode = False
        self.active_connected_server = None
        self.ping_results = {}
        self.pending_app_update = None
        self.tray_icon = None

        self.title(tr("app_title", version=CURRENT_VERSION))
        self.geometry("460x720")
        self.minsize(430, 660)
        self.configure(fg_color=BG_DARK)

        # Window icon
        ico_path = os.path.join(get_base_dir(), "assets", "app.ico")
        if os.path.exists(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

        self.logo_ctk = self._load_logo((96, 96))

        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.setup_ui()
        self.setup_tray()

        # Background tasks
        if self.settings.get("auto_update_components", True):
            self.updater.start_background_sync(interval_hours=6)
        self.start_periodic_sub_sync()
        threading.Thread(target=self._bg_check_app_update, daemon=True).start()

    def _load_logo(self, size=(96, 96)):
        for name in ("logo.png", "anita_icon.png"):
            p = os.path.join(get_base_dir(), "assets", name)
            if os.path.exists(p):
                try:
                    img = Image.open(p)
                    return ctk.CTkImage(light_image=img, dark_image=img, size=size)
                except Exception:
                    pass
        return None

    def _is_rtl(self):
        return get_language() == "fa"

    def _anchor(self):
        return "e" if self._is_rtl() else "w"

    def _justify(self):
        return "right" if self._is_rtl() else "left"

    def attach_context_menu(self, widget):
        """Attaches right-click Cut/Copy/Paste/Select All context menu to an entry widget."""
        menu = Menu(self, tearoff=0, bg=SURFACE_ELEVATED, fg="white", activebackground=ACCENT_YELLOW, activeforeground=TEXT_DARK)
        menu.add_command(label=tr("menu_cut"), command=lambda: widget.event_generate("<<Cut>>"))
        menu.add_command(label=tr("menu_copy"), command=lambda: widget.event_generate("<<Copy>>"))
        menu.add_command(label=tr("menu_paste"), command=lambda: self._do_paste(widget))
        menu.add_separator()
        menu.add_command(label=tr("menu_select_all"), command=lambda: self._select_all(widget))

        def show_menu(event):
            try:
                menu.tk_popup(event.x_root, event.y_root)
            finally:
                menu.grab_release()

        widget.bind("<Button-3>", show_menu)

    def _do_paste(self, widget):
        try:
            text = self.clipboard_get()
            if text:
                widget.insert("insert", text)
        except Exception:
            pass

    def _select_all(self, widget):
        try:
            widget.select_range(0, "end")
            widget.icursor("end")
        except Exception:
            pass

    def setup_ui(self):
        for child in self.winfo_children():
            child.destroy()

        self.title(tr("app_title", version=CURRENT_VERSION))

        # Header Bar
        header = ctk.CTkFrame(self, fg_color=SURFACE_COLOR, corner_radius=0, height=56)
        header.pack(fill="x")
        header.pack_propagate(False)

        brand_frame = ctk.CTkFrame(header, fg_color="transparent")
        brand_frame.pack(side="left", padx=12, pady=8)

        ctk.CTkLabel(
            brand_frame,
            text="ANITA VPN",
            font=ctk.CTkFont(size=15, weight="bold"),
            text_color="white",
        ).pack(side="left", padx=(0, 6))

        ctk.CTkLabel(
            brand_frame,
            text=CURRENT_VERSION,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=ACCENT_YELLOW,
            text_color=TEXT_DARK,
            corner_radius=6,
            padx=6,
            pady=2,
        ).pack(side="left")

        right_header = ctk.CTkFrame(header, fg_color="transparent")
        right_header.pack(side="right", padx=10, pady=8)

        self.update_pill_btn = ctk.CTkButton(
            right_header,
            text=tr("update_pill"),
            width=74,
            height=26,
            font=ctk.CTkFont(size=11, weight="bold"),
            fg_color=ACCENT_GREEN,
            hover_color="#27ae60",
            text_color=TEXT_DARK,
            corner_radius=12,
            command=self.on_header_update_clicked,
        )
        if self.pending_app_update and self.pending_app_update.get("update_available"):
            self.update_pill_btn.pack(side="left", padx=(0, 6))

        self.lang_var = ctk.StringVar(value="فارسی" if get_language() == "fa" else "English")
        self.lang_dropdown = ctk.CTkOptionMenu(
            right_header,
            values=["English", "فارسی"],
            variable=self.lang_var,
            width=82,
            height=26,
            fg_color=SURFACE_ELEVATED,
            button_color=SURFACE_ELEVATED,
            button_hover_color="#2e3340",
            command=self.on_language_selected,
        )
        self.lang_dropdown.pack(side="left", padx=(0, 8))

        self.adv_var = ctk.BooleanVar(value=bool(self.settings.get("advanced_mode", False)))
        ctk.CTkSwitch(
            right_header,
            text=tr("adv_switch"),
            variable=self.adv_var,
            progress_color=ACCENT_YELLOW,
            font=ctk.CTkFont(size=11, weight="bold"),
            command=self.on_toggle_advanced,
        ).pack(side="left")

        # Main container
        self.content = ctk.CTkFrame(self, fg_color="transparent")
        self.content.pack(fill="both", expand=True, padx=14, pady=12)

        if self.adv_var.get():
            self.setup_advanced_view()
        else:
            self.setup_simple_view()

    def on_language_selected(self, choice):
        lang_code = "fa" if choice == "فارسی" else "en"
        set_language(lang_code)
        self.settings["language"] = lang_code
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"language": lang_code})
        self.setup_ui()

    def on_toggle_advanced(self):
        adv = self.adv_var.get()
        self.settings["advanced_mode"] = adv
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"advanced_mode": adv})
        if adv:
            self.geometry("680x760")
        else:
            self.geometry("460x720")
        self.setup_ui()

    # ------------------------------------------------------------------
    # Simple View
    # ------------------------------------------------------------------
    def setup_simple_view(self):
        # Logo & Status
        hero = ctk.CTkFrame(self.content, fg_color="transparent")
        hero.pack(fill="x", pady=(6, 12))

        if self.logo_ctk:
            ctk.CTkLabel(hero, text="", image=self.logo_ctk).pack(pady=(0, 8))

        status_key = "status_connected" if self.is_connected else ("status_connecting" if self.is_connecting else "status_disconnected")
        status_color = ACCENT_GREEN if self.is_connected else (ACCENT_YELLOW if self.is_connecting else "white")
        status_text = tr(status_key)
        if self.is_connected and self.low_speed_mode:
            status_text = f"{status_text} • {tr('status_low_speed_badge')}"

        self.status_label = ctk.CTkLabel(
            hero,
            text=status_text,
            font=ctk.CTkFont(size=24, weight="bold"),
            text_color=status_color,
        )
        self.status_label.pack()

        self.status_sublabel = ctk.CTkLabel(
            hero,
            text=tr("status_sub_ready"),
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
        )
        self.status_sublabel.pack(pady=(2, 12))

        # Big Yellow Connect Button
        btn_text = tr("btn_disconnect") if self.is_connected else (tr("btn_cancel") if self.is_connecting else tr("btn_connect"))
        btn_fg = ACCENT_RED if self.is_connected else (SURFACE_ELEVATED if self.is_connecting else ACCENT_YELLOW)
        btn_txt_color = "white" if (self.is_connected or self.is_connecting) else TEXT_DARK
        btn_hover = "#c0392b" if self.is_connected else ("#2f3542" if self.is_connecting else ACCENT_YELLOW_HOVER)

        self.connect_btn = ctk.CTkButton(
            hero,
            text=btn_text,
            height=54,
            font=ctk.CTkFont(size=17, weight="bold"),
            fg_color=btn_fg,
            hover_color=btn_hover,
            text_color=btn_txt_color,
            corner_radius=12,
            command=self.toggle_connection,
        )
        self.connect_btn.pack(fill="x", padx=8, pady=(4, 4))

        # Mode Card
        tunnel_mode = self.settings.get("tunnel_mode", "tun")
        mode_card = ctk.CTkFrame(self.content, fg_color=SURFACE_COLOR, corner_radius=10)
        mode_card.pack(fill="x", pady=8)

        mode_title = tr("mode_card_title") if tunnel_mode == "tun" else tr("mode_card_title_proxy")
        mode_badge = tr("mode_card_badge") if tunnel_mode == "tun" else tr("mode_card_badge_proxy")

        ctk.CTkLabel(
            mode_card,
            text=mode_title,
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color="white",
            anchor=self._anchor(),
        ).pack(side="left", padx=12, pady=10)

        ctk.CTkLabel(
            mode_card,
            text=mode_badge,
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=ACCENT_GREEN if tunnel_mode == "tun" else ACCENT_YELLOW,
        ).pack(side="right", padx=12, pady=10)

        # Subscription Source Card
        sub_card = ctk.CTkFrame(self.content, fg_color=SURFACE_COLOR, corner_radius=10)
        sub_card.pack(fill="x", pady=8)

        sub_head = ctk.CTkFrame(sub_card, fg_color="transparent")
        sub_head.pack(fill="x", padx=12, pady=(10, 4))

        self.sub_head_lbl = ctk.CTkLabel(
            sub_head,
            text=tr("sub_source_title"),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_MUTED,
        )
        self.sub_head_lbl.pack(side="left")

        subs = self.data.get("subscriptions", [])
        total_nodes = len(get_combined_servers(subs, "all"))
        self.sub_badge_lbl = ctk.CTkLabel(
            sub_head,
            text=tr("all_subs_count", count=len(subs), total=total_nodes),
            font=ctk.CTkFont(size=11),
            text_color=ACCENT_YELLOW,
        )
        self.sub_badge_lbl.pack(side="right")

        sub_options = [tr("all_subs_option")] + [s.get("name", "Sub") for s in subs]
        cur_sub_id = self.data.get("active_sub_id", "all")
        cur_sub_label = tr("all_subs_option")
        for s in subs:
            if s.get("id") == cur_sub_id:
                cur_sub_label = s.get("name", "Sub")
                break

        self.sub_var = ctk.StringVar(value=cur_sub_label)
        self.sub_dropdown = ctk.CTkOptionMenu(
            sub_card,
            values=sub_options,
            variable=self.sub_var,
            height=34,
            fg_color=SURFACE_ELEVATED,
            button_color=ACCENT_YELLOW,
            button_hover_color=ACCENT_YELLOW_HOVER,
            command=self.on_sub_dropdown_changed,
        )
        self.sub_dropdown.pack(fill="x", padx=12, pady=(2, 12))

        # Active Node Card
        node_card = ctk.CTkFrame(self.content, fg_color=SURFACE_COLOR, corner_radius=10)
        node_card.pack(fill="x", pady=8)

        node_head = ctk.CTkFrame(node_card, fg_color="transparent")
        node_head.pack(fill="x", padx=12, pady=(10, 4))

        ctk.CTkLabel(
            node_head,
            text=tr("active_node_title"),
            font=ctk.CTkFont(size=12, weight="bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left")

        self.ping_lbl = ctk.CTkLabel(
            node_head,
            text=tr("latency_none"),
            font=ctk.CTkFont(size=11, weight="bold"),
            text_color=ACCENT_YELLOW,
        )
        self.ping_lbl.pack(side="right")

        servers = self.data.get("servers", [])
        server_options = [tr("auto_best_server")] + [
            s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
            for s in servers
        ]
        self.server_var = ctk.StringVar(value=server_options[0])

        node_row = ctk.CTkFrame(node_card, fg_color="transparent")
        node_row.pack(fill="x", padx=12, pady=(2, 12))

        self.server_dropdown = ctk.CTkOptionMenu(
            node_row,
            values=server_options,
            variable=self.server_var,
            height=34,
            fg_color=SURFACE_ELEVATED,
            button_color=ACCENT_YELLOW,
            button_hover_color=ACCENT_YELLOW_HOVER,
            command=self.on_server_dropdown_changed,
        )
        self.server_dropdown.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.quick_ping_btn = ctk.CTkButton(
            node_row,
            text=tr("btn_ping"),
            width=84,
            height=34,
            fg_color=SURFACE_ELEVATED,
            hover_color="#2e3340",
            command=self.run_ping_test,
        )
        self.quick_ping_btn.pack(side="right")

        # Footer Info Bar
        footer = ctk.CTkFrame(self.content, fg_color=SURFACE_COLOR, corner_radius=8)
        footer.pack(fill="x", side="bottom", pady=(10, 0))

        self.info_bar_lbl = ctk.CTkLabel(
            footer,
            text=tr("info_bar_updated", total=total_nodes) if total_nodes else tr("info_bar_subs"),
            font=ctk.CTkFont(size=11),
            text_color=TEXT_MUTED,
        )
        self.info_bar_lbl.pack(side="left", padx=12, pady=8)

        ctk.CTkButton(
            footer,
            text=tr("btn_refresh_all"),
            width=110,
            height=26,
            font=ctk.CTkFont(size=11),
            fg_color=SURFACE_ELEVATED,
            hover_color="#2e3340",
            command=self.update_all_subscriptions_action,
        ).pack(side="right", padx=8, pady=6)

    def on_sub_dropdown_changed(self, choice):
        subs = self.data.get("subscriptions", [])
        if choice == tr("all_subs_option"):
            active_id = "all"
        else:
            match = next((s for s in subs if s.get("name") == choice), None)
            active_id = match.get("id", "all") if match else "all"

        self.data["active_sub_id"] = active_id
        self.data["servers"] = get_combined_servers(subs, active_id)
        save_servers(self.data.get("url", ""), self.data["servers"], active_sub_id=active_id)
        self.refresh_all_server_views()

    def on_server_dropdown_changed(self, choice):
        if choice == tr("auto_best_server"):
            if hasattr(self, "ping_lbl"):
                self.ping_lbl.configure(text=tr("latency_none"), text_color=ACCENT_YELLOW)
            return
        srv = self._find_server_by_display_tag(choice)
        if srv and hasattr(self, "ping_lbl"):
            ms = self.ping_results.get(srv.get("tag", ""))
            if ms and ms > 0:
                color = ACCENT_GREEN if ms < 250 else ACCENT_YELLOW
                self.ping_lbl.configure(text=tr("latency_text", ms=ms), text_color=color)
            else:
                self.ping_lbl.configure(text=tr("latency_none"), text_color=ACCENT_YELLOW)

    def _find_server_by_display_tag(self, label: str):
        for s in self.data.get("servers", []):
            disp = s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
            if disp == label:
                return s
        return None

    def refresh_all_server_views(self):
        subs = self.data.get("subscriptions", [])
        servers = get_combined_servers(subs, self.data.get("active_sub_id", "all"))
        self.data["servers"] = servers
        total_all = len(get_combined_servers(subs, "all"))

        if hasattr(self, "sub_badge_lbl") and self.sub_badge_lbl.winfo_exists():
            if self.data.get("active_sub_id", "all") == "all":
                self.sub_badge_lbl.configure(text=tr("all_subs_count", count=len(subs), total=total_all))
            else:
                self.sub_badge_lbl.configure(text=tr("sub_servers_count", count=len(servers)))

        if hasattr(self, "sub_dropdown") and self.sub_dropdown.winfo_exists():
            opts = [tr("all_subs_option")] + [s.get("name", "Sub") for s in subs]
            self.sub_dropdown.configure(values=opts)

        if hasattr(self, "server_dropdown") and self.server_dropdown.winfo_exists():
            s_opts = [tr("auto_best_server")] + [
                s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
                for s in servers
            ]
            self.server_dropdown.configure(values=s_opts)
            if self.server_var.get() not in s_opts:
                self.server_var.set(s_opts[0])

        if hasattr(self, "info_bar_lbl") and self.info_bar_lbl.winfo_exists():
            self.info_bar_lbl.configure(text=tr("info_bar_updated", total=total_all))

        if hasattr(self, "servers_list_frame") and self.servers_list_frame.winfo_exists():
            self._populate_servers_list()

        if hasattr(self, "subs_list_frame") and self.subs_list_frame.winfo_exists():
            self.refresh_subscriptions_ui()

    # ------------------------------------------------------------------
    # Advanced View (5 Tabs)
    # ------------------------------------------------------------------
    def setup_advanced_view(self):
        self.advanced_tabview = ctk.CTkTabview(
            self.content,
            fg_color=SURFACE_COLOR,
            segmented_button_selected_color=ACCENT_YELLOW,
            segmented_button_selected_hover_color=ACCENT_YELLOW_HOVER,
            segmented_button_unselected_color=SURFACE_ELEVATED,
            text_color=TEXT_DARK,
        )
        self.advanced_tabview.pack(fill="both", expand=True)

        self.tab_servers = self.advanced_tabview.add(tr("tab_servers"))
        self.tab_subs = self.advanced_tabview.add(tr("tab_subs"))
        self.tab_routing = self.advanced_tabview.add(tr("tab_routing"))
        self.tab_components = self.advanced_tabview.add(tr("tab_components"))
        self.tab_tools = self.advanced_tabview.add(tr("tab_tools"))

        self.setup_servers_tab()
        self.setup_subs_tab()
        self.setup_routing_tab()
        self.setup_components_tab()
        self.setup_tools_tab()

    def setup_servers_tab(self):
        top = ctk.CTkFrame(self.tab_servers, fg_color="transparent")
        top.pack(fill="x", padx=8, pady=8)

        self.search_entry = ctk.CTkEntry(top, placeholder_text=tr("search_placeholder"))
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.search_entry.bind("<KeyRelease>", lambda e: self._populate_servers_list())
        self.attach_context_menu(self.search_entry)

        self.ping_all_btn = ctk.CTkButton(
            top, text=tr("btn_test_all"), width=90, fg_color=ACCENT_YELLOW, text_color=TEXT_DARK, command=self.run_ping_test
        )
        self.ping_all_btn.pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            top, text=tr("btn_clear"), width=80, fg_color=ACCENT_RED, command=self.clear_all_servers
        ).pack(side="left")

        self.servers_list_frame = ctk.CTkScrollableFrame(self.tab_servers, fg_color=BG_DARK)
        self.servers_list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self._populate_servers_list()

    def _populate_servers_list(self):
        if not hasattr(self, "servers_list_frame") or not self.servers_list_frame.winfo_exists():
            return
        for child in self.servers_list_frame.winfo_children():
            child.destroy()

        query = self.search_entry.get().strip().lower() if hasattr(self, "search_entry") and self.search_entry.winfo_exists() else ""
        servers = self.data.get("servers", [])
        filtered = [
            s for s in servers
            if not query or query in (s.get("tag", "") + " " + s.get("type", "") + " " + s.get("server", "")).lower()
        ]

        if not filtered:
            ctk.CTkLabel(self.servers_list_frame, text=tr("no_servers_match"), text_color=TEXT_MUTED).pack(pady=24)
            return

        for s in filtered:
            row = ctk.CTkFrame(self.servers_list_frame, fg_color=SURFACE_ELEVATED, corner_radius=8)
            row.pack(fill="x", pady=4, padx=4)

            disp = s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
            ctk.CTkLabel(row, text=disp, anchor="w", font=ctk.CTkFont(size=12)).pack(
                side="left", fill="x", expand=True, padx=10, pady=8
            )

            ms = self.ping_results.get(s.get("tag", ""))
            if ms is None:
                p_txt, p_col = "-- ms", TEXT_MUTED
            elif ms < 0:
                p_txt, p_col = tr("timeout"), ACCENT_RED
            else:
                p_txt = f"{ms} ms"
                p_col = ACCENT_GREEN if ms < 250 else ACCENT_YELLOW

            ctk.CTkLabel(row, text=p_txt, width=70, text_color=p_col, font=ctk.CTkFont(size=11, weight="bold")).pack(side="left", padx=4)

            ctk.CTkButton(
                row,
                text=tr("btn_select"),
                width=68,
                height=26,
                fg_color=ACCENT_YELLOW,
                text_color=TEXT_DARK,
                command=lambda target=s: self._select_and_connect(target),
            ).pack(side="right", padx=8, pady=6)

    def _select_and_connect(self, server: dict):
        disp = server.get("full_display_tag") or f"[{server.get('type', 'vless').upper()}] {server.get('tag', 'Node')}"
        self.adv_var.set(False)
        self.settings["advanced_mode"] = False
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"advanced_mode": False})
        self.geometry("460x720")
        self.setup_ui()
        if hasattr(self, "server_var"):
            self.server_var.set(disp)
        self.toggle_connection(explicit_server=server)

    def setup_subs_tab(self):
        add_card = ctk.CTkFrame(self.tab_subs, fg_color=BG_DARK, corner_radius=8)
        add_card.pack(fill="x", padx=8, pady=8)

        ctk.CTkLabel(
            add_card,
            text=tr("add_sub_title"),
            font=ctk.CTkFont(size=13, weight="bold"),
            anchor=self._anchor(),
        ).pack(fill="x", padx=12, pady=(10, 6))

        self.new_sub_name_entry = ctk.CTkEntry(add_card, placeholder_text=tr("sub_name_placeholder"))
        self.new_sub_name_entry.pack(fill="x", padx=12, pady=(0, 6))
        self.attach_context_menu(self.new_sub_name_entry)

        url_row = ctk.CTkFrame(add_card, fg_color="transparent")
        url_row.pack(fill="x", padx=12, pady=(0, 8))

        self.new_sub_url_entry = ctk.CTkEntry(url_row, placeholder_text=tr("sub_url_placeholder"))
        self.new_sub_url_entry.pack(side="left", fill="x", expand=True, padx=(0, 6))
        self.attach_context_menu(self.new_sub_url_entry)

        ctk.CTkButton(
            url_row, text=tr("btn_paste_url"), width=86, fg_color=SURFACE_ELEVATED, command=self.paste_clipboard_to_url_entry
        ).pack(side="left")

        btn_row = ctk.CTkFrame(add_card, fg_color="transparent")
        btn_row.pack(fill="x", padx=12, pady=(0, 8))

        ctk.CTkButton(
            btn_row, text=tr("btn_add_sub"), fg_color=ACCENT_YELLOW, text_color=TEXT_DARK, command=self.add_subscription_action
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btn_row, text=tr("btn_clipboard"), fg_color=SURFACE_ELEVATED, command=self.import_from_clipboard
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            btn_row, text=tr("btn_file"), fg_color=SURFACE_ELEVATED, command=self.import_from_file
        ).pack(side="left")

        self.sub_status_label = ctk.CTkLabel(add_card, text=tr("sub_ready"), font=ctk.CTkFont(size=11), text_color=TEXT_MUTED)
        self.sub_status_label.pack(anchor=self._anchor(), padx=12, pady=(0, 8))

        list_head = ctk.CTkFrame(self.tab_subs, fg_color="transparent")
        list_head.pack(fill="x", padx=12, pady=(4, 4))
        ctk.CTkLabel(list_head, text=tr("saved_subs_title"), font=ctk.CTkFont(size=13, weight="bold")).pack(side="left")
        ctk.CTkButton(
            list_head, text=tr("btn_update_all_subs"), width=150, height=28, fg_color=SURFACE_ELEVATED, command=self.update_all_subscriptions_action
        ).pack(side="right")

        self.auto_update_sub_var = ctk.BooleanVar(value=bool(self.settings.get("auto_update_sub", True)))
        ctk.CTkCheckBox(
            self.tab_subs,
            text=tr("auto_sub_check"),
            variable=self.auto_update_sub_var,
            checkbox_width=18,
            checkbox_height=18,
            command=self._save_auto_sub_setting,
        ).pack(anchor="w", padx=12, pady=(0, 6))

        self.subs_list_frame = ctk.CTkScrollableFrame(self.tab_subs, fg_color=BG_DARK)
        self.subs_list_frame.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.refresh_subscriptions_ui()

    def _save_auto_sub_setting(self):
        val = self.auto_update_sub_var.get()
        self.settings["auto_update_sub"] = val
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"auto_update_sub": val})

    def paste_clipboard_to_url_entry(self):
        try:
            text = self.clipboard_get().strip()
            if not text:
                messagebox.showinfo(tr("tab_subs"), tr("dialog_clipboard_empty_msg"))
                return
            self.new_sub_url_entry.delete(0, "end")
            self.new_sub_url_entry.insert(0, text)
            self.sub_status_label.configure(text=tr("sub_pasted_ready"), text_color=ACCENT_GREEN)
        except Exception as e:
            messagebox.showerror(tr("dialog_parse_err_title"), tr("dialog_clipboard_err_msg", error=e))

    def refresh_subscriptions_ui(self):
        if not hasattr(self, "subs_list_frame") or not self.subs_list_frame.winfo_exists():
            return
        for child in self.subs_list_frame.winfo_children():
            child.destroy()

        subs = self.data.get("subscriptions", [])
        if not subs:
            ctk.CTkLabel(self.subs_list_frame, text=tr("no_subs_yet"), text_color=TEXT_MUTED, justify="center").pack(pady=30)
            return

        for s in subs:
            row = ctk.CTkFrame(self.subs_list_frame, fg_color=SURFACE_ELEVATED, corner_radius=8)
            row.pack(fill="x", pady=4, padx=4)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=10, pady=8)

            ctk.CTkLabel(info, text=s.get("name", "Sub"), font=ctk.CTkFont(size=12, weight="bold"), anchor="w").pack(fill="x")
            meta = f"{tr('servers_count_badge', count=len(s.get('servers', [])))} {tr('updated_at', date=s.get('updated_at', '-'))}"
            ctk.CTkLabel(info, text=meta, font=ctk.CTkFont(size=10), text_color=TEXT_MUTED, anchor="w").pack(fill="x")

            ctk.CTkButton(
                row,
                text=tr("btn_delete_single"),
                width=64,
                height=26,
                fg_color=ACCENT_RED,
                command=lambda sid=s["id"], sname=s.get("name", "Sub"): self.delete_subscription(sid, sname),
            ).pack(side="right", padx=(4, 8), pady=8)

            ctk.CTkButton(
                row,
                text=tr("btn_update_single"),
                width=72,
                height=26,
                fg_color=ACCENT_YELLOW,
                text_color=TEXT_DARK,
                command=lambda sub_obj=s: self.refresh_single_subscription(sub_obj),
            ).pack(side="right", padx=4, pady=8)

    def add_subscription_action(self):
        raw_url = self.new_sub_url_entry.get().strip()
        name = self.new_sub_name_entry.get().strip()
        if not raw_url:
            messagebox.showwarning(tr("dialog_add_sub_failed_title"), tr("dialog_empty_sub_msg"))
            return
        self._import_subscription_async(raw_url, name)

    def import_from_clipboard(self):
        try:
            text = self.clipboard_get().strip()
            if not text:
                messagebox.showinfo(tr("dialog_no_nodes_title"), tr("dialog_clipboard_empty_msg"))
                return
            self._import_subscription_async(text, "Clipboard")
        except Exception as e:
            messagebox.showerror(tr("dialog_parse_err_title"), tr("dialog_clipboard_err_msg", error=e))

    def import_from_file(self):
        path = filedialog.askopenfilename(title="Select Config / Subscription File")
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read().strip()
            name = os.path.splitext(os.path.basename(path))[0]
            servers, err = fetch_subscription(content)
            if not servers:
                messagebox.showerror(tr("dialog_parse_err_title"), err)
                return
            self._save_new_sub(name, "", servers)
            messagebox.showinfo(tr("dialog_file_success_title"), tr("dialog_file_success_msg", count=len(servers), name=name))
        except Exception as e:
            messagebox.showerror(tr("dialog_parse_err_title"), tr("dialog_file_err_msg", error=e))

    def _import_subscription_async(self, raw_url: str, name: str):
        def worker():
            servers, err = fetch_subscription(raw_url)
            if not servers:
                self.after(0, lambda: messagebox.showerror(tr("dialog_add_sub_failed_title"), err))
                return
            sub_name = name or f"Sub {len(self.data.get('subscriptions', [])) + 1}"
            self.after(0, lambda: self._on_sub_imported(sub_name, raw_url, servers))

        threading.Thread(target=worker, daemon=True).start()

    def _on_sub_imported(self, name, url, servers):
        self._save_new_sub(name, url if url.startswith("http") else "", servers)
        if hasattr(self, "new_sub_url_entry") and self.new_sub_url_entry.winfo_exists():
            self.new_sub_url_entry.delete(0, "end")
        if hasattr(self, "new_sub_name_entry") and self.new_sub_name_entry.winfo_exists():
            self.new_sub_name_entry.delete(0, "end")
        messagebox.showinfo(tr("dialog_import_success_title"), tr("dialog_import_success_msg", name=name, count=len(servers)))

    def _save_new_sub(self, name, url, servers):
        subs = list(self.data.get("subscriptions", []))
        sub_id = f"sub_{int(time.time() * 1000)}"
        subs.append({
            "id": sub_id,
            "name": name,
            "url": url,
            "servers": servers,
            "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "enabled": True,
        })
        self.data["subscriptions"] = subs
        self.data["servers"] = get_combined_servers(subs, self.data.get("active_sub_id", "all"))
        save_servers(url, self.data["servers"], subscriptions=subs)
        self.refresh_all_server_views()

    def refresh_single_subscription(self, sub_obj: dict):
        url = sub_obj.get("url", "").strip()
        if not url:
            return

        def worker():
            servers, err = fetch_subscription(url)
            if not servers:
                self.after(0, lambda: messagebox.showerror(
                    tr("dialog_add_sub_failed_title"),
                    tr("dialog_sub_refresh_failed_msg", name=sub_obj.get("name", "Sub"), err=err),
                ))
                return
            sub_obj["servers"] = servers
            sub_obj["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            save_servers(url, self.data.get("servers", []), subscriptions=self.data["subscriptions"])
            self.after(0, self.refresh_all_server_views)

        threading.Thread(target=worker, daemon=True).start()

    def delete_subscription(self, sub_id: str, name: str):
        if not messagebox.askyesno(tr("btn_delete_single"), tr("dialog_confirm_delete_sub_msg", name=name)):
            return
        subs = [s for s in self.data.get("subscriptions", []) if s.get("id") != sub_id]
        self.data["subscriptions"] = subs
        if self.data.get("active_sub_id") == sub_id:
            self.data["active_sub_id"] = "all"
        save_servers("", [], subscriptions=subs, active_sub_id=self.data.get("active_sub_id", "all"))
        self.refresh_all_server_views()

    def update_all_subscriptions_action(self, silent: bool = False):
        subs = self.data.get("subscriptions", [])
        if not subs:
            if not silent:
                messagebox.showinfo(tr("tab_subs"), tr("dialog_no_subs_to_update"))
            return

        def worker():
            total_nodes = 0
            for s in subs:
                if s.get("url", "").startswith("http"):
                    servers, _ = fetch_subscription(s["url"])
                    if servers:
                        s["servers"] = servers
                        s["updated_at"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
                total_nodes += len(s.get("servers", []))
            save_servers("", [], subscriptions=subs)
            self.after(0, self.refresh_all_server_views)
            if not silent:
                self.after(0, lambda: messagebox.showinfo(
                    tr("dialog_subs_updated_title"),
                    tr("dialog_subs_updated_msg", total_nodes=total_nodes),
                ))

        threading.Thread(target=worker, daemon=True).start()

    def clear_all_servers(self):
        if not messagebox.askyesno(tr("dialog_confirm_clear_title"), tr("dialog_confirm_clear_msg")):
            return
        self.data["subscriptions"] = []
        self.data["servers"] = []
        self.data["active_sub_id"] = "all"
        save_servers("", [], subscriptions=[], active_sub_id="all")
        self.refresh_all_server_views()

    def setup_routing_tab(self):
        card = ctk.CTkFrame(self.tab_routing, fg_color=BG_DARK, corner_radius=8)
        card.pack(fill="x", padx=12, pady=12)

        ctk.CTkLabel(card, text=tr("routing_title"), font=ctk.CTkFont(size=14, weight="bold"), anchor=self._anchor()).pack(
            fill="x", padx=14, pady=(14, 10)
        )

        self.routing_var = ctk.StringVar(value=self.settings.get("routing_mode", "global"))
        for val, key in (("global", "routing_global"), ("bypass_iran", "routing_bypass_iran")):
            ctk.CTkRadioButton(
                card,
                text=tr(key),
                variable=self.routing_var,
                value=val,
                fg_color=ACCENT_YELLOW,
                command=self._save_routing_settings,
            ).pack(anchor="w", padx=18, pady=6)

        ctk.CTkFrame(card, fg_color=SURFACE_ELEVATED, height=1).pack(fill="x", padx=14, pady=12)

        self.tun_mode_var = ctk.BooleanVar(value=(self.settings.get("tunnel_mode", "tun") == "tun"))
        ctk.CTkCheckBox(
            card,
            text=tr("routing_tun_toggle"),
            variable=self.tun_mode_var,
            fg_color=ACCENT_YELLOW,
            command=self._save_routing_settings,
        ).pack(anchor="w", padx=18, pady=6)

        self.fragment_var = ctk.BooleanVar(value=bool(self.settings.get("enable_fragment", False)))
        ctk.CTkCheckBox(
            card,
            text=tr("routing_fragment_toggle"),
            variable=self.fragment_var,
            fg_color=ACCENT_YELLOW,
            command=self._save_routing_settings,
        ).pack(anchor="w", padx=18, pady=(6, 16))

    def _save_routing_settings(self):
        updates = {
            "routing_mode": self.routing_var.get(),
            "tunnel_mode": "tun" if self.tun_mode_var.get() else "proxy",
            "enable_fragment": self.fragment_var.get(),
        }
        self.settings.update(updates)
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings=updates)

    def setup_components_tab(self):
        scroll = ctk.CTkScrollableFrame(self.tab_components, fg_color="transparent")
        scroll.pack(fill="both", expand=True, padx=6, pady=6)

        comp_card = ctk.CTkFrame(scroll, fg_color=BG_DARK, corner_radius=8)
        comp_card.pack(fill="x", padx=6, pady=6)

        ctk.CTkLabel(comp_card, text=tr("components_title"), font=ctk.CTkFont(size=14, weight="bold"), anchor=self._anchor()).pack(
            fill="x", padx=14, pady=(12, 4)
        )
        ctk.CTkLabel(
            comp_card, text=tr("components_desc"), font=ctk.CTkFont(size=11), text_color=TEXT_MUTED, wraplength=560, justify=self._justify(), anchor=self._anchor()
        ).pack(fill="x", padx=14, pady=(0, 8))

        self.auto_update_components_var = ctk.BooleanVar(value=bool(self.settings.get("auto_update_components", True)))
        ctk.CTkSwitch(
            comp_card,
            text=tr("auto_comp_switch"),
            variable=self.auto_update_components_var,
            progress_color=ACCENT_YELLOW,
            command=self._save_auto_comp_setting,
        ).pack(anchor="w", padx=14, pady=6)

        versions = self.updater.get_installed_component_versions()
        self.comp_details_lbl = ctk.CTkLabel(
            comp_card,
            text=versions["details_text"],
            font=ctk.CTkFont(size=12),
            justify="left",
            anchor="w",
            text_color="white",
        )
        self.comp_details_lbl.pack(fill="x", padx=16, pady=8)

        last = self.updater.get_last_component_status()
        status_txt = tr("comp_status_updated", time=last["last_check_time"]) if last and last.get("last_check_time") else tr("comp_status_ready")
        self.comp_status_lbl = ctk.CTkLabel(comp_card, text=status_txt, font=ctk.CTkFont(size=11), text_color=ACCENT_GREEN, anchor="w")
        self.comp_status_lbl.pack(fill="x", padx=14, pady=(0, 8))

        self.update_all_comp_btn = ctk.CTkButton(
            comp_card,
            text=tr("btn_update_components"),
            fg_color=ACCENT_YELLOW,
            text_color=TEXT_DARK,
            command=self.update_all_components_action,
        )
        self.update_all_comp_btn.pack(fill="x", padx=14, pady=(0, 14))

        # Self-Updater Card
        app_card = ctk.CTkFrame(scroll, fg_color=BG_DARK, corner_radius=8)
        app_card.pack(fill="x", padx=6, pady=6)

        self.app_updater_title_lbl = ctk.CTkLabel(app_card, text=tr("app_updater_title"), font=ctk.CTkFont(size=14, weight="bold"), anchor=self._anchor())
        self.app_updater_title_lbl.pack(fill="x", padx=14, pady=(12, 4))

        self.app_updater_desc_lbl = ctk.CTkLabel(
            app_card, text=tr("app_updater_desc"), font=ctk.CTkFont(size=11), text_color=TEXT_MUTED, wraplength=560, anchor=self._anchor()
        )
        self.app_updater_desc_lbl.pack(fill="x", padx=14, pady=(0, 6))

        self.app_update_status_lbl = ctk.CTkLabel(
            app_card, text=tr("app_status_current", version=CURRENT_VERSION), font=ctk.CTkFont(size=11), text_color=ACCENT_YELLOW, anchor="w"
        )
        self.app_update_status_lbl.pack(fill="x", padx=14, pady=(0, 8))

        self.app_update_progress = ctk.CTkProgressBar(app_card, progress_color=ACCENT_YELLOW)
        self.app_update_progress.set(0)
        self.app_update_progress.pack(fill="x", padx=14, pady=(0, 8))

        btns = ctk.CTkFrame(app_card, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(0, 14))

        self.check_app_btn = ctk.CTkButton(btns, text=tr("btn_check_app_updates"), fg_color=SURFACE_ELEVATED, command=self.check_app_updates_action)
        self.check_app_btn.pack(side="left", padx=(0, 8))

        self.upgrade_app_btn = ctk.CTkButton(
            btns, text=tr("btn_upgrade_app"), fg_color=ACCENT_YELLOW, text_color=TEXT_DARK, command=self.install_app_update_action
        )
        self.upgrade_app_btn.pack(side="left")

    def _save_auto_comp_setting(self):
        val = self.auto_update_components_var.get()
        self.settings["auto_update_components"] = val
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"auto_update_components": val})

    def on_updater_status(self, msg: str):
        if hasattr(self, "comp_status_lbl") and self.comp_status_lbl.winfo_exists():
            self.after(0, lambda m=msg: self.comp_status_lbl.configure(text=m))

    def update_all_components_action(self):
        self.update_all_comp_btn.configure(state="disabled", text=tr("btn_updating_components"))

        def worker():
            _, report = self.updater.update_all_components(log_cb=self.on_updater_status)
            versions = self.updater.get_installed_component_versions()
            def done():
                if self.update_all_comp_btn.winfo_exists():
                    self.update_all_comp_btn.configure(state="normal", text=tr("btn_update_components"))
                if self.comp_details_lbl.winfo_exists():
                    self.comp_details_lbl.configure(text=versions["details_text"])
                messagebox.showinfo(tr("dialog_comp_result_title"), report)
            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def check_app_updates_action(self):
        self.check_app_btn.configure(state="disabled", text=tr("btn_checking_updates"))

        def worker():
            res = self.updater.check_app_self_update()
            self.pending_app_update = res
            def done():
                if self.check_app_btn.winfo_exists():
                    self.check_app_btn.configure(state="normal", text=tr("btn_check_app_updates"))
                if res.get("update_available"):
                    if messagebox.askyesno(
                        tr("dialog_update_avail_title"),
                        tr("dialog_update_avail_msg", latest=res["latest_version"], changelog=res["changelog"]),
                    ):
                        self.install_app_update_action()
                else:
                    messagebox.showinfo(tr("dialog_up_to_date_title"), tr("dialog_up_to_date_msg", version=CURRENT_VERSION))
            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def install_app_update_action(self):
        if not self.pending_app_update or not self.pending_app_update.get("setup_url"):
            messagebox.showinfo(tr("dialog_update_avail_title"), tr("dialog_select_first"))
            return
        setup_url = self.pending_app_update["setup_url"]
        latest = self.pending_app_update.get("latest_version", "")

        def worker():
            try:
                def prog(pct):
                    self.after(0, lambda p=pct: (
                        self.app_update_progress.set(p / 100.0) if self.app_update_progress.winfo_exists() else None,
                        self.app_update_status_lbl.configure(text=tr("downloading_pct", version=latest, pct=p))
                        if self.app_update_status_lbl.winfo_exists() else None,
                    ))
                installer_path = self.updater.download_app_update(setup_url, progress_cb=prog)
                def finish():
                    messagebox.showinfo(tr("dialog_update_ready_title"), tr("dialog_update_ready_msg"))
                    self.updater.launch_update_installer(installer_path)
                    self.on_exit()
                self.after(0, finish)
            except Exception as e:
                self.after(0, lambda err=e: messagebox.showerror(tr("dialog_update_failed_title"), tr("dialog_update_failed_msg", error=err)))

        threading.Thread(target=worker, daemon=True).start()

    def _bg_check_app_update(self):
        time.sleep(8)
        res = self.updater.check_app_self_update()
        self.pending_app_update = res
        if res.get("update_available") and hasattr(self, "update_pill_btn") and self.update_pill_btn.winfo_exists():
            self.after(0, lambda: self.update_pill_btn.pack(side="left", padx=(0, 6)))

    def on_header_update_clicked(self):
        self.adv_var.set(True)
        self.settings["advanced_mode"] = True
        self.geometry("680x760")
        self.setup_ui()
        if hasattr(self, "advanced_tabview"):
            self.advanced_tabview.set(tr("tab_components"))

    def setup_tools_tab(self):
        card = ctk.CTkFrame(self.tab_tools, fg_color=BG_DARK, corner_radius=8)
        card.pack(fill="x", padx=12, pady=12)

        ctk.CTkLabel(card, text=tr("tools_title"), font=ctk.CTkFont(size=14, weight="bold"), anchor=self._anchor()).pack(
            fill="x", padx=14, pady=(14, 6)
        )
        ctk.CTkLabel(card, text=tr("tools_desc"), font=ctk.CTkFont(size=11), text_color=TEXT_MUTED, wraplength=560, anchor=self._anchor()).pack(
            fill="x", padx=14, pady=(0, 14)
        )

        ctk.CTkButton(
            card,
            text=tr("btn_launch_patten"),
            height=42,
            fg_color=ACCENT_YELLOW,
            text_color=TEXT_DARK,
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self.launch_v2rayn_gui,
        ).pack(fill="x", padx=14, pady=(0, 10))

        ctk.CTkButton(
            card,
            text=tr("btn_open_logs"),
            height=36,
            fg_color=SURFACE_ELEVATED,
            command=self.open_logs_folder,
        ).pack(fill="x", padx=14, pady=(0, 14))

    def launch_v2rayn_gui(self):
        ok, msg = self.vpn.launch_advanced_patten()
        if not ok:
            messagebox.showerror(tr("dialog_launch_error_title"), msg)

    def open_logs_folder(self):
        data_dir = get_data_dir()
        try:
            if sys.platform == "win32":
                os.startfile(data_dir)
            else:
                subprocess.Popen(["xdg-open", data_dir])
        except Exception as e:
            messagebox.showerror(tr("dialog_launch_error_title"), str(e))

    # ------------------------------------------------------------------
    # Ping & Connection
    # ------------------------------------------------------------------
    def run_ping_test(self):
        servers = self.data.get("servers", [])
        if not servers:
            messagebox.showinfo(tr("dialog_no_servers_title"), tr("dialog_no_servers_msg"))
            return

        if hasattr(self, "quick_ping_btn") and self.quick_ping_btn.winfo_exists():
            self.quick_ping_btn.configure(state="disabled", text="...")

        def worker():
            results = ping_servers(servers)
            self.ping_results.update(results)

            def done():
                if hasattr(self, "quick_ping_btn") and self.quick_ping_btn.winfo_exists():
                    self.quick_ping_btn.configure(state="normal", text=tr("btn_ping"))
                valid = [ms for ms in results.values() if ms > 0]
                if valid and hasattr(self, "ping_lbl") and self.ping_lbl.winfo_exists():
                    best = min(valid)
                    self.ping_lbl.configure(text=tr("latency_text", ms=best), text_color=ACCENT_GREEN if best < 250 else ACCENT_YELLOW)
                if hasattr(self, "servers_list_frame") and self.servers_list_frame.winfo_exists():
                    self._populate_servers_list()

            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _verify_connection(self):
        """Verifies traffic passes through local HTTP proxy 127.0.0.1:10809."""
        proxy_handler = urllib.request.ProxyHandler({
            "http": "http://127.0.0.1:10809",
            "https": "http://127.0.0.1:10809",
        })
        opener = urllib.request.build_opener(proxy_handler)
        for attempt in range(2):
            for url in CHECK_ENDPOINTS:
                if self._abort_connecting:
                    return False, False
                t0 = time.perf_counter()
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": "AnitaVPN/2.9.0"})
                    with opener.open(req, timeout=12) as resp:
                        if resp.status in (200, 204):
                            elapsed = time.perf_counter() - t0
                            return True, (elapsed > 4.5 or attempt > 0)
                except Exception:
                    continue
            time.sleep(0.5)
        return False, False

    def toggle_connection(self, explicit_server=None):
        if self.is_connecting:
            self._abort_connecting = True
            self.vpn.stop()
            self.is_connecting = False
            self.is_connected = False
            self._update_conn_ui(tr("status_sub_cancelled"))
            return

        if self.is_connected:
            self.vpn.stop()
            self.is_connected = False
            self.low_speed_mode = False
            self.active_connected_server = None
            self._update_conn_ui(tr("status_sub_ready"))
            return

        servers = self.data.get("servers", [])
        if not servers:
            messagebox.showinfo(tr("dialog_no_servers_title"), tr("dialog_no_servers_msg"))
            return

        self.is_connecting = True
        self._abort_connecting = False
        self._update_conn_ui(tr("status_sub_init"))

        def worker():
            mode = self.settings.get("tunnel_mode", "tun")
            routing_mode = self.settings.get("routing_mode", "global")
            enable_fragment = bool(self.settings.get("enable_fragment", False))

            candidates = []
            if explicit_server is not None:
                candidates = [explicit_server]
            else:
                choice = self.server_var.get() if hasattr(self, "server_var") else tr("auto_best_server")
                if choice == tr("auto_best_server"):
                    self.after(0, lambda: self._set_sub_status(tr("status_sub_selecting")))
                    results = ping_servers(servers)
                    self.ping_results.update(results)
                    scored = sorted(
                        servers,
                        key=lambda s: results.get(s.get("tag", ""), 99999) if results.get(s.get("tag", ""), -1) > 0 else 99999,
                    )
                    candidates = scored[:5]
                else:
                    match = self._find_server_by_display_tag(choice)
                    candidates = [match] if match else [servers[0]]

            last_err = ""
            for srv in candidates:
                if self._abort_connecting:
                    break
                tag = srv.get("tag", "Server")
                self.after(0, lambda t=tag: self._set_sub_status(tr("status_sub_connecting_to", tag=t)))
                try:
                    self.vpn.start(srv, mode=mode, routing_mode=routing_mode, enable_fragment=enable_fragment)
                    ok, is_slow = self._verify_connection()
                    if ok:
                        self.is_connected = True
                        self.is_connecting = False
                        self.low_speed_mode = is_slow
                        self.active_connected_server = srv
                        self.after(0, lambda t=tag: self._update_conn_ui(t))
                        return
                    last_err = self.vpn.get_last_error_log()
                except Exception as e:
                    last_err = str(e)
                finally:
                    if not self.is_connected:
                        self.vpn.stop()

            self.is_connecting = False
            self.is_connected = False
            if self._abort_connecting:
                self.after(0, lambda: self._update_conn_ui(tr("status_sub_cancelled")))
                return

            err_msg = tr("dialog_conn_failed_msg")
            if last_err:
                err_msg = f"{err_msg}\n\n{last_err[:600]}"
            self.after(0, lambda: self._update_conn_ui(tr("status_sub_ready")))
            self.after(0, lambda m=err_msg: messagebox.showerror(tr("dialog_conn_failed_title"), m))

        threading.Thread(target=worker, daemon=True).start()

    def _set_sub_status(self, text: str):
        if hasattr(self, "status_sublabel") and self.status_sublabel.winfo_exists():
            self.status_sublabel.configure(text=text)

    def _update_conn_ui(self, sub_text: str):
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            if self.is_connected:
                txt = tr("status_connected")
                if self.low_speed_mode:
                    txt = f"{txt} • {tr('status_low_speed_badge')}"
                self.status_label.configure(text=txt, text_color=ACCENT_GREEN)
            elif self.is_connecting:
                self.status_label.configure(text=tr("status_connecting"), text_color=ACCENT_YELLOW)
            else:
                self.status_label.configure(text=tr("status_disconnected"), text_color="white")
        if hasattr(self, "connect_btn") and self.connect_btn.winfo_exists():
            if self.is_connected:
                self.connect_btn.configure(text=tr("btn_disconnect"), fg_color=ACCENT_RED, hover_color="#c0392b", text_color="white")
            elif self.is_connecting:
                self.connect_btn.configure(text=tr("btn_cancel"), fg_color=SURFACE_ELEVATED, hover_color="#2f3542", text_color="white")
            else:
                self.connect_btn.configure(text=tr("btn_connect"), fg_color=ACCENT_YELLOW, hover_color=ACCENT_YELLOW_HOVER, text_color=TEXT_DARK)
        self._set_sub_status(sub_text)

    # ------------------------------------------------------------------
    # Periodic Sub Sync & Tray
    # ------------------------------------------------------------------
    def start_periodic_sub_sync(self):
        def loop():
            time.sleep(15)
            while True:
                if self.settings.get("auto_update_sub", True) and self.data.get("subscriptions"):
                    self.update_all_subscriptions_action(silent=True)
                time.sleep(6 * 3600)

        threading.Thread(target=loop, daemon=True).start()

    def setup_tray(self):
        if pystray is None:
            return
        icon_path = os.path.join(get_base_dir(), "assets", "logo.png")
        if not os.path.exists(icon_path):
            return
        try:
            image = Image.open(icon_path)
            menu = pystray.Menu(
                pystray.MenuItem("Show Anita VPN", lambda icon, item: self.after(0, self.deiconify)),
                pystray.MenuItem("Exit", lambda icon, item: self.after(0, self.on_exit)),
            )
            self.tray_icon = pystray.Icon("AnitaVPN", image, f"Anita VPN {CURRENT_VERSION}", menu)
            threading.Thread(target=self.tray_icon.run, daemon=True).start()
        except Exception:
            self.tray_icon = None

    def on_close(self):
        if self.tray_icon:
            self.withdraw()
        else:
            self.on_exit()

    def on_exit(self):
        try:
            self.vpn.stop()
        except Exception:
            pass
        if self.tray_icon:
            try:
                self.tray_icon.stop()
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    if sys.platform == "win32" and not is_admin():
        data = load_servers()
        if data.get("settings", {}).get("tunnel_mode", "tun") == "tun":
            elevate()
    app = AnitaVPNApp()
    app.mainloop()
