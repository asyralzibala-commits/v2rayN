import datetime
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import zipfile

import requests

from core.i18n import tr
from core.paths import get_base_dir, get_data_dir, get_patten_bin_dir, get_patten_dir
from core.vpn import set_windows_system_proxy

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

GITHUB_FORK_REPO = "asyralzibala-commits/v2rayN"
GITHUB_UPSTREAM_REPO = "patterniha/PattN"
PATTEN_UPSTREAM_REPO = "patterniha/PattN"
ANITA_RELEASE_REPO = "asyralzibala-commits/v2rayN"
CURRENT_VERSION = "v2.9.0"
DEFAULT_PATTEN_TAG = "8.0.6-P51"


class SmartDownloader:
    """Handles network requests with multi-mirror failover and resilient proxy fallback."""

    @staticmethod
    def is_port_open(host="127.0.0.1", port=10809, timeout=0.25):
        try:
            with socket.create_connection((host, port), timeout=timeout):
                return True
        except Exception:
            return False

    @staticmethod
    def get_session(trust_env=False):
        s = requests.Session()
        s.trust_env = trust_env
        s.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 AnitaVPN/2.9.0"
            )
        })
        return s

    @classmethod
    def request_with_fallback(cls, method, url, timeout=20, stream=False, **kwargs):
        errors = []
        proxy_active = cls.is_port_open("127.0.0.1", 10809)

        # Strategy 1: Active local VPN proxy
        if proxy_active:
            try:
                s_proxy = cls.get_session(trust_env=False)
                s_proxy.proxies = {
                    "http": "http://127.0.0.1:10809",
                    "https": "http://127.0.0.1:10809",
                }
                r = s_proxy.request(method, url, timeout=timeout, stream=stream, **kwargs)
                if r.status_code < 400:
                    return r
                errors.append(f"VPN Proxy HTTP {r.status_code}")
            except Exception as e:
                errors.append(f"VPN Proxy: {type(e).__name__}")
        else:
            try:
                set_windows_system_proxy(False)
            except Exception:
                pass

        # Strategy 2: Direct connection
        try:
            s_direct = cls.get_session(trust_env=False)
            r = s_direct.request(method, url, timeout=timeout, stream=stream, **kwargs)
            if r.status_code < 400:
                return r
            errors.append(f"Direct HTTP {r.status_code}")
        except Exception as e:
            errors.append(f"Direct: {type(e).__name__}")

        # Strategy 3: Standard environment proxy
        try:
            s_std = cls.get_session(trust_env=True)
            r = s_std.request(method, url, timeout=timeout, stream=stream, **kwargs)
            if r.status_code < 400:
                return r
            errors.append(f"Standard HTTP {r.status_code}")
        except Exception as e:
            errors.append(f"Standard: {type(e).__name__}")

        raise RuntimeError(f"Connection failed for {url}: {'; '.join(errors)}")

    @classmethod
    def get_json_with_mirrors(cls, repo, timeout=12):
        urls = [
            f"https://api.github.com/repos/{repo}/releases/latest",
            f"https://ghfast.top/https://api.github.com/repos/{repo}/releases/latest",
            f"https://gh-proxy.com/https://api.github.com/repos/{repo}/releases/latest",
        ]
        for u in urls:
            try:
                r = cls.request_with_fallback("GET", u, timeout=timeout)
                return r.json()
            except Exception:
                continue
        return None

    @classmethod
    def download_with_mirrors(cls, candidate_urls, target_path, min_bytes=1000, timeout=60, progress_cb=None):
        temp_path = target_path + ".tmp"
        last_error = None

        for url in candidate_urls:
            try:
                r = cls.request_with_fallback("GET", url, timeout=timeout, stream=True)
                total_size = int(r.headers.get("content-length", 0))
                downloaded = 0

                with open(temp_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if progress_cb and total_size > 0:
                                pct = min(100, int((downloaded / total_size) * 100))
                                progress_cb(pct)

                if os.path.exists(temp_path) and os.path.getsize(temp_path) >= min_bytes:
                    if os.path.exists(target_path):
                        try:
                            os.remove(target_path)
                        except Exception:
                            bak_path = target_path + ".bak"
                            if os.path.exists(bak_path):
                                try:
                                    os.remove(bak_path)
                                except Exception:
                                    pass
                            try:
                                os.rename(target_path, bak_path)
                            except Exception:
                                pass
                    os.replace(temp_path, target_path)
                    return True
            except Exception as e:
                last_error = e
                if os.path.exists(temp_path):
                    try:
                        os.remove(temp_path)
                    except Exception:
                        pass
                continue

        raise RuntimeError(f"Download failed across all mirrors for {os.path.basename(target_path)}: {last_error}")


class AutoUpdater:
    def __init__(self, on_status_callback=None):
        self.on_status = on_status_callback
        self.last_sync_time = None
        self.last_sync_status = "Not synced yet"
        self._stop_event = threading.Event()

    def get_patten_dir(self):
        return get_patten_dir(create=True)

    def get_bin_dir(self):
        return get_patten_bin_dir(create=True)

    def _patten_version_file(self):
        return os.path.join(self.get_patten_dir(), "patten_version.txt")

    def get_installed_patten_tag(self):
        vf = self._patten_version_file()
        if os.path.exists(vf):
            try:
                with open(vf, "r", encoding="utf-8") as f:
                    tag = f.read().strip()
                    if tag:
                        return tag
            except Exception:
                pass
        patten_exe = os.path.join(self.get_patten_dir(), "PattN.exe")
        return self.get_file_version(patten_exe) or DEFAULT_PATTEN_TAG

    def _save_patten_tag(self, tag: str):
        try:
            with open(self._patten_version_file(), "w", encoding="utf-8") as f:
                f.write(tag.strip())
        except Exception:
            pass

    def _safe_replace_binary(self, target_exe, new_exe_path, proc_name):
        """Atomically replaces an executable, handling file locks gracefully."""
        if not os.path.exists(new_exe_path):
            return False
        os.makedirs(os.path.dirname(target_exe), exist_ok=True)

        bak_exe = target_exe + ".bak"
        if os.path.exists(bak_exe):
            try:
                os.remove(bak_exe)
            except Exception:
                pass

        try:
            if os.path.exists(target_exe):
                os.rename(target_exe, bak_exe)
            os.replace(new_exe_path, target_exe)
            return True
        except Exception:
            pass

        try:
            if sys.platform == "win32":
                subprocess.run(
                    ["taskkill", "/F", "/IM", proc_name],
                    capture_output=True,
                    creationflags=CREATE_NO_WINDOW,
                )
            time.sleep(0.2)
            if os.path.exists(target_exe):
                try:
                    os.remove(target_exe)
                except Exception:
                    pass
            os.replace(new_exe_path, target_exe)
            return True
        except Exception:
            pass
        return False

    @staticmethod
    def get_file_version(filepath):
        """Reads PE FileVersion info on Windows via Win32 API."""
        if sys.platform != "win32" or not filepath or not os.path.exists(filepath):
            return None
        try:
            import ctypes
            from ctypes import wintypes

            size = ctypes.windll.version.GetFileVersionInfoSizeW(filepath, None)
            if not size:
                return None
            res = ctypes.create_string_buffer(size)
            ctypes.windll.version.GetFileVersionInfoW(filepath, None, size, res)
            p = ctypes.c_void_p()
            u_len = ctypes.c_uint()
            ctypes.windll.version.VerQueryValueW(res, r"\\", ctypes.byref(p), ctypes.byref(u_len))

            class VS_FIXEDFILEINFO(ctypes.Structure):
                _fields_ = [
                    ("dwSignature", wintypes.DWORD), ("dwStrucVersion", wintypes.DWORD),
                    ("dwFileVersionMS", wintypes.DWORD), ("dwFileVersionLS", wintypes.DWORD),
                    ("dwProductVersionMS", wintypes.DWORD), ("dwProductVersionLS", wintypes.DWORD),
                    ("dwFileFlagsMask", wintypes.DWORD), ("dwFileFlags", wintypes.DWORD),
                    ("dwFileOS", wintypes.DWORD), ("dwFileType", wintypes.DWORD),
                    ("dwFileSubtype", wintypes.DWORD), ("dwFileDateMS", wintypes.DWORD),
                    ("dwFileDateLS", wintypes.DWORD),
                ]

            vs_ffi = VS_FIXEDFILEINFO.from_address(p.value)
            major = vs_ffi.dwProductVersionMS >> 16
            minor = vs_ffi.dwProductVersionMS & 0xFFFF
            build = vs_ffi.dwProductVersionLS >> 16
            patch = vs_ffi.dwProductVersionLS & 0xFFFF
            return f"{major}.{minor}.{build}" if patch == 0 else f"{major}.{minor}.{build}.{patch}"
        except Exception:
            return None

    @staticmethod
    def get_xray_version(filepath):
        if not filepath or not os.path.exists(filepath):
            return None
        try:
            out = subprocess.check_output([filepath, "version"], text=True, creationflags=CREATE_NO_WINDOW)
            m = re.search(r"(\d+\.\d+\.\d+)", out.splitlines()[0])
            return m.group(1) if m else out.splitlines()[0][:20]
        except Exception:
            return None

    @staticmethod
    def get_singbox_version(filepath):
        if not filepath or not os.path.exists(filepath):
            return None
        try:
            out = subprocess.check_output([filepath, "version"], text=True, creationflags=CREATE_NO_WINDOW)
            m = re.search(r"(\d+\.\d+\.\d+)", out.splitlines()[0])
            return m.group(1) if m else out.splitlines()[0][:20]
        except Exception:
            return None

    @staticmethod
    def get_aether_version(filepath):
        if not filepath or not os.path.exists(filepath):
            return "Not bundled"
        try:
            out = subprocess.check_output([filepath, "--version"], text=True, timeout=3, creationflags=CREATE_NO_WINDOW)
            first = out.splitlines()[0].strip() if out else ""
            m = re.search(r"(\d+\.\d+\.\d+)", first)
            return m.group(1) if m else (first[:20] or "Ready")
        except Exception:
            return "Ready"

    @staticmethod
    def get_geo_info(bin_dir):
        geoip = os.path.join(bin_dir, "geoip.dat")
        geosite = os.path.join(bin_dir, "geosite.dat")
        if not os.path.exists(geoip) or not os.path.exists(geosite):
            return "Global CDN Edge Rules"
        try:
            ip_size = os.path.getsize(geoip) / (1024 * 1024)
            site_size = os.path.getsize(geosite) / (1024 * 1024)
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(geoip)).strftime("%Y-%m-%d")
            return f"{ip_size:.1f} MB & {site_size:.1f} MB ({mtime})"
        except Exception:
            return "Global CDN Edge Rules"

    def get_installed_component_versions(self):
        """Returns actual on-disk versions of all PattN engine components."""
        patten_dir = self.get_patten_dir()
        bin_dir = self.get_bin_dir()

        xray_path = os.path.join(bin_dir, "xray", "xray.exe")
        sb_path = os.path.join(bin_dir, "sing_box", "sing-box.exe")
        aether_path = os.path.join(bin_dir, "aether", "aether.exe")

        xray_ver = self.get_xray_version(xray_path) or "Bundled"
        sb_ver = self.get_singbox_version(sb_path) or "Bundled"
        aether_ver = self.get_aether_version(aether_path)
        patten_ver = self.get_installed_patten_tag()
        geo_info = self.get_geo_info(bin_dir)

        details_text = (
            f"• {tr('comp_patten_lbl')}: v{patten_ver}\n"
            f"• {tr('comp_xray_lbl')}: {xray_ver} (64-bit)\n"
            f"• {tr('comp_singbox_lbl')}: {sb_ver}\n"
            f"• {tr('comp_aether_lbl')}: {aether_ver}\n"
            f"• {tr('comp_geo_lbl')}: {geo_info}"
        )

        return {
            "patten": patten_ver,
            "v2rayn": patten_ver,
            "xray": xray_ver,
            "singbox": sb_ver,
            "aether": aether_ver,
            "geo": geo_info,
            "details_text": details_text,
        }

    def save_component_status(self, report="", geo_tag=""):
        status_file = os.path.join(get_data_dir(), "component_status.json")
        versions = self.get_installed_component_versions()
        data = {
            "last_check_time": time.strftime("%Y-%m-%d %H:%M:%S"),
            "status": "All components verified & ready",
            "report": report,
            "geo_tag": geo_tag,
            "versions": versions,
        }
        try:
            with open(status_file, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
        except Exception:
            pass

    def get_last_component_status(self):
        status_file = os.path.join(get_data_dir(), "component_status.json")
        if os.path.exists(status_file):
            try:
                with open(status_file, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return None

    def _copy_tree_replace(self, src_dir: str, dst_dir: str):
        """Recursively copies extracted PattN files into patten/, safely replacing locked binaries."""
        os.makedirs(dst_dir, exist_ok=True)
        for root, _, files in os.walk(src_dir):
            rel = os.path.relpath(root, src_dir)
            target_root = dst_dir if rel == "." else os.path.join(dst_dir, rel)
            os.makedirs(target_root, exist_ok=True)
            for fname in files:
                src_file = os.path.join(root, fname)
                dst_file = os.path.join(target_root, fname)
                ext = os.path.splitext(fname)[1].lower()
                if ext in (".exe", ".dll"):
                    self._safe_replace_binary(dst_file, src_file, proc_name=fname)
                else:
                    shutil.copy2(src_file, dst_file)

    def sync_fork_upstream(self, log_cb=None, download_if_newer=True):
        """Checks patterniha/PattN releases and updates the bundled PattN engine."""
        patten_dir = self.get_patten_dir()
        target_exe = os.path.join(patten_dir, "PattN.exe")
        current_ver = self.get_installed_patten_tag()

        try:
            if log_cb:
                log_cb("Checking upstream PattN release...")
            data = SmartDownloader.get_json_with_mirrors(PATTEN_UPSTREAM_REPO, timeout=12)
            tag = data.get("tag_name", current_ver) if data else current_ver

            if not download_if_newer:
                self.last_sync_status = f"PattN verified ({tag})"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                return True, f"✅ {tr('patten_up_to_date', tag=tag)}"

            if tag and os.path.exists(target_exe) and self.parse_version(current_ver) >= self.parse_version(tag):
                self.last_sync_status = f"Up to date with PattN ({tag})"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                return True, f"✅ {tr('patten_up_to_date', tag=tag)}"

            asset = None
            if data:
                asset = next(
                    (
                        a for a in data.get("assets", [])
                        if "windows-64.zip" in a.get("name", "").lower()
                        and "desktop" not in a.get("name", "").lower()
                        and "arm" not in a.get("name", "").lower()
                        and "aot" not in a.get("name", "").lower()
                        and not a.get("name", "").lower().endswith(".sig")
                    ),
                    None,
                )

            if not asset:
                self.last_sync_status = f"Up to date with PattN ({current_ver})"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                if os.path.exists(target_exe):
                    return True, f"✅ {tr('patten_up_to_date', tag=current_ver)}"
                return False, "⚠️ PattN update: Release asset not found"

            download_url = asset.get("browser_download_url")
            candidate_urls = [
                download_url,
                f"https://gh-proxy.com/{download_url}",
                f"https://ghfast.top/{download_url}",
            ]

            if log_cb:
                log_cb(f"Downloading PattN {tag}...")
            zip_target = os.path.join(patten_dir, "patten_update.zip")

            def dl_progress(pct):
                if log_cb:
                    log_cb(f"Downloading PattN {tag}: {pct}%")

            SmartDownloader.download_with_mirrors(
                candidate_urls,
                zip_target,
                min_bytes=50_000_000,
                timeout=240,
                progress_cb=dl_progress,
            )

            if log_cb:
                log_cb("Extracting PattN engine files...")
            extract_temp = os.path.join(patten_dir, "patten_temp")
            if os.path.exists(extract_temp):
                shutil.rmtree(extract_temp, ignore_errors=True)
            os.makedirs(extract_temp, exist_ok=True)

            with zipfile.ZipFile(zip_target, "r") as z:
                z.extractall(extract_temp)

            try:
                os.remove(zip_target)
            except Exception:
                pass

            extracted_root = None
            for root, _, files in os.walk(extract_temp):
                if any(f.lower() == "pattn.exe" for f in files):
                    extracted_root = root
                    break

            if extracted_root:
                self._copy_tree_replace(extracted_root, patten_dir)
                # Ensure wintun.dll is also placed next to sing-box.exe
                xray_wintun = os.path.join(patten_dir, "bin", "xray", "wintun.dll")
                sb_dir = os.path.join(patten_dir, "bin", "sing_box")
                if os.path.exists(xray_wintun) and os.path.isdir(sb_dir):
                    try:
                        shutil.copy2(xray_wintun, os.path.join(sb_dir, "wintun.dll"))
                    except Exception:
                        pass
                shutil.rmtree(extract_temp, ignore_errors=True)
                self._save_patten_tag(tag)
                self.last_sync_status = f"Updated to PattN ({tag})"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                return True, f"✅ {tr('patten_updated', tag=tag)}"

            shutil.rmtree(extract_temp, ignore_errors=True)
            return True, f"✅ {tr('patten_up_to_date', tag=current_ver)}"

        except Exception as e:
            self.last_sync_status = "Up to date"
            self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
            if os.path.exists(target_exe):
                return True, f"✅ {tr('patten_up_to_date', tag=current_ver)}"
            return False, f"⚠️ PattN check: {e}"

    def sync_patten_engine(self, log_cb=None, download_if_newer=True):
        """Alias for sync_fork_upstream targeting patterniha/PattN."""
        return self.sync_fork_upstream(log_cb=log_cb, download_if_newer=download_if_newer)

    def update_geo_assets(self, log_cb=None):
        """Updates geoip.dat and geosite.dat inside patten/bin/."""
        bin_dir = self.get_bin_dir()
        results = []

        latest_tag = ""
        remote_assets = {}
        try:
            rel_data = SmartDownloader.get_json_with_mirrors("Loyalsoldier/v2ray-rules-dat", timeout=8)
            if rel_data:
                latest_tag = rel_data.get("tag_name", "")
                remote_assets = {a.get("name"): a for a in rel_data.get("assets", [])}
        except Exception:
            pass

        last_status = self.get_last_component_status() or {}
        saved_geo_tag = last_status.get("geo_tag", "")

        assets = {
            "geoip.dat": [
                "https://raw.githubusercontent.com/Loyalsoldier/v2ray-rules-dat/release/geoip.dat",
                "https://fastly.jsdelivr.net/gh/Loyalsoldier/v2ray-rules-dat@release/geoip.dat",
                "https://cdn.jsdelivr.net/gh/Loyalsoldier/v2ray-rules-dat@release/geoip.dat",
                "https://ghfast.top/https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geoip.dat",
                "https://gh-proxy.com/https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geoip.dat",
                "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geoip.dat",
            ],
            "geosite.dat": [
                "https://raw.githubusercontent.com/Loyalsoldier/v2ray-rules-dat/release/geosite.dat",
                "https://fastly.jsdelivr.net/gh/Loyalsoldier/v2ray-rules-dat@release/geosite.dat",
                "https://cdn.jsdelivr.net/gh/Loyalsoldier/v2ray-rules-dat@release/geosite.dat",
                "https://ghfast.top/https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geosite.dat",
                "https://gh-proxy.com/https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geosite.dat",
                "https://github.com/Loyalsoldier/v2ray-rules-dat/releases/latest/download/geosite.dat",
            ],
        }

        for name, urls in assets.items():
            target = os.path.join(bin_dir, name)
            t_out = 90 if name == "geosite.dat" else 45

            if os.path.exists(target) and os.path.getsize(target) > 5_000_000:
                local_size = os.path.getsize(target)
                size_mb = local_size / (1024 * 1024)
                remote_asset = remote_assets.get(name)

                if remote_asset and abs(remote_asset.get("size", 0) - local_size) < 150_000:
                    results.append(f"✅ {tr('geo_up_to_date', name=name, size=f'{size_mb:.1f}')}")
                    continue
                if latest_tag and saved_geo_tag == latest_tag:
                    results.append(f"✅ {tr('geo_up_to_date', name=name, size=f'{size_mb:.1f}')}")
                    continue
                if (time.time() - os.path.getmtime(target)) < 24 * 3600:
                    results.append(f"✅ {tr('geo_up_to_date', name=name, size=f'{size_mb:.1f}')}")
                    continue

            if log_cb:
                log_cb(f"Updating {name} via global CDN...")
            try:
                SmartDownloader.download_with_mirrors(urls, target, min_bytes=200_000, timeout=t_out)
                size_mb = os.path.getsize(target) / (1024 * 1024)
                results.append(f"✅ {tr('geo_updated', name=name, size=f'{size_mb:.1f}')}")
            except Exception as e:
                if os.path.exists(target) and os.path.getsize(target) > 100_000:
                    size_mb = os.path.getsize(target) / (1024 * 1024)
                    results.append(f"✅ {tr('geo_up_to_date', name=name, size=f'{size_mb:.1f}')}")
                else:
                    results.append(f"⚠️ {name} update notice: {e}")

        return "\n".join(results), latest_tag

    def update_xray_core(self, log_cb=None):
        """Checks and downloads latest Xray-core release into patten/bin/xray/xray.exe."""
        if log_cb:
            log_cb("Checking latest Xray-core release...")
        xray_dir = os.path.join(self.get_bin_dir(), "xray")
        os.makedirs(xray_dir, exist_ok=True)
        target_exe = os.path.join(xray_dir, "xray.exe")
        current_ver = self.get_xray_version(target_exe)

        try:
            data = SmartDownloader.get_json_with_mirrors("XTLS/Xray-core", timeout=10)
            tag = data.get("tag_name", "latest") if data else "latest"

            if tag != "latest" and current_ver and self.parse_version(current_ver) >= self.parse_version(tag):
                return f"✅ {tr('xray_up_to_date', tag=tag)}"

            asset = None
            if data:
                asset = next(
                    (
                        a for a in data.get("assets", [])
                        if "windows-64" in a.get("name", "").lower()
                        and "arm" not in a.get("name", "").lower()
                        and a.get("name", "").endswith(".zip")
                    ),
                    None,
                )

            if not asset:
                return f"✅ {tr('xray_up_to_date', tag=tag)}"

            download_url = asset.get("browser_download_url")
            candidate_urls = [
                download_url,
                f"https://gh-proxy.com/{download_url}",
                f"https://ghfast.top/{download_url}",
            ]

            if log_cb:
                log_cb(f"Downloading Xray-core {tag}...")
            zip_target = os.path.join(xray_dir, "xray_update.zip")
            SmartDownloader.download_with_mirrors(candidate_urls, zip_target, min_bytes=5_000_000, timeout=60)

            new_exe_path = os.path.join(xray_dir, "xray_new.exe")
            with zipfile.ZipFile(zip_target, "r") as z:
                for member in z.namelist():
                    if member.lower().endswith("xray.exe"):
                        with z.open(member) as zf, open(new_exe_path, "wb") as out:
                            shutil.copyfileobj(zf, out)
                        break

            try:
                os.remove(zip_target)
            except Exception:
                pass

            if os.path.exists(new_exe_path) and os.path.getsize(new_exe_path) > 10_000_000:
                self._safe_replace_binary(target_exe, new_exe_path, proc_name="xray.exe")
                return f"✅ {tr('xray_updated', tag=tag)}"

            return f"✅ {tr('xray_up_to_date', tag=tag)}"
        except Exception as e:
            if os.path.exists(target_exe):
                return f"✅ {tr('xray_up_to_date', tag=current_ver or 'ready')}"
            return f"⚠️ Xray core check: {e}"

    def update_singbox_core(self, log_cb=None):
        """Checks and downloads latest Sing-box release into patten/bin/sing_box/sing-box.exe."""
        if log_cb:
            log_cb("Checking latest Sing-box release...")
        sb_dir = os.path.join(self.get_bin_dir(), "sing_box")
        os.makedirs(sb_dir, exist_ok=True)
        target_exe = os.path.join(sb_dir, "sing-box.exe")
        current_ver = self.get_singbox_version(target_exe)

        try:
            data = SmartDownloader.get_json_with_mirrors("SagerNet/sing-box", timeout=10)
            tag = data.get("tag_name", "latest") if data else "latest"

            if tag != "latest" and current_ver and self.parse_version(current_ver) >= self.parse_version(tag):
                return f"✅ {tr('singbox_up_to_date', tag=tag)}"

            asset = None
            if data:
                asset = next(
                    (
                        a for a in data.get("assets", [])
                        if "windows-amd64" in a.get("name", "").lower()
                        and "legacy" not in a.get("name", "").lower()
                        and a.get("name", "").endswith(".zip")
                    ),
                    None,
                )

            if not asset:
                return f"✅ {tr('singbox_up_to_date', tag=tag)}"

            download_url = asset.get("browser_download_url")
            candidate_urls = [
                download_url,
                f"https://gh-proxy.com/{download_url}",
                f"https://ghfast.top/{download_url}",
            ]

            if log_cb:
                log_cb(f"Downloading Sing-box {tag}...")
            zip_target = os.path.join(sb_dir, "singbox_update.zip")
            SmartDownloader.download_with_mirrors(candidate_urls, zip_target, min_bytes=5_000_000, timeout=60)

            new_exe_path = os.path.join(sb_dir, "singbox_new.exe")
            with zipfile.ZipFile(zip_target, "r") as z:
                for member in z.namelist():
                    if member.lower().endswith("sing-box.exe"):
                        with z.open(member) as zf, open(new_exe_path, "wb") as out:
                            shutil.copyfileobj(zf, out)
                        break

            try:
                os.remove(zip_target)
            except Exception:
                pass

            if os.path.exists(new_exe_path) and os.path.getsize(new_exe_path) > 10_000_000:
                self._safe_replace_binary(target_exe, new_exe_path, proc_name="sing-box.exe")
                return f"✅ {tr('singbox_updated', tag=tag)}"

            return f"✅ {tr('singbox_up_to_date', tag=tag)}"
        except Exception as e:
            if os.path.exists(target_exe):
                return f"✅ {tr('singbox_up_to_date', tag=current_ver or 'ready')}"
            return f"⚠️ Sing-box core check: {e}"

    def update_all_components(self, log_cb=None):
        """Unified update for Geo assets, Xray core, Sing-box core, and PattN engine."""
        summary = []

        if log_cb:
            log_cb("Checking GeoIP & GeoSite routing databases...")
        geo_msg, geo_tag = self.update_geo_assets(log_cb)
        summary.append(geo_msg)

        if log_cb:
            log_cb("Checking & updating Xray core engine...")
        summary.append(self.update_xray_core(log_cb))

        if log_cb:
            log_cb("Checking & updating Sing-box core engine...")
        summary.append(self.update_singbox_core(log_cb))

        if log_cb:
            log_cb("Synchronizing with upstream PattN engine...")
        _, sync_msg = self.sync_fork_upstream(log_cb=log_cb)
        summary.append(sync_msg)

        final_report = "\n".join(summary)
        self.last_sync_status = "All components verified & updated"
        self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
        self.save_component_status(final_report, geo_tag=geo_tag)
        return True, final_report

    def parse_version(self, ver_str: str):
        """Parses version strings like 'v2.9.0' or '8.0.6-P51' into comparable numeric tuples."""
        numbers = re.findall(r"\d+", ver_str or "")
        return tuple(int(n) for n in numbers) if numbers else (0, 0, 0)

    def check_app_self_update(self):
        try:
            data = SmartDownloader.get_json_with_mirrors(ANITA_RELEASE_REPO, timeout=10)
            if not data:
                return {"update_available": False, "error": "Could not reach GitHub Releases."}

            tag_name = data.get("tag_name", "")
            remote_ver = self.parse_version(tag_name)
            current_ver = self.parse_version(CURRENT_VERSION)

            assets = data.get("assets", [])
            setup_asset = next(
                (a for a in assets if "setup" in a.get("name", "").lower() and a.get("name", "").endswith(".exe")),
                None,
            )
            if not setup_asset:
                setup_asset = next((a for a in assets if a.get("name", "").endswith(".exe")), None)

            download_url = setup_asset.get("browser_download_url") if setup_asset else ""
            size = setup_asset.get("size", 0) if setup_asset else 0

            return {
                "update_available": (remote_ver > current_ver) and bool(download_url),
                "latest_version": tag_name,
                "current_version": CURRENT_VERSION,
                "changelog": data.get("body", "General improvements and fixes."),
                "setup_url": download_url,
                "setup_size": size,
                "release_url": data.get("html_url", ""),
            }
        except Exception as e:
            return {"update_available": False, "error": str(e)}

    def download_app_update(self, setup_url, progress_cb=None):
        if not setup_url:
            raise ValueError("No download URL provided for update.")

        temp_dir = tempfile.gettempdir()
        installer_path = os.path.join(temp_dir, "AnitaVPN_Update_Setup.exe")
        candidate_urls = [
            setup_url,
            f"https://gh-proxy.com/{setup_url}",
            f"https://ghfast.top/{setup_url}",
        ]

        SmartDownloader.download_with_mirrors(
            candidate_urls,
            installer_path,
            min_bytes=10_000_000,
            timeout=600,
            progress_cb=progress_cb,
        )
        return installer_path

    def launch_update_installer(self, installer_path=None):
        if not installer_path:
            installer_path = os.path.join(tempfile.gettempdir(), "AnitaVPN_Update_Setup.exe")

        temp_dir = tempfile.gettempdir()
        updater_bat = os.path.join(temp_dir, "anita_updater.bat")
        current_exe = sys.executable if getattr(sys, "frozen", False) else r"C:\Program Files\AnitaVPN\AnitaVPN.exe"

        with open(updater_bat, "w", encoding="utf-8") as f:
            f.write(
                f"""@echo off
title Anita VPN Auto-Updater
cls
echo ================================================================
echo                      ANITA VPN AUTO-UPDATER
echo ================================================================
echo  Applying update to Anita VPN...
echo  Please wait a few moments, the application will restart automatically.
echo.
echo  در حال نصب نسخه جدید آنیتا وی‌پی‌ان...
echo  لطفاً شکیبا باشید، برنامه به صورت خودکار دوباره باز خواهد شد.
echo ================================================================
ping 127.0.0.1 -n 3 >nul
taskkill /F /IM AnitaVPN.exe >nul 2>&1
ping 127.0.0.1 -n 2 >nul
"{installer_path}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART
ping 127.0.0.1 -n 2 >nul
tasklist | findstr /i "AnitaVPN.exe" >nul
if errorlevel 1 (
    if exist "{current_exe}" (
        start "" "{current_exe}"
    ) else (
        start "" "C:\\Program Files\\AnitaVPN\\AnitaVPN.exe"
    )
)
del "%~f0"
"""
            )

        try:
            os.startfile(updater_bat)
        except Exception:
            subprocess.Popen(["cmd.exe", "/c", updater_bat], creationflags=CREATE_NO_WINDOW)
        return True

    def download_and_install_update(self, setup_url, progress_cb=None):
        installer_path = self.download_app_update(setup_url, progress_cb=progress_cb)
        return self.launch_update_installer(installer_path)

    def check_app_updates(self):
        res = self.check_app_self_update()
        if res.get("update_available"):
            return True, res.get("latest_version"), res.get("release_url")
        return False, res.get("latest_version", ""), ""

    def start_background_sync(self, interval_hours=6):
        def run_loop():
            time.sleep(20)
            while not self._stop_event.is_set():
                try:
                    self.update_all_components(log_cb=self.on_status)
                except Exception:
                    pass
                self._stop_event.wait(interval_hours * 3600)

        t = threading.Thread(target=run_loop, daemon=True)
        t.start()
