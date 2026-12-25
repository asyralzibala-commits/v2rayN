import ctypes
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
from core.paths import get_asset_path, get_base_dir, get_data_dir
from core.ping import get_server_key, ping_servers
from core.shapes import (
    render_circle_logo,
    render_pinched_pill,
    render_squircle,
    render_starburst,
)
from core.subscription import (
    fetch_subscription,
    get_combined_servers,
    load_servers,
    save_servers,
)
from core.updater import AutoUpdater, CURRENT_VERSION
from core.vpn import VPNManager, cleanup_stale_system_proxy

# Anita VPN — Luxury Obsidian & Gold Design System
BG_DARK = "#0A0908"
SURFACE_COLOR = "#13110E"
SURFACE_ELEVATED = "#1C1914"
SURFACE_HOVER = "#26221B"
SURFACE_CARD_ALT = "#16130F"
BORDER_SUBTLE = "#2B261E"
BORDER_HOVER = "#473E2D"
BORDER_GOLD_MUTED = "#5E4D14"
BORDER_GREEN_MUTED = "#1F6E42"
ACCENT_YELLOW = "#FFD000"
ACCENT_YELLOW_HOVER = "#FFE152"
ACCENT_YELLOW_SOFT = "#261F0B"
ACCENT_GREEN = "#2ECC71"
ACCENT_GREEN_HOVER = "#47E388"
ACCENT_GREEN_SOFT = "#0E2618"
ACCENT_RED = "#FF5252"
ACCENT_RED_SOFT = "#291212"
ACCENT_RED_HOVER = "#3D1919"
TEXT_PRIMARY = "#F6F3EC"
TEXT_SECONDARY = "#C9C2B5"
TEXT_MUTED = "#8E877A"
TEXT_DARK = "#0A0908"

PROTO_BADGE_STYLES = {
    "vless": ("#1E2B3A", "#60A5FA", "VLESS"),
    "vmess": ("#2B1F3A", "#C084FC", "VMESS"),
    "trojan": ("#332412", "#FBBF24", "TROJAN"),
    "hysteria2": ("#132E24", "#34D399", "HY2"),
    "hy2": ("#132E24", "#34D399", "HY2"),
    "tuic": ("#142A33", "#22D3EE", "TUIC"),
    "shadowsocks": ("#2D1F28", "#F472B6", "SS"),
    "ss": ("#2D1F28", "#F472B6", "SS"),
}

CHECK_ENDPOINTS = [
    "http://cp.cloudflare.com/generate_204",
    "http://www.google.com/generate_204",
    "https://api.ipify.org?format=json",
]

ctk.set_appearance_mode("dark")
ctk.set_default_color_theme("dark-blue")


def ui_font(size: int, weight: str = "normal"):
    if sys.platform == "win32":
        return ctk.CTkFont(family="Segoe UI", size=size, weight=weight)
    return ctk.CTkFont(size=size, weight=weight)


def mono_font(size: int, weight: str = "normal"):
    if sys.platform == "win32":
        return ctk.CTkFont(family="Consolas", size=size, weight=weight)
    return ctk.CTkFont(family="monospace", size=size, weight=weight)


def _apply_dark_titlebar(window):
    """Applies immersive dark obsidian caption/border colors on Windows 10/11."""
    if sys.platform != "win32":
        return
    try:
        window.update_idletasks()
        hwnd = ctypes.windll.user32.GetParent(window.winfo_id())
        if not hwnd:
            hwnd = window.winfo_id()
        dwm = ctypes.windll.dwmapi.DwmSetWindowAttribute
        dark = ctypes.c_int(1)
        dwm(hwnd, 20, ctypes.byref(dark), ctypes.sizeof(dark))
        caption_color = ctypes.c_int(0x0008090A)  # BGR for #0A0908
        dwm(hwnd, 35, ctypes.byref(caption_color), ctypes.sizeof(caption_color))
        border_color = ctypes.c_int(0x001E262B)   # BGR for #2B261E
        dwm(hwnd, 34, ctypes.byref(border_color), ctypes.sizeof(border_color))
    except Exception:
        pass


