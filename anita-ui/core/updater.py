import datetime
import hashlib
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

try:
    import requests
except ImportError:
    requests = None

from core.i18n import tr
from core.paths import get_data_dir, get_patten_bin_dir, get_patten_dir

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
CREATE_NEW_CONSOLE = getattr(subprocess, "CREATE_NEW_CONSOLE", 0)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)

GITHUB_FORK_REPO = "asyralzibala-commits/v2rayN"
GITHUB_UPSTREAM_REPO = "patterniha/PattN"
PATTEN_UPSTREAM_REPO = "patterniha/PattN"
ANITA_RELEASE_REPO = "asyralzibala-commits/v2rayN"
CURRENT_VERSION = "v3.1.0"
DEFAULT_PATTEN_TAG = "8.0.6-P51"
_ENGINE_PROCESSES = ("PattN.exe", "xray.exe", "sing-box.exe", "aether.exe", "mihomo.exe")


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
        if requests is None:
            raise RuntimeError("Python 'requests' package is not installed.")
        ver = CURRENT_VERSION.lstrip("v")
        s = requests.Session()
        s.trust_env = trust_env
        s.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                f"(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 AnitaVPN/{ver}"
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
                r.close()
                errors.append(f"VPN Proxy HTTP {r.status_code}")
            except Exception as e:
                errors.append(f"VPN Proxy: {type(e).__name__}")

        # Strategy 2: Direct connection
        try:
            s_direct = cls.get_session(trust_env=False)
            r = s_direct.request(method, url, timeout=timeout, stream=stream, **kwargs)
            if r.status_code < 400:
                return r
            r.close()
            errors.append(f"Direct HTTP {r.status_code}")
        except Exception as e:
            errors.append(f"Direct: {type(e).__name__}")

        # Strategy 3: Standard environment proxy
        try:
            s_std = cls.get_session(trust_env=True)
            r = s_std.request(method, url, timeout=timeout, stream=stream, **kwargs)
            if r.status_code < 400:
                return r
            r.close()
            errors.append(f"Standard HTTP {r.status_code}")
        except Exception as e:
            errors.append(f"Standard: {type(e).__name__}")

        raise RuntimeError(f"Connection failed for {url}: {'; '.join(errors)}")

    @classmethod
    def get_json_with_mirrors(cls, repo, timeout=12, official_only=False):
        urls = [f"https://api.github.com/repos/{repo}/releases/latest"]
        if not official_only:
            urls.extend([
                f"https://ghfast.top/https://api.github.com/repos/{repo}/releases/latest",
                f"https://gh-proxy.com/https://api.github.com/repos/{repo}/releases/latest",
            ])
        for u in urls:
            try:
                r = cls.request_with_fallback(
                    "GET",
                    u,
                    timeout=timeout,
                    headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
                )
                try:
                    data = r.json()
                finally:
                    r.close()
                if isinstance(data, dict) and "tag_name" in data and isinstance(data.get("assets"), list):
                    return data
            except Exception:
                continue
        return None

    @classmethod
    def download_with_mirrors(
        cls,
        candidate_urls,
        target_path,
        min_bytes=1000,
        timeout=60,
        progress_cb=None,
        expected_size=None,
        expected_sha256=None,
    ):
        temp_path = target_path + ".tmp"
        last_error = None

        for url in candidate_urls:
            r = None
            try:
                r = cls.request_with_fallback("GET", url, timeout=timeout, stream=True)
                try:
                    total_size = int(r.headers.get("content-length") or 0)
                except (ValueError, TypeError):
                    total_size = 0
                downloaded = 0
                hasher = hashlib.sha256() if expected_sha256 else None

                with open(temp_path, "wb") as f:
                    for chunk in r.iter_content(chunk_size=65536):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)
                            if hasher is not None:
                                hasher.update(chunk)
                            denom = expected_size if expected_size and expected_size > 0 else total_size
                            if progress_cb and denom > 0:
                                pct = min(100, int((downloaded / denom) * 100))
                                progress_cb(pct)

                if total_size > 0 and downloaded != total_size:
                    raise RuntimeError(f"Incomplete download: got {downloaded} of {total_size} bytes")
                if expected_size and expected_size > 0 and downloaded != expected_size:
                    raise RuntimeError(f"Size mismatch: got {downloaded}, expected {expected_size} bytes")
                if downloaded < min_bytes:
                    raise RuntimeError(f"Downloaded file too small: {downloaded} bytes (< {min_bytes})")
                if hasher is not None and hasher.hexdigest().lower() != str(expected_sha256).strip().lower():
                    raise RuntimeError("SHA-256 integrity check failed")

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
            finally:
                if r is not None:
                    try:
                        r.close()
                    except Exception:
                        pass

        raise RuntimeError(f"Download failed across all mirrors for {os.path.basename(target_path)}: {last_error}")


