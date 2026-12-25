import ctypes
import json
import os
import shutil
import socket
import subprocess
import sys
import time

try:
    import winreg
except ImportError:
    winreg = None

from core.admin import is_admin
from core.paths import get_bin_path, get_data_dir, get_patten_bin_dir

# WinINet Constants for applying proxy settings immediately
INTERNET_OPTION_SETTINGS_CHANGED = 39
INTERNET_OPTION_REFRESH = 37

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
SINGBOX_ONLY_PROTOCOLS = ("hysteria2", "tuic", "wireguard")


def set_windows_system_proxy(enable: bool, proxy_server: str = "127.0.0.1:10809"):
    """Enables or disables the Windows system proxy via Registry and WinINet."""
    if winreg is None or sys.platform != "win32":
        return False
    try:
        reg_path = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, reg_path, 0, winreg.KEY_WRITE) as key:
            if enable:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 1)
                winreg.SetValueEx(key, "ProxyServer", 0, winreg.REG_SZ, proxy_server)
                winreg.SetValueEx(key, "ProxyOverride", 0, winreg.REG_SZ, "<local>;localhost;127.0.0.1")
            else:
                winreg.SetValueEx(key, "ProxyEnable", 0, winreg.REG_DWORD, 0)

        internet_set_option = ctypes.windll.Wininet.InternetSetOptionW
        internet_set_option(0, INTERNET_OPTION_SETTINGS_CHANGED, 0, 0)
        internet_set_option(0, INTERNET_OPTION_REFRESH, 0, 0)
        return True
    except Exception as e:
        print(f"Error updating Windows proxy settings: {e}")
        return False


