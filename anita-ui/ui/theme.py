import ctypes
import sys

import customtkinter as ctk

# Anita VPN — Luxury Obsidian & Gold Design System
BG_DARK = "#0A0908"
SURFACE_COLOR = "#13110E"
SURFACE_ELEVATED = "#1C1914"
SURFACE_HOVER = "#26221B"
SURFACE_CARD_ALT = "#16130F"
SURFACE_WELL = "#0E0C0A"
BORDER_SUBTLE = "#2B261E"
BORDER_HOVER = "#473E2D"
BORDER_GOLD_MUTED = "#5E4D14"
BORDER_GREEN_MUTED = "#1F6E42"
BORDER_RED_MUTED = "#5C2323"
SCROLLBAR_THUMB = "#2B261E"
SCROLLBAR_HOVER = "#473E2D"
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