def _safe_extract_zip(zip_path: str, extract_dir: str, max_total_bytes: int = 1_500_000_000):
    """Safely extracts a zip file rejecting path traversal and excessive decompression."""
    base_abs = os.path.abspath(extract_dir)
    total_uncompressed = 0
    with zipfile.ZipFile(zip_path, "r") as z:
        for info in z.infolist():
            dest_path = os.path.abspath(os.path.join(base_abs, info.filename))
            if os.path.commonpath([base_abs, dest_path]) != base_abs:
                raise RuntimeError(f"Unsafe archive member path: {info.filename}")
            total_uncompressed += max(0, info.file_size)
            if total_uncompressed > max_total_bytes:
                raise RuntimeError("Archive exceeds maximum allowed uncompressed size")
        z.extractall(base_abs)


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

    def _stop_engine_processes(self):
        if sys.platform != "win32":
            return
        for proc_name in _ENGINE_PROCESSES:
            try:
                subprocess.run(
                    ["taskkill", "/F", "/IM", proc_name],
                    capture_output=True,
                    timeout=5,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                pass
        time.sleep(0.25)

    def _safe_replace_binary(self, target_exe, new_exe_path, proc_name):
        """Atomically replaces a binary, rolling back backup if os.replace fails."""
        if not os.path.exists(new_exe_path):
            return False
        os.makedirs(os.path.dirname(target_exe), exist_ok=True)

        bak_exe = target_exe + ".bak"
        moved_to_bak = False
        if os.path.exists(bak_exe):
            try:
                os.remove(bak_exe)
            except Exception:
                bak_exe = f"{target_exe}.{int(time.time())}.bak"

        try:
            if os.path.exists(target_exe):
                os.rename(target_exe, bak_exe)
                moved_to_bak = True
            os.replace(new_exe_path, target_exe)
            return True
        except Exception:
            if moved_to_bak and os.path.exists(bak_exe) and not os.path.exists(target_exe):
                try:
                    os.rename(bak_exe, target_exe)
                except Exception:
                    pass

        if sys.platform == "win32" and proc_name.lower().endswith(".exe"):
            try:
                subprocess.run(
                    ["taskkill", "/F", "/IM", proc_name],
                    capture_output=True,
                    timeout=5,
                    creationflags=CREATE_NO_WINDOW,
                )
            except Exception:
                pass

        for attempt in range(5):
            time.sleep(0.3)
            moved_to_bak = False
            try:
                if os.path.exists(target_exe):
                    if os.path.exists(bak_exe):
                        try:
                            os.remove(bak_exe)
                        except Exception:
                            bak_exe = f"{target_exe}.{int(time.time())}.{attempt}.bak"
                    os.rename(target_exe, bak_exe)
                    moved_to_bak = True
                os.replace(new_exe_path, target_exe)
                return True
            except Exception:
                if moved_to_bak and os.path.exists(bak_exe) and not os.path.exists(target_exe):
                    try:
                        os.rename(bak_exe, target_exe)
                    except Exception:
                        pass
                if sys.platform == "win32" and proc_name.lower().endswith(".exe") and attempt < 4:
                    try:
                        subprocess.run(
                            ["taskkill", "/F", "/IM", proc_name],
                            capture_output=True,
                            timeout=5,
                            creationflags=CREATE_NO_WINDOW,
                        )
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
            if not ctypes.windll.version.GetFileVersionInfoW(filepath, None, size, res):
                return None
            p = ctypes.c_void_p()
            u_len = ctypes.c_uint()
            if not ctypes.windll.version.VerQueryValueW(res, "\\", ctypes.byref(p), ctypes.byref(u_len)):
                return None
            if not p.value:
                return None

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
            out = subprocess.check_output(
                [filepath, "version"],
                text=True,
                timeout=3,
                creationflags=CREATE_NO_WINDOW,
            )
            m = re.search(r"(\d+\.\d+\.\d+)", out.splitlines()[0])
            return m.group(1) if m else out.splitlines()[0][:20]
        except Exception:
            return None

    @staticmethod
    def get_singbox_version(filepath):
        if not filepath or not os.path.exists(filepath):
            return None
        try:
            out = subprocess.check_output(
                [filepath, "version"],
                text=True,
                timeout=3,
                creationflags=CREATE_NO_WINDOW,
            )
            m = re.search(r"(\d+\.\d+\.\d+)", out.splitlines()[0])
            return m.group(1) if m else out.splitlines()[0][:20]
        except Exception:
            return None

    @staticmethod
    def get_aether_version(filepath):
        if not filepath or not os.path.exists(filepath):
            return "Not bundled"
        try:
            out = subprocess.check_output(
                [filepath, "--version"],
                text=True,
                timeout=3,
                creationflags=CREATE_NO_WINDOW,
            )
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
        """Recursively copies extracted PattN files into patten/, returning (ok, failed_files)."""
        os.makedirs(dst_dir, exist_ok=True)
        self._stop_engine_processes()
        failed = []
        for root, _, files in os.walk(src_dir):
            rel = os.path.relpath(root, src_dir)
            target_root = dst_dir if rel == "." else os.path.join(dst_dir, rel)
            os.makedirs(target_root, exist_ok=True)
            for fname in files:
                src_file = os.path.join(root, fname)
                dst_file = os.path.join(target_root, fname)
                ext = os.path.splitext(fname)[1].lower()
                if ext in (".exe", ".dll"):
                    if not self._safe_replace_binary(dst_file, src_file, proc_name=fname):
                        failed.append(os.path.join(rel, fname) if rel != "." else fname)
                else:
                    try:
                        shutil.copy2(src_file, dst_file)
                    except Exception:
                        failed.append(os.path.join(rel, fname) if rel != "." else fname)
        return len(failed) == 0, failed

    def sync_fork_upstream(self, log_cb=None, download_if_newer=True):
        """Checks patterniha/PattN releases and updates the bundled PattN engine."""
        patten_dir = self.get_patten_dir()
        target_exe = os.path.join(patten_dir, "PattN.exe")
        current_ver = self.get_installed_patten_tag()
        zip_target = os.path.join(patten_dir, "patten_update.zip")
        extract_temp = os.path.join(patten_dir, "patten_temp")

        try:
            if log_cb:
                log_cb("Checking upstream PattN release...")
            data = SmartDownloader.get_json_with_mirrors(PATTEN_UPSTREAM_REPO, timeout=12)
            if not data:
                self.last_sync_status = "PattN check failed"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                return False, "⚠️ PattN update check: Could not reach GitHub Releases."

            tag = data.get("tag_name", current_ver)

            if not download_if_newer:
                self.last_sync_status = f"PattN verified ({tag})"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                return True, f"✅ {tr('patten_up_to_date', tag=tag)}"

            if tag and os.path.exists(target_exe) and self.parse_version(current_ver) >= self.parse_version(tag):
                self.last_sync_status = f"Up to date with PattN ({tag})"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                return True, f"✅ {tr('patten_up_to_date', tag=tag)}"

            asset = next(
                (
                    a for a in data.get("assets", [])
                    if a.get("name", "").lower().endswith("windows-64.zip")
                    and "desktop" not in a.get("name", "").lower()
                    and "arm" not in a.get("name", "").lower()
                    and "aot" not in a.get("name", "").lower()
                ),
                None,
            )

            if not asset:
                self.last_sync_status = f"PattN asset missing ({tag})"
                self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
                return False, f"⚠️ PattN update: Release asset not found for {tag}"

            download_url = asset.get("browser_download_url")
            expected_size = asset.get("size") or None
            candidate_urls = [
                download_url,
                f"https://gh-proxy.com/{download_url}",
                f"https://ghfast.top/{download_url}",
            ]

            if log_cb:
                log_cb(f"Downloading PattN {tag}...")

            def dl_progress(pct):
                if log_cb:
                    log_cb(f"Downloading PattN {tag}: {pct}%")

            SmartDownloader.download_with_mirrors(
                candidate_urls,
                zip_target,
                min_bytes=50_000_000,
                timeout=240,
                progress_cb=dl_progress,
                expected_size=expected_size,
            )

            if log_cb:
                log_cb("Extracting PattN engine files...")
            if os.path.exists(extract_temp):
                shutil.rmtree(extract_temp, ignore_errors=True)
            os.makedirs(extract_temp, exist_ok=True)

            _safe_extract_zip(zip_target, extract_temp)

            extracted_root = None
            for root, _, files in os.walk(extract_temp):
                if any(f.lower() == "pattn.exe" for f in files):
                    extracted_root = root
                    break

            if not extracted_root:
                return False, "⚠️ PattN update: PattN.exe not found in archive"

            ok, failed = self._copy_tree_replace(extracted_root, patten_dir)
            if not ok:
                return False, f"⚠️ PattN update incomplete (locked/failed: {', '.join(failed[:5])})"

            # Ensure wintun.dll is also placed next to sing-box.exe
            xray_wintun = os.path.join(patten_dir, "bin", "xray", "wintun.dll")
            sb_dir = os.path.join(patten_dir, "bin", "sing_box")
            if os.path.exists(xray_wintun) and os.path.isdir(sb_dir):
                try:
                    shutil.copy2(xray_wintun, os.path.join(sb_dir, "wintun.dll"))
                except Exception:
                    pass

            self._save_patten_tag(tag)
            self.last_sync_status = f"Updated to PattN ({tag})"
            self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
            return True, f"✅ {tr('patten_updated', tag=tag)}"

        except Exception as e:
            self.last_sync_status = f"PattN update error: {e}"
            self.last_sync_time = time.strftime("%Y-%m-%d %H:%M:%S")
            return False, f"⚠️ PattN check: {e}"
        finally:
            if os.path.exists(zip_target):
                try:
                    os.remove(zip_target)
                except Exception:
                    pass
            if os.path.exists(extract_temp):
                shutil.rmtree(extract_temp, ignore_errors=True)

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
            remote_asset = remote_assets.get(name)
            expected_size = remote_asset.get("size") if isinstance(remote_asset, dict) else None

            if os.path.exists(target) and os.path.getsize(target) > 5_000_000:
                local_size = os.path.getsize(target)
                size_mb = local_size / (1024 * 1024)
                if latest_tag and saved_geo_tag == latest_tag:
                    results.append(f"✅ {tr('geo_up_to_date', name=name, size=f'{size_mb:.1f}')}")
                    continue
                if remote_asset and expected_size and expected_size == local_size:
                    results.append(f"✅ {tr('geo_up_to_date', name=name, size=f'{size_mb:.1f}')}")
                    continue
                if not latest_tag and (time.time() - os.path.getmtime(target)) < 24 * 3600:
                    results.append(f"✅ {tr('geo_up_to_date', name=name, size=f'{size_mb:.1f}')}")
                    continue

            if log_cb:
                log_cb(f"Updating {name} via global CDN...")
            try:
                SmartDownloader.download_with_mirrors(
                    urls,
                    target,
                    min_bytes=2_000_000,
                    timeout=t_out,
                    expected_size=expected_size,
                )
                size_mb = os.path.getsize(target) / (1024 * 1024)
                results.append(f"✅ {tr('geo_updated', name=name, size=f'{size_mb:.1f}')}")
            except Exception as e:
                results.append(f"⚠️ {name} update error: {e}")

        return "\n".join(results), latest_tag

    def update_xray_core(self, log_cb=None):
        """Checks and downloads latest Xray-core release into patten/bin/xray/xray.exe."""
        if log_cb:
            log_cb("Checking latest Xray-core release...")
        xray_dir = os.path.join(self.get_bin_dir(), "xray")
        os.makedirs(xray_dir, exist_ok=True)
        target_exe = os.path.join(xray_dir, "xray.exe")
        current_ver = self.get_xray_version(target_exe)
        zip_target = os.path.join(xray_dir, "xray_update.zip")
        new_exe_path = os.path.join(xray_dir, "xray_new.exe")

        try:
            data = SmartDownloader.get_json_with_mirrors("XTLS/Xray-core", timeout=10)
            if not data:
                return "⚠️ Xray core check: Could not reach GitHub Releases."
            tag = data.get("tag_name", "latest")

            if tag != "latest" and current_ver and self.parse_version(current_ver) >= self.parse_version(tag):
                return f"✅ {tr('xray_up_to_date', tag=tag)}"

            asset = next(
                (
                    a for a in data.get("assets", [])
                    if "windows-64" in a.get("name", "").lower()
                    and "arm" not in a.get("name", "").lower()
                    and a.get("name", "").lower().endswith(".zip")
                ),
                None,
            )

            if not asset:
                return f"⚠️ Xray core check: Windows-64 asset not found for {tag}"

            download_url = asset.get("browser_download_url")
            candidate_urls = [
                download_url,
                f"https://gh-proxy.com/{download_url}",
                f"https://ghfast.top/{download_url}",
            ]

            if log_cb:
                log_cb(f"Downloading Xray-core {tag}...")
            SmartDownloader.download_with_mirrors(
                candidate_urls,
                zip_target,
                min_bytes=5_000_000,
                timeout=60,
                expected_size=asset.get("size") or None,
            )

            with zipfile.ZipFile(zip_target, "r") as z:
                for member in z.namelist():
                    if os.path.basename(member).lower() == "xray.exe":
                        with z.open(member) as zf, open(new_exe_path, "wb") as out:
                            shutil.copyfileobj(zf, out)
                        break

            if os.path.exists(new_exe_path) and os.path.getsize(new_exe_path) > 10_000_000:
                if self._safe_replace_binary(target_exe, new_exe_path, proc_name="xray.exe"):
                    return f"✅ {tr('xray_updated', tag=tag)}"
                return f"⚠️ Xray core update failed: could not replace {target_exe}"

            return "⚠️ Xray core update failed: xray.exe missing or incomplete in archive"
        except Exception as e:
            return f"⚠️ Xray core check: {e}"
        finally:
            for p in (zip_target, new_exe_path):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass

    def update_singbox_core(self, log_cb=None):
        """Checks and downloads latest Sing-box release into patten/bin/sing_box/sing-box.exe."""
        if log_cb:
            log_cb("Checking latest Sing-box release...")
        sb_dir = os.path.join(self.get_bin_dir(), "sing_box")
        os.makedirs(sb_dir, exist_ok=True)
        target_exe = os.path.join(sb_dir, "sing-box.exe")
        current_ver = self.get_singbox_version(target_exe)
        zip_target = os.path.join(sb_dir, "singbox_update.zip")
        new_exe_path = os.path.join(sb_dir, "singbox_new.exe")

        try:
            data = SmartDownloader.get_json_with_mirrors("SagerNet/sing-box", timeout=10)
            if not data:
                return "⚠️ Sing-box core check: Could not reach GitHub Releases."
            tag = data.get("tag_name", "latest")

            if tag != "latest" and current_ver and self.parse_version(current_ver) >= self.parse_version(tag):
                return f"✅ {tr('singbox_up_to_date', tag=tag)}"

            asset = next(
                (
                    a for a in data.get("assets", [])
                    if "windows-amd64" in a.get("name", "").lower()
                    and "legacy" not in a.get("name", "").lower()
                    and a.get("name", "").lower().endswith(".zip")
                ),
                None,
            )

            if not asset:
                return f"⚠️ Sing-box core check: Windows-amd64 asset not found for {tag}"

            download_url = asset.get("browser_download_url")
            candidate_urls = [
                download_url,
                f"https://gh-proxy.com/{download_url}",
                f"https://ghfast.top/{download_url}",
            ]

            if log_cb:
                log_cb(f"Downloading Sing-box {tag}...")
            SmartDownloader.download_with_mirrors(
                candidate_urls,
                zip_target,
                min_bytes=5_000_000,
                timeout=60,
                expected_size=asset.get("size") or None,
            )

            with zipfile.ZipFile(zip_target, "r") as z:
                for member in z.namelist():
                    if os.path.basename(member).lower() == "sing-box.exe":
                        with z.open(member) as zf, open(new_exe_path, "wb") as out:
                            shutil.copyfileobj(zf, out)
                        break

            if os.path.exists(new_exe_path) and os.path.getsize(new_exe_path) > 10_000_000:
                if self._safe_replace_binary(target_exe, new_exe_path, proc_name="sing-box.exe"):
                    return f"✅ {tr('singbox_updated', tag=tag)}"
                return f"⚠️ Sing-box core update failed: could not replace {target_exe}"

            return "⚠️ Sing-box core update failed: sing-box.exe missing or incomplete in archive"
        except Exception as e:
            return f"⚠️ Sing-box core check: {e}"
        finally:
            for p in (zip_target, new_exe_path):
                if os.path.exists(p):
                    try:
                        os.remove(p)
                    except Exception:
                        pass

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
        """Parses version strings like 'v3.0.1', 'v3.0.1-beta.1', or '8.0.6-P51' into comparable tuples.

        Prerelease tags (alpha, beta, rc, pre, dev) rank below final releases.
        PattN patch suffixes (-P51) rank above the base release.
        """
        raw = str(ver_str or "").strip().lstrip("vV")
        if not raw:
            return (0, 0, 0, 0, 0, 0, 0)

        patten_match = re.match(r"^(\d+(?:\.\d+)*)-P(\d+)(?:-(alpha|beta|rc|pre|dev)[\.\-]?(\d*))?$", raw, re.IGNORECASE)
        if patten_match:
            base = [int(x) for x in patten_match.group(1).split(".")]
            while len(base) < 3:
                base.append(0)
            p_num = int(patten_match.group(2))
            pre_tag = (patten_match.group(3) or "").lower()
            pre_num = int(patten_match.group(4) or 0) if pre_tag else 0
            is_final = 0 if pre_tag else 1
            return (base[0], base[1], base[2], p_num, is_final, pre_num, 0)

        std_match = re.match(r"^(\d+(?:\.\d+)*)(?:-(alpha|beta|rc|pre|dev)[\.\-]?(\d*))?", raw, re.IGNORECASE)
        if std_match:
            base = [int(x) for x in std_match.group(1).split(".")]
            while len(base) < 3:
                base.append(0)
            pre_tag = (std_match.group(2) or "").lower()
            pre_num = int(std_match.group(3) or 0) if pre_tag else 0
            pre_rank = {"dev": 1, "alpha": 2, "beta": 3, "pre": 4, "rc": 5}.get(pre_tag, 0)
            is_final = 0 if pre_tag else 1
            return (base[0], base[1], base[2], 0, is_final, pre_rank, pre_num)

        numbers = [int(n) for n in re.findall(r"\d+", raw)]
        while len(numbers) < 3:
            numbers.append(0)
        return (numbers[0], numbers[1], numbers[2], 0, 1, 0, 0)

    def check_app_self_update(self):
        try:
            data = SmartDownloader.get_json_with_mirrors(ANITA_RELEASE_REPO, timeout=10, official_only=True)
            if not data:
                return {"update_available": False, "error": "Could not reach GitHub Releases."}
            if data.get("draft") or data.get("prerelease"):
                return {"update_available": False, "latest_version": CURRENT_VERSION, "current_version": CURRENT_VERSION}

            tag_name = str(data.get("tag_name") or "").strip()
            remote_ver = self.parse_version(tag_name)
            current_ver = self.parse_version(CURRENT_VERSION)

            assets = data.get("assets", [])
            setup_asset = next(
                (
                    a for a in assets
                    if str(a.get("name") or "").lower().startswith("anitavpn_setup_")
                    and str(a.get("name") or "").lower().endswith(".exe")
                ),
                None,
            )

            download_url = setup_asset.get("browser_download_url", "") if setup_asset else ""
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

    def download_app_update(self, setup_url, progress_cb=None, expected_size=None, expected_sha256=None):
        if not setup_url:
            raise ValueError("No download URL provided for update.")
        if not str(setup_url).lower().startswith("https://github.com/"):
            raise ValueError("Self-update URL must be an official HTTPS GitHub release URL.")

        update_dir = tempfile.mkdtemp(prefix="anitavpn_update_")
        installer_path = os.path.join(update_dir, "AnitaVPN_Update_Setup.exe")

        # Download elevated self-update installer strictly from official GitHub URL (no third-party mirrors).
        SmartDownloader.download_with_mirrors(
            [setup_url],
            installer_path,
            min_bytes=10_000_000,
            timeout=600,
            progress_cb=progress_cb,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
        )
        return installer_path

    def launch_update_installer(self, installer_path=None, target_version=""):
        if not installer_path or not os.path.isfile(installer_path):
            raise FileNotFoundError("Downloaded update installer not found.")

        tmp_dir = os.path.dirname(os.path.abspath(installer_path))
        updater_ps1 = os.path.join(tmp_dir, "anita_updater.ps1")
        updater_cmd = os.path.join(tmp_dir, "anita_updater.cmd")
        is_frozen = bool(getattr(sys, "frozen", False))
        current_exe = os.path.abspath(sys.executable) if is_frozen else r"C:\Program Files\AnitaVPN\AnitaVPN.exe"
        install_dir = os.path.dirname(current_exe) if is_frozen else ""
        data_dir = get_data_dir()
        os.makedirs(data_dir, exist_ok=True)
        log_file = os.path.join(data_dir, "anita_update.log")
        inno_log = os.path.join(data_dir, "anita_inno_setup.log")

        # PowerShell 5.1 compatible updater script; receives all dynamic values strictly via env vars.
        ps1_body = r"""$ErrorActionPreference = 'Continue'
$installer     = $env:ANITA_INSTALLER_PATH
$currentExe    = $env:ANITA_CURRENT_EXE
$installDir    = $env:ANITA_INSTALL_DIR
$parentPidRaw  = $env:ANITA_PARENT_PID
$targetVersion = $env:ANITA_TARGET_VERSION
$tmpDir        = $env:ANITA_TMP_DIR
$logFile       = $env:ANITA_LOG_FILE
$innoLog       = $env:ANITA_INNO_LOG
$targetProcs   = @('AnitaVPN', 'xray', 'sing-box', 'PattN', 'aether', 'mihomo')

function Write-Log {
    param([string]$Message)
    $ts = Get-Date -Format 'yyyy-MM-dd HH:mm:ss'
    $line = "[$ts] $Message"
    Write-Host $line
    if ($logFile) {
        try {
            Add-Content -Path $logFile -Value $line -Encoding UTF8 -ErrorAction SilentlyContinue
        } catch {}
    }
}

function Stop-TargetProcesses {
    foreach ($name in $targetProcs) {
        try {
            $procs = Get-Process -Name $name -ErrorAction SilentlyContinue
            if ($procs) {
                $procs | Stop-Process -Force -ErrorAction SilentlyContinue
            }
        } catch {}
        try {
            & taskkill.exe /F /IM "$name.exe" *> $null
        } catch {}
    }
}

Clear-Host
Write-Host "================================================================" -ForegroundColor Yellow
Write-Host "                     ANITA VPN AUTO-UPDATER                     " -ForegroundColor Yellow
if ($targetVersion) {
    Write-Host ("                     Target Version: " + $targetVersion) -ForegroundColor Cyan
}
Write-Host "================================================================" -ForegroundColor Yellow
Write-Host "  Applying update safely. Please wait; Anita VPN will restart." -ForegroundColor Gray
Write-Host "================================================================" -ForegroundColor Yellow
Write-Host ""

Write-Log "=== Anita VPN Auto-Updater started (target=$targetVersion, pid=$PID) ==="
Write-Log "Installer: $installer"
Write-Log "CurrentExe: $currentExe"
Write-Log "InstallDir: $installDir"

if (-not $installer -or -not (Test-Path -LiteralPath $installer)) {
    Write-Host ""
    Write-Host "ERROR: Installer file not found: $installer" -ForegroundColor Red
    Write-Log "ERROR: Installer file not found: $installer"
    Start-Sleep -Seconds 8
    exit 1
}

# 1. Wait up to 8s for parent PID to exit; force-stop if still alive after 3s.
if ($parentPidRaw -match '^\d+$') {
    $parentPid = [int]$parentPidRaw
    $waitStart = Get-Date
    while (((Get-Date) - $waitStart).TotalSeconds -lt 8) {
        $p = Get-Process -Id $parentPid -ErrorAction SilentlyContinue
        if (-not $p) { break }
        if (((Get-Date) - $waitStart).TotalSeconds -ge 3) {
            Write-Log "Parent process (PID $parentPid) still alive after 3s; forcing stop..."
            try { Stop-Process -Id $parentPid -Force -ErrorAction SilentlyContinue } catch {}
        }
        Start-Sleep -Milliseconds 300
    }
}

# 2. Force-stop all Anita VPN & engine processes (including tray instances).
Write-Log "Stopping running Anita VPN and engine processes..."
Stop-TargetProcesses

# 3. Reset Windows system proxy.
try {
    $proxyReg = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
    Set-ItemProperty -Path $proxyReg -Name 'ProxyEnable' -Value 0 -Type DWord -ErrorAction SilentlyContinue
    Write-Log "Windows system proxy reset (ProxyEnable=0)."
} catch {
    Write-Log "Warning: Could not reset system proxy: $($_.Exception.Message)"
}

# 4. Wait-for-unlock loop (up to 15s, poll every 500ms).
$unlockDeadline = (Get-Date).AddSeconds(15)
$isUnlocked = $false
while ((Get-Date) -lt $unlockDeadline) {
    $running = @()
    foreach ($name in $targetProcs) {
        if (Get-Process -Name $name -ErrorAction SilentlyContinue) {
            $running += $name
        }
    }
    if ($running.Count -gt 0) {
        Write-Log ("Waiting for processes to exit: " + ($running -join ', '))
        Stop-TargetProcesses
        Start-Sleep -Milliseconds 500
        continue
    }

    $fileLocked = $false
    if ($currentExe -and (Test-Path -LiteralPath $currentExe)) {
        $fs = $null
        try {
            $fs = [System.IO.File]::Open($currentExe, 'Open', 'ReadWrite', 'None')
        } catch [System.UnauthorizedAccessException] {
            $fs = $null
            # Non-elevated process cannot open ReadWrite under Program Files; probe Read-exclusive instead.
            try {
                $fs = [System.IO.File]::Open($currentExe, 'Open', 'Read', 'None')
            } catch [System.UnauthorizedAccessException] {
                $fileLocked = $false
            } catch {
                $fileLocked = $true
            }
        } catch {
            $fileLocked = $true
        } finally {
            if ($null -ne $fs) {
                $fs.Close()
                $fs.Dispose()
            }
        }
    }

    if (-not $fileLocked) {
        $isUnlocked = $true
        break
    }

    Write-Log "Waiting for file lock release on $currentExe..."
    Start-Sleep -Milliseconds 500
}
if (-not $isUnlocked) {
    Write-Log "Warning: Unlock wait timed out after 15s; continuing to installer."
} else {
    Write-Log "All target processes stopped and files unlocked."
}

# 5. Build Inno Setup arguments (quote paths containing spaces).
$innoArgs = @(
    '/VERYSILENT',
    '/SUPPRESSMSGBOXES',
    '/NORESTART',
    '/SP-',
    '/CLOSEAPPLICATIONS',
    '/FORCECLOSEAPPLICATIONS',
    ('/LOG="' + $innoLog + '"')
)
if ($installDir -and $installDir.Trim().Length -gt 0) {
    $cleanDir = $installDir.Trim().TrimEnd('\', '/')
    $innoArgs += ('/DIR="' + $cleanDir + '"')
}

# 6. Check elevation status.
$isElevated = $false
try {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    $isElevated = $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
} catch {}
Write-Log "Running elevated: $isElevated"

function Invoke-AnitaInstaller {
    $code = -1
    try {
        if ($isElevated) {
            $proc = Start-Process -FilePath $installer -ArgumentList $innoArgs -Wait -PassThru -ErrorAction Stop
        } else {
            $proc = Start-Process -FilePath $installer -ArgumentList $innoArgs -Verb RunAs -Wait -PassThru -ErrorAction Stop
        }
        if ($null -ne $proc) {
            $code = $proc.ExitCode
        }
    } catch {
        Write-Log "Installer invocation failed: $($_.Exception.Message)"
        $code = -1
    }

    # Safety loop (up to 15s) ensuring AnitaVPN_Update_Setup has fully exited.
    $setupDeadline = (Get-Date).AddSeconds(15)
    while ((Get-Date) -lt $setupDeadline) {
        if (-not (Get-Process -Name 'AnitaVPN_Update_Setup' -ErrorAction SilentlyContinue)) {
            break
        }
        Write-Log "Waiting for AnitaVPN_Update_Setup process to finish..."
        Start-Sleep -Milliseconds 500
    }

    return $code
}

# 7. Run installer synchronously; retry once on non-zero exit code.
Write-Log "Launching Inno Setup installer..."
$exitCode = Invoke-AnitaInstaller
Write-Log "Installer exit code (attempt 1): $exitCode"

if ($exitCode -ne 0) {
    Write-Log "Installer failed with exit code $exitCode. Killing lingering processes and retrying once..."
    Stop-TargetProcesses
    Start-Sleep -Seconds 2
    $exitCode = Invoke-AnitaInstaller
    Write-Log "Installer exit code (attempt 2): $exitCode"
}

if ($exitCode -ne 0) {
    Write-Host ""
    Write-Host "================================================================" -ForegroundColor Red
    Write-Host ("  ERROR: Update failed (exit code: " + $exitCode + ").") -ForegroundColor Red
    Write-Host ("  Update log: " + $logFile) -ForegroundColor Yellow
    Write-Host ("  Inno log:   " + $innoLog) -ForegroundColor Yellow
    Write-Host "================================================================" -ForegroundColor Red
    Write-Log "ERROR: Update failed after retry (exit code=$exitCode)."
    Start-Sleep -Seconds 8
    exit $exitCode
}

# 8. Resolve updated AnitaVPN.exe location.
$launchExe = ''
if ($currentExe -and (Test-Path -LiteralPath $currentExe)) {
    $launchExe = $currentExe
} elseif (Test-Path -LiteralPath 'C:\Program Files\AnitaVPN\AnitaVPN.exe') {
    $launchExe = 'C:\Program Files\AnitaVPN\AnitaVPN.exe'
} else {
    $regKeys = @(
        'HKLM:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}_is1',
        'HKLM:\SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}_is1',
        'HKCU:\SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\{8D6E4A72-5E1B-4C93-9B11-A7E5F4C2D900}_is1'
    )
    foreach ($rk in $regKeys) {
        try {
            $loc = (Get-ItemProperty -Path $rk -Name 'InstallLocation' -ErrorAction SilentlyContinue).InstallLocation
            if ($loc) {
                $candidate = Join-Path $loc 'AnitaVPN.exe'
                if (Test-Path -LiteralPath $candidate) {
                    $launchExe = $candidate
                    break
                }
            }
        } catch {}
    }
}

# 9. Flush filesystem and relaunch updated Anita VPN.
Start-Sleep -Seconds 1
if ($launchExe) {
    Write-Log "Relaunching Anita VPN: $launchExe"
    try {
        $workDir = Split-Path -Path $launchExe -Parent
        Start-Process -FilePath $launchExe -WorkingDirectory $workDir
    } catch {
        Write-Log "ERROR: Failed to launch $launchExe : $($_.Exception.Message)"
    }

    $confirmDeadline = (Get-Date).AddSeconds(6)
    $started = $false
    while ((Get-Date) -lt $confirmDeadline) {
        if (Get-Process -Name 'AnitaVPN' -ErrorAction SilentlyContinue) {
            $started = $true
            break
        }
        Start-Sleep -Milliseconds 400
    }
    if ($started) {
        Write-Log "Confirmed AnitaVPN is running."
    } else {
        Write-Log "Warning: AnitaVPN process not detected within 6s of launch."
    }
} else {
    Write-Log "ERROR: Could not locate installed AnitaVPN.exe to relaunch."
    Start-Sleep -Seconds 5
}

# 10. Schedule detached temp directory cleanup ONLY after everything above completes.
if ($tmpDir -and (Test-Path -LiteralPath $tmpDir)) {
    $cleanCmd = 'ping 127.0.0.1 -n 5 >nul & rmdir /s /q "' + $tmpDir + '"'
    try {
        Start-Process -FilePath 'cmd.exe' -ArgumentList '/c', $cleanCmd -WindowStyle Hidden
        Write-Log "Scheduled temp cleanup for $tmpDir."
    } catch {
        Write-Log "Warning: Failed to schedule temp cleanup: $($_.Exception.Message)"
    }
}

Write-Log "=== Anita VPN Auto-Updater finished successfully ==="
exit 0
"""

        cmd_body = r"""@echo off
chcp 65001 >nul
title Anita VPN Auto-Updater
where powershell.exe >nul 2>&1
if errorlevel 1 goto fallback
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ANITA_UPDATER_PS1%"
exit /b %ERRORLEVEL%

:fallback
echo ================================================================
echo                      ANITA VPN AUTO-UPDATER
echo ================================================================
echo  PowerShell unavailable; running fallback installer...
echo ================================================================
ping 127.0.0.1 -n 5 >nul
for %%P in (AnitaVPN.exe xray.exe sing-box.exe PattN.exe aether.exe mihomo.exe) do (
    taskkill /F /IM %%P >nul 2>&1
)
reg add "HKCU\Software\Microsoft\Windows\CurrentVersion\Internet Settings" /v ProxyEnable /t REG_DWORD /d 0 /f >nul 2>&1
ping 127.0.0.1 -n 3 >nul
if defined ANITA_INSTALL_DIR (
    start "" /wait "%ANITA_INSTALLER_PATH%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS /LOG="%ANITA_INNO_LOG%" /DIR="%ANITA_INSTALL_DIR%"
) else (
    start "" /wait "%ANITA_INSTALLER_PATH%" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART /SP- /CLOSEAPPLICATIONS /FORCECLOSEAPPLICATIONS /LOG="%ANITA_INNO_LOG%"
)
set "UPD_ERR=%ERRORLEVEL%"
if not "%UPD_ERR%"=="0" (
    echo Update installer exited with error code %UPD_ERR%.
    echo Inno log: %ANITA_INNO_LOG%
    ping 127.0.0.1 -n 9 >nul
    exit /b %UPD_ERR%
)
ping 127.0.0.1 -n 2 >nul
if exist "%ANITA_CURRENT_EXE%" (
    start "" "%ANITA_CURRENT_EXE%"
) else if exist "C:\Program Files\AnitaVPN\AnitaVPN.exe" (
    start "" "C:\Program Files\AnitaVPN\AnitaVPN.exe"
)
if defined ANITA_TMP_DIR (
    start "" /min cmd.exe /c "ping 127.0.0.1 -n 5 >nul & rmdir /s /q "%ANITA_TMP_DIR%""
)
exit /b 0
"""

        with open(updater_ps1, "w", encoding="utf-8-sig", newline="\r\n") as f:
            f.write(ps1_body)
        with open(updater_cmd, "w", encoding="utf-8", newline="\r\n") as f:
            f.write(cmd_body)

        env = os.environ.copy()
        env["ANITA_INSTALLER_PATH"] = os.path.abspath(installer_path)
        env["ANITA_CURRENT_EXE"] = current_exe
        env["ANITA_INSTALL_DIR"] = install_dir
        env["ANITA_PARENT_PID"] = str(os.getpid())
        env["ANITA_TARGET_VERSION"] = str(target_version or "")
        env["ANITA_TMP_DIR"] = tmp_dir
        env["ANITA_UPDATER_PS1"] = updater_ps1
        env["ANITA_LOG_FILE"] = log_file
        env["ANITA_INNO_LOG"] = inno_log

        subprocess.Popen(
            ["cmd.exe", "/c", updater_cmd],
            env=env,
            close_fds=True,
            creationflags=CREATE_NEW_CONSOLE | CREATE_NEW_PROCESS_GROUP,
        )
        return True

    def download_and_install_update(
        self,
        setup_url,
        progress_cb=None,
        expected_size=None,
        expected_sha256=None,
        target_version="",
    ):
        installer_path = self.download_app_update(
            setup_url,
            progress_cb=progress_cb,
            expected_size=expected_size,
            expected_sha256=expected_sha256,
        )
        return self.launch_update_installer(installer_path, target_version=target_version)

    def check_app_updates(self):
        res = self.check_app_self_update()
        if res.get("update_available"):
            return True, res.get("latest_version"), res.get("release_url")
        return False, res.get("latest_version", ""), ""

    def start_background_sync(self, interval_hours=6):
        def run_loop():
            if self._stop_event.wait(20):
                return
            while not self._stop_event.is_set():
                try:
                    self.update_all_components(log_cb=self.on_status)
                except Exception:
                    pass
                self._stop_event.wait(interval_hours * 3600)

        t = threading.Thread(target=run_loop, daemon=True)
        t.start()
