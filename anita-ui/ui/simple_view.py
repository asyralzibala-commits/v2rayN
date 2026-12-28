import threading
from tkinter import messagebox

import customtkinter as ctk

from core.i18n import tr
from core.ping import get_server_key
from core.subscription import get_combined_servers, save_servers
from ui.theme import (
    ACCENT_GREEN,
    ACCENT_YELLOW,
    ACCENT_YELLOW_HOVER,
    ACCENT_YELLOW_SOFT,
    BG_DARK,
    BORDER_GOLD_MUTED,
    BORDER_GREEN_MUTED,
    BORDER_HOVER,
    BORDER_SUBTLE,
    SURFACE_COLOR,
    SURFACE_ELEVATED,
    SURFACE_HOVER,
    TEXT_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    _apply_dark_titlebar,
    ui_font,
)
from ui.widgets import ExpressiveShapeButton, attach_focus_ring


class SimpleViewMixin:
    """Simple Expressive view and quick config/link picker modal."""

    def _format_simple_sub_status(self):
        if self.is_connected:
            active_mode = getattr(self.vpn, "effective_mode", self.settings.get("tunnel_mode", "tun"))
            mode_tag = "TUN" if active_mode == "tun" else "Proxy"
        else:
            tunnel_mode = self.settings.get("tunnel_mode", "tun")
            mode_tag = "TUN" if tunnel_mode == "tun" else "Proxy"
        subs = self.data.get("subscriptions", [])
        total_nodes = len(get_combined_servers(subs, "all"))
        if self.is_connected and self.active_connected_server:
            tag = self.active_connected_server.get("tag", "Server")
            if len(tag) > 22:
                tag = tag[:19] + "..."
            ms = self.ping_results.get(get_server_key(self.active_connected_server))
            if ms and ms > 0:
                return f"{tag} • {ms} ms • {mode_tag}"
            return f"{tag} • {mode_tag}"
        if total_nodes == 0:
            return tr("dialog_no_servers_msg").split(".")[0]
        active_name = self.selected_server_label
        if len(active_name) > 28:
            active_name = active_name[:25] + "..."
        return f"{active_name} • {mode_tag}"

    def _status_visual_state(self):
        if self.is_connected:
            return BORDER_GREEN_MUTED, ACCENT_GREEN, ACCENT_GREEN
        if self.is_connecting:
            return BORDER_GOLD_MUTED, ACCENT_YELLOW, ACCENT_YELLOW
        return BORDER_SUBTLE, TEXT_MUTED, TEXT_PRIMARY

    def setup_simple_view(self):
        stack = ctk.CTkFrame(self.content, fg_color=BG_DARK)
        stack.pack(expand=True, fill="both")

        # Pack bottom controls FIRST so Config & Advanced are always reserved and never clipped off-screen
        bottom_bar = ctk.CTkFrame(stack, fg_color=BG_DARK)
        bottom_bar.pack(side="bottom", fill="x", pady=(6, 4))

        # 6. Squircle Config / Link Picker Button
        subs = self.data.get("subscriptions", [])
        total_nodes = len(get_combined_servers(subs, "all"))
        cfg_label = tr("btn_choose_config")
        if total_nodes > 0:
            cfg_label = f"{cfg_label} ({total_nodes})"

        self.config_btn = ExpressiveShapeButton(
            bottom_bar,
            text=cfg_label,
            image=self.img_squircle,
            hover_image=self.img_squircle_hover,
            width=300,
            height=54,
            font=ui_font(13, "bold"),
            text_color=TEXT_PRIMARY,
            command=self.open_config_picker_modal,
        )
        self.config_btn.pack(pady=(0, 10))

        # 7. Pinched Hourglass Advanced Button
        self.advanced_btn = ExpressiveShapeButton(
            bottom_bar,
            text=tr("btn_advanced"),
            image=self.img_pinched,
            hover_image=self.img_pinched_hover,
            width=196,
            height=48,
            font=ui_font(13, "bold"),
            text_color=ACCENT_YELLOW,
            command=self._switch_to_advanced,
        )
        self.advanced_btn.pack(pady=(0, 4))

        # Hero area fills the remaining space above bottom_bar with centered vertical balance
        hero_area = ctk.CTkFrame(stack, fg_color=BG_DARK)
        hero_area.pack(side="top", fill="both", expand=True)

        hero_inner = ctk.CTkFrame(hero_area, fg_color=BG_DARK)
        hero_inner.pack(expand=True)

        # 1. Top Circular Anita Gold Medallion (swaps to emerald ring/glow when connected)
        logo_img = self.img_logo_medallion_connected if self.is_connected else self.img_logo_medallion
        self.logo_lbl = ctk.CTkLabel(hero_inner, text="", image=logo_img, fg_color="transparent")
        self.logo_lbl.pack(pady=(4, 4))

        # 2. Clean crisp wordmark
        ctk.CTkLabel(
            hero_inner,
            text="ANITA VPN",
            font=ui_font(12, "bold"),
            text_color=TEXT_SECONDARY,
        ).pack(pady=(0, 8))

        # 3. Sleek Status Pill Card (vector circular dot + crisp label)
        border_col, dot_col, status_color = self._status_visual_state()
        status_key = "status_connected" if self.is_connected else ("status_connecting" if self.is_connecting else "status_disconnected")
        status_text = tr(status_key)
        if self.is_connected and self.low_speed_mode:
            status_text = f"{status_text} • {tr('status_low_speed_badge')}"

        self.status_card = ctk.CTkFrame(
            hero_inner,
            fg_color=SURFACE_COLOR,
            corner_radius=18,
            border_width=1,
            border_color=border_col,
        )
        self.status_card.pack(pady=(0, 4))

        pill_inner = ctk.CTkFrame(self.status_card, fg_color="transparent")
        pill_inner.pack(padx=18, pady=6)

        self.status_dot = ctk.CTkFrame(
            pill_inner,
            width=9,
            height=9,
            corner_radius=5,
            fg_color=dot_col,
        )
        self.status_dot.pack(side="left", padx=(0, 8))

        self.status_label = ctk.CTkLabel(
            pill_inner,
            text=status_text,
            font=ui_font(16, "bold"),
            text_color=status_color,
        )
        self.status_label.pack(side="left")

        # 4. Secondary status readout
        self.status_sublabel = ctk.CTkLabel(
            hero_inner,
            text=self._format_simple_sub_status(),
            font=ui_font(12),
            text_color=TEXT_SECONDARY,
        )
        self.status_sublabel.pack(pady=(2, 12))

        # 5. Hero Scalloped Starburst Connect Button
        btn_text = tr("btn_disconnect") if self.is_connected else (tr("btn_cancel") if self.is_connecting else tr("btn_connect"))
        star_img = self.img_star_connected if self.is_connected else self.img_star_frames[0]
        star_hov = self.img_star_connected_hover if self.is_connected else self.img_star_hover

        self.connect_btn = ExpressiveShapeButton(
            hero_inner,
            text=btn_text,
            image=star_img,
            hover_image=star_hov,
            width=180,
            height=180,
            font=ui_font(16, "bold"),
            text_color=TEXT_DARK,
            command=self.toggle_connection,
        )
        self.connect_btn.pack(pady=(2, 4))

        if self.is_connecting:
            self._start_starburst_animation()

    def _start_starburst_animation(self):
        if hasattr(self, "connect_btn") and self.connect_btn.winfo_exists():
            self.connect_btn.set_animating(True)
        if self._anim_after_id is not None:
            return
        self._animate_connect_starburst()

    def _stop_starburst_animation(self):
        if hasattr(self, "connect_btn") and self.connect_btn.winfo_exists():
            try:
                self.connect_btn.set_animating(False)
            except Exception:
                pass
        if self._anim_after_id is not None:
            try:
                self.after_cancel(self._anim_after_id)
            except Exception:
                pass
            self._anim_after_id = None

    def _animate_connect_starburst(self):
        if not self.is_connecting or not hasattr(self, "connect_btn") or not self.connect_btn.winfo_exists():
            self._anim_after_id = None
            return
        self._anim_frame = (self._anim_frame + 1) % len(self.img_star_frames)
        self.connect_btn.set_frame_image(self.img_star_frames[self._anim_frame])
        self._anim_after_id = self.after(45, self._animate_connect_starburst)

    def _build_sub_options(self):
        subs = self.data.get("subscriptions", [])
        self._sub_label_to_id = {}
        active_sub_id = self.data.get("active_sub_id", "all")
        active_sub_label = tr("all_subs_option")
        seen_names = {}
        opts = [tr("all_subs_option")]
        for s in subs:
            raw_name = str(s.get("name") or "Sub")
            count = seen_names.get(raw_name, 0) + 1
            seen_names[raw_name] = count
            label = raw_name if count == 1 else f"{raw_name} ({count})"
            opts.append(label)
            sid = s.get("id", "")
            self._sub_label_to_id[label] = sid
            if sid == active_sub_id:
                active_sub_label = label
        return opts, active_sub_label

    def open_config_picker_modal(self):
        if self.config_modal and self.config_modal.winfo_exists():
            self.config_modal.focus_force()
            return

        modal = ctk.CTkToplevel(self)
        modal.title(tr("modal_config_title"))
        mw, mh = 480, 520
        try:
            self.update_idletasks()
            px = self.winfo_rootx() + max(0, (self.winfo_width() - mw) // 2)
            py = self.winfo_rooty() + max(0, (self.winfo_height() - mh) // 2)
            modal.geometry(f"{mw}x{mh}+{px}+{py}")
        except Exception:
            modal.geometry(f"{mw}x{mh}")
        modal.resizable(False, False)
        modal.configure(fg_color=BG_DARK)
        modal.transient(self)
        modal.grab_set()
        modal.protocol("WM_DELETE_WINDOW", self._close_config_modal)
        modal.after(10, lambda m=modal: _apply_dark_titlebar(m))
        self.config_modal = modal

        outer = ctk.CTkFrame(modal, fg_color=BG_DARK)
        outer.pack(fill="both", expand=True, padx=18, pady=16)

        ctk.CTkLabel(
            outer,
            text=tr("modal_config_title"),
            font=ui_font(17, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        ).pack(fill="x", pady=(0, 12))

        # Card 1: Quick Import
        import_card = ctk.CTkFrame(
            outer,
            fg_color=SURFACE_COLOR,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        import_card.pack(fill="x", pady=(0, 12))

        ctk.CTkLabel(
            import_card,
            text=tr("modal_quick_import_title"),
            font=ui_font(12, "bold"),
            text_color=TEXT_SECONDARY,
            anchor=self._anchor(),
        ).pack(fill="x", padx=14, pady=(12, 6))

        self.modal_url_entry = ctk.CTkEntry(
            import_card,
            placeholder_text=tr("quick_add_placeholder"),
            height=40,
            corner_radius=10,
            font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            border_color=BORDER_SUBTLE,
            text_color=TEXT_PRIMARY,
            placeholder_text_color=TEXT_MUTED,
        )
        self.modal_url_entry.pack(fill="x", padx=14, pady=(0, 10))
        attach_focus_ring(self.modal_url_entry)
        self.attach_context_menu(self.modal_url_entry)

        quick_btns = ctk.CTkFrame(import_card, fg_color="transparent")
        quick_btns.pack(fill="x", padx=14, pady=(0, 14))

        ctk.CTkButton(
            quick_btns,
            text=tr("btn_paste_and_add"),
            height=36,
            corner_radius=10,
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            font=ui_font(12, "bold"),
            command=self._modal_paste_and_add,
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            quick_btns,
            text=tr("btn_add_sub"),
            width=102,
            height=36,
            corner_radius=10,
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            font=ui_font(12, "bold"),
            command=self._modal_add_from_entry,
        ).pack(side="right")

        # Card 2: Server & Subscription Picker
        picker_card = ctk.CTkFrame(
            outer,
            fg_color=SURFACE_COLOR,
            corner_radius=14,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        picker_card.pack(fill="x", pady=(0, 14))

        ctk.CTkLabel(
            picker_card,
            text=tr("modal_server_picker_title"),
            font=ui_font(12, "bold"),
            text_color=TEXT_SECONDARY,
            anchor=self._anchor(),
        ).pack(fill="x", padx=14, pady=(12, 8))

        subs = self.data.get("subscriptions", [])
        sub_head = ctk.CTkFrame(picker_card, fg_color="transparent")
        sub_head.pack(fill="x", padx=14, pady=(0, 5))
        ctk.CTkLabel(
            sub_head,
            text=tr("sub_source_title"),
            font=ui_font(11, "bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left")

        total_nodes = len(get_combined_servers(subs, "all"))
        sub_badge_pill = ctk.CTkFrame(
            sub_head,
            fg_color=ACCENT_YELLOW_SOFT,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_GOLD_MUTED,
        )
        sub_badge_pill.pack(side="right")
        self.sub_badge_lbl = ctk.CTkLabel(
            sub_badge_pill,
            text=tr("all_subs_count", count=len(subs), total=total_nodes),
            font=ui_font(10, "bold"),
            text_color=ACCENT_YELLOW,
            padx=8,
            pady=2,
        )
        self.sub_badge_lbl.pack()

        sub_options, cur_sub_label = self._build_sub_options()
        self.sub_var = ctk.StringVar(value=cur_sub_label)
        self.sub_dropdown = ctk.CTkOptionMenu(
            picker_card,
            values=sub_options,
            variable=self.sub_var,
            height=38,
            corner_radius=10,
            font=ui_font(12),
            dropdown_font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            button_color=SURFACE_HOVER,
            button_hover_color=BORDER_HOVER,
            text_color=TEXT_PRIMARY,
            dropdown_fg_color=SURFACE_COLOR,
            dropdown_hover_color=SURFACE_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            command=self.on_sub_dropdown_changed,
        )
        self.sub_dropdown.pack(fill="x", padx=14, pady=(0, 12))

        ctk.CTkFrame(picker_card, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(fill="x", padx=14, pady=(0, 10))

        node_head = ctk.CTkFrame(picker_card, fg_color="transparent")
        node_head.pack(fill="x", padx=14, pady=(0, 5))
        ctk.CTkLabel(
            node_head,
            text=tr("active_node_title"),
            font=ui_font(11, "bold"),
            text_color=TEXT_MUTED,
        ).pack(side="left")

        ping_pill = ctk.CTkFrame(
            node_head,
            fg_color=SURFACE_ELEVATED,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        ping_pill.pack(side="right")
        self.ping_lbl = ctk.CTkLabel(
            ping_pill,
            text=tr("latency_none"),
            font=ui_font(10, "bold"),
            text_color=ACCENT_YELLOW,
            padx=8,
            pady=2,
        )
        self.ping_lbl.pack()

        servers = self.data.get("servers", [])
        server_options = [tr("auto_best_server")] + [
            s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
            for s in servers
        ]
        if self.selected_server_label not in server_options:
            self.selected_server_label = server_options[0]

        self.server_var = ctk.StringVar(value=self.selected_server_label)
        self.server_dropdown = ctk.CTkOptionMenu(
            picker_card,
            values=server_options,
            variable=self.server_var,
            height=38,
            corner_radius=10,
            font=ui_font(12),
            dropdown_font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            button_color=SURFACE_HOVER,
            button_hover_color=BORDER_HOVER,
            text_color=TEXT_PRIMARY,
            dropdown_fg_color=SURFACE_COLOR,
            dropdown_hover_color=SURFACE_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            command=self.on_server_dropdown_changed,
        )
        self.server_dropdown.pack(fill="x", padx=14, pady=(0, 12))

        # Ping + Refresh row
        action_row = ctk.CTkFrame(picker_card, fg_color="transparent")
        action_row.pack(fill="x", padx=14, pady=(0, 14))

        self.quick_ping_btn = ctk.CTkButton(
            action_row,
            text=tr("btn_ping"),
            height=34,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.run_ping_test,
        )
        self.quick_ping_btn.pack(side="left", fill="x", expand=True, padx=(0, 6))

        ctk.CTkButton(
            action_row,
            text=tr("btn_refresh_all"),
            height=34,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.update_all_subscriptions_action,
        ).pack(side="left", fill="x", expand=True, padx=(6, 0))

        # Full-width Gold Done button
        ctk.CTkButton(
            outer,
            text=tr("btn_done"),
            height=42,
            corner_radius=12,
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            font=ui_font(14, "bold"),
            command=self._close_config_modal,
        ).pack(fill="x", pady=(2, 0))

    def _modal_paste_and_add(self):
        try:
            text = self.clipboard_get().strip()
            if not text:
                messagebox.showinfo(tr("modal_config_title"), tr("dialog_clipboard_empty_msg"))
                return
            self.modal_url_entry.delete(0, "end")
            self.modal_url_entry.insert(0, text)
            self._import_subscription_async(text, "")
        except Exception as e:
            messagebox.showerror(tr("dialog_parse_err_title"), tr("dialog_clipboard_err_msg", error=e))

    def _modal_add_from_entry(self):
        raw = self.modal_url_entry.get().strip()
        if not raw:
            messagebox.showwarning(tr("dialog_add_sub_failed_title"), tr("dialog_empty_sub_msg"))
            return
        self._import_subscription_async(raw, "")

    def _close_config_modal(self):
        if self.config_modal and self.config_modal.winfo_exists():
            self.config_modal.destroy()
        self.config_modal = None
        self.refresh_all_server_views()

    def on_sub_dropdown_changed(self, choice):
        subs = self.data.get("subscriptions", [])
        if choice == tr("all_subs_option"):
            active_id = "all"
        else:
            active_id = self._sub_label_to_id.get(choice, "all")

        self.data["active_sub_id"] = active_id
        self.data["servers"] = get_combined_servers(subs, active_id)
        save_servers(self.data.get("url", ""), self.data["servers"], active_sub_id=active_id)
        self.refresh_all_server_views()

    def on_server_dropdown_changed(self, choice):
        self.selected_server_label = choice
        if choice == tr("auto_best_server"):
            if hasattr(self, "ping_lbl") and self.ping_lbl.winfo_exists():
                self.ping_lbl.configure(text=tr("latency_none"), text_color=ACCENT_YELLOW)
        else:
            srv = self._find_server_by_display_tag(choice)
            if srv and hasattr(self, "ping_lbl") and self.ping_lbl.winfo_exists():
                ms = self.ping_results.get(get_server_key(srv))
                if ms and ms > 0:
                    color = ACCENT_GREEN if ms < 250 else ACCENT_YELLOW
                    self.ping_lbl.configure(text=tr("latency_text", ms=ms), text_color=color)
                else:
                    self.ping_lbl.configure(text=tr("latency_none"), text_color=ACCENT_YELLOW)
        if hasattr(self, "status_sublabel") and self.status_sublabel.winfo_exists():
            self.status_sublabel.configure(text=self._format_simple_sub_status())

    def _find_server_by_display_tag(self, label: str):
        for s in self.data.get("servers", []):
            disp = s.get("full_display_tag") or f"[{s.get('type', 'vless').upper()}] {s.get('tag', 'Node')}"
            if disp == label:
                return s
        return None
