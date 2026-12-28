import atexit
import copy
import ctypes
import ipaddress
import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time

try:
    import winreg
except ImportError:
    winreg = None

from core.admin import is_admin
from core.paths import get_bin_path, get_data_dir, get_patten_bin_dir
from core.patten_sync import sync_to_patten_db

# WinINet Constants for applying proxy settings immediately
INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SINGBOX_ONLY_PROTOCOLS = ("hysteria2", "tuic")
_NON_SCHEMA_KEYS = ("sub_id", "sub_name", "full_display_tag", "raw_uri")
_REG_PATH = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"

_PREV_PROXY_STATE = None
_PROXY_LOCK = threading.Lock()


def _notify_wininet_refresh():
    try:
        internet_set_option = ctypes.windll.Wininet.InternetSetOptionW
        internet_set_option(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        internet_set_option(0, INTERNET_OPTION_REFRESH, 0, 0)
    except Exception:
        pass


def _read_windows_proxy_state():
    """Reads current Windows WinINet proxy settings from HKCU."""
    if winreg is None or sys.platform != "win32":
        return None
    state = {"ProxyEnable": 0, "ProxyServer": None, "ProxyOverride": None}
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_READ) as key:
            for name in ("ProxyEnable", "ProxyServer", "ProxyOverride"):
                try:
                    val, _ = winreg.QueryValueEx(key, name)
                    state[name] = val
                except FileNotFoundError:
                    pass
    except Exception:
        return None
    return state


def set_windows_system_proxy(enable: bool, proxy_server: str = "127.0.0.1:10809"):
    """Enables or restores the Windows system proxy via Registry and WinINet."""
    global _PREV_PROXY_STATE
    if winreg is None or sys.platform != "win32":
        return False
    with _PROXY_LOCK:
        try:
            if enable:
                if _PREV_PROXY_STATE is None:
                    cur = _read_windows_proxy_state()
                    if cur is not None:
                        _PREV_PROXY_STATE = cur
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_WRITE) as key:
                    winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                    winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, proxy_server)
                    winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, "<local>;localhost;127.0.0.1")
            else:
                prev = _PREV_PROXY_STATE
                _PREV_PROXY_STATE = None
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_WRITE) as key:
                    if prev is not None and prev.get("ProxyServer") != proxy_server:
                        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, int(prev.get("ProxyEnable") or 0))
                        if prev.get("ProxyServer") is not None:
                            winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, str(prev["ProxyServer"]))
                        if prev.get("ProxyOverride") is not None:
                            winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, str(prev["ProxyOverride"]))
                    else:
                        winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)

            _notify_wininet_refresh()
            return True
        except Exception as e:
            print(f"Error updating Windows proxy settings: {e}")
            return False


def cleanup_stale_system_proxy(proxy_server: str = "127.0.0.1:10809") -> bool:
    """Clears a leftover Anita VPN system proxy after crash/force-kill when port is closed."""
    if winreg is None or sys.platform != "win32":
        return False
    cur = _read_windows_proxy_state()
    if not cur:
        return False
    if int(cur.get("ProxyEnable") or 0) == 1 and str(cur.get("ProxyServer") or "").strip() == proxy_server:
        host, _, port_str = proxy_server.partition(":")
        try:
            with socket.create_connection((host, int(port_str or 10809)), timeout=0.25):
                return False  # Proxy port is actually alive; leave it alone
        except Exception:
            pass
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0, winreg.KEY_WRITE) as key:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)
            _notify_wininet_refresh()
            return True
        except Exception:
            return False
    return False


def _normalize_singbox_server_ports(val) -> list:
    """Normalizes Hysteria2 server_ports / mport into Sing-box ['start:end', ...] list."""
    if not val:
        return []
    raw_items = val if isinstance(val, (list, tuple)) else str(val).split(",")
    result = []
    for item in raw_items:
        token = str(item or "").strip()
        if not token:
            continue
        if ":" in token:
            parts = token.split(":", 1)
            if parts[0].isdigit() and parts[1].isdigit():
                result.append(f"{parts[0]}:{parts[1]}")
        elif "-" in token:
            parts = token.split("-", 1)
            if parts[0].strip().isdigit() and parts[1].strip().isdigit():
                result.append(f"{parts[0].strip()}:{parts[1].strip()}")
        elif token.isdigit():
            result.append(f"{token}:{token}")
    return result


def _ip_to_cidr(addr: str):
    """Validates an IPv4/IPv6 literal and returns /32 or /128 CIDR, or None if invalid."""
    clean = str(addr or "").strip().strip("[]")
    if not clean:
        return None
    try:
        ip_obj = ipaddress.ip_address(clean)
        prefix = 32 if ip_obj.version == 4 else 128
        return f"{ip_obj.compressed}/{prefix}"
    except ValueError:
        return None


def _resolve_server_ips(server_host: str) -> list:
    """Resolves IPv4/IPv6 literals or hostnames into unique IP strings."""
    clean = str(server_host or "").strip().strip("[]")
    if not clean:
        return []
    try:
        ip_obj = ipaddress.ip_address(clean)
        return [ip_obj.compressed]
    except ValueError:
        pass

    ips = []
    try:
        infos = socket.getaddrinfo(clean, None, proto=socket.IPPROTO_TCP)
        for info in infos:
            sockaddr = info[4]
            if sockaddr and sockaddr[0]:
                ip_str = sockaddr[0].split("%")[0]
                if ip_str not in ips:
                    ips.append(ip_str)
    except Exception:
        pass
    return ips