def _wait_for_port(host: str, port: int, timeout: float = 5.0, proc=None) -> bool:
    """Waits until a local TCP port accepts connections or the core process exits."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        if proc is not None and proc.poll() is not None:
            return False
        try:
            with socket.create_connection((host, port), timeout=0.3):
                return True
        except Exception:
            time.sleep(0.15)
    return False


class VPNManager:
    def __init__(self):
        self.xray_proc = None
        self.tun_proc = None
        self.proxy_log_fh = None
        self.tun_log_fh = None
        self.data_dir = get_data_dir()
        self.xray_log = os.path.join(self.data_dir, "xray.log")
        self.tun_log = os.path.join(self.data_dir, "tun.log")
        self.xray_config = os.path.join(self.data_dir, "xray_config.json")
        self.singbox_proxy_config = os.path.join(self.data_dir, "singbox_proxy_config.json")
        self.tun_config = os.path.join(self.data_dir, "tun_config.json")
        self.current_mode = "tun"
        self.last_core_type = "xray"
        self.last_error = ""

    def is_running(self):
        """Checks if either proxy core is alive."""
        if self.xray_proc and self.xray_proc.poll() is None:
            return True
        if self.tun_proc and self.tun_proc.poll() is None:
            return True
        return False

    def get_last_error_log(self, max_lines: int = 6) -> str:
        """Returns the last non-empty lines from active core/TUN logs for diagnostics."""
        chunks = []
        for label, path in (("Core", self.xray_log), ("TUN", self.tun_log)):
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
            if not headers and server.get("server"):
                headers["Host"] = server["server"]
            stream_settings["wsSettings"] = {
                "path": transport.get("path", "/"),
                "headers": headers,
            }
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

        if is_reality:
            stream_settings["security"] = "reality"
            stream_settings["realitySettings"] = {
                "show": False,
                "fingerprint": (tls_info.get("utls") or {}).get("fingerprint") or "chrome",
                "serverName": tls_info.get("server_name") or server.get("server", ""),
                "publicKey": reality_data.get("public_key", ""),
                "shortId": reality_data.get("short_id", ""),
                "spiderX": reality_data.get("spider_x", ""),
            }
        elif is_tls:
            stream_settings["security"] = "tls"
            tls_settings = {
                "allowInsecure": bool(tls_info.get("insecure", False)),
                "serverName": tls_info.get("server_name") or server.get("server", ""),
                "fingerprint": (tls_info.get("utls") or {}).get("fingerprint") or "chrome",
            }
            if tls_info.get("alpn"):
                tls_settings["alpn"] = list(tls_info["alpn"])
            if tls_info.get("cipher_suites"):
                tls_settings["cipherSuites"] = tls_info["cipher_suites"]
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

    def generate_xray_config(self, server: dict, routing_mode: str = "global", enable_fragment: bool = False):
        """Generates a modern Xray configuration honoring all transports, TLS/Reality, PattN cipherSuites & optional fragment."""
        proto = str(server.get("type", "vless") or "vless").lower()
        stream_settings, net_type = self._build_xray_stream_settings(server, enable_fragment=enable_fragment)
        use_fragment = enable_fragment and stream_settings.get("security") in ("tls", "reality")

        if proto == "vless":
            user_obj = {
                "id": server.get("uuid", ""),
                "encryption": server.get("encryption", "none") or "none",
            }
            # Only attach flow when explicitly configured AND transport is TCP/RAW
            flow = str(server.get("flow", "") or "").strip()
            if flow and net_type in ("tcp", "raw"):
                user_obj["flow"] = flow

            outbound = {
                "protocol": "vless",
                "tag": "proxy",
                "settings": {
                    "vnext": [{
                        "address": server.get("server", ""),
                        "port": int(server.get("server_port", 443)),
                        "users": [user_obj],
                    }]
                },
                "streamSettings": stream_settings,
            }
        elif proto == "vmess":
            outbound = {
                "protocol": "vmess",
                "tag": "proxy",
                "settings": {
                    "vnext": [{
                        "address": server.get("server", ""),
                        "port": int(server.get("server_port", 443)),
                        "users": [{
                            "id": server.get("uuid", ""),
                            "alterId": int(server.get("alter_id", 0)),
                            "security": server.get("security", "auto") or "auto",
                        }],
                    }]
                },
                "streamSettings": stream_settings,
            }
        elif proto in ("shadowsocks", "ss"):
            outbound = {
                "protocol": "shadowsocks",
                "tag": "proxy",
                "settings": {
                    "servers": [{
                        "address": server.get("server", ""),
                        "port": int(server.get("server_port", 8388)),
                        "method": server.get("method", "aes-128-gcm"),
                        "password": server.get("password", ""),
                    }]
                },
            }
        elif proto == "trojan":
            outbound = {
                "protocol": "trojan",
                "tag": "proxy",
                "settings": {
                    "servers": [{
                        "address": server.get("server", ""),
                        "port": int(server.get("server_port", 443)),
                        "password": server.get("password", ""),
                    }]
                },
                "streamSettings": stream_settings,
            }
        else:
            outbound = {"protocol": "freedom", "tag": "proxy"}

        outbounds = [
            outbound,
            {"protocol": "freedom", "tag": "direct", "settings": {}},
            {"protocol": "blackhole", "tag": "block", "settings": {}},
        ]

        if use_fragment:
            outbounds.append({
                "protocol": "freedom",
                "tag": "fragment",
                "settings": {
                    "fragment": {
                        "packets": "tlshello",
                        "length": "100-200",
                        "interval": "10-20",
                    }
                },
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
                "error": self.xray_log,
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
        """Generates a Sing-box 1.12+ proxy config for protocols not handled by Xray (Hysteria2, TUIC, WireGuard)."""
        proto = str(server.get("type", "")).lower()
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

        if proto == "hysteria2":
            outbound = {
                "type": "hysteria2",
                "tag": "proxy",
                "server": server.get("server", ""),
                "server_port": int(server.get("server_port", 443)),
                "password": server.get("password", ""),
                "tls": sb_tls or {"enabled": True, "server_name": server.get("server", "")},
            }
            if server.get("obfs"):
                outbound["obfs"] = server["obfs"]
            if server.get("server_ports"):
                outbound["server_ports"] = [server["server_ports"]]
        elif proto == "tuic":
            outbound = {
                "type": "tuic",
                "tag": "proxy",
                "server": server.get("server", ""),
                "server_port": int(server.get("server_port", 443)),
                "uuid": server.get("uuid", ""),
                "password": server.get("password", ""),
                "congestion_control": server.get("congestion_control", "bbr"),
                "udp_relay_mode": server.get("udp_relay_mode", "native"),
                "tls": sb_tls or {"enabled": True, "server_name": server.get("server", ""), "alpn": ["h3"]},
            }
        else:
            outbound = dict(server)
            outbound["tag"] = "proxy"

        rules = [{"action": "sniff"}]
        if routing_mode in ("bypass_lan", "bypass_iran"):
            rules.append({"ip_is_private": True, "outbound": "direct"})
            if routing_mode == "bypass_iran":
                rules.append({"domain_suffix": [".ir"], "outbound": "direct"})

        return {
            "log": {
                "level": "warn",
                "output": self.xray_log,
            },
            "dns": {
                "strategy": "ipv4_only",
                "servers": [
                    {"tag": "dns-remote", "type": "tcp", "server": "1.1.1.1", "detour": "proxy"},
                    {"tag": "dns-local", "type": "local"},
                ],
                "final": "dns-remote",
            },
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

    def generate_singbox_tun_config(self, server_ip: str = None, routing_mode: str = "global"):
        """Generates modern Sing-box 1.12+/1.14+ config bridging TUN (Wintun) to local SOCKS5 port."""
        rules = [
            {"protocol": "dns", "action": "hijack-dns"},
            {"action": "sniff"},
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
                    "python.exe",
                ],
                "outbound": "direct",
            },
        ]

        if routing_mode == "bypass_iran":
            rules.append({"domain_suffix": [".ir"], "outbound": "direct"})

        if server_ip:
            clean_ip = server_ip.strip()
            if clean_ip:
                rules.append({
                    "ip_cidr": [f"{clean_ip}/32"],
                    "outbound": "direct",
                })

        return {
            "log": {
                "level": "warn",
                "output": self.tun_log,
            },
            "dns": {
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
            },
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
        if src_wintun and os.path.exists(src_wintun) and os.path.abspath(src_wintun) != os.path.abspath(target_wintun):
            try:
                shutil.copy2(src_wintun, target_wintun)
            except Exception as e:
                print(f"Warning: could not copy wintun.dll to sing_box dir: {e}")

    def _build_core_env(self):
        env = os.environ.copy()
        geo_path = get_bin_path("geoip.dat")
        if os.path.exists(geo_path):
            env["XRAY_LOCATION_ASSET"] = os.path.dirname(geo_path)
        else:
            patten_bin = get_patten_bin_dir(create=False)
            if os.path.isdir(patten_bin):
                env["XRAY_LOCATION_ASSET"] = patten_bin
        return env

    def _clear_logs(self):
        for path in (self.xray_log, self.tun_log):
            try:
                with open(path, "w", encoding="utf-8") as f:
                    f.write("")
            except Exception:
                pass

    def start(self, server: dict, mode: str = "tun", routing_mode: str = "global", enable_fragment: bool = False):
        """Starts the appropriate proxy core (Xray or Sing-box) and optionally Sing-box TUN."""
        self.stop()
        self._clear_logs()
        self.last_error = ""
        self.current_mode = mode

        proto = str(server.get("type", "vless") or "vless").lower()
        use_singbox_proxy = proto in SINGBOX_ONLY_PROTOCOLS
        self.last_core_type = "sing-box" if use_singbox_proxy else "xray"

        # Resolve remote server host/IP for TUN bypass rule
        server_host = str(server.get("server", "") or "").strip()
        server_ip = None
        if server_host:
            try:
                server_ip = socket.gethostbyname(server_host)
            except Exception:
                if all(c.isdigit() or c == "." for c in server_host):
                    server_ip = server_host

        startupinfo = None
        if sys.platform == "win32":
            startupinfo = subprocess.STARTUPINFO()
            startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW

        core_env = self._build_core_env()

        if use_singbox_proxy:
            sb_cfg = self.generate_singbox_proxy_config(server, routing_mode=routing_mode)
            with open(self.singbox_proxy_config, "w", encoding="utf-8") as f:
                json.dump(sb_cfg, f, indent=2)
            core_bin = get_bin_path("sing-box.exe")
            if not os.path.exists(core_bin):
                raise FileNotFoundError(f"Sing-box core binary not found: {core_bin}")
            cmd = [core_bin, "run", "-c", self.singbox_proxy_config]
        else:
            xray_cfg = self.generate_xray_config(server, routing_mode=routing_mode, enable_fragment=enable_fragment)
            with open(self.xray_config, "w", encoding="utf-8") as f:
                json.dump(xray_cfg, f, indent=2)
            core_bin = get_bin_path("xray.exe")
            if not os.path.exists(core_bin):
                raise FileNotFoundError(f"Xray core binary not found: {core_bin}")
            cmd = [core_bin, "run", "-config", self.xray_config]

        self.proxy_log_fh = open(self.xray_log, "a", encoding="utf-8", errors="replace")
        self.xray_proc = subprocess.Popen(
            cmd,
            env=core_env,
            stdout=self.proxy_log_fh,
            stderr=subprocess.STDOUT,
            startupinfo=startupinfo,
            creationflags=CREATE_NO_WINDOW,
        )

        # Wait up to 5s for local SOCKS5 port to open
        ready = _wait_for_port("127.0.0.1", 10808, timeout=5.0, proc=self.xray_proc)
        if not ready:
            exited = self.xray_proc.poll() is not None
            details = self.get_last_error_log()
            if exited:
                msg = f"{self.last_core_type} core failed to start."
            else:
                msg = f"{self.last_core_type} core did not open port 10808 in time."
            if details:
                msg = f"{msg}\n\n{details}"
            self.last_error = msg
            self.stop()
            raise RuntimeError(msg)

        # 2. Mode Handling
        if mode == "tun":
            if is_admin():
                tun_cfg = self.generate_singbox_tun_config(server_ip=server_ip, routing_mode=routing_mode)
                with open(self.tun_config, "w", encoding="utf-8") as f:
                    json.dump(tun_cfg, f, indent=2)

                singbox_bin = get_bin_path("sing-box.exe")
                if os.path.exists(singbox_bin):
                    self._ensure_wintun_next_to_singbox(singbox_bin)
                    self.tun_log_fh = open(self.tun_log, "a", encoding="utf-8", errors="replace")
                    self.tun_proc = subprocess.Popen(
                        [singbox_bin, "run", "-c", self.tun_config],
                        cwd=os.path.dirname(singbox_bin),
                        env=core_env,
                        stdout=self.tun_log_fh,
                        stderr=subprocess.STDOUT,
                        startupinfo=startupinfo,
                        creationflags=CREATE_NO_WINDOW,
                    )
                    time.sleep(1.2)
                    if self.tun_proc.poll() is not None:
                        print("TUN adapter exited early; falling back to System Proxy mode.")
                        self.last_error = self.get_last_error_log()
                        self.tun_proc = None
            else:
                print("Running without Admin privileges: Falling back gracefully to System Proxy mode.")

        # Always configure system proxy as supplementary or fallback
        set_windows_system_proxy(True, "127.0.0.1:10809")
        return True

    def stop(self):
        """Cleanly stops all processes and disables Windows system proxy."""
        set_windows_system_proxy(False)

        if self.tun_proc:
            try:
                self.tun_proc.terminate()
                self.tun_proc.wait(timeout=2)
            except Exception:
                try:
                    self.tun_proc.kill()
                except Exception:
                    pass
            self.tun_proc = None

        if self.xray_proc:
            try:
                self.xray_proc.terminate()
                self.xray_proc.wait(timeout=2)
            except Exception:
                try:
                    self.xray_proc.kill()
                except Exception:
                    pass
            self.xray_proc = None

        for attr in ("tun_log_fh", "proxy_log_fh"):
            fh = getattr(self, attr, None)
            if fh:
                try:
                    fh.close()
                except Exception:
                    pass
                setattr(self, attr, None)

        if sys.platform == "win32":
            for proc_name in ("sing-box.exe", "xray.exe"):
                try:
                    subprocess.run(
                        ["taskkill", "/F", "/IM", proc_name],
                        capture_output=True,
                        creationflags=CREATE_NO_WINDOW,
                    )
                except Exception:
                    pass
        return True

    def launch_advanced_patten(self):
        """Launches the full bundled PattN GUI application."""
        patten_bin = get_bin_path("PattN.exe")
        if os.path.exists(patten_bin):
            subprocess.Popen([patten_bin], cwd=os.path.dirname(patten_bin))
            return True, "PattN launched."
        return False, f"PattN.exe not found at {patten_bin}"

    def launch_advanced_v2rayn(self):
        """Backward-compatible alias delegating to launch_advanced_patten."""
        return self.launch_advanced_patten()
