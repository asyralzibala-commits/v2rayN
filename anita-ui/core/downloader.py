import hashlib
import os
import socket
import zipfile

try:
    import requests
except ImportError:
    requests = None

from core.version import VERSION_NUMBER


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
        s = requests.Session()
        s.trust_env = trust_env
        s.headers.update({
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                f"(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 AnitaVPN/{VERSION_NUMBER}"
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
