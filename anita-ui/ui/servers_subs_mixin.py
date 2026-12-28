import datetime
import os
import threading
import time
from tkinter import filedialog, messagebox

import customtkinter as ctk

from core.i18n import tr
from core.ping import get_server_key
from core.subscription import fetch_subscription, get_combined_servers, save_servers
from ui.theme import (
    ACCENT_GREEN,
    ACCENT_GREEN_HOVER,
    ACCENT_GREEN_SOFT,
    ACCENT_RED,
    ACCENT_RED_HOVER,
    ACCENT_RED_SOFT,
    ACCENT_YELLOW,
    ACCENT_YELLOW_HOVER,
    ACCENT_YELLOW_SOFT,
    BG_DARK,
    BORDER_GOLD_MUTED,
    BORDER_GREEN_MUTED,
    BORDER_HOVER,
    BORDER_RED_MUTED,
    BORDER_SUBTLE,
    PROTO_BADGE_STYLES,
    SCROLLBAR_HOVER,
    SCROLLBAR_THUMB,
    SURFACE_CARD_ALT,
    SURFACE_COLOR,
    SURFACE_ELEVATED,
    SURFACE_HOVER,
    TEXT_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    ui_font,
)
from ui.widgets import attach_focus_ring


class ServersSubsMixin:
    """Advanced view shell, Servers tab, and Subscriptions tab."""

    def refresh_all_server_views(self):
        subs = self.data.get("subscriptions", [])
        servers = get_combined_servers(subs, self.data.get("active_sub_id", "all"))
        self.data["servers"] = servers
        total_all = len(get_combined_servers(subs, "all"))

        if hasattr(self, "config_btn") and self.config_btn.winfo_exists():
            cfg_label = tr("btn_choose_config")
            if total_nodes := total_all:
                cfg_label = f"{cfg_label} ({total_nodes})"
            self.config_btn.configure_button(text=cfg_label)

        if hasattr(self, "status_sublabel") and self.status_sublabel.winfo_exists() and not self.is_connecting:
            self.status_sublabel.configure(text=self._format_simple_sub_status())

        if hasattr(self, "sub_badge_lbl") and self.sub_badge_lbl.winfo_exists():
            if self.data.get("active_sub_id", "all") == "all":
                self.sub_badge_lbl.configure(text=tr("all_subs_count", count=len(subs), total=total_all))
            else:
                self.sub_badge_lbl.configure(text=tr("sub_servers_count", count=len(servers)))

        opts, active_sub_label = self._build_sub_options()

        if hasattr(self, "sub_dropdown") and self.sub_dropdown.winfo_exists():
            self.sub_dropdown.configure(values=opts)
            if hasattr(self, "sub_var"):
                self.sub_var.set(active_sub_label)

        if hasattr(self, "server_dropdown") and self.server_dropdown.winfo_exists():
            s_opts = [tr("auto_best_server")] + [
                s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
                for s in servers
            ]
            self.server_dropdown.configure(values=s_opts)
            if self.selected_server_label not in s_opts:
                self.selected_server_label = s_opts[0]
            self.server_var.set(self.selected_server_label)

        if hasattr(self, "servers_list_frame") and self.servers_list_frame.winfo_exists():
            self._populate_servers_list()

        if hasattr(self, "subs_list_frame") and self.subs_list_frame.winfo_exists():
            self.refresh_subscriptions_ui()

    def setup_advanced_view(self):
        nav_bar = ctk.CTkFrame(
            self.content,
            fg_color=SURFACE_COLOR,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        nav_bar.pack(fill="x", pady=(12, 10))

        nav_inner = ctk.CTkFrame(nav_bar, fg_color="transparent")
        nav_inner.pack(fill="x", padx=5, pady=5)

        self._adv_tab_buttons = {}
        self._adv_tab_frames = {}

        tab_defs = [
            ("servers", tr("tab_servers")),
            ("subs", tr("tab_subs")),
            ("routing", tr("tab_routing")),
            ("components", tr("tab_components")),
            ("tools", tr("tab_tools")),
        ]

        for key, label in tab_defs:
            btn = ctk.CTkButton(
                nav_inner,
                text=label,
                height=36,
                corner_radius=10,
                font=ui_font(12, "bold"),
                fg_color="transparent",
                hover_color=SURFACE_ELEVATED,
                text_color=TEXT_SECONDARY,
                cursor="hand2",
                command=lambda k=key: self._select_adv_tab(k),
            )
            btn.pack(side="left", fill="x", expand=True, padx=2)
            self._adv_tab_buttons[key] = btn

        self.adv_tab_container = ctk.CTkFrame(
            self.content,
            fg_color=SURFACE_COLOR,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        self.adv_tab_container.pack(fill="both", expand=True)

        for key, _label in tab_defs:
            frame = ctk.CTkFrame(self.adv_tab_container, fg_color="transparent")
            self._adv_tab_frames[key] = frame

        self.tab_servers = self._adv_tab_frames["servers"]
        self.tab_subs = self._adv_tab_frames["subs"]
        self.tab_routing = self._adv_tab_frames["routing"]
        self.tab_components = self._adv_tab_frames["components"]
        self.tab_tools = self._adv_tab_frames["tools"]

        self.setup_servers_tab()
        self.setup_subs_tab()
        self.setup_routing_tab()
        self.setup_components_tab()
        self.setup_tools_tab()

        initial_tab = self._active_adv_tab if self._active_adv_tab in self._adv_tab_frames else "servers"
        self._select_adv_tab(initial_tab)

    def _select_adv_tab(self, key: str):
        if key not in self._adv_tab_frames:
            return
        self._active_adv_tab = key
        for k, frame in self._adv_tab_frames.items():
            if k == key:
                frame.pack(fill="both", expand=True, padx=10, pady=10)
            else:
                frame.pack_forget()
        for k, btn in self._adv_tab_buttons.items():
            if k == key:
                btn.configure(
                    fg_color=ACCENT_YELLOW,
                    hover_color=ACCENT_YELLOW_HOVER,
                    text_color=TEXT_DARK,
                )
            else:
                btn.configure(
                    fg_color="transparent",
                    hover_color=SURFACE_ELEVATED,
                    text_color=TEXT_SECONDARY,
                )

    def setup_servers_tab(self):
        top = ctk.CTkFrame(self.tab_servers, fg_color="transparent")
        top.pack(fill="x", padx=2, pady=(0, 10))

        self.search_entry = ctk.CTkEntry(
            top,
            placeholder_text=tr("search_placeholder"),
            height=38,
            corner_radius=10,
            font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
        )
        self.search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        self.search_entry.bind("<KeyRelease>", lambda e: self._populate_servers_list())
        attach_focus_ring(self.search_entry)
        self.attach_context_menu(self.search_entry)

        self.ping_all_btn = ctk.CTkButton(
            top,
            text=tr("btn_test_all"),
            width=102,
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            command=self.run_ping_test,
        )
        self.ping_all_btn.pack(side="left", padx=(0, 6))

        ctk.CTkButton(
            top,
            text=tr("btn_clear"),
            width=90,
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=ACCENT_RED_SOFT,
            hover_color=ACCENT_RED_HOVER,
            text_color=ACCENT_RED,
            border_width=1,
            border_color=BORDER_RED_MUTED,
            command=self.clear_all_servers,
        ).pack(side="left")

        self.servers_list_frame = ctk.CTkScrollableFrame(
            self.tab_servers,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
            scrollbar_button_color=SCROLLBAR_THUMB,
            scrollbar_button_hover_color=SCROLLBAR_HOVER,
        )
        self.servers_list_frame.pack(fill="both", expand=True, padx=2, pady=(0, 2))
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
            ctk.CTkLabel(
                self.servers_list_frame,
                text=tr("no_servers_match"),
                font=ui_font(12),
                text_color=TEXT_MUTED,
            ).pack(pady=32)
            return

        active_key = get_server_key(self.active_connected_server) if self.active_connected_server else None

        for s in filtered:
            s_key = get_server_key(s)
            disp = s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
            is_active_conn = self.is_connected and active_key and s_key == active_key
            is_selected = disp == self.selected_server_label

            row_fg = ACCENT_GREEN_SOFT if is_active_conn else SURFACE_CARD_ALT
            row_border = BORDER_GREEN_MUTED if is_active_conn else (BORDER_GOLD_MUTED if is_selected else BORDER_SUBTLE)

            row = ctk.CTkFrame(
                self.servers_list_frame,
                fg_color=row_fg,
                corner_radius=10,
                border_width=1,
                border_color=row_border,
            )
            row.pack(fill="x", pady=4, padx=4)
            if not is_active_conn:
                row.bind("<Enter>", lambda _e, r=row: r.configure(border_color=BORDER_HOVER))
                row.bind("<Leave>", lambda _e, r=row, b=row_border: r.configure(border_color=b))

            proto = str(s.get("type") or "vless").lower()
            badge_bg, badge_fg, badge_txt = PROTO_BADGE_STYLES.get(
                proto, (SURFACE_ELEVATED, TEXT_SECONDARY, proto.upper()[:6])
            )
            badge = ctk.CTkFrame(row, fg_color=badge_bg, corner_radius=7)
            badge.pack(side="left", padx=(10, 8), pady=9)
            ctk.CTkLabel(
                badge,
                text=badge_txt,
                font=ui_font(9, "bold"),
                text_color=badge_fg,
                width=46,
                padx=4,
                pady=2,
            ).pack()

            name_txt = s.get("tag") or disp
            ctk.CTkLabel(
                row,
                text=name_txt,
                anchor=self._anchor(),
                font=ui_font(12, "bold" if (is_active_conn or is_selected) else "normal"),
                text_color=TEXT_PRIMARY,
            ).pack(side="left", fill="x", expand=True, padx=(2, 8), pady=9)

            ms = self.ping_results.get(s_key)
            if ms is None:
                p_txt, p_col, p_bg = "-- ms", TEXT_MUTED, SURFACE_ELEVATED
            elif ms < 0:
                p_txt, p_col, p_bg = tr("timeout"), ACCENT_RED, ACCENT_RED_SOFT
            else:
                p_txt = f"{ms} ms"
                p_col = ACCENT_GREEN if ms < 250 else ACCENT_YELLOW
                p_bg = ACCENT_GREEN_SOFT if ms < 250 else ACCENT_YELLOW_SOFT

            ping_pill = ctk.CTkFrame(row, fg_color=p_bg, corner_radius=8)
            ping_pill.pack(side="left", padx=4)
            ctk.CTkLabel(
                ping_pill,
                text=p_txt,
                width=64,
                text_color=p_col,
                font=ui_font(10, "bold"),
                padx=6,
                pady=3,
            ).pack()

            ctk.CTkButton(
                row,
                text=tr("btn_select"),
                width=74,
                height=28,
                corner_radius=9,
                font=ui_font(11, "bold"),
                fg_color=ACCENT_GREEN if is_active_conn else ACCENT_YELLOW,
                hover_color=ACCENT_GREEN_HOVER if is_active_conn else ACCENT_YELLOW_HOVER,
                text_color=TEXT_DARK,
                command=lambda target=s: self._select_and_connect(target),
            ).pack(side="right", padx=(6, 10), pady=8)

    def _select_and_connect(self, server: dict):
        disp = server.get("full_display_tag") or f"[{server.get('type', 'vless').upper()}] {server.get('tag', 'Node')}"
        self.selected_server_label = disp
        self._switch_to_simple()
        self.toggle_connection(explicit_server=server)

    def setup_subs_tab(self):
        add_card = ctk.CTkFrame(
            self.tab_subs,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        add_card.pack(fill="x", padx=2, pady=(0, 10))

        ctk.CTkLabel(
            add_card,
            text=tr("add_sub_title"),
            font=ui_font(14, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        ).pack(fill="x", padx=14, pady=(12, 8))

        self.new_sub_name_entry = ctk.CTkEntry(
            add_card,
            placeholder_text=tr("sub_name_placeholder"),
            height=36,
            corner_radius=10,
            font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
        )
        self.new_sub_name_entry.pack(fill="x", padx=14, pady=(0, 8))
        attach_focus_ring(self.new_sub_name_entry)
        self.attach_context_menu(self.new_sub_name_entry)

        url_row = ctk.CTkFrame(add_card, fg_color="transparent")
        url_row.pack(fill="x", padx=14, pady=(0, 10))

        self.new_sub_url_entry = ctk.CTkEntry(
            url_row,
            placeholder_text=tr("sub_url_placeholder"),
            height=36,
            corner_radius=10,
            font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
        )
        self.new_sub_url_entry.pack(side="left", fill="x", expand=True, padx=(0, 8))
        attach_focus_ring(self.new_sub_url_entry)
        self.attach_context_menu(self.new_sub_url_entry)

        ctk.CTkButton(
            url_row,
            text=tr("btn_paste_url"),
            width=92,
            height=36,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.paste_clipboard_to_url_entry,
        ).pack(side="left")

        btn_row = ctk.CTkFrame(add_card, fg_color="transparent")
        btn_row.pack(fill="x", padx=14, pady=(0, 8))

        ctk.CTkButton(
            btn_row,
            text=tr("btn_add_sub"),
            height=36,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            command=self.add_subscription_action,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btn_row,
            text=tr("btn_clipboard"),
            height=36,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.import_from_clipboard,
        ).pack(side="left", padx=(0, 8))
        ctk.CTkButton(
            btn_row,
            text=tr("btn_file"),
            height=36,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.import_from_file,
        ).pack(side="left")

        self.sub_status_label = ctk.CTkLabel(
            add_card,
            text=tr("sub_ready"),
            font=ui_font(11),
            text_color=TEXT_MUTED,
        )
        self.sub_status_label.pack(anchor=self._anchor(), padx=14, pady=(0, 10))

        list_head = ctk.CTkFrame(self.tab_subs, fg_color="transparent")
        list_head.pack(fill="x", padx=6, pady=(2, 6))
        ctk.CTkLabel(
            list_head,
            text=tr("saved_subs_title"),
            font=ui_font(13, "bold"),
            text_color=TEXT_PRIMARY,
        ).pack(side="left")
        ctk.CTkButton(
            list_head,
            text=tr("btn_update_all_subs"),
            width=164,
            height=30,
            corner_radius=10,
            font=ui_font(11, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=ACCENT_YELLOW,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.update_all_subscriptions_action,
        ).pack(side="right")

        self.auto_update_sub_var = ctk.BooleanVar(value=bool(self.settings.get("auto_update_sub", True)))
        ctk.CTkCheckBox(
            self.tab_subs,
            text=tr("auto_sub_check"),
            variable=self.auto_update_sub_var,
            font=ui_font(11),
            text_color=TEXT_SECONDARY,
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            checkmark_color=TEXT_DARK,
            border_color=BORDER_HOVER,
            checkbox_width=18,
            checkbox_height=18,
            command=self._save_auto_sub_setting,
        ).pack(anchor=self._anchor(), padx=6, pady=(0, 8))

        self.subs_list_frame = ctk.CTkScrollableFrame(
            self.tab_subs,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
            scrollbar_button_color=SCROLLBAR_THUMB,
            scrollbar_button_hover_color=SCROLLBAR_HOVER,
        )
        self.subs_list_frame.pack(fill="both", expand=True, padx=2, pady=(0, 2))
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
            ctk.CTkLabel(
                self.subs_list_frame,
                text=tr("no_subs_yet"),
                font=ui_font(12),
                text_color=TEXT_MUTED,
                justify="center",
            ).pack(pady=34)
            return

        for s in subs:
            row = ctk.CTkFrame(
                self.subs_list_frame,
                fg_color=SURFACE_CARD_ALT,
                corner_radius=10,
                border_width=1,
                border_color=BORDER_SUBTLE,
            )
            row.pack(fill="x", pady=4, padx=4)

            info = ctk.CTkFrame(row, fg_color="transparent")
            info.pack(side="left", fill="x", expand=True, padx=12, pady=10)

            ctk.CTkLabel(
                info,
                text=s.get("name", "Sub"),
                font=ui_font(13, "bold"),
                text_color=TEXT_PRIMARY,
                anchor="w",
            ).pack(fill="x")

            meta_row = ctk.CTkFrame(info, fg_color="transparent")
            meta_row.pack(fill="x", pady=(4, 0))

            count_pill = ctk.CTkFrame(
                meta_row,
                fg_color=ACCENT_GREEN_SOFT,
                corner_radius=8,
                border_width=1,
                border_color=BORDER_GREEN_MUTED,
            )
            count_pill.pack(side="left", padx=(0, 8))
            ctk.CTkLabel(
                count_pill,
                text=tr("servers_count_badge", count=len(s.get("servers", []))),
                font=ui_font(10, "bold"),
                text_color=ACCENT_GREEN,
                padx=8,
                pady=1,
            ).pack()

            ctk.CTkLabel(
                meta_row,
                text=tr("updated_at", date=s.get("updated_at", "-")),
                font=ui_font(10),
                text_color=TEXT_MUTED,
            ).pack(side="left")

            ctk.CTkButton(
                row,
                text=tr("btn_delete_single"),
                width=68,
                height=28,
                corner_radius=9,
                font=ui_font(11, "bold"),
                fg_color=ACCENT_RED_SOFT,
                hover_color=ACCENT_RED_HOVER,
                text_color=ACCENT_RED,
                border_width=1,
                border_color=BORDER_RED_MUTED,
                command=lambda sid=s["id"], sname=s.get("name", "Sub"): self.delete_subscription(sid, sname),
            ).pack(side="right", padx=(4, 10), pady=10)

            ctk.CTkButton(
                row,
                text=tr("btn_update_single"),
                width=78,
                height=28,
                corner_radius=9,
                font=ui_font(11, "bold"),
                fg_color=ACCENT_YELLOW,
                hover_color=ACCENT_YELLOW_HOVER,
                text_color=TEXT_DARK,
                command=lambda sub_obj=s: self.refresh_single_subscription(sub_obj),
            ).pack(side="right", padx=4, pady=10)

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
            with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
                content = f.read().strip()
            name = os.path.splitext(os.path.basename(path))[0]
            if content.lower().startswith(("http://", "https://")):
                self._import_subscription_async(content, name)
                return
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
        low_url = (url or "").lower()
        self._save_new_sub(name, url if low_url.startswith(("http://", "https://")) else "", servers)
        if hasattr(self, "new_sub_url_entry") and self.new_sub_url_entry.winfo_exists():
            self.new_sub_url_entry.delete(0, "end")
        if hasattr(self, "new_sub_name_entry") and self.new_sub_name_entry.winfo_exists():
            self.new_sub_name_entry.delete(0, "end")
        if hasattr(self, "modal_url_entry") and self.modal_url_entry.winfo_exists():
            self.modal_url_entry.delete(0, "end")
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

    def _apply_sub_refresh_results(self, updates_by_id: dict, silent: bool = False):
        subs = self.data.get("subscriptions", [])
        changed = False
        total_nodes = 0
        now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        for s in subs:
            sid = s.get("id")
            if sid in updates_by_id:
                s["servers"] = updates_by_id[sid]
                s["updated_at"] = now_str
                changed = True
            total_nodes += len(s.get("servers", []))
        if changed:
            self.data["subscriptions"] = subs
            save_servers("", [], subscriptions=subs)
        self.refresh_all_server_views()
        if not silent:
            messagebox.showinfo(
                tr("dialog_subs_updated_title"),
                tr("dialog_subs_updated_msg", total_nodes=total_nodes),
            )

    def refresh_single_subscription(self, sub_obj: dict):
        sub_id = sub_obj.get("id", "")
        sub_name = sub_obj.get("name", "Sub")
        url = str(sub_obj.get("url") or "").strip()
        if not url:
            return

        def worker():
            servers, err = fetch_subscription(url)
            if not servers:
                self.after(0, lambda: messagebox.showerror(
                    tr("dialog_add_sub_failed_title"),
                    tr("dialog_sub_refresh_failed_msg", name=sub_name, err=err),
                ))
                return
            self.after(0, lambda: self._apply_sub_refresh_results({sub_id: servers}, silent=True))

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
        snapshot = [
            (s.get("id"), str(s.get("url") or "").strip())
            for s in self.data.get("subscriptions", [])
            if isinstance(s, dict)
        ]
        if not snapshot:
            if not silent:
                messagebox.showinfo(tr("tab_subs"), tr("dialog_no_subs_to_update"))
            return

        def worker():
            updates = {}
            for sid, url in snapshot:
                if sid and url.lower().startswith(("http://", "https://")):
                    servers, _ = fetch_subscription(url)
                    if servers:
                        updates[sid] = servers
            self.after(0, lambda: self._apply_sub_refresh_results(updates, silent=silent))

        threading.Thread(target=worker, daemon=True).start()

    def clear_all_servers(self):
        if not messagebox.askyesno(tr("dialog_confirm_clear_title"), tr("dialog_confirm_clear_msg")):
            return
        if self.is_connecting or self.is_connected:
            self.toggle_connection()
        self.data["subscriptions"] = []
        self.data["servers"] = []
        self.data["active_sub_id"] = "all"
        self.ping_results = {}
        self.selected_server_label = tr("auto_best_server")
        save_servers("", [], subscriptions=[], active_sub_id="all")
        self.refresh_all_server_views()
