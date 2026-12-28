import os
import subprocess
import sys
import threading
import time
from tkinter import messagebox

import customtkinter as ctk

from core.i18n import tr
from core.paths import get_data_dir
from core.subscription import AETHER_SCAN_MODES, create_aether_server, save_servers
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
    SCROLLBAR_HOVER,
    SCROLLBAR_THUMB,
    SURFACE_CARD_ALT,
    SURFACE_COLOR,
    SURFACE_ELEVATED,
    SURFACE_HOVER,
    SURFACE_WELL,
    TEXT_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    TEXT_SECONDARY,
    mono_font,
    ui_font,
)
from ui.widgets import attach_focus_ring


class SettingsToolsMixin:
    """Routing, Components & Updates, and Tools tabs."""

    def setup_routing_tab(self):
        scroll = ctk.CTkScrollableFrame(
            self.tab_routing,
            fg_color="transparent",
            scrollbar_button_color=SCROLLBAR_THUMB,
            scrollbar_button_hover_color=SCROLLBAR_HOVER,
        )
        scroll.pack(fill="both", expand=True, padx=0, pady=0)

        # Card 1: Traffic Routing Mode
        routing_card = ctk.CTkFrame(
            scroll,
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
            opt_card = ctk.CTkFrame(
                routing_card,
                fg_color=SURFACE_CARD_ALT,
                corner_radius=10,
                border_width=1,
                border_color=BORDER_SUBTLE,
            )
            opt_card.pack(fill="x", padx=16, pady=(0, 8))
            ctk.CTkRadioButton(
                opt_card,
                text=tr(key),
                variable=self.routing_var,
                value=val,
                font=ui_font(12),
                text_color=TEXT_PRIMARY,
                fg_color=ACCENT_YELLOW,
                hover_color=ACCENT_YELLOW_HOVER,
                border_color=BORDER_HOVER,
                command=self._save_routing_settings,
            ).pack(anchor=self._anchor(), padx=12, pady=9)

        ctk.CTkFrame(routing_card, fg_color="transparent", height=6).pack()

        # Card 2: Tunnel & Anti-Censorship
        tunnel_card = ctk.CTkFrame(
            scroll,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        tunnel_card.pack(fill="x", padx=2, pady=(0, 12))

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
        ).pack(anchor=self._anchor(), padx=18, pady=(4, 10))

        ctk.CTkFrame(tunnel_card, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(fill="x", padx=16, pady=(0, 10))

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
        ).pack(anchor=self._anchor(), padx=18, pady=(2, 8))

        self._frag_preset_map = {
            tr("frag_preset_standard"): "standard",
            tr("frag_preset_aggressive"): "aggressive",
            tr("frag_preset_extreme"): "extreme",
            tr("frag_preset_custom"): "custom",
        }
        self._frag_preset_rev = {v: k for k, v in self._frag_preset_map.items()}
        cur_preset = str(self.settings.get("fragment_preset") or "standard").lower()
        if cur_preset not in self._frag_preset_rev:
            cur_preset = "standard"

        preset_row = ctk.CTkFrame(tunnel_card, fg_color="transparent")
        preset_row.pack(fill="x", padx=18, pady=(0, 10))
        ctk.CTkLabel(
            preset_row,
            text=tr("routing_fragment_preset_lbl"),
            font=ui_font(12),
            text_color=TEXT_SECONDARY,
        ).pack(side="left", padx=(0, 10))
        self.frag_preset_var = ctk.StringVar(value=self._frag_preset_rev[cur_preset])
        self.frag_preset_menu = ctk.CTkOptionMenu(
            preset_row,
            values=list(self._frag_preset_map.keys()),
            variable=self.frag_preset_var,
            height=34,
            corner_radius=9,
            font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            button_color=SURFACE_HOVER,
            button_hover_color=BORDER_HOVER,
            dropdown_fg_color=SURFACE_COLOR,
            dropdown_hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            command=self._on_fragment_preset_change,
        )
        self.frag_preset_menu.pack(side="left", fill="x", expand=True)

        self.frag_custom_row = ctk.CTkFrame(tunnel_card, fg_color="transparent")
        self.frag_packets_var = ctk.StringVar(value=str(self.settings.get("fragment_packets") or "tlshello"))
        self.frag_length_var = ctk.StringVar(value=str(self.settings.get("fragment_length") or "100-200"))
        self.frag_interval_var = ctk.StringVar(value=str(self.settings.get("fragment_interval") or "10-20"))

        for lbl_key, var, pad_r in (
            ("frag_packets_lbl", self.frag_packets_var, 8),
            ("frag_length_lbl", self.frag_length_var, 8),
            ("frag_interval_lbl", self.frag_interval_var, 0),
        ):
            col = ctk.CTkFrame(self.frag_custom_row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, padx=(0, pad_r))
            ctk.CTkLabel(
                col,
                text=tr(lbl_key),
                font=ui_font(11),
                text_color=TEXT_MUTED,
                anchor="w",
            ).pack(fill="x", pady=(0, 2))
            entry = ctk.CTkEntry(
                col,
                textvariable=var,
                height=32,
                font=mono_font(11),
                fg_color=SURFACE_ELEVATED,
                border_color=BORDER_SUBTLE,
                text_color=TEXT_PRIMARY,
            )
            entry.pack(fill="x")
            attach_focus_ring(entry)
            entry.bind("<FocusOut>", lambda _e: self._save_routing_settings(), add="+")
            entry.bind("<Return>", lambda _e: self._save_routing_settings())

        if cur_preset == "custom":
            self.frag_custom_row.pack(fill="x", padx=18, pady=(0, 10))

        ctk.CTkFrame(tunnel_card, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(fill="x", padx=16, pady=(2, 10))

        self.mux_var = ctk.BooleanVar(value=bool(self.settings.get("enable_mux", False)))
        ctk.CTkSwitch(
            tunnel_card,
            text=tr("routing_mux_toggle"),
            variable=self.mux_var,
            font=ui_font(12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_YELLOW,
            button_color=TEXT_PRIMARY,
            button_hover_color=ACCENT_YELLOW_HOVER,
            command=self._save_routing_settings,
        ).pack(anchor=self._anchor(), padx=18, pady=(2, 6))

        self.noise_var = ctk.BooleanVar(value=bool(self.settings.get("enable_noise", False)))
        ctk.CTkSwitch(
            tunnel_card,
            text=tr("routing_noise_toggle"),
            variable=self.noise_var,
            font=ui_font(12),
            text_color=TEXT_PRIMARY,
            progress_color=ACCENT_YELLOW,
            button_color=TEXT_PRIMARY,
            button_hover_color=ACCENT_YELLOW_HOVER,
            command=self._save_routing_settings,
        ).pack(anchor=self._anchor(), padx=18, pady=(4, 14))

        # Card 3: Aether Emergency Core (Cloudflare WARP / MASQUE)
        aether_card = ctk.CTkFrame(
            scroll,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        aether_card.pack(fill="x", padx=2, pady=(0, 10))

        ctk.CTkLabel(
            aether_card,
            text=tr("aether_card_title"),
            font=ui_font(14, "bold"),
            text_color=ACCENT_YELLOW,
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(14, 4))
        ctk.CTkLabel(
            aether_card,
            text=tr("aether_card_desc"),
            font=ui_font(11),
            text_color=TEXT_MUTED,
            wraplength=600,
            justify=self._justify(),
            anchor=self._anchor(),
        ).pack(fill="x", padx=16, pady=(0, 12))

        self._aether_mode_map = {
            tr("aether_mode_masque"): "masque",
            tr("aether_mode_gool"): "gool",
            tr("aether_mode_mim"): "mim",
            tr("aether_mode_wg"): "wg",
        }
        self._aether_mode_rev = {v: k for k, v in self._aether_mode_map.items()}
        cur_aether_mode = str(self.settings.get("aether_mode") or "masque").lower()
        if cur_aether_mode not in self._aether_mode_rev:
            cur_aether_mode = "masque"
        cur_aether_scan = str(self.settings.get("aether_scan") or "balanced").lower()
        if cur_aether_scan not in AETHER_SCAN_MODES:
            cur_aether_scan = "balanced"

        opts_row = ctk.CTkFrame(aether_card, fg_color="transparent")
        opts_row.pack(fill="x", padx=16, pady=(0, 12))

        mode_col = ctk.CTkFrame(opts_row, fg_color="transparent")
        mode_col.pack(side="left", fill="x", expand=True, padx=(0, 8))
        ctk.CTkLabel(
            mode_col,
            text=tr("aether_mode_lbl"),
            font=ui_font(11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 3))
        self.aether_mode_var = ctk.StringVar(value=self._aether_mode_rev[cur_aether_mode])
        ctk.CTkOptionMenu(
            mode_col,
            values=list(self._aether_mode_map.keys()),
            variable=self.aether_mode_var,
            height=34,
            corner_radius=9,
            font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            button_color=SURFACE_HOVER,
            button_hover_color=BORDER_HOVER,
            dropdown_fg_color=SURFACE_COLOR,
            dropdown_hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            command=lambda _v: self._save_routing_settings(),
        ).pack(fill="x")

        scan_col = ctk.CTkFrame(opts_row, fg_color="transparent")
        scan_col.pack(side="left", fill="x", expand=True)
        ctk.CTkLabel(
            scan_col,
            text=tr("aether_scan_lbl"),
            font=ui_font(11),
            text_color=TEXT_SECONDARY,
            anchor="w",
        ).pack(fill="x", pady=(0, 3))
        self.aether_scan_var = ctk.StringVar(value=cur_aether_scan)
        ctk.CTkOptionMenu(
            scan_col,
            values=list(AETHER_SCAN_MODES),
            variable=self.aether_scan_var,
            height=34,
            corner_radius=9,
            font=ui_font(12),
            fg_color=SURFACE_ELEVATED,
            button_color=SURFACE_HOVER,
            button_hover_color=BORDER_HOVER,
            dropdown_fg_color=SURFACE_COLOR,
            dropdown_hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            command=lambda _v: self._save_routing_settings(),
        ).pack(fill="x")

        aether_btns = ctk.CTkFrame(aether_card, fg_color="transparent")
        aether_btns.pack(fill="x", padx=16, pady=(0, 14))

        ctk.CTkButton(
            aether_btns,
            text=tr("btn_connect_aether"),
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=ACCENT_YELLOW,
            hover_color=ACCENT_YELLOW_HOVER,
            text_color=TEXT_DARK,
            command=self._connect_aether_action,
        ).pack(side="left", fill="x", expand=True, padx=(0, 8))

        ctk.CTkButton(
            aether_btns,
            text=tr("btn_save_aether"),
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=SURFACE_ELEVATED,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self._save_aether_server_action,
        ).pack(side="left", fill="x", expand=True)

    def _on_fragment_preset_change(self, _choice=None):
        preset = self._frag_preset_map.get(self.frag_preset_var.get(), "standard")
        if hasattr(self, "frag_custom_row") and self.frag_custom_row.winfo_exists():
            if preset == "custom":
                self.frag_custom_row.pack(fill="x", padx=18, pady=(0, 12))
            else:
                self.frag_custom_row.pack_forget()
        self._save_routing_settings()

    def _selected_aether_params(self):
        mode = self._aether_mode_map.get(self.aether_mode_var.get(), "masque") if hasattr(self, "aether_mode_var") else self.settings.get("aether_mode", "masque")
        scan = self.aether_scan_var.get() if hasattr(self, "aether_scan_var") else self.settings.get("aether_scan", "balanced")
        return mode, scan

    def _connect_aether_action(self):
        self._save_routing_settings()
        mode, scan = self._selected_aether_params()
        srv = create_aether_server(mode=mode, scan=scan)
        self.toggle_connection(explicit_server=srv)

    def _save_aether_server_action(self):
        self._save_routing_settings()
        mode, scan = self._selected_aether_params()
        srv = create_aether_server(mode=mode, scan=scan)
        subs = list(self.data.get("subscriptions") or [])
        aether_sub = next((s for s in subs if isinstance(s, dict) and s.get("id") == "aether_emergency"), None)
        if aether_sub is None:
            aether_sub = {
                "id": "aether_emergency",
                "name": "Aether Emergency",
                "url": f"aether://{mode}?scan={scan}",
                "servers": [srv],
                "updated_at": time.strftime("%Y-%m-%d %H:%M"),
                "enabled": True,
            }
            subs.append(aether_sub)
        else:
            existing = list(aether_sub.get("servers") or [])
            replaced = False
            for idx, item in enumerate(existing):
                if isinstance(item, dict) and item.get("tag") == srv["tag"]:
                    existing[idx] = srv
                    replaced = True
                    break
            if not replaced:
                existing.append(srv)
            aether_sub["servers"] = existing
            aether_sub["url"] = f"aether://{mode}?scan={scan}"
            aether_sub["updated_at"] = time.strftime("%Y-%m-%d %H:%M")
            aether_sub["enabled"] = True

        self.data["subscriptions"] = subs
        save_servers(self.data.get("url", ""), self.data.get("servers", []), subscriptions=subs)
        if hasattr(self, "refresh_all_server_views"):
            self.refresh_all_server_views()
        messagebox.showinfo(tr("dialog_aether_saved_title"), tr("dialog_aether_saved_msg", tag=srv["tag"]))

    def _save_routing_settings(self):
        updates = {
            "routing_mode": self.routing_var.get(),
            "tunnel_mode": "tun" if self.tun_mode_var.get() else "proxy",
            "enable_fragment": self.fragment_var.get(),
        }
        if hasattr(self, "frag_preset_var") and hasattr(self, "_frag_preset_map"):
            updates["fragment_preset"] = self._frag_preset_map.get(self.frag_preset_var.get(), "standard")
        if hasattr(self, "frag_packets_var"):
            updates["fragment_packets"] = self.frag_packets_var.get().strip() or "tlshello"
        if hasattr(self, "frag_length_var"):
            updates["fragment_length"] = self.frag_length_var.get().strip() or "100-200"
        if hasattr(self, "frag_interval_var"):
            updates["fragment_interval"] = self.frag_interval_var.get().strip() or "10-20"
        if hasattr(self, "aether_mode_var") and hasattr(self, "_aether_mode_map"):
            updates["aether_mode"] = self._aether_mode_map.get(self.aether_mode_var.get(), "masque")
        if hasattr(self, "aether_scan_var"):
            updates["aether_scan"] = self.aether_scan_var.get().strip().lower() or "balanced"
        if hasattr(self, "mux_var"):
            updates["enable_mux"] = bool(self.mux_var.get())
        if hasattr(self, "noise_var"):
            updates["enable_noise"] = bool(self.noise_var.get())
        self.settings.update(updates)
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings=updates)

    def setup_components_tab(self):
        scroll = ctk.CTkScrollableFrame(
            self.tab_components,
            fg_color="transparent",
            scrollbar_button_color=SCROLLBAR_THUMB,
            scrollbar_button_hover_color=SCROLLBAR_HOVER,
        )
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
        ).pack(anchor=self._anchor(), padx=16, pady=(0, 10))

        versions = self.updater.get_installed_component_versions()
        details_box = ctk.CTkFrame(
            comp_card,
            fg_color=SURFACE_WELL,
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
            anchor=self._anchor(),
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
            anchor=self._anchor(),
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

        has_pending_update = bool(self.pending_app_update and self.pending_app_update.get("update_available"))
        self.upgrade_app_btn = ctk.CTkButton(
            btns,
            text=tr("btn_upgrade_app"),
            height=38,
            corner_radius=10,
            font=ui_font(12, "bold"),
            fg_color=ACCENT_YELLOW if has_pending_update else SURFACE_ELEVATED,
            hover_color=ACCENT_YELLOW_HOVER if has_pending_update else SURFACE_HOVER,
            text_color=TEXT_DARK if has_pending_update else TEXT_SECONDARY,
            border_width=0 if has_pending_update else 1,
            border_color=BORDER_SUBTLE,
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
                    if hasattr(self, "upgrade_app_btn") and self.upgrade_app_btn.winfo_exists():
                        self.upgrade_app_btn.configure(
                            fg_color=ACCENT_YELLOW,
                            hover_color=ACCENT_YELLOW_HOVER,
                            text_color=TEXT_DARK,
                            border_width=0,
                        )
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
        ).pack(fill="x", padx=16, pady=(0, 14))

        ctk.CTkFrame(card, height=1, fg_color=BORDER_SUBTLE, corner_radius=0).pack(fill="x", padx=16, pady=(0, 14))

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
        ok, msg = self.vpn.launch_advanced_patten(data=self.data)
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