class ExpressiveShapeButton(ctk.CTkFrame):
    """Clickable Material 3 Expressive shape button built on CTkLabel (supports compound='center')."""

    def __init__(
        self,
        master,
        text: str,
        image,
        hover_image=None,
        width: int = 200,
        height: int = 64,
        text_color: str = TEXT_DARK,
        font=None,
        command=None,
        bg_color: str = BG_DARK,
        **kwargs,
    ):
        super().__init__(master, width=width, height=height, fg_color=bg_color, corner_radius=0, **kwargs)
        self.pack_propagate(False)
        self._normal_image = image
        self._hover_image = hover_image if hover_image is not None else image
        self._command = command
        self._is_hovered = False
        self._animating = False

        self._lbl = ctk.CTkLabel(
            self,
            text=text,
            image=self._normal_image,
            compound="center",
            width=width,
            height=height,
            fg_color=bg_color,
            text_color=text_color,
            font=font,
            cursor="hand2",
        )
        self._lbl.pack(fill="both", expand=True)

        targets = [self, self._lbl]
        if hasattr(self._lbl, "_label"):
            targets.append(self._lbl._label)
        for widget in targets:
            widget.bind("<Button-1>", self._on_click)
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def _on_click(self, _event=None):
        if self._command:
            self._command()

    def _on_enter(self, _event=None):
        self._is_hovered = True
        if not self._animating and self._hover_image is not None:
            self._lbl.configure(image=self._hover_image)

    def _on_leave(self, _event=None):
        self._is_hovered = False
        if not self._animating and self._normal_image is not None:
            self._lbl.configure(image=self._normal_image)

    def configure_button(self, text=None, image=None, hover_image=None, text_color=None):
        if image is not None:
            self._normal_image = image
        if hover_image is not None:
            self._hover_image = hover_image
        lbl_kwargs = {}
        if text is not None:
            lbl_kwargs["text"] = text
        if text_color is not None:
            lbl_kwargs["text_color"] = text_color
        if (image is not None or hover_image is not None) and not self._animating:
            lbl_kwargs["image"] = self._hover_image if self._is_hovered else self._normal_image
        if lbl_kwargs:
            self._lbl.configure(**lbl_kwargs)

    def set_animating(self, active: bool):
        self._animating = bool(active)

    def set_frame_image(self, image):
        """Sets an animation frame image without overwriting hover logic."""
        self._lbl.configure(image=image)


