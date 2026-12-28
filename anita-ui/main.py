import os
import sys
import threading
import time
import urllib.request
from tkinter import Menu, messagebox

import customtkinter as ctk
from PIL import Image

try:
    import pystray
except ImportError:
    pystray = None

from core.admin import elevate, is_admin
from core.i18n import get_language, set_language, tr
from core.paths import get_asset_path
from core.ping import get_server_key, ping_servers
from core.shapes import (
    render_circle_logo,
    render_pinched_pill,
    render_squircle,
    render_starburst,
)
from core.subscription import load_servers, resolve_fragment_config, save_servers
from core.updater import AutoUpdater
from core.version import CURRENT_VERSION
from core.vpn import VPNManager, cleanup_stale_system_proxy
from ui.servers_subs_mixin import ServersSubsMixin
from ui.settings_tools_mixin import SettingsToolsMixin
from ui.simple_view import SimpleViewMixin
from ui.theme import (
    ACCENT_GREEN,
    ACCENT_GREEN_HOVER,
    ACCENT_YELLOW,
    ACCENT_YELLOW_HOVER,
    BG_DARK,
    BORDER_SUBTLE,
    CHECK_ENDPOINTS,
    SURFACE_CARD_ALT,
    SURFACE_COLOR,
    SURFACE_ELEVATED,
    SURFACE_HOVER,
    TEXT_DARK,
    TEXT_MUTED,
    TEXT_PRIMARY,
    _apply_dark_titlebar,
    ui_font,
)


class AnitaVPNApp(SimpleViewMixin, ServersSubsMixin, SettingsToolsMixin, ctk.CTk):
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
                cursor="hand2",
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
        vp_inner = ctk.CTkFrame(version_pill, fg_color="transparent")
        vp_inner.pack(padx=11, pady=3)
        ctk.CTkLabel(
            vp_inner,
            text=CURRENT_VERSION,
            font=ui_font(11, "bold"),
            text_color=ACCENT_YELLOW,
        ).pack(side="left")
        ctk.CTkLabel(
            vp_inner,
            text=" • PattN",
            font=ui_font(11),
            text_color=TEXT_MUTED,
        ).pack(side="left")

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
            cursor="hand2",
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
            cursor="hand2",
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

        if self.vpn.is_patten_running():
            should_close = messagebox.askyesno(
                tr("dialog_patten_running_title"),
                tr("dialog_patten_running_msg"),
            )
            if not should_close:
                return
            if not self.vpn.close_patten():
                messagebox.showwarning(
                    tr("dialog_patten_running_title"),
                    tr("dialog_patten_close_failed_msg"),
                )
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
            fragment_config = resolve_fragment_config(self.settings)
            enable_mux = bool(self.settings.get("enable_mux", False))
            enable_noise = bool(self.settings.get("enable_noise", False))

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
                    self.vpn.start(
                        srv,
                        mode=mode,
                        routing_mode=routing_mode,
                        enable_fragment=enable_fragment,
                        fragment_config=fragment_config,
                        enable_mux=enable_mux,
                        enable_noise=enable_noise,
                    )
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
            self.status_dot.configure(fg_color=dot_col)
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