def _wait_for_port(host: str, port: int, timeout: float = 5.0, proc=None) -> bool:
    """Waits until a local TCP port accepts connections or the core process exits."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return proc is None or proc.poll() is None
        except Exception:
            time.sleep(0.15)
    return False


def _safe_int(val, default: int) -> int:
    try:
        if val is None or str(val).strip() == "":
            return default
        return int(val)
    except (ValueError, TypeError):
        return default


class VPNManager:
    def __init__(self, register_atexit: bool = True):
        self._lock = threading.Lock()
        self.xray_proc = None
        self.aether_proc = None
        self.tun_proc = None
        self.proxy_log_fh = None
        self.aether_log_fh = None
        self.tun_log_fh = None
        self.data_dir = get_data_dir()
        self.xray_log = os.path.join(self.data_dir, "xray.log")
        self.aether_log = os.path.join(self.data_dir, "aether.log")
        self.tun_log = os.path.join(self.data_dir, "tun.log")
        self.xray_config = os.path.join(self.data_dir, "xray_config.json")
        self.singbox_proxy_config = os.path.join(self.data_dir, "singbox_proxy_config.json")
        self.tun_config = os.path.join(self.data_dir, "tun_config.json")
        self.current_mode = "tun"
        self.effective_mode = "proxy"
        self.last_core_type = "xray"
        self.last_error = ""
        self._proxy_enabled_by_us = False
        if register_atexit:
            atexit.register(self._atexit_cleanup)

    def _atexit_cleanup(self):
        if self.xray_proc or self.aether_proc or self.tun_proc or self._proxy_enabled_by_us:
            try:
                self.stop()
            except Exception:
                pass

    def is_running(self):
        """Checks if any proxy core is alive."""
        if self.xray_proc and self.xray_proc.poll() is None:
            return True
        if self.aether_proc and self.aether_proc.poll() is None:
            return True
        if self.tun_proc and self.tun_proc.poll() is None:
            return True
        return False

    def get_last_error_log(self, max_lines: int = 6) -> str:
        """Returns the last non-empty lines from active core/TUN logs for diagnostics."""
        chunks = []
        for label, path in (("Core", self.xray_log), ("Aether", self.aether_log), ("TUN", self.tun_log)):
            if not os.path.exists(path):
                continue
            try:
                with open(path, "r", encoding="utf-8", errors="replace") as f:
                    lines = [ln.strip() for ln in f.readlines() if ln.strip()]
                if lines:
                    tail = lines[-max_lines:]
                    chunks.append(f"[{label} log]\n" + "\n".join(tail))
            except Exception:
                continue
        if not chunks and self.last_error:
            return self.last_error
        return "\n\n".join(chunks)

    def _resolve_utls_fingerprint(self, tls_info: dict):
        """Returns fingerprint string; respects explicit empty fp='' when utls key is present."""
        if "utls" in tls_info and isinstance(tls_info["utls"], dict):
            return str(tls_info["utls"].get("fingerprint") or "").strip()
        return "chrome"

    def _build_xray_stream_settings(self, server: dict, enable_fragment: bool = False):
        """Builds Xray streamSettings supporting TCP/RAW, WS, gRPC, HTTPUpgrade, XHTTP, H2, TLS, Reality & cipherSuites."""
        transport = server.get("transport") or {}
        net_type = str(transport.get("type", "tcp") or "tcp").lower()
        if net_type == "splithttp":
            net_type = "xhttp"
        elif net_type == "h2":
            net_type = "http"
        elif net_type == "raw":
            net_type = "tcp"

        stream_settings = {
            "network": net_type,
        }

        # Transport settings
        if net_type == "ws":
            headers = dict(transport.get("headers") or {})
            host_hdr = headers.get("Host") or transport.get("host") or server.get("server", "")
            ws_cfg = {
                "path": transport.get("path", "/"),
            }
            if host_hdr:
                ws_cfg["host"] = host_hdr
            stream_settings["wsSettings"] = ws_cfg
        elif net_type == "grpc":
            grpc_cfg = {
                "serviceName": transport.get("service_name", ""),
                "multiMode": str(transport.get("mode", "")).lower() == "multi",
            }
            if transport.get("authority"):
                grpc_cfg["authority"] = transport["authority"]
            stream_settings["grpcSettings"] = grpc_cfg
        elif net_type == "httpupgrade":
            stream_settings["httpupgradeSettings"] = {
                "path": transport.get("path", "/"),
                "host": transport.get("host", server.get("server", "")),
            }
        elif net_type == "xhttp":
            xhttp_cfg = {
                "path": transport.get("path", "/"),
                "host": transport.get("host", server.get("server", "")),
                "mode": transport.get("mode", "auto"),
            }
            if isinstance(transport.get("extra"), dict):
                xhttp_cfg["extra"] = transport["extra"]
            stream_settings["xhttpSettings"] = xhttp_cfg
        elif net_type == "http":
            host_val = transport.get("host", [server.get("server", "")])
            if isinstance(host_val, str):
                host_val = [host_val]
            stream_settings["httpSettings"] = {
                "path": transport.get("path", "/"),
                "host": host_val,
            }
        elif net_type == "tcp" and transport.get("header_type") == "http":
            headers = {}
            host_hdr = (transport.get("headers") or {}).get("Host", "")
            if host_hdr:
                headers["Host"] = [h.strip() for h in host_hdr.split(",") if h.strip()]
            stream_settings["tcpSettings"] = {
                "header": {
                    "type": "http",
                    "request": {
                        "path": [transport.get("path", "/")],
                        "headers": headers,
                    },
                }
            }

        # Security / TLS / Reality
        tls_info = server.get("tls") or {}
        reality_data = tls_info.get("reality") or {}
        is_reality = bool(reality_data.get("enabled"))
        is_tls = bool(tls_info.get("enabled"))

        fp = self._resolve_utls_fingerprint(tls_info)

        if is_reality:
            reality_settings = {
                "show": False,
                "serverName": tls_info.get("server_name") or server.get("server", ""),
                "publicKey": str(reality_data.get("public_key", "") or ""),
                "shortId": str(reality_data.get("short_id", "") or ""),
                "spiderX": str(reality_data.get("spider_x", "") or ""),
            }
            if fp:
                reality_settings["fingerprint"] = fp
            stream_settings["security"] = "reality"
            stream_settings["realitySettings"] = reality_settings
        elif is_tls:
            stream_settings["security"] = "tls"
            # Do NOT emit deprecated/removed allowInsecure (breaks Xray-core 26.6+).
            tls_settings = {
                "serverName": tls_info.get("server_name") or server.get("server", ""),
            }
            if fp:
                tls_settings["fingerprint"] = fp
            if tls_info.get("alpn"):
                tls_settings["alpn"] = list(tls_info["alpn"])
            if tls_info.get("cipher_suites"):
                tls_settings["cipherSuites"] = tls_info["cipher_suites"]
            if tls_info.get("pin_sha256"):
                tls_settings["pinnedPeerCertSha256"] = tls_info["pin_sha256"]
            stream_settings["tlsSettings"] = tls_settings
        else:
            stream_settings["security"] = "none"

        # Optional TLS fragment dialer proxy for censored networks
        if enable_fragment and stream_settings["security"] in ("tls", "reality"):
            stream_settings["sockopt"] = {
                "dialerProxy": "fragment",
                "tcpNoDelay": True,
            }

        return stream_settings, net_type

    def generate_xray_config(
        self,
        server: dict,
        routing_mode: str = "global",
        enable_fragment: bool = False,
        fragment_config: dict = None,
        enable_mux: bool = False,
        enable_noise: bool = False,
    ):
        """Generates a modern Xray configuration honoring all transports, TLS/Reality, PattN cipherSuites, fragment, mux & noise."""
        proto = str(server.get("type", "vless") or "vless").lower()
        stream_settings, net_type = self._build_xray_stream_settings(server, enable_fragment=enable_fragment)
        transport = server.get("transport") or {}
        use_fragment = enable_fragment and stream_settings.get("security") in ("tls", "reality")

        if proto == "vless":
            settings = {
                "address": server.get("server", ""),
                "port": _safe_int(server.get("server_port"), 443),
                "id": server.get("uuid", ""),
                "encryption": server.get("encryption", "none") or "none",
            }
            # Only attach flow when explicitly configured, TCP/RAW (not HTTP header), and TLS/Reality enabled
            flow = str(server.get("flow", "") or "").strip()
            if (
                flow
                and net_type in ("tcp", "raw")
                and transport.get("header_type") != "http"
                and stream_settings.get("security") in ("tls", "reality")
            ):
                settings["flow"] = flow

            outbound = {
                "protocol": "vless",
                "tag": "proxy",
                "settings": settings,
                "streamSettings": stream_settings,
            }
        elif proto == "vmess":
            outbound = {
                "protocol": "vmess",
                "tag": "proxy",
                "settings": {
                    "address": server.get("server", ""),
                    "port": _safe_int(server.get("server_port"), 443),
                    "id": server.get("uuid", ""),
                    "security": server.get("security", "auto") or "auto",
                },
                "streamSettings": stream_settings,
            }
        elif proto in ("shadowsocks", "ss"):
            outbound = {
                "protocol": "shadowsocks",
                "tag": "proxy",
                "settings": {
                    "address": server.get("server", ""),
                    "port": _safe_int(server.get("server_port"), 8388),
                    "method": server.get("method", "aes-128-gcm"),
                    "password": server.get("password", ""),
                },
            }
        elif proto == "trojan":
            outbound = {
                "protocol": "trojan",
                "tag": "proxy",
                "settings": {
                    "address": server.get("server", ""),
                    "port": _safe_int(server.get("server_port"), 443),
                    "password": server.get("password", ""),
                },
                "streamSettings": stream_settings,
            }
        else:
            raise ValueError(f"Unsupported protocol for Xray core: {proto}")

        # Optional Mux (skip on VLESS with flow such as xtls-rprx-vision, which Xray rejects)
        if enable_mux:
            has_vless_flow = proto == "vless" and bool(str((outbound.get("settings") or {}).get("flow") or "").strip())
            if not has_vless_flow:
                outbound["mux"] = {
                    "enabled": True,
                    "concurrency": 8,
                    "xudpConcurrency": 16,
                    "xudpProxyUDP443": "reject",
                }

        outbounds = [
            outbound,
            {"protocol": "freedom", "tag": "direct", "settings": {}},
            {"protocol": "blackhole", "tag": "block", "settings": {}},
        ]

        noise_list = [{"type": "rand", "packet": "10-20", "delay": "10-16"}]

        if use_fragment:
            fc = fragment_config if isinstance(fragment_config, dict) else {}
            frag_packets = str(fc.get("packets") or "").strip() or "tlshello"
            frag_length = str(fc.get("length") or "").strip() or "100-200"
            frag_interval = str(fc.get("interval") or "").strip() or "10-20"
            frag_settings = {
                "fragment": {
                    "packets": frag_packets,
                    "length": frag_length,
                    "interval": frag_interval,
                }
            }
            if enable_noise:
                frag_settings["noises"] = noise_list
            outbounds.append({
                "protocol": "freedom",
                "tag": "fragment",
                "settings": frag_settings,
                "streamSettings": {
                    "sockopt": {
                        "tcpNoDelay": True,
                        "mark": 255,
                    }
                },
            })
        elif enable_noise and "streamSettings" in outbound:
            outbound["streamSettings"].setdefault("sockopt", {})["dialerProxy"] = "noise"
            outbound["streamSettings"]["sockopt"]["tcpNoDelay"] = True
            outbounds.append({
                "protocol": "freedom",
                "tag": "noise",
                "settings": {"noises": noise_list},
                "streamSettings": {
                    "sockopt": {
                        "tcpNoDelay": True,
                        "mark": 255,
                    }
                },
            })

        routing_rules = []
        if routing_mode in ("bypass_lan", "bypass_iran"):
            routing_rules.append({
                "type": "field",
                "ip": ["geoip:private"],
                "outboundTag": "direct",
            })
            if routing_mode == "bypass_iran":
                routing_rules.append({
                    "type": "field",
                    "domain": ["geosite:ir", "domain:ir"],
                    "outboundTag": "direct",
                })
                routing_rules.append({
                    "type": "field",
                    "ip": ["geoip:ir"],
                    "outboundTag": "direct",
                })

        return {
            "log": {
                "loglevel": "warning",
            },
            "inbounds": [
                {
                    "tag": "socks-in",
                    "port": 10808,
                    "listen": "127.0.0.1",
                    "protocol": "socks",
                    "settings": {"auth": "noauth", "udp": True},
                    "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"]},
                },
                {
                    "tag": "http-in",
                    "port": 10809,
                    "listen": "127.0.0.1",
                    "protocol": "http",
                    "settings": {"allowTransparent": False},
                },
            ],
            "outbounds": outbounds,
            "routing": {
                "domainStrategy": "IPIfNonMatch",
                "rules": routing_rules,
            },
            "policy": {
                "levels": {
                    "0": {
                        "handshake": 15,
                        "connIdle": 600,
                        "uplinkOnly": 5,
                        "downlinkOnly": 10,
                        "bufferSize": 64,
                    }
                }
            },
        }

    def generate_singbox_proxy_config(self, server: dict, routing_mode: str = "global"):
        """Generates a Sing-box 1.12+ proxy config for protocols not handled by Xray (Hysteria2, TUIC)."""
        proto = str(server.get("type", "")).lower()
        if proto == "wireguard":
            raise ValueError("WireGuard is not supported in Sing-box 1.13+ outbound schema.")

        tls_info = server.get("tls") or {}

        sb_tls = None
        if tls_info.get("enabled"):
            sb_tls = {
                "enabled": True,
                "server_name": tls_info.get("server_name") or server.get("server", ""),
                "insecure": bool(tls_info.get("insecure", False)),
            }
            if tls_info.get("alpn"):
                sb_tls["alpn"] = list(tls_info["alpn"])
            pin = str(tls_info.get("pin_sha256") or "").strip()
            if pin:
                sb_tls["certificate_public_key_sha256"] = [pin]

        if proto == "hysteria2":
            outbound = {
                "type": "hysteria2",
                "tag": "proxy",
                "server": server.get("server", ""),
                "password": server.get("password", ""),
                "tls": sb_tls or {"enabled": True, "server_name": server.get("server", "")},
            }
            if server.get("obfs"):
                outbound["obfs"] = server["obfs"]
            norm_ports = _normalize_singbox_server_ports(server.get("server_ports"))
            if norm_ports:
                outbound["server_ports"] = norm_ports
            else:
                outbound["server_port"] = _safe_int(server.get("server_port"), 443)
        elif proto == "tuic":
            outbound = {
                "type": "tuic",
                "tag": "proxy",
                "server": server.get("server", ""),
                "server_port": _safe_int(server.get("server_port"), 443),
                "uuid": server.get("uuid", ""),
                "password": server.get("password", ""),
                "congestion_control": server.get("congestion_control", "bbr"),
                "udp_relay_mode": server.get("udp_relay_mode", "native"),
                "tls": sb_tls or {"enabled": True, "server_name": server.get("server", ""), "alpn": ["h3"]},
            }
        else:
            outbound = {k: v for k, v in server.items() if k not in _NON_SCHEMA_KEYS}
            outbound["tag"] = "proxy"

        rules = [{"action": "sniff"}]
        dns_rules = []
        if routing_mode in ("bypass_lan", "bypass_iran"):
            rules.append({"ip_is_private": True, "outbound": "direct"})
            if routing_mode == "bypass_iran":
                rules.append({"domain_suffix": [".ir"], "outbound": "direct"})
                dns_rules.append({"domain_suffix": [".ir"], "server": "dns-local"})

        dns_cfg = {
            "strategy": "ipv4_only",
            "servers": [
                {"tag": "dns-remote", "type": "tcp", "server": "1.1.1.1", "detour": "proxy"},
                {"tag": "dns-local", "type": "local"},
            ],
            "final": "dns-remote",
        }
        if dns_rules:
            dns_cfg["rules"] = dns_rules

        return {
            "log": {
                "level": "warn",
            },
            "dns": dns_cfg,
            "inbounds": [
                {
                    "type": "socks",
                    "tag": "socks-in",
                    "listen": "127.0.0.1",
                    "listen_port": 10808,
                },
                {
                    "type": "http",
                    "tag": "http-in",
                    "listen": "127.0.0.1",
                    "listen_port": 10809,
                },
            ],
            "outbounds": [
                outbound,
                {"type": "direct", "tag": "direct"},
            ],
            "route": {
                "default_domain_resolver": "dns-local",
                "rules": rules,
                "final": "proxy",
            },
        }

    def generate_singbox_tun_config(self, server_ip=None, routing_mode: str = "global", server_host: str = None):
        """Generates modern Sing-box 1.12+/1.14+ config bridging TUN (Wintun) to local SOCKS5 port."""
        # sniff MUST precede protocol-based hijack-dns rule so protocol is populated.
        rules = [
            {"action": "sniff"},
            {"protocol": "dns", "action": "hijack-dns"},
            {"ip_is_private": True, "outbound": "direct"},
            {
                "process_name": [
                    "xray.exe",
                    "sing-box.exe",
                    "PattN.exe",
                    "aether.exe",
                    "mihomo.exe",
                    "v2rayN.exe",
                    "AnitaVPN.exe",
                ],
                "outbound": "direct",
            },
        ]

        dns_rules = []
        if server_host:
            clean_host = str(server_host).strip().strip("[]")
            if clean_host and _ip_to_cidr(clean_host) is None:
                dns_rules.append({"domain": [clean_host], "server": "dns-local"})

        if routing_mode == "bypass_iran":
            rules.append({"domain_suffix": [".ir"], "outbound": "direct"})
            dns_rules.append({"domain_suffix": [".ir"], "server": "dns-local"})

        cidrs = []
        if server_ip:
            raw_ips = server_ip if isinstance(server_ip, (list, tuple, set)) else [server_ip]
            for ip_item in raw_ips:
                cidr = _ip_to_cidr(ip_item)
                if cidr and cidr not in cidrs:
                    cidrs.append(cidr)
        if cidrs:
            rules.append({
                "ip_cidr": cidrs,
                "outbound": "direct",
            })

        dns_cfg = {
            "strategy": "ipv4_only",
            "servers": [
                {
                    "tag": "dns-remote",
                    "type": "tcp",
                    "server": "1.1.1.1",
                    "detour": "proxy",
                },
                {
                    "tag": "dns-local",
                    "type": "local",
                },
            ],
            "final": "dns-remote",
        }
        if dns_rules:
            dns_cfg["rules"] = dns_rules

        return {
            "log": {
                "level": "warn",
            },
            "dns": dns_cfg,
            "inbounds": [
                {
                    "type": "tun",
                    "tag": "tun-in",
                    "interface_name": "AnitaVPN-Tun",
                    "address": ["172.19.0.1/30"],
                    "auto_route": True,
                    "strict_route": False,
                    "stack": "mixed",
                }
            ],
            "outbounds": [
                {
                    "type": "socks",
                    "tag": "proxy",
                    "server": "127.0.0.1",
                    "server_port": 10808,
                    "connect_timeout": "15s",
                },
                {
                    "type": "direct",
                    "tag": "direct",
                },
            ],
            "route": {
                "auto_detect_interface": True,
                "default_domain_resolver": "dns-local",
                "rules": rules,
                "final": "proxy",
            },
        }

    def _ensure_wintun_next_to_singbox(self, singbox_bin: str):
        """PattN ships wintun.dll under bin/xray/; copy beside sing-box.exe if missing."""
        sb_dir = os.path.dirname(singbox_bin)
        target_wintun = os.path.join(sb_dir, "wintun.dll")
        if os.path.exists(target_wintun):
            return
        src_wintun = get_bin_path("wintun.dll")
        if src_wintun and os.path.isfile(src_wintun) and os.path.abspath(src_wintun) != os.path.abspath(target_wintun):
            try:
                shutil.copy2(src_wintun, target_wintun)
            except Exception as e:
                print(f"Warning: could not copy wintun.dll to sing_box dir: {e}")

    def _build_core_env(self):
        env = os.environ.copy()
        geo_path = get_bin_path("geoip.dat")
        if os.path.isfile(geo_path):
            env["XRAY_LOCATION_ASSET"] = os.path.dirname(geo_path)
        else:
            patten_bin = get_patten_bin_dir(create=False)
            if os.path.isdir(patten_bin):
                env["XRAY_LOCATION_ASSET"] = patten_bin
        return env

    def prepare_raw_xray_config(self, server: dict) -> dict:
        """Prepares a raw Xray JSON config, preserving outbounds/routing/fragment/noise and ensuring 10808/10809 inbounds."""
        raw_cfg = server.get("raw_config")
        if not isinstance(raw_cfg, dict) or not isinstance(raw_cfg.get("outbounds"), list):
            raise ValueError("Invalid raw Xray JSON config: missing 'outbounds' list.")
        cfg = copy.deepcopy(raw_cfg)
        existing_inbounds = cfg.get("inbounds")
        kept_inbounds = []
        if isinstance(existing_inbounds, list):
            for ib in existing_inbounds:
                if not isinstance(ib, dict):
                    continue
                if ib.get("port") in (10808, 10809):
                    continue
                kept_inbounds.append(ib)
        kept_inbounds.insert(0, {
            "tag": "http-in",
            "port": 10809,
            "listen": "127.0.0.1",
            "protocol": "http",
            "settings": {"allowTransparent": False},
        })
        kept_inbounds.insert(0, {
            "tag": "socks-in",
            "port": 10808,
            "listen": "127.0.0.1",
            "protocol": "socks",
            "settings": {"auth": "noauth", "udp": True},
            "sniffing": {"enabled": True, "destOverride": ["http", "tls", "quic"]},
        })
        cfg["inbounds"] = kept_inbounds
        if not isinstance(cfg.get("log"), dict):
            cfg["log"] = {"loglevel": "warning"}
        return cfg

    def build_aether_command(
        self,
        server: dict,
        bind_addr: str = "127.0.0.1:10818",
        enable_fragment: bool = False,
    ) -> list:
        """Builds the verified CLI command line to launch Aether core locally."""
        aether_bin = get_bin_path("aether.exe")
        mode = str(server.get("aether_mode") or "masque").strip().lower()
        if mode not in ("masque", "gool", "mim", "wg"):
            mode = "masque"
        cmd = [aether_bin, "--bind", bind_addr, f"--{mode}", "-4"]
        if mode in ("masque", "gool", "mim"):
            transport = str(server.get("aether_transport") or "h3").strip().lower()
            cmd.append("--h2" if transport in ("h2", "http2") else "--h3")
        scan = str(server.get("aether_scan") or "balanced").strip().lower()
        if scan not in ("turbo", "balanced", "thorough", "verified", "ironclad"):
            scan = "balanced"
        cmd.extend(["--scan", scan])
        endpoint = str(server.get("endpoint") or "").strip()
        if endpoint:
            cmd.extend(["--peer", endpoint])
        noize = str(server.get("aether_noize") or "").strip().lower()
        if noize:
            cmd.extend(["--noize", noize])
        if enable_fragment:
            cmd.append("--fragment")
        return cmd

    def generate_aether_bridge_singbox_config(self, aether_port: int = 10818, routing_mode: str = "global") -> dict:
        """Generates a Sing-box config bridging local 10808/10809 to Aether's SOCKS5 listener."""
        rules = [{"action": "sniff"}]
        dns_rules = []
        if routing_mode in ("bypass_lan", "bypass_iran"):
            rules.append({"ip_is_private": True, "outbound": "direct"})
            if routing_mode == "bypass_iran":
                rules.append({"domain_suffix": [".ir"], "outbound": "direct"})
                dns_rules.append({"domain_suffix": [".ir"], "server": "dns-local"})

        dns_cfg = {
            "strategy": "ipv4_only",
            "servers": [
                {"tag": "dns-remote", "type": "tcp", "server": "1.1.1.1", "detour": "proxy"},
                {"tag": "dns-local", "type": "local"},
            ],
            "final": "dns-remote",
        }
        if dns_rules:
            dns_cfg["rules"] = dns_rules

        return {
            "log": {
                "level": "warn",
            },
            "dns": dns_cfg,
            "inbounds": [
                {
                    "type": "socks",
                    "tag": "socks-in",
                    "listen": "127.0.0.1",
                    "listen_port": 10808,
                },
                {
                    "type": "http",
                    "tag": "http-in",
                    "listen": "127.0.0.1",
                    "listen_port": 10809,
                },
            ],
            "outbounds": [
                {
                    "type": "socks",
                    "tag": "proxy",
                    "server": "127.0.0.1",
                    "server_port": int(aether_port),
                },
                {"type": "direct", "tag": "direct"},
            ],
            "route": {
                "default_domain_resolver": "dns-local",
                "rules": rules,
                "final": "proxy",
            },
        }

    def _clear_logs(self):
        for path in (self.xray_log, self.aether_log, self.tun_log):
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("")
            except Exception:
                pass

    def _close_handle(self, attr: str):
        fh = getattr(self, attr, None)
        if fh:
            try:
                fh.close()
            except Exception:
                pass
            setattr(self, attr, None)

    def _terminate_proc(self, proc):
        if not proc:
            return
        try:
            proc.terminate()
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
                proc.wait(timeout=2)
            except Exception:
                pass

    def _remove_runtime_configs(self):
        for cfg_path in (self.xray_config, self.singbox_proxy_config, self.tun_config):
            if os.path.exists(cfg_path):
                try:
                    os.remove(cfg_path)
                except Exception:
                    pass

    def _stop_unlocked(self):
        if self._proxy_enabled_by_us:
            set_windows_system_proxy(False)
            self._proxy_enabled_by_us = False

        if self.tun_proc:
            self._terminate_proc(self.tun_proc)
            self.tun_proc = None

        if self.xray_proc:
            self._terminate_proc(self.xray_proc)
            self.xray_proc = None

        if self.aether_proc:
            self._terminate_proc(self.aether_proc)
            self.aether_proc = None

        self._close_handle("tun_log_fh")
        self._close_handle("proxy_log_fh")
        self._close_handle("aether_log_fh")
        self._remove_runtime_configs()
        return True

    def start(
        self,
        server: dict,
        mode: str = "tun",
        routing_mode: str = "global",
        enable_fragment: bool = False,
        fragment_config: dict = None,
        enable_mux: bool = False,
        enable_noise: bool = False,
    ):
        """Starts the appropriate proxy core (Xray, Sing-box, or Aether) and optionally Sing-box TUN."""
        with self._lock:
            self._stop_unlocked()
            self._clear_logs()
            self.last_error = ""
            self.current_mode = mode
            self.effective_mode = "proxy"

            proto = str(server.get("type", "vless") or "vless").lower()
            if proto == "wireguard":
                raise ValueError("WireGuard is not supported in Sing-box 1.13+ outbound schema.")
            use_aether = proto == "aether"
            use_raw_xray = proto == "xray_json"
            use_singbox_proxy = proto in SINGBOX_ONLY_PROTOCOLS
            if use_aether:
                self.last_core_type = "aether"
            elif use_singbox_proxy:
                self.last_core_type = "sing-box"
            else:
                self.last_core_type = "xray"

            server_ips = (
                _resolve_server_ips(server.get("server", ""))
                if mode == "tun" and not use_aether and not use_raw_xray
                else []
            )

            startupinfo = None
            if sys.platform == "win32":
                startupinfo = subprocess.STARTUPINFO()
                startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

            core_env = self._build_core_env()

            if use_aether:
                aether_cmd = self.build_aether_command(
                    server,
                    bind_addr="127.0.0.1:10818",
                    enable_fragment=enable_fragment,
                )
                aether_bin = aether_cmd[0]
                if not os.path.isfile(aether_bin):
                    raise FileNotFoundError(f"Aether core binary not found: {aether_bin}")
                core_bin = get_bin_path("sing-box.exe")
                if not os.path.isfile(core_bin):
                    raise FileNotFoundError(f"Sing-box core binary not found: {core_bin}")

                self.aether_log_fh = open(self.aether_log, "a", encoding="utf-8", errors="replace")
                try:
                    self.aether_proc = subprocess.Popen(
                        aether_cmd,
                        cwd=os.path.dirname(aether_bin),
                        env=core_env,
                        stdout=self.aether_log_fh,
                        stderr=subprocess.STDOUT,
                        startupinfo=startupinfo,
                        creationflags=CREATE_NO_WINDOW,
                    )
                except Exception:
                    self._close_handle("aether_log_fh")
                    raise

                aether_ready = _wait_for_port("127.0.0.1", 10818, timeout=20.0, proc=self.aether_proc)
                if not aether_ready:
                    exited = self.aether_proc.poll() is not None
                    details = self.get_last_error_log()
                    msg = (
                        "Aether core failed to start."
                        if exited
                        else "Aether core did not open SOCKS5 port 10818 in time."
                    )
                    if details:
                        msg = f"{msg}\n\n{details}"
                    self.last_error = msg
                    self._stop_unlocked()
                    raise RuntimeError(msg)

                sb_cfg = self.generate_aether_bridge_singbox_config(aether_port=10818, routing_mode=routing_mode)
                with open(self.singbox_proxy_config, "w", encoding="utf-8") as f:
                    json.dump(sb_cfg, f, indent=2)
                cmd = [core_bin, "run", "-c", self.singbox_proxy_config]
            elif use_raw_xray:
                xray_cfg = self.prepare_raw_xray_config(server)
                with open(self.xray_config, "w", encoding="utf-8") as f:
                    json.dump(xray_cfg, f, indent=2)
                core_bin = get_bin_path("xray.exe")
                if not os.path.isfile(core_bin):
                    raise FileNotFoundError(f"Xray core binary not found: {core_bin}")
                cmd = [core_bin, "run", "-config", self.xray_config]
            elif use_singbox_proxy:
                sb_cfg = self.generate_singbox_proxy_config(server, routing_mode=routing_mode)
                with open(self.singbox_proxy_config, "w", encoding="utf-8") as f:
                    json.dump(sb_cfg, f, indent=2)
                core_bin = get_bin_path("sing-box.exe")
                if not os.path.isfile(core_bin):
                    raise FileNotFoundError(f"Sing-box core binary not found: {core_bin}")
                cmd = [core_bin, "run", "-c", self.singbox_proxy_config]
            else:
                xray_cfg = self.generate_xray_config(
                    server,
                    routing_mode=routing_mode,
                    enable_fragment=enable_fragment,
                    fragment_config=fragment_config,
                    enable_mux=enable_mux,
                    enable_noise=enable_noise,
                )
                with open(self.xray_config, "w", encoding="utf-8") as f:
                    json.dump(xray_cfg, f, indent=2)
                core_bin = get_bin_path("xray.exe")
                if not os.path.isfile(core_bin):
                    raise FileNotFoundError(f"Xray core binary not found: {core_bin}")
                cmd = [core_bin, "run", "-config", self.xray_config]

            self.proxy_log_fh = open(self.xray_log, "a", encoding="utf-8", errors="replace")
            try:
                self.xray_proc = subprocess.Popen(
                    cmd,
                    env=core_env,
                    stdout=self.proxy_log_fh,
                    stderr=subprocess.STDOUT,
                    startupinfo=startupinfo,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                self._close_handle("proxy_log_fh")
                raise

            socks_ready = _wait_for_port("127.0.0.1", 10808, timeout=5.0, proc=self.xray_proc)
            http_ready = socks_ready and _wait_for_port("127.0.0.1", 10809, timeout=2.0, proc=self.xray_proc)
            if not (socks_ready and http_ready):
                exited = self.xray_proc.poll() is not None
                details = self.get_last_error_log()
                if exited:
                    msg = f"{self.last_core_type} core failed to start."
                elif not socks_ready:
                    msg = f"{self.last_core_type} core did not open port 10808 in time."
                else:
                    msg = f"{self.last_core_type} core did not open HTTP port 10809 in time."
                if details:
                    msg = f"{msg}\n\n{details}"
                self.last_error = msg
                self._stop_unlocked()
                raise RuntimeError(msg)

            # 2. Mode Handling
            if mode == "tun":
                if is_admin():
                    tun_cfg = self.generate_singbox_tun_config(
                        server_ip=server_ips,
                        routing_mode=routing_mode,
                        server_host=server.get("server", ""),
                    )
                    with open(self.tun_config, "w", encoding="utf-8") as f:
                        json.dump(tun_cfg, f, indent=2)

                    singbox_bin = get_bin_path("sing-box.exe")
                    if os.path.isfile(singbox_bin):
                        self._ensure_wintun_next_to_singbox(singbox_bin)
                        self.tun_log_fh = open(self.tun_log, "a", encoding="utf-8", errors="replace")
                        try:
                            self.tun_proc = subprocess.Popen(
                                [singbox_bin, "run", "-c", self.tun_config],
                                cwd=os.path.dirname(singbox_bin),
                                env=core_env,
                                stdout=self.tun_log_fh,
                                stderr=subprocess.STDOUT,
                                startupinfo=startupinfo,
                                creationflags=CREATE_NO_WINDOW,
                            )
                        except Exception as e:
                            self._close_handle("tun_log_fh")
                            self.last_error = str(e)
                        else:
                            time.sleep(1.2)
                            if self.tun_proc.poll() is not None:
                                print("TUN adapter exited early; falling back to System Proxy mode.")
                                self.last_error = self.get_last_error_log()
                                self.tun_proc = None
                                self._close_handle("tun_log_fh")
                            else:
                                self.effective_mode = "tun"
                    else:
                        self.last_error = f"sing-box.exe not found at {singbox_bin}; using System Proxy mode."
                        print(self.last_error)
                else:
                    print("Running without Admin privileges: Falling back gracefully to System Proxy mode.")

            # Always configure system proxy as supplementary or fallback
            if set_windows_system_proxy(True, "127.0.0.1:10809"):
                self._proxy_enabled_by_us = True
            return True

    def stop(self):
        """Cleanly stops all processes owned by this manager and restores Windows system proxy."""
        with self._lock:
            return self._stop_unlocked()

    def is_patten_running(self) -> bool:
        """Returns True if the full PattN GUI application (PattN.exe) is currently running."""
        if sys.platform != "win32":
            return False
        try:
            res = subprocess.run(
                ["tasklist", "/FI", "IMAGENAME eq PattN.exe", "/NH"],
                capture_output=True,
                text=True,
                creationflags=CREATE_NO_WINDOW,
                timeout=5,
            )
            return "pattn.exe" in (res.stdout or "").lower()
        except Exception:
            return False

    def close_patten(self) -> bool:
        """Closes PattN.exe and its child process tree."""
        if sys.platform != "win32":
            return True
        try:
            subprocess.run(
                ["taskkill", "/IM", "PattN.exe", "/T", "/F"],
                capture_output=True,
                text=True,
                creationflags=CREATE_NO_WINDOW,
                timeout=8,
            )
            time.sleep(0.4)
            return not self.is_patten_running()
        except Exception:
            return False

    def launch_advanced_patten(self, data: dict = None):
        """Syncs Anita configs into PattN's guiNDB.db and launches the full bundled PattN GUI."""
        patten_bin = get_bin_path("PattN.exe")
        if os.path.isfile(patten_bin):
            patten_dir = os.path.dirname(patten_bin)
            if isinstance(data, dict):
                ok_sync, count, sync_msg = sync_to_patten_db(patten_dir, data)
                if not ok_sync:
                    print(f"Warning: {sync_msg}")
                else:
                    print(f"PattN sync: {count} profile(s) synced.")
            subprocess.Popen([patten_bin], cwd=patten_dir)
            return True, "PattN launched."
        return False, f"PattN.exe not found at {patten_bin}"

    def launch_advanced_v2rayn(self, data: dict = None):
        """Backward-compatible alias delegating to launch_advanced_patten."""
        return self.launch_advanced_patten(data=data)