class AnitaVPNApp(ctk.CTk):
    def __init__(self):
        super().__init__()

        self.data = load_servers()
        self.settings = self.data.get("settings", {})
        set_language(self.settings.get("language", "fa"))

        self.vpn = VPNManager()
        cleanup_stale_system_proxy()
        self.updater = AutoUpdater(on_status_callback=self.on_updater_status)

        self.is_connected = False
        self.is_connecting = False
        self._conn_gen = 0
        self._cancel_event = threading.Event()
        self._is_downloading_update = False
        self._sub_label_to_id = {}
        self.low_speed_mode = False
        self.active_connected_server = None
        self.ping_results = {}
        self.pending_app_update = None
        self.tray_icon = None
        self.selected_server_label = tr("auto_best_server")
        self.config_modal = None
        self._anim_after_id = None
        self._anim_frame = 0
        self._active_adv_tab = "servers"
        self._adv_tab_buttons = {}
        self._adv_tab_frames = {}

        is_adv_init = bool(self.settings.get("advanced_mode", False))
        self.title(tr("app_title", version=CURRENT_VERSION))
        self.geometry("740x760" if is_adv_init else "440x680")
        self.minsize(400, 600)
        self.configure(fg_color=BG_DARK)
        self.after(10, lambda: _apply_dark_titlebar(self))

        # Window icon
        ico_path = get_asset_path(os.path.join("assets", "app.ico"))
        if os.path.isfile(ico_path):
            try:
                self.iconbitmap(ico_path)
            except Exception:
                pass

        # Pre-render Material 3 Expressive high-DPI shapes
        self._init_expressive_assets()

        self.protocol("WM_DELETE_WINDOW", self.on_close)

        self.setup_ui()
        self.setup_tray()

        # Background tasks
        if self.settings.get("auto_update_components", True):
            self.updater.start_background_sync(interval_hours=6)
        self.start_periodic_sub_sync()
        threading.Thread(target=self._bg_check_app_update, daemon=True).start()

    def _find_logo_path(self):
        for name in ("logo.png", "anita_icon.png"):
            p = get_asset_path(os.path.join("assets", name))
            if os.path.isfile(p):
                return p
        return None

    def _init_expressive_assets(self):
        logo_path = self._find_logo_path()

        # 1. Top circular Anita gold logo medallion (104x104, idle gold & connected emerald glow)
        medallion_pil = render_circle_logo(
            104,
            bg_color=ACCENT_YELLOW,
            logo_path=logo_path,
            output_scale=2,
            glow_color=ACCENT_YELLOW,
        )
        medallion_conn_pil = render_circle_logo(
            104,
            bg_color=ACCENT_YELLOW,
            logo_path=logo_path,
            ring_color=ACCENT_GREEN,
            output_scale=2,
            glow_color=ACCENT_GREEN,
        )
        self.img_logo_medallion = ctk.CTkImage(light_image=medallion_pil, dark_image=medallion_pil, size=(104, 104))
        self.img_logo_medallion_connected = ctk.CTkImage(
            light_image=medallion_conn_pil, dark_image=medallion_conn_pil, size=(104, 104)
        )

        # 2. Squircle "Choose configuration / link" (300x54, sculpted obsidian glass)
        sq_norm = render_squircle(
            300,
            54,
            fill="#181511",
            fill_bottom="#12100D",
            border_color="#352E23",
            border_width=2,
            output_scale=2,
            highlight=True,
        )
        sq_hov = render_squircle(
            300,
            54,
            fill="#221E18",
            fill_bottom="#181511",
            border_color=ACCENT_YELLOW,
            border_width=2,
            output_scale=2,
            highlight=True,
        )
        self.img_squircle = ctk.CTkImage(light_image=sq_norm, dark_image=sq_norm, size=(300, 54))
        self.img_squircle_hover = ctk.CTkImage(light_image=sq_hov, dark_image=sq_hov, size=(300, 54))

        # 3. Hero scalloped starburst Connect button (180x180) — 24 rotating frames for smooth connecting animation
        self.img_star_frames = []
        for i in range(24):
            frame_pil = render_starburst(
                180,
                fill=ACCENT_YELLOW,
                fill_top="#FFE866",
                fill_bottom="#E0A200",
                lobes=10,
                amplitude=0.105,
                angle_deg=i * 1.5,
                output_scale=2,
                glow_color=ACCENT_YELLOW,
                inner_ring=True,
            )
            self.img_star_frames.append(ctk.CTkImage(light_image=frame_pil, dark_image=frame_pil, size=(180, 180)))

        star_hov = render_starburst(
            180,
            fill="#FFE14D",
            fill_top="#FFF08A",
            fill_bottom="#F0B400",
            lobes=10,
            amplitude=0.105,
            angle_deg=0.0,
            output_scale=2,
            glow_color=ACCENT_YELLOW,
            inner_ring=True,
        )
        self.img_star_hover = ctk.CTkImage(light_image=star_hov, dark_image=star_hov, size=(180, 180))

        star_conn = render_starburst(
            180,
            fill=ACCENT_GREEN,
            fill_top="#4AE68B",
            fill_bottom="#1CA654",
            lobes=10,
            amplitude=0.105,
            angle_deg=0.0,
            ring_color=ACCENT_YELLOW,
            ring_width=4,
            output_scale=2,
            glow_color=ACCENT_GREEN,
            inner_ring=True,
        )
        star_conn_hov = render_starburst(
            180,
            fill="#3AD97E",
            fill_top="#64F0A0",
            fill_bottom="#22B861",
            lobes=10,
            amplitude=0.105,
            angle_deg=0.0,
            ring_color=ACCENT_YELLOW_HOVER,
            ring_width=4,
            output_scale=2,
            glow_color=ACCENT_GREEN_HOVER,
            inner_ring=True,
        )
        self.img_star_connected = ctk.CTkImage(light_image=star_conn, dark_image=star_conn, size=(180, 180))
        self.img_star_connected_hover = ctk.CTkImage(light_image=star_conn_hov, dark_image=star_conn_hov, size=(180, 180))

        # 4. Pinched hourglass "Advanced" button (196x48)
        pp_norm = render_pinched_pill(
            196,
            48,
            fill="#16130F",
            fill_bottom="#110F0C",
            border_color="#332D22",
            border_width=2,
            pinch=0.075,
            output_scale=2,
            highlight=True,
        )
        pp_hov = render_pinched_pill(
            196,
            48,
            fill="#211D17",
            fill_bottom="#171410",
            border_color=ACCENT_YELLOW,
            border_width=2,
            pinch=0.075,
            output_scale=2,
            highlight=True,
        )
        self.img_pinched = ctk.CTkImage(light_image=pp_norm, dark_image=pp_norm, size=(196, 48))
        self.img_pinched_hover = ctk.CTkImage(light_image=pp_hov, dark_image=pp_hov, size=(196, 48))

    def _is_rtl(self):
        return get_language() == "fa"

    def _anchor(self):
        return "e" if self._is_rtl() else "w"

    def _justify(self):
        return "right" if self._is_rtl() else "left"

    def attach_context_menu(self, widget):
        """Attaches right-click Cut/Copy/Paste/Select All context menu to an entry widget."""
        parent = widget.winfo_toplevel()
        menu = Menu(parent, tearoff=0, bg=SURFACE_ELEVATED, fg=TEXT_PRIMARY, activebackground=ACCENT_YELLOW, activeforeground=TEXT_DARK)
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
        self._stop_starburst_animation()
        if self.config_modal:
            try:
                if self.config_modal.winfo_exists():
                    self.config_modal.destroy()
            except Exception:
                pass
            self.config_modal = None
        for child in self.winfo_children():
            child.destroy()

        self.title(tr("app_title", version=CURRENT_VERSION))
        is_adv = bool(self.settings.get("advanced_mode", False))

        # Polished obsidian header bar
        header = ctk.CTkFrame(self, fg_color=BG_DARK if not is_adv else SURFACE_COLOR, corner_radius=0, height=54)
        header.pack(fill="x")
        header.pack_propagate(False)

        left_hdr = ctk.CTkFrame(header, fg_color="transparent")
        left_hdr.pack(side="left", padx=16, pady=11)

        if is_adv:
            ctk.CTkButton(
                left_hdr,
                text=tr("btn_back_simple"),
                height=30,
                width=118,
                corner_radius=15,
                font=ui_font(12, "bold"),
                fg_color=SURFACE_ELEVATED,
                hover_color=SURFACE_HOVER,
                text_color=ACCENT_YELLOW,
                border_width=1,
                border_color=BORDER_SUBTLE,
                command=self._switch_to_simple,
            ).pack(side="left", padx=(0, 8))

        version_pill = ctk.CTkFrame(
            left_hdr,
            fg_color=SURFACE_CARD_ALT,
            corner_radius=13,
            border_width=1,
            border_color=BORDER_SUBTLE,
        )
        version_pill.pack(side="left")
        ctk.CTkLabel(
            version_pill,
            text=f"{CURRENT_VERSION} • PattN",
            font=ui_font(11, "bold"),
            text_color=ACCENT_YELLOW,
            padx=11,
            pady=3,
        ).pack()

        self.update_pill_btn = ctk.CTkButton(
            left_hdr,
            text=tr("update_pill"),
            width=82,
            height=26,
            font=ui_font(10, "bold"),
            fg_color=ACCENT_GREEN,
            hover_color=ACCENT_GREEN_HOVER,
            text_color=TEXT_DARK,
            corner_radius=13,
            command=self.on_header_update_clicked,
        )
        if self.pending_app_update and self.pending_app_update.get("update_available"):
            self.update_pill_btn.pack(side="left", padx=(8, 0))

        right_hdr = ctk.CTkFrame(header, fg_color="transparent")
        right_hdr.pack(side="right", padx=16, pady=11)

        lang_toggle_label = "EN" if get_language() == "fa" else "فارسی"
        self.lang_toggle_btn = ctk.CTkButton(
            right_hdr,
            text=lang_toggle_label,
            width=62,
            height=30,
            corner_radius=15,
            font=ui_font(11, "bold"),
            fg_color=SURFACE_CARD_ALT,
            hover_color=SURFACE_HOVER,
            text_color=TEXT_PRIMARY,
            border_width=1,
            border_color=BORDER_SUBTLE,
            command=self.toggle_language,
        )
        self.lang_toggle_btn.pack(side="right")
        self.lang_toggle_btn.bind("<Enter>", lambda _e: self.lang_toggle_btn.configure(border_color=ACCENT_YELLOW))
        self.lang_toggle_btn.bind("<Leave>", lambda _e: self.lang_toggle_btn.configure(border_color=BORDER_SUBTLE))

        if is_adv:
            ctk.CTkFrame(self, fg_color=BORDER_SUBTLE, height=1, corner_radius=0).pack(fill="x")

        # Main container
        self.content = ctk.CTkFrame(self, fg_color=BG_DARK, corner_radius=0)
        self.content.pack(fill="both", expand=True, padx=16, pady=(0, 14))

        if is_adv:
            self.setup_advanced_view()
        else:
            self.setup_simple_view()

    def toggle_language(self):
        was_auto = self.selected_server_label == tr("auto_best_server")
        lang_code = "en" if get_language() == "fa" else "fa"
        set_language(lang_code)
        if was_auto:
            self.selected_server_label = tr("auto_best_server")
        self.settings["language"] = lang_code
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"language": lang_code})
        self.setup_ui()

    def _switch_to_advanced(self, tab_key: str = None):
        if tab_key:
            self._active_adv_tab = tab_key
        self.settings["advanced_mode"] = True
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"advanced_mode": True})
        self.geometry("740x760")
        self.setup_ui()

    def _switch_to_simple(self):
        self.settings["advanced_mode"] = False
        save_servers(self.data.get("url", ""), self.data.get("servers", []), settings={"advanced_mode": False})
        self.geometry("440x680")
        self.setup_ui()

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

    # ------------------------------------------------------------------
    # Luxury Obsidian & Gold Simple View
    # ------------------------------------------------------------------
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

        # Hero area fills the remaining space above bottom_bar
        hero_area = ctk.CTkFrame(stack, fg_color=BG_DARK)
        hero_area.pack(side="top", fill="both", expand=True)

        # 1. Top Circular Anita Gold Medallion (swaps to emerald ring/glow when connected)
        logo_img = self.img_logo_medallion_connected if self.is_connected else self.img_logo_medallion
        self.logo_lbl = ctk.CTkLabel(hero_area, text="", image=logo_img, fg_color="transparent")
        self.logo_lbl.pack(pady=(8, 4))

        # 2. Letter-spaced wordmark
        ctk.CTkLabel(
            hero_area,
            text="A N I T A   V P N",
            font=ui_font(12, "bold"),
            text_color=TEXT_MUTED,
        ).pack(pady=(0, 6))

        # 3. Sleek Status Pill Card (dot + crisp label)
        border_col, dot_col, status_color = self._status_visual_state()
        status_key = "status_connected" if self.is_connected else ("status_connecting" if self.is_connecting else "status_disconnected")
        status_text = tr(status_key)
        if self.is_connected and self.low_speed_mode:
            status_text = f"{status_text} • {tr('status_low_speed_badge')}"

        self.status_card = ctk.CTkFrame(
            hero_area,
            fg_color=SURFACE_COLOR,
            corner_radius=18,
            border_width=1,
            border_color=border_col,
        )
        self.status_card.pack(pady=(0, 4))

        pill_inner = ctk.CTkFrame(self.status_card, fg_color="transparent")
        pill_inner.pack(padx=18, pady=5)

        self.status_dot = ctk.CTkLabel(
            pill_inner,
            text="●",
            font=ui_font(13, "bold"),
            text_color=dot_col,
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
            hero_area,
            text=self._format_simple_sub_status(),
            font=ui_font(12),
            text_color=TEXT_SECONDARY,
        )
        self.status_sublabel.pack(pady=(2, 10))

        # 5. Hero Scalloped Starburst Connect Button
        btn_text = tr("btn_disconnect") if self.is_connected else (tr("btn_cancel") if self.is_connecting else tr("btn_connect"))
        star_img = self.img_star_connected if self.is_connected else self.img_star_frames[0]
        star_hov = self.img_star_connected_hover if self.is_connected else self.img_star_hover

        self.connect_btn = ExpressiveShapeButton(
            hero_area,
            text=btn_text,
            image=star_img,
            hover_image=star_hov,
            width=180,
            height=180,
            font=ui_font(16, "bold"),
            text_color=TEXT_DARK,
            command=self.toggle_connection,
        )
        self.connect_btn.pack(pady=(2, 6))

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

    # ------------------------------------------------------------------
    # Quick Configuration & Link Picker Modal
    # ------------------------------------------------------------------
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
            button_color="#2E2715",
            button_hover_color="#3E341A",
            text_color=TEXT_PRIMARY,
            dropdown_fg_color=SURFACE_COLOR,
            dropdown_hover_color=SURFACE_HOVER,
            dropdown_text_color=TEXT_PRIMARY,
            command=self.on_sub_dropdown_changed,
        )
        self.sub_dropdown.pack(fill="x", padx=14, pady=(0, 12))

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
            button_color="#2E2715",
            button_hover_color="#3E341A",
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

    # ------------------------------------------------------------------
    # Advanced View (5 Tabs — Custom Crisp Pill Navigation Bar)
    # ------------------------------------------------------------------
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
        nav_inner.pack(fill="x", padx=4, pady=4)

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
                height=34,
                corner_radius=10,
                font=ui_font(12, "bold"),
                fg_color="transparent",
                hover_color=SURFACE_ELEVATED,
                text_color=TEXT_SECONDARY,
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
            border_color=ACCENT_RED,
            command=self.clear_all_servers,
        ).pack(side="left")

        self.servers_list_frame = ctk.CTkScrollableFrame(
            self.tab_servers,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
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
            row_border = BORDER_GREEN_MUTED if is_active_conn else (BORDER_GOLD_MUTED if is_selected else "#26211A")

            row = ctk.CTkFrame(
                self.servers_list_frame,
                fg_color=row_fg,
                corner_radius=10,
                border_width=1,
                border_color=row_border,
            )
            row.pack(fill="x", pady=4, padx=4)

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
            height=34,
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
            height=34,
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
            height=34,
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
        ).pack(anchor="w", padx=6, pady=(0, 8))

        self.subs_list_frame = ctk.CTkScrollableFrame(
            self.tab_subs,
            fg_color=BG_DARK,
            corner_radius=12,
            border_width=1,
            border_color=BORDER_SUBTLE,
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
                border_color="#26211A",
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
                border_color=ACCENT_RED,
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

    def install_app_update_action(self):
        if self._is_downloading_update:
            return
        if not self.pending_app_update or not self.pending_app_update.get("setup_url"):
            messagebox.showinfo(tr("dialog_update_avail_title"), tr("dialog_select_first"))
            return
        setup_url = self.pending_app_update["setup_url"]
        setup_size = self.pending_app_update.get("setup_size") or None
        latest = self.pending_app_update.get("latest_version", "")
        self._is_downloading_update = True

        if hasattr(self, "upgrade_app_btn") and self.upgrade_app_btn.winfo_exists():
            self.upgrade_app_btn.configure(state="disabled")
        if hasattr(self, "check_app_btn") and self.check_app_btn.winfo_exists():
            self.check_app_btn.configure(state="disabled")

        def worker():
            last_pct = [-1]
            try:
                def prog(pct):
                    if pct == last_pct[0]:
                        return
                    last_pct[0] = pct

                    def _upd(p=pct):
                        try:
                            if hasattr(self, "app_update_progress") and self.app_update_progress.winfo_exists():
                                self.app_update_progress.set(p / 100.0)
                            if hasattr(self, "app_update_status_lbl") and self.app_update_status_lbl.winfo_exists():
                                self.app_update_status_lbl.configure(text=tr("downloading_pct", version=latest, pct=p))
                        except Exception:
                            pass

                    self.after(0, _upd)

                installer_path = self.updater.download_app_update(
                    setup_url,
                    progress_cb=prog,
                    expected_size=setup_size,
                )

                def finish():
                    self._is_downloading_update = False
                    messagebox.showinfo(tr("dialog_update_ready_title"), tr("dialog_update_ready_msg"))
                    self._conn_gen += 1
                    self._cancel_event.set()
                    self.updater._stop_event.set()
                    self._stop_starburst_animation()
                    try:
                        self.vpn.stop()
                    except Exception:
                        pass
                    if self.tray_icon:
                        try:
                            self.tray_icon.stop()
                        except Exception:
                            pass
                    self.updater.launch_update_installer(installer_path, target_version=latest)
                    try:
                        self.destroy()
                    except Exception:
                        pass
                    try:
                        sys.stdout.flush()
                    except Exception:
                        pass
                    try:
                        sys.stderr.flush()
                    except Exception:
                        pass
                    os._exit(0)

                self.after(0, finish)
            except Exception as e:
                def fail(err=e):
                    self._is_downloading_update = False
                    if hasattr(self, "upgrade_app_btn") and self.upgrade_app_btn.winfo_exists():
                        self.upgrade_app_btn.configure(state="normal")
                    if hasattr(self, "check_app_btn") and self.check_app_btn.winfo_exists():
                        self.check_app_btn.configure(state="normal")
                    messagebox.showerror(tr("dialog_update_failed_title"), tr("dialog_update_failed_msg", error=err))

                self.after(0, fail)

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
        if hasattr(self, "ping_all_btn") and self.ping_all_btn.winfo_exists():
            self.ping_all_btn.configure(state="disabled", text="...")

        def worker():
            results = ping_servers(servers)

            def done():
                self.ping_results.update(results)
                if hasattr(self, "quick_ping_btn") and self.quick_ping_btn.winfo_exists():
                    self.quick_ping_btn.configure(state="normal", text=tr("btn_ping"))
                if hasattr(self, "ping_all_btn") and self.ping_all_btn.winfo_exists():
                    self.ping_all_btn.configure(state="normal", text=tr("btn_test_all"))
                if hasattr(self, "ping_lbl") and self.ping_lbl.winfo_exists():
                    if self.selected_server_label == tr("auto_best_server"):
                        valid = [ms for ms in results.values() if ms > 0]
                        if valid:
                            best = min(valid)
                            self.ping_lbl.configure(text=tr("latency_text", ms=best), text_color=ACCENT_GREEN if best < 250 else ACCENT_YELLOW)
                    else:
                        srv = self._find_server_by_display_tag(self.selected_server_label)
                        if srv:
                            ms = self.ping_results.get(get_server_key(srv))
                            if ms and ms > 0:
                                self.ping_lbl.configure(text=tr("latency_text", ms=ms), text_color=ACCENT_GREEN if ms < 250 else ACCENT_YELLOW)
                if hasattr(self, "servers_list_frame") and self.servers_list_frame.winfo_exists():
                    self._populate_servers_list()

            self.after(0, done)

        threading.Thread(target=worker, daemon=True).start()

    def _verify_connection(self, cancel_event: threading.Event):
        """Verifies traffic passes through local HTTP proxy 127.0.0.1:10809."""
        self._last_verify_error = ""
        last_probe_err = ""
        proxy_handler = urllib.request.ProxyHandler({
            "http": "http://127.0.0.1:10809",
            "https": "http://127.0.0.1:10809",
        })
        opener = urllib.request.build_opener(proxy_handler)
        ua = f"AnitaVPN/{CURRENT_VERSION.lstrip('v')}"
        for attempt in range(2):
            for url in CHECK_ENDPOINTS:
                if cancel_event.is_set():
                    return False, False
                t0 = time.perf_counter()
                try:
                    req = urllib.request.Request(url, headers={"User-Agent": ua})
                    with opener.open(req, timeout=12) as resp:
                        if cancel_event.is_set():
                            return False, False
                        if resp.status in (200, 204):
                            elapsed = time.perf_counter() - t0
                            self._last_verify_error = ""
                            return True, (elapsed > 4.5 or attempt > 0)
                except Exception as e:
                    last_probe_err = f"{type(e).__name__}: {e}"
                    continue
            if cancel_event.wait(0.5):
                return False, False
        self._last_verify_error = last_probe_err
        return False, False

    def _stop_vpn_async(self, on_done=None):
        def _do_stop():
            try:
                self.vpn.stop()
            except Exception:
                pass
            if on_done:
                try:
                    self.after(0, on_done)
                except Exception:
                    pass

        threading.Thread(target=_do_stop, daemon=True).start()

    def toggle_connection(self, explicit_server=None):
        if explicit_server is None and self.is_connecting:
            self._conn_gen += 1
            self._cancel_event.set()
            self.is_connecting = False
            self.is_connected = False
            self.active_connected_server = None
            self._stop_starburst_animation()
            self._update_conn_ui(tr("status_sub_cancelled"))
            self._stop_vpn_async()
            return

        if explicit_server is None and self.is_connected:
            self._conn_gen += 1
            self._cancel_event.set()
            self.is_connected = False
            self.low_speed_mode = False
            self.active_connected_server = None
            self._update_conn_ui(self._format_simple_sub_status())
            self._stop_vpn_async()
            return

        servers = self.data.get("servers", [])
        if not servers and explicit_server is None:
            self.open_config_picker_modal()
            return

        # Cancel any prior attempt cleanly before starting a new connection (including explicit_server switch)
        self._cancel_event.set()
        self._conn_gen += 1
        my_gen = self._conn_gen
        my_cancel = threading.Event()
        self._cancel_event = my_cancel

        self.is_connected = False
        self.is_connecting = True
        self.low_speed_mode = False
        self.active_connected_server = None
        self._update_conn_ui(tr("status_sub_init"))
        self._start_starburst_animation()

        def worker():
            mode = self.settings.get("tunnel_mode", "tun")
            routing_mode = self.settings.get("routing_mode", "global")
            enable_fragment = bool(self.settings.get("enable_fragment", False))

            candidates = []
            if explicit_server is not None:
                candidates = [explicit_server]
            else:
                choice = self.selected_server_label
                if choice == tr("auto_best_server"):
                    self.after(0, lambda: self._set_sub_status(tr("status_sub_selecting")) if my_gen == self._conn_gen else None)
                    results = ping_servers(servers)
                    self.after(0, lambda r=results: self.ping_results.update(r))
                    scored = sorted(
                        servers,
                        key=lambda s: results.get(get_server_key(s), 99999) if results.get(get_server_key(s), -1) > 0 else 99999,
                    )
                    candidates = scored[:5]
                else:
                    match = self._find_server_by_display_tag(choice)
                    candidates = [match] if match else [servers[0]]

            last_err = ""
            for srv in candidates:
                if my_cancel.is_set() or my_gen != self._conn_gen:
                    break
                tag = srv.get("tag", "Server")
                self.after(0, lambda t=tag: self._set_sub_status(tr("status_sub_connecting_to", tag=t)) if my_gen == self._conn_gen else None)
                try:
                    self.vpn.start(srv, mode=mode, routing_mode=routing_mode, enable_fragment=enable_fragment)
                    if my_cancel.is_set() or my_gen != self._conn_gen:
                        break
                    ok, is_slow = self._verify_connection(my_cancel)
                    if ok and not my_cancel.is_set() and my_gen == self._conn_gen:
                        self.is_connected = True
                        self.is_connecting = False
                        self.low_speed_mode = is_slow
                        self.active_connected_server = srv
                        self.after(0, lambda: self._update_conn_ui(self._format_simple_sub_status()) if my_gen == self._conn_gen else None)
                        return
                    if my_cancel.is_set() or my_gen != self._conn_gen:
                        break
                    last_err = self.vpn.get_last_error_log()
                    if not last_err:
                        probe_err = getattr(self, "_last_verify_error", "")
                        if probe_err:
                            last_err = f"Proxy verification failed: {probe_err}"
                except Exception as e:
                    if my_cancel.is_set() or my_gen != self._conn_gen:
                        break
                    last_err = str(e)
                finally:
                    if my_gen == self._conn_gen and not self.is_connected:
                        self.vpn.stop()

            if my_cancel.is_set() or my_gen != self._conn_gen:
                return

            self.is_connecting = False
            self.is_connected = False
            err_msg = tr("dialog_conn_failed_msg")
            if last_err:
                err_msg = f"{err_msg}\n\n{last_err[:600]}"
            self.after(0, lambda: self._update_conn_ui(self._format_simple_sub_status()))
            self.after(0, lambda m=err_msg: messagebox.showerror(tr("dialog_conn_failed_title"), m))

        threading.Thread(target=worker, daemon=True).start()

    def _set_sub_status(self, text: str):
        if hasattr(self, "status_sublabel") and self.status_sublabel.winfo_exists():
            self.status_sublabel.configure(text=text)

    def _update_conn_ui(self, sub_text: str):
        if not self.is_connecting:
            self._stop_starburst_animation()
        border_col, dot_col, status_color = self._status_visual_state()
        if hasattr(self, "logo_lbl") and self.logo_lbl.winfo_exists():
            logo_img = self.img_logo_medallion_connected if self.is_connected else self.img_logo_medallion
            self.logo_lbl.configure(image=logo_img)
        if hasattr(self, "status_card") and self.status_card.winfo_exists():
            self.status_card.configure(border_color=border_col)
        if hasattr(self, "status_dot") and self.status_dot.winfo_exists():
            self.status_dot.configure(text_color=dot_col)
        if hasattr(self, "status_label") and self.status_label.winfo_exists():
            if self.is_connected:
                txt = tr("status_connected")
                if self.low_speed_mode:
                    txt = f"{txt} • {tr('status_low_speed_badge')}"
                self.status_label.configure(text=txt, text_color=status_color)
            elif self.is_connecting:
                self.status_label.configure(text=tr("status_connecting"), text_color=status_color)
            else:
                self.status_label.configure(text=tr("status_disconnected"), text_color=status_color)
        if hasattr(self, "connect_btn") and self.connect_btn.winfo_exists():
            if self.is_connected:
                self.connect_btn.configure_button(
                    text=tr("btn_disconnect"),
                    image=self.img_star_connected,
                    hover_image=self.img_star_connected_hover,
                    text_color=TEXT_DARK,
                )
            elif self.is_connecting:
                self.connect_btn.configure_button(
                    text=tr("btn_cancel"),
                    image=self.img_star_frames[self._anim_frame],
                    hover_image=self.img_star_frames[self._anim_frame],
                    text_color=TEXT_DARK,
                )
            else:
                self.connect_btn.configure_button(
                    text=tr("btn_connect"),
                    image=self.img_star_frames[0],
                    hover_image=self.img_star_hover,
                    text_color=TEXT_DARK,
                )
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
        icon_path = self._find_logo_path()
        if not icon_path:
            return
        try:
            with Image.open(icon_path) as raw_img:
                image = raw_img.copy()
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
        self._conn_gen += 1
        self._cancel_event.set()
        self.updater._stop_event.set()
        self._stop_starburst_animation()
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
