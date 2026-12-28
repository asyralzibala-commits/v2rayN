import os
import subprocess
import sys
import threading
import time
from tkinter import messagebox

import customtkinter as ctk

from core.i18n import tr
from core.paths import get_data_dir
from core.subscription import save_servers
from core.version import CURRENT_VERSION
from ui.theme import (
    ACCENT_GREEN,
    ACCENT_YELLOW,
    ACCENT_YELLOW_HOVER,
    ACCENT_YELLOW_SOFT,
    BG_DARK,
    BORDER_GOLD_MUTED,
    BORDER_HOVER,
    BORDER_SUBTLE,
    SURFACE_ELEVATED,
    SURFACE_HOVER,
    TEXT_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    mono_font,
    ui_font,
)


class SettingsToolsMixin:
    """Routing, Components & Updates, and Tools tabs."""

    def setup_routing_tab(self):
        # Card 1: Traffic Routing Mode
        routing_card = ctk.CTkFrame(
            self.tab_routing,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        routing_card.pack(fill="x", padx=2, pady=(0, 12))

        ctk.CTkLabel(
            routing_card,
            text=tr("routing_title"),
            font=ui_font(14, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(14, 10))

        self.routing_var = ctk.StringVar(value=self.settings.get("routing_mode", "global"))
        for val, key in (("global", "routing_global"), ("bypass_iran", "routing_bypass_iran")):
            ctk.CTkRadioButton(
                routing_card,
                text=tr(key),
                variable=self.routing_var,
                value=val,
                font=ui_font(12),
                text_color=TEXT_PRIMARY,
                fg_color=ACCENT_YELLOW,
                hover_color=ACCENT_YELLOW_HOVER,
                border_color=BORDER_HOVER,
                command=self._save_routing_settings,
            ).pack(anchor="w", padx=18, pady=7)

        ctk.CTkFrame(routing_card, fg_color="transparent", height=10).pack()

        # Card 2: Tunnel & Anti-Censorship
        tunnel_card = ctk.CTkFrame(
            self.tab_routing,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        tunnel_card.pack(fill="x", padx=2, pady=(0, 10))

        ctk.CTkLabel(
            tunnel_card,
            text=tr("routing_tunnel_title"),
            font=ui_font(14, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(14, 10))

        self.tun_mode_var = ctk.BooleanVar(value=(self.settings.get("tunnel_mode", "tun") == "tun"))
        ctk.CTkSwitch(
            tunnel_card,
            text=tr("routing_tun_toggle"),
            variable=self.tun_mode_var,
            font=ui_font(12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_YELLOW,
            button_color=TEXT_PRIMARY,
            button_hover_color=ACCENT_YELLOW_HOVER,
            command=self._save_routing_settings,
        ).pack(anchor="w", padx=18, pady=8)

        self.fragment_var = ctk.BooleanVar(value=bool(self.settings.get("enable_fragment", False)))
        ctk.CTkSwitch(
            tunnel_card,
            text=tr("routing_fragment_toggle"),
            variable=self.fragment_var,
            font=ui_font(12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_YELLOW,
            button_color=TEXT_PRIMARY,
            button_hover_color=ACCENT_YELLOW_HOVER,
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
        scroll.pack(fill="both", expand=True, padx=0, pady=0)

        # Card 1: Core Components & PattN Engine
        comp_card = ctk.CTkFrame(
            scroll,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        comp_card.pack(fill="x", padx=2, pady=(0, 12))

        ctk.CTkLabel(
            comp_card,
            text=tr("components_title"),
            font=ui_font(14, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            comp_card,
            text=tr("components_desc"),
            font=ui_font(11),
            text_color=TEXT_MUTED,
            wraplength=600,
            justify=self._justify(),
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(0, 10))

        self.auto_update_components_var = ctk.BooleanVar(value=bool(self.settings.get("auto_update_components", True)))
        ctk.CTkSwitch(
            comp_card,
            text=tr("auto_comp_switch"),
            variable=self.auto_update_components_var,
            font=ui_font(12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_YELLOW,
            button_color=TEXT_PRIMARY,
            button_hover_color=ACCENT_YELLOW_HOVER,
            command=self._save_auto_comp_setting,
        ).pack(anchor="w", padx=16, pady=(0, 10))

        versions = self.updater.get_installed_component_versions()
        details_box = ctk.CTkFrame(
            comp_card,
            fg_color="#0E0C0A",
            corner_radius=10,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        details_box.pack(fill="x", padx=16, pady=(0, 10))
        self.comp_details_lbl = ctk.CTkLabel(
            details_box,
            text=versions["details_text"],
            font=mono_font(11),
            justify="left",
            anchor="w",
            text_color=TEXT_SECONDARY,
        )
        self.comp_details_lbl.pack(fill="x", padx=14, pady=10)

        last = self.updater.get_last_component_status()
        status_txt = tr("comp_status_updated", time=last["last_check_time"]) if last and last.get("last_check_time") else tr("comp_status_ready")
        self.comp_status_lbl = ctk.CTkLabel(
            comp_card,
            text=status_txt,
            font=ui_font(11, "bold"),
            text_color=ACCENT_GREEN,
            anchor="w",
        )
        self.comp_status_lbl.pack(fill="x", padx=16, pady=(0, 10))

        self.update_all_comp_btn = ctk.CTkButton(
            comp_card,
            text=tr("btn_update_components"),
            height=40,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            command=self.update_all_components_action,
        )
        self.update_all_comp_btn.pack(fill="x", padx=16, pady=(0, 14))

        # Card 2: Application Self-Updater
        app_card = ctk.CTkFrame(
            scroll,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        app_card.pack(fill="x", padx=2, pady=(0, 6))

        app_head = ctk.CTkFrame(app_card, fg_color="transparent")
        app_head.pack(fill="x", padx=16, pady=(14, 4))
        self.app_updater_title_lbl = ctk.CTkLabel(
            app_head,
            text=tr("app_updater_title"),
            font=ui_font(14, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        )
        self.app_updater_title_lbl.pack(side="left", fill="x", expand=True)

        app_ver_pill = ctk.CTkFrame(
            app_head,
            fg_color=ACCENT_YELLOW_SOFT,
            corner_radius=10,
            border_width=1,
            border_color=BORDER_GOLD_MUTED,
        )
        app_ver_pill.pack(side="right")
        ctk.CTkLabel(
            app_ver_pill,
            text=CURRENT_VERSION,
            font=ui_font(10, "bold"),
            text_color=ACCENT_YELLOW,
            padx=10,
            pady=2,
        ).pack()

        self.app_updater_desc_lbl = ctk.CTkLabel(
            app_card,
            text=tr("app_updater_desc"),
            font=ui_font(11),
            text_color=TEXT_MUTED,
            wraplength=600,
            justify=self._justify(),
            anchor=self._anchor(),
        )
        self.app_updater_desc_lbl.pack(fill="x", padx=16, pady=(0, 8))

        self.app_update_status_lbl = ctk.CTkLabel(
            app_card,
            text=tr("app_status_current", version=CURRENT_VERSION),
            font=ui_font(11, "bold"),
            text_color=TEXT_SECONDARY,
            anchor="w",
        )
        self.app_update_status_lbl.pack(fill="x", padx=16, pady=(0, 8))

        self.app_update_progress = ctk.CTkProgressBar(
            app_card,
            height=8,
            corner_radius=4,
            fg_color=SURFACE_ELEVATED,
            progress_color=ACCENT_YELLOW,
        )
        self.app_update_progress.set(0)
        self.app_update_progress.pack(fill="x", padx=16, pady=(0, 12))

        btns = ctk.CTkFrame(app_card, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=(0, 14))

        self.check_app_btn = ctk.CTkButton(
            btns,
            text=tr("btn_check_app_updates"),
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.check_app_updates_action,
        )
        self.check_app_btn.pack(side="left", fill="x", expand=True, padx=(0, 8))

        self.upgrade_app_btn = ctk.CTkButton(
            btns,
            text=tr("btn_upgrade_app"),
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            command=self.install_app_update_action,
        )
        self.upgrade_app_btn.pack(side="left", fill="x", expand=True)

    def _save_auto_comp_setting(self):
        val = self.auto_update_components_var.get()
        self.settings["auto_update_components"] = val
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"auto_update_components": val})

    def _set_comp_status_ui(self, msg: str):
        try:
            if hasattr(self, "comp_status_lbl") and self.comp_status_lbl.winfo_exists():
                self.comp_status_lbl.configure(text=msg)
        except Exception:
            pass

    def on_updater_status(self, msg: str):
        try:
            self.after(0, lambda m=msg: self._set_comp_status_ui(m))
        except Exception:
            pass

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
                elif res.get("error"):
                    messagebox.showerror(tr("dialog_update_failed_title"), res["error"])
                else:
                    messagebox.showinfo(tr("dialog_up_to_date_title"), tr("dialog_up_to_date_msg", version=CURRENT_VERSION))

            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _show_update_pill(self):
        try:
            if hasattr(self, "update_pill_btn") and self.update_pill_btn.winfo_exists():
                self.update_pill_btn.pack(side="left", padx=(8, 0))
        except Exception:
            pass

    def _bg_check_app_update(self):
        time.sleep(8)
        res = self.updater.check_app_self_update()
        self.pending_app_update = res
        if res.get("update_available"):
            try:
                self.after(0, self._show_update_pill)
            except Exception:
                pass

    def on_header_update_clicked(self):
        self._switch_to_advanced(tab_key="components")

    def setup_tools_tab(self):
        card = ctk.CTkFrame(
            self.tab_tools,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        card.pack(fill="x", padx=2, pady=(0, 12))

        ctk.CTkLabel(
            card,
            text=tr("tools_title"),
            font=ui_font(14, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(16, 6))
        ctk.CTkLabel(
            card,
            text=tr("tools_desc"),
            font=ui_font(11),
            text_color=TEXT_MUTED,
            wraplength=600,
            justify=self._justify(),
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(0, 16))

        ctk.CTkButton(
            card,
            text=tr("btn_launch_patten"),
            height=44,
            corner_radius=10,
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            font=ui_font(13, "bold"),
            command=self.launch_v2rayn_gui,
        ).pack(fill="x", padx=16, pady=(0, 10))

        ctk.CTkButton(
            card,
            text=tr("btn_open_logs"),
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.open_logs_folder,
        ).pack(fill="x", padx=16, pady=(0, 16))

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
