import base64
import json
import os
import re
import shutil
import tempfile
import threading
import time
import urllib.parse

try:
    import requests
except ImportError:
    requests = None

try:
    import yaml
except ImportError:
    yaml = None

from core.paths import get_data_dir

DATA_FILE = os.path.join(get_data_dir(), "servers.json")
_STORAGE_LOCK = threading.Lock()

AETHER_MODES = ("masque", "gool", "mim", "wg")
_AETHER_MODE_ALIASES = {
    "masque": "masque",
    "gool": "gool",
    "wiw": "gool",
    "mim": "mim",
    "masque-in-masque": "mim",
    "wg": "wg",
    "wireguard": "wg",
    "warp": "wg",
}
AETHER_SCAN_MODES = ("turbo", "balanced", "thorough", "verified", "ironclad")
AETHER_NOIZE_PROFILES = ("off", "light", "firewall", "balanced", "gfw", "aggressive")
FRAGMENT_PRESETS = {
    "standard": {"packets": "tlshello", "length": "100-200", "interval": "10-20"},
    "aggressive": {"packets": "tlshello", "length": "10-20", "interval": "10-20"},
    "extreme": {"packets": "1-3", "length": "10-20", "interval": "5-10"},
}


def resolve_fragment_config(settings: dict = None) -> dict:
    """Resolves TLS fragment parameters from preset or custom user settings."""
    cfg = settings if isinstance(settings, dict) else {}
    preset = str(cfg.get("fragment_preset") or "standard").strip().lower()
    if preset in FRAGMENT_PRESETS:
        return dict(FRAGMENT_PRESETS[preset])
    default = FRAGMENT_PRESETS["standard"]
    if preset == "custom":
        packets = str(cfg.get("fragment_packets") or "").strip() or default["packets"]
        length = str(cfg.get("fragment_length") or "").strip() or default["length"]
        interval = str(cfg.get("fragment_interval") or "").strip() or default["interval"]
        return {"packets": packets, "length": length, "interval": interval}
    return dict(default)


def create_aether_server(
    mode: str = "masque",
    scan: str = "balanced",
    endpoint: str = "",
    tag: str = "",
    transport: str = "h3",
    noize: str = "",
) -> dict:
    """Builds a normalized Aether (Cloudflare WARP / MASQUE / MiM / WireGuard) server entry."""
    raw_mode = str(mode or "").strip().lower()
    norm_mode = _AETHER_MODE_ALIASES.get(raw_mode, "masque")
    norm_scan = str(scan or "").strip().lower()
    if norm_scan not in AETHER_SCAN_MODES:
        norm_scan = "balanced"
    raw_tr = str(transport or "h3").strip().lower()
    norm_transport = "h2" if raw_tr in ("h2", "http2") else "h3"
    raw_noize = str(noize or "").strip().lower()
    norm_noize = raw_noize if raw_noize in AETHER_NOIZE_PROFILES else ""
    clean_ep = str(endpoint or "").strip()
    display_tag = str(tag or "").strip() or f"Aether-{norm_mode.upper()} ({norm_scan})"
    return {
        "type": "aether",
        "tag": display_tag,
        "server": clean_ep or "cloudflare-warp",
        "server_port": 443,
        "aether_mode": norm_mode,
        "aether_scan": norm_scan,
        "aether_transport": norm_transport,
        "aether_noize": norm_noize,
        "endpoint": clean_ep,
    }


def parse_aether(url: str) -> dict:
    """Parses aether:// URI links (e.g. aether://masque?scan=verified&h2=1#MyAether)."""
    netloc, query_str, name = extract_netloc(url, "aether")
    query = _parse_query_raw(query_str)

    mode = _qget(query, "mode").strip().lower()
    endpoint = _qget(query, "peer", "endpoint", "ep", "server").strip()
    netloc_clean = netloc.strip()
    if netloc_clean.lower() in _AETHER_MODE_ALIASES:
        if not mode:
            mode = _AETHER_MODE_ALIASES[netloc_clean.lower()]
    elif netloc_clean:
        if not endpoint:
            endpoint = netloc_clean
    if not mode:
        mode = "masque"

    scan = _qget(query, "scan", default="balanced").strip().lower()
    transport = _qget(query, "transport").strip().lower()
    if not transport and _is_truthy(_qget(query, "h2")):
        transport = "h2"
    noize = _qget(query, "noize").strip().lower()
    srv = create_aether_server(
        mode=mode,
        scan=scan,
        endpoint=endpoint,
        tag=name,
        transport=transport or "h3",
        noize=noize,
    )
    srv["raw_uri"] = url.strip()
    return srv


def decode_base64(data: str) -> str:
    """Safely decodes standard or URL-safe base64 strings with loose padding."""
    clean = re.sub(r"\s+", "", data)
    clean = clean.replace("-", "+").replace("_", "/")
    missing = len(clean) % 4
    if missing:
        clean += "=" * (4 - missing)
    raw = base64.b64decode(clean)
    try:
        return raw.decode("utf-8")
    except Exception:
        return raw.decode("latin-1", errors="ignore")


def extract_netloc(url_str: str, scheme: str):
    """Safely extracts netloc, query, and decoded fragment from custom URI schemes."""
    prefix = f"{scheme}://"
    if not url_str.lower().startswith(prefix):
        return "", "", ""
    rest = url_str[len(prefix):]

    fragment = ""
    if "#" in rest:
        rest, fragment = rest.split("#", 1)
        fragment = urllib.parse.unquote(fragment.strip())

    query = ""
    if "?" in rest:
        rest, query = rest.split("?", 1)

    rest = rest.rstrip("/")
    return rest, query, fragment


def _parse_query_raw(query_str: str) -> dict:
    """Parses URI query parameters with a single percent-decode, preserving literal '+'."""
    result = {}
    if not query_str:
        return result
    for part in query_str.split("&"):
        if not part:
            continue
        if "=" in part:
            k_raw, v_raw = part.split("=", 1)
        else:
            k_raw, v_raw = part, ""
        key = urllib.parse.unquote(k_raw).strip().lower()
        val = urllib.parse.unquote(v_raw)
        if key:
            result.setdefault(key, []).append(val)
    return result


def _qget(query: dict, *keys, default: str = "") -> str:
    """Case-insensitive query parameter getter."""
    for k in keys:
        vals = query.get(k.lower())
        if vals:
            return vals[0]
    return default


def _qhas(query: dict, *keys) -> bool:
    return any(k.lower() in query for k in keys)


def _normalize_port_ranges(raw_val: str):
    """Parses port range specs like '20000-30000,40000:50000' into Sing-box list + fallback int port."""
    if not raw_val:
        return [], None
    ranges = []
    first_port = None
    for part in str(raw_val).split(","):
        tok = part.strip()
        if not tok:
            continue
        if "-" in tok:
            a, b = tok.split("-", 1)
            a, b = a.strip(), b.strip()
            if a.isdigit() and b.isdigit():
                ranges.append(f"{a}:{b}")
                if first_port is None:
                    first_port = int(a)
        elif ":" in tok:
            a, b = tok.split(":", 1)
            a, b = a.strip(), b.strip()
            if a.isdigit() and b.isdigit():
                ranges.append(f"{a}:{b}")
                if first_port is None:
                    first_port = int(a)
        elif tok.isdigit():
            ranges.append(f"{tok}:{tok}")
            if first_port is None:
                first_port = int(tok)
    return ranges, first_port


def _split_host_port(host_port: str, allow_range: bool = False):
    """Splits IPv4/domain:port or [IPv6]:port safely, optionally supporting port ranges."""
    host_port = host_port.strip()
    if host_port.startswith("["):
        if "]:" not in host_port:
            raise ValueError(f"Missing port in IPv6 address: {host_port}")
        host, port_part = host_port[1:].split("]:", 1)
    else:
        if ":" not in host_port:
            raise ValueError(f"Missing port in server address: {host_port}")
        host, port_part = host_port.rsplit(":", 1)

    host = host.strip()
    port_raw = port_part.split("/")[0].strip()
    if allow_range and ("-" in port_raw or "," in port_raw):
        ranges, first_port = _normalize_port_ranges(port_raw)
        if first_port is None:
            raise ValueError(f"Invalid port range: {port_raw}")
        return host, first_port, ranges
    port = int(port_raw)
    if allow_range:
        return host, port, []
    return host, port


def _parse_alpn(val) -> list:
    if not val:
        return []
    if isinstance(val, (list, tuple)):
        return [str(item).strip() for item in val if str(item).strip()]
    return [item.strip() for item in str(val).split(",") if item.strip()]


def _parse_extra_json(val: str):
    if not val:
        return None
    raw = str(val).strip()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    return None


def _is_truthy(val) -> bool:
    return str(val if val is not None else "").strip().lower() in ("1", "true", "yes")


def _parse_query_transport(query: dict, server: str):
    """Builds a normalized transport dict from URI query parameters."""
    transport_type = (_qget(query, "type", default="tcp") or "tcp").lower()
    path_raw = _qget(query, "path")
    host_raw = _qget(query, "host")
    header_type = (_qget(query, "headertype", "header_type") or "").lower()

    if transport_type in ("tcp", "raw"):
        if header_type == "http":
            return {
                "type": "tcp",
                "header_type": "http",
                "path": path_raw or "/",
                "headers": {"Host": host_raw} if host_raw else {},
            }
        return None

    if transport_type == "ws":
        host = host_raw or server
        return {
            "type": "ws",
            "path": path_raw or "/",
            "headers": {"Host": host},
        }

    if transport_type == "grpc":
        svc = _qget(query, "servicename", "service_name") or path_raw
        tr_obj = {
            "type": "grpc",
            "service_name": svc,
        }
        mode = (_qget(query, "mode") or "").lower()
        if mode:
            tr_obj["mode"] = mode
        authority = _qget(query, "authority")
        if authority:
            tr_obj["authority"] = authority
        return tr_obj

    if transport_type == "httpupgrade":
        return {
            "type": "httpupgrade",
            "path": path_raw or "/",
            "host": host_raw or server,
        }

    if transport_type in ("xhttp", "splithttp"):
        tr_obj = {
            "type": "xhttp",
            "path": path_raw or "/",
            "host": host_raw or server,
            "mode": _qget(query, "mode", default="auto") or "auto",
        }
        extra = _parse_extra_json(_qget(query, "extra"))
        if extra:
            tr_obj["extra"] = extra
        return tr_obj

    if transport_type in ("h2", "http"):
        hosts = [h.strip() for h in host_raw.split(",") if h.strip()]
        return {
            "type": "http",
            "path": path_raw or "/",
            "host": hosts or [server],
        }

    return None


def _parse_query_tls(query: dict, server: str, force_tls: bool = False):
    """Builds a normalized TLS/Reality dict from URI query params (including PattN fields)."""
    security = (_qget(query, "security") or "").lower()
    if force_tls and security not in ("tls", "reality"):
        security = "tls"
    if security not in ("tls", "reality"):
        return None

    sni = _qget(query, "sni") or server
    insecure_val = _qget(query, "allowinsecure", "allow_insecure", "insecure", default="0")
    tls = {
        "enabled": True,
        "server_name": sni,
        "insecure": _is_truthy(insecure_val),
    }

    if _qhas(query, "fp"):
        fp = _qget(query, "fp").strip()
        tls["utls"] = {
            "enabled": bool(fp),
            "fingerprint": fp,
        }
    else:
        tls["utls"] = {
            "enabled": True,
            "fingerprint": "chrome",
        }

    alpn = _parse_alpn(_qget(query, "alpn"))
    if alpn:
        tls["alpn"] = alpn

    cipher_suites = _qget(query, "ciphersuites", "cipher_suites").strip()
    if cipher_suites:
        tls["cipher_suites"] = cipher_suites

    pin = _qget(query, "pinsha256", "pin_sha256", "pcs").strip()
    if pin:
        tls["pin_sha256"] = pin

    if security == "reality":
        tls["reality"] = {
            "enabled": True,
            "public_key": _qget(query, "pbk").strip(),
            "short_id": _qget(query, "sid").strip(),
            "spider_x": _qget(query, "spx"),
        }

    return tls


def parse_vless(url: str):
    netloc, query_str, name = extract_netloc(url, "vless")
    if "@" not in netloc:
        raise ValueError("Missing '@' separator in VLESS link")

    uuid, server_port = netloc.rsplit("@", 1)
    server, port = _split_host_port(server_port)

    query = _parse_query_raw(query_str)
    tag = name or f"VLESS-{server}"

    outbound = {
        "type": "vless",
        "tag": tag,
        "server": server,
        "server_port": port,
        "uuid": urllib.parse.unquote(uuid.strip()),
        "encryption": (_qget(query, "encryption", default="none") or "none").strip(),
        "packet_encoding": "xudp",
        "raw_uri": url.strip(),
    }

    flow = _qget(query, "flow").strip()
    if flow:
        outbound["flow"] = flow

    tls = _parse_query_tls(query, server, force_tls=False)
    if tls:
        outbound["tls"] = tls

    transport = _parse_query_transport(query, server)
    if transport:
        outbound["transport"] = transport

    return outbound


def parse_vmess(url: str):
    b64_str = url.split("://", 1)[1].strip()
    if "#" in b64_str:
        b64_str = b64_str.split("#", 1)[0].strip()
    if "?" in b64_str:
        b64_str = b64_str.split("?", 1)[0].strip()
    b64_str = b64_str.rstrip("/")
    json_str = decode_base64(b64_str)
    data = json.loads(json_str)

    server = str(data.get("add") or "").strip().strip("[]")
    if not server:
        raise ValueError("Missing server address in VMess link")
    port_raw = data.get("port")
    if port_raw is None or str(port_raw).strip() == "":
        raise ValueError("Missing port in VMess link")
    port = int(str(port_raw).strip())
    aid_raw = str(data.get("aid") if data.get("aid") is not None else "0").strip() or "0"
    tag = str(data.get("ps") or "").strip() or f"VMess-{server}"

    outbound = {
        "type": "vmess",
        "tag": tag,
        "server": server,
        "server_port": port,
        "uuid": str(data.get("id") or "").strip(),
        "security": str(data.get("scy") or "auto").strip(),
        "alter_id": int(aid_raw),
        "packet_encoding": "xudp",
        "raw_uri": url.strip(),
    }

    tls_type = str(data.get("tls") or "").lower()
    if tls_type in ("tls", "1", "true"):
        insecure_raw = data.get("allowInsecure", data.get("allow_insecure", data.get("insecure", "0")))
        tls_cfg = {
            "enabled": True,
            "server_name": str(data.get("sni") or data.get("host") or server).strip(),
            "insecure": _is_truthy(insecure_raw),
        }
        if "fp" in data:
            fp = str(data.get("fp") or "").strip()
            tls_cfg["utls"] = {"enabled": bool(fp), "fingerprint": fp}
        else:
            tls_cfg["utls"] = {"enabled": True, "fingerprint": "chrome"}
        alpn = _parse_alpn(data.get("alpn"))
        if alpn:
            tls_cfg["alpn"] = alpn
        cs = str(data.get("cipherSuites") or data.get("cipher_suites") or "").strip()
        if cs:
            tls_cfg["cipher_suites"] = cs
        outbound["tls"] = tls_cfg

    net_type = str(data.get("net") or "tcp").lower()
    host = str(data.get("host") or server).strip()
    path = str(data.get("path") or "/").strip()
    header_type = str(data.get("type") or "").lower()

    if net_type == "ws":
        outbound["transport"] = {
            "type": "ws",
            "path": path,
            "headers": {"Host": host},
        }
    elif net_type == "grpc":
        tr_obj = {
            "type": "grpc",
            "service_name": str(data.get("path") or "").strip(),
            "mode": str(data.get("type") or "").lower(),
        }
        if data.get("host"):
            tr_obj["authority"] = str(data.get("host")).strip()
        outbound["transport"] = tr_obj
    elif net_type == "httpupgrade":
        outbound["transport"] = {
            "type": "httpupgrade",
            "path": path,
            "host": host,
        }
    elif net_type in ("xhttp", "splithttp"):
        tr_obj = {
            "type": "xhttp",
            "path": path,
            "host": host,
            "mode": str(data.get("type") or "auto"),
        }
        extra = _parse_extra_json(data.get("extra")) if isinstance(data.get("extra"), str) else data.get("extra")
        if isinstance(extra, dict):
            tr_obj["extra"] = extra
        outbound["transport"] = tr_obj
    elif net_type in ("h2", "http"):
        outbound["transport"] = {
            "type": "http",
            "path": path,
            "host": [h.strip() for h in host.split(",") if h.strip()] or [server],
        }
    elif net_type in ("tcp", "raw") and header_type == "http":
        outbound["transport"] = {
            "type": "tcp",
            "header_type": "http",
            "path": path,
            "headers": {"Host": host} if host else {},
        }

    return outbound


def parse_trojan(url: str):
    netloc, query_str, name = extract_netloc(url, "trojan")
    if "@" not in netloc:
        raise ValueError("Missing '@' in Trojan link")
    password, server_port = netloc.rsplit("@", 1)
    server, port = _split_host_port(server_port)

    query = _parse_query_raw(query_str)
    tag = name or f"Trojan-{server}"

    outbound = {
        "type": "trojan",
        "tag": tag,
        "server": server,
        "server_port": port,
        "password": urllib.parse.unquote(password.strip()),
        "raw_uri": url.strip(),
    }

    tls = _parse_query_tls(query, server, force_tls=True)
    if tls:
        outbound["tls"] = tls

    transport = _parse_query_transport(query, server)
    if transport:
        outbound["transport"] = transport

    return outbound


def parse_ss(url: str):
    netloc, query_str, name = extract_netloc(url, "ss")
    unquoted_fields = False
    if "@" in netloc:
        userinfo_raw, server_port = netloc.rsplit("@", 1)
        userinfo_dec = urllib.parse.unquote(userinfo_raw)
        if ":" in userinfo_dec:
            userinfo = userinfo_dec
            unquoted_fields = True
        else:
            try:
                userinfo = decode_base64(userinfo_dec)
                unquoted_fields = True
            except Exception:
                userinfo = userinfo_dec
    else:
        try:
            decoded = decode_base64(urllib.parse.unquote(netloc))
            if "@" in decoded:
                userinfo, server_port = decoded.rsplit("@", 1)
                unquoted_fields = True
            else:
                raise ValueError("Invalid base64 payload in Shadowsocks URL")
        except Exception:
            raise ValueError("Invalid Shadowsocks URL structure")

    if ":" not in userinfo:
        raise ValueError("Shadowsocks method and password missing ':'")
    method, password = userinfo.split(":", 1)
    if not unquoted_fields:
        method = urllib.parse.unquote(method)
        password = urllib.parse.unquote(password)
    server, port = _split_host_port(server_port)

    query = _parse_query_raw(query_str)
    tag = name or f"SS-{server}"
    outbound = {
        "type": "shadowsocks",
        "tag": tag,
        "server": server,
        "server_port": port,
        "method": method.strip(),
        "password": password.strip(),
        "raw_uri": url.strip(),
    }
    plugin = _qget(query, "plugin").strip()
    if plugin:
        outbound["plugin"] = plugin
    return outbound


def parse_hysteria2(url: str):
    scheme = "hy2" if url.lower().startswith("hy2://") else "hysteria2"
    netloc, query_str, name = extract_netloc(url, scheme)
    if "@" in netloc:
        auth, server_port = netloc.rsplit("@", 1)
    else:
        auth = ""
        server_port = netloc

    server, port, netloc_ranges = _split_host_port(server_port, allow_range=True)
    query = _parse_query_raw(query_str)
    tag = name or f"Hy2-{server}"

    insecure_val = _qget(query, "insecure", "allowinsecure", "allow_insecure", default="0")
    tls = {
        "enabled": True,
        "server_name": _qget(query, "sni") or server,
        "insecure": _is_truthy(insecure_val),
    }
    alpn = _parse_alpn(_qget(query, "alpn"))
    if alpn:
        tls["alpn"] = alpn
    pin = _qget(query, "pinsha256", "pin_sha256").strip()
    if pin:
        tls["pin_sha256"] = pin

    outbound = {
        "type": "hysteria2",
        "tag": tag,
        "server": server,
        "server_port": port,
        "password": urllib.parse.unquote(auth.strip()),
        "tls": tls,
        "raw_uri": url.strip(),
    }

    obfs = _qget(query, "obfs").strip()
    if obfs:
        outbound["obfs"] = {
            "type": obfs,
            "password": _qget(query, "obfs-password", "obfs_password"),
        }

    mport = _qget(query, "mport").strip()
    if mport:
        mport_ranges, _ = _normalize_port_ranges(mport)
        if mport_ranges:
            outbound["server_ports"] = mport_ranges
    elif netloc_ranges:
        outbound["server_ports"] = netloc_ranges

    return outbound


def parse_tuic(url: str):
    netloc, query_str, name = extract_netloc(url, "tuic")
    if "@" not in netloc:
        raise ValueError("Missing '@' in TUIC link")
    userinfo, server_port = netloc.rsplit("@", 1)
    if ":" in userinfo:
        uuid, password = userinfo.split(":", 1)
    else:
        uuid, password = userinfo, ""

    server, port = _split_host_port(server_port)
    query = _parse_query_raw(query_str)
    tag = name or f"TUIC-{server}"

    insecure_val = _qget(query, "allow_insecure", "allowinsecure", "insecure", default="0")
    tls = {
        "enabled": True,
        "server_name": _qget(query, "sni") or server,
        "insecure": _is_truthy(insecure_val),
    }
    alpn = _parse_alpn(_qget(query, "alpn", default="h3"))
    if alpn:
        tls["alpn"] = alpn

    return {
        "type": "tuic",
        "tag": tag,
        "server": server,
        "server_port": port,
        "uuid": urllib.parse.unquote(uuid.strip()),
        "password": urllib.parse.unquote(password.strip()),
        "congestion_control": (_qget(query, "congestion_control", default="bbr") or "bbr").strip(),
        "udp_relay_mode": (_qget(query, "udp_relay_mode", default="native") or "native").strip(),
        "tls": tls,
        "raw_uri": url.strip(),
    }


def _parse_clash_proxy(p: dict):
    """Parses a single Clash YAML proxy dict, returning outbound dict or None."""
    p_type = str(p.get("type") or "").lower()
    server = str(p.get("server") or "").strip().strip("[]")
    if not server:
        return None
    tag = str(p.get("name") or server)
    port_raw = p.get("port")
    if port_raw is None or str(port_raw).strip() == "":
        return None
    port_ranges, first_port = _normalize_port_ranges(str(port_raw))
    port = first_port if first_port is not None else int(str(port_raw).strip())
    sni = str(p.get("servername") or p.get("sni") or server).strip()
    net = str(p.get("network") or "tcp").lower()

    def _build_clash_transport():
        if net == "ws":
            ws_opts = p.get("ws-opts") if isinstance(p.get("ws-opts"), dict) else {}
            return {
                "type": "ws",
                "path": str(ws_opts.get("path") or "/"),
                "headers": ws_opts.get("headers") if isinstance(ws_opts.get("headers"), dict) else {},
            }
        if net == "grpc":
            grpc_opts = p.get("grpc-opts") if isinstance(p.get("grpc-opts"), dict) else {}
            return {
                "type": "grpc",
                "service_name": str(grpc_opts.get("grpc-service-name") or ""),
            }
        if net == "httpupgrade":
            hu_opts = p.get("httpupgrade-opts") if isinstance(p.get("httpupgrade-opts"), dict) else {}
            return {
                "type": "httpupgrade",
                "path": str(hu_opts.get("path") or "/"),
                "host": str(hu_opts.get("host") or server),
            }
        if net in ("xhttp", "splithttp"):
            xh_opts = p.get("xhttp-opts") if isinstance(p.get("xhttp-opts"), dict) else {}
            return {
                "type": "xhttp",
                "path": str(xh_opts.get("path") or "/"),
                "host": str(xh_opts.get("host") or server),
                "mode": str(xh_opts.get("mode") or "auto"),
            }
        if net in ("h2", "http"):
            h2_opts = p.get("h2-opts") if isinstance(p.get("h2-opts"), dict) else {}
            hosts = h2_opts.get("host")
            if isinstance(hosts, str):
                hosts = [h.strip() for h in hosts.split(",") if h.strip()]
            elif not isinstance(hosts, list):
                hosts = [server]
            return {
                "type": "http",
                "path": str(h2_opts.get("path") or "/"),
                "host": hosts or [server],
            }
        return None

    if p_type == "vless":
        ob = {
            "type": "vless",
            "tag": tag,
            "server": server,
            "server_port": port,
            "uuid": str(p.get("uuid") or ""),
            "encryption": str(p.get("encryption") or "none"),
        }
        if p.get("flow"):
            ob["flow"] = str(p.get("flow"))
        if p.get("tls"):
            tls_obj = {
                "enabled": True,
                "server_name": sni,
                "insecure": bool(p.get("skip-cert-verify", False)),
            }
            if p.get("client-fingerprint"):
                tls_obj["utls"] = {"enabled": True, "fingerprint": str(p.get("client-fingerprint"))}
            alpn = _parse_alpn(p.get("alpn"))
            if alpn:
                tls_obj["alpn"] = alpn
            ro = p.get("reality-opts")
            if isinstance(ro, dict):
                tls_obj["reality"] = {
                    "enabled": True,
                    "public_key": str(ro.get("public-key") or ""),
                    "short_id": str(ro.get("short-id") if ro.get("short-id") is not None else ""),
                }
            ob["tls"] = tls_obj
        tr_obj = _build_clash_transport()
        if tr_obj:
            ob["transport"] = tr_obj
        return ob

    if p_type == "vmess":
        aid = p.get("alterId")
        ob = {
            "type": "vmess",
            "tag": tag,
            "server": server,
            "server_port": port,
            "uuid": str(p.get("uuid") or ""),
            "security": str(p.get("cipher") or "auto"),
            "alter_id": int(aid) if aid is not None and str(aid).strip() != "" else 0,
        }
        if p.get("tls"):
            tls_obj = {
                "enabled": True,
                "server_name": sni,
                "insecure": bool(p.get("skip-cert-verify", False)),
            }
            if p.get("client-fingerprint"):
                tls_obj["utls"] = {"enabled": True, "fingerprint": str(p.get("client-fingerprint"))}
            alpn = _parse_alpn(p.get("alpn"))
            if alpn:
                tls_obj["alpn"] = alpn
            ob["tls"] = tls_obj
        tr_obj = _build_clash_transport()
        if tr_obj:
            ob["transport"] = tr_obj
        return ob

    if p_type == "trojan":
        tls_obj = {
            "enabled": True,
            "server_name": str(p.get("sni") or p.get("servername") or server).strip(),
            "insecure": bool(p.get("skip-cert-verify", False)),
        }
        if p.get("client-fingerprint"):
            tls_obj["utls"] = {"enabled": True, "fingerprint": str(p.get("client-fingerprint"))}
        alpn = _parse_alpn(p.get("alpn"))
        if alpn:
            tls_obj["alpn"] = alpn
        ob = {
            "type": "trojan",
            "tag": tag,
            "server": server,
            "server_port": port,
            "password": str(p.get("password") or ""),
            "tls": tls_obj,
        }
        tr_obj = _build_clash_transport()
        if tr_obj:
            ob["transport"] = tr_obj
        return ob

    if p_type in ("ss", "shadowsocks"):
        return {
            "type": "shadowsocks",
            "tag": tag,
            "server": server,
            "server_port": port,
            "method": str(p.get("cipher") or ""),
            "password": str(p.get("password") or ""),
        }

    if p_type in ("hysteria2", "hy2"):
        tls_obj = {
            "enabled": True,
            "server_name": str(p.get("sni") or server).strip(),
            "insecure": bool(p.get("skip-cert-verify", False)),
        }
        alpn = _parse_alpn(p.get("alpn"))
        if alpn:
            tls_obj["alpn"] = alpn
        ob = {
            "type": "hysteria2",
            "tag": tag,
            "server": server,
            "server_port": port,
            "password": str(p.get("password") or ""),
            "tls": tls_obj,
        }
        if p.get("obfs"):
            ob["obfs"] = {
                "type": str(p.get("obfs")),
                "password": str(p.get("obfs-password") or ""),
            }
        ports_val = p.get("ports") or ""
        if ports_val:
            parsed_ranges, _ = _normalize_port_ranges(str(ports_val))
            if parsed_ranges:
                ob["server_ports"] = parsed_ranges
        elif port_ranges and "-" in str(port_raw):
            ob["server_ports"] = port_ranges
        return ob

    if p_type == "tuic":
        alpn = _parse_alpn(p.get("alpn")) or ["h3"]
        return {
            "type": "tuic",
            "tag": tag,
            "server": server,
            "server_port": port,
            "uuid": str(p.get("uuid") or ""),
            "password": str(p.get("password") or ""),
            "congestion_control": str(p.get("congestion-controller") or "bbr"),
            "udp_relay_mode": str(p.get("udp-relay-mode") or "native"),
            "tls": {
                "enabled": True,
                "server_name": str(p.get("sni") or server).strip(),
                "insecure": bool(p.get("skip-cert-verify", False)),
                "alpn": alpn,
            },
        }

    return None


def parse_clash_yaml(content: str):
    """Parses Clash YAML proxies into normalized outbounds, isolating per-proxy errors."""
    if yaml is None:
        return []
    try:
        data = yaml.safe_load(content)
    except Exception:
        return []
    if not isinstance(data, dict) or not isinstance(data.get("proxies"), list):
        return []

    servers = []
    for p in data["proxies"]:
        if not isinstance(p, dict):
            continue
        try:
            ob = _parse_clash_proxy(p)
            if ob:
                servers.append(ob)
        except Exception:
            continue
    return servers


def _try_parse_singbox_json(text: str):
    if not (text.startswith("{") and "outbounds" in text):
        return None
    try:
        sb_data = json.loads(text)
        if not isinstance(sb_data, dict):
            return None
        supported = ("vless", "vmess", "trojan", "shadowsocks", "hysteria2", "tuic")
        raw_outbounds = sb_data.get("outbounds", [])
        if not isinstance(raw_outbounds, list):
            return None
        valid = [o for o in raw_outbounds if isinstance(o, dict) and o.get("type") in supported]
        return valid or None
    except Exception:
        return None


def _extract_xray_display_endpoint(data: dict):
    """Extracts (host, port) from the first proxy outbound in a raw Xray JSON config."""
    outbounds = data.get("outbounds") or []
    for ob in outbounds:
        if not isinstance(ob, dict):
            continue
        proto = str(ob.get("protocol") or "").lower()
        if not proto or proto in ("freedom", "blackhole", "dns", "loopback"):
            continue
        settings = ob.get("settings") or {}
        if isinstance(settings, dict):
            if settings.get("address"):
                try:
                    return str(settings["address"]).strip(), int(settings.get("port") or 443)
                except (ValueError, TypeError):
                    return str(settings["address"]).strip(), 443
            vnext = settings.get("vnext")
            if isinstance(vnext, list) and vnext and isinstance(vnext[0], dict) and vnext[0].get("address"):
                try:
                    return str(vnext[0]["address"]).strip(), int(vnext[0].get("port") or 443)
                except (ValueError, TypeError):
                    return str(vnext[0]["address"]).strip(), 443
            servers = settings.get("servers")
            if isinstance(servers, list) and servers and isinstance(servers[0], dict) and servers[0].get("address"):
                try:
                    return str(servers[0]["address"]).strip(), int(servers[0].get("port") or 443)
                except (ValueError, TypeError):
                    return str(servers[0]["address"]).strip(), 443
    return "custom-xray", 443


def _try_parse_raw_xray_json(text: str):
    """Parses a full raw Xray JSON config (preserving fragment, dialerProxy, DNS, routing)."""
    if not (text.startswith("{") and "outbounds" in text):
        return None
    try:
        data = json.loads(text)
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    raw_outbounds = data.get("outbounds")
    if not isinstance(raw_outbounds, list) or not raw_outbounds:
        return None
    if not any(isinstance(o, dict) and isinstance(o.get("protocol"), str) for o in raw_outbounds):
        return None

    host, port = _extract_xray_display_endpoint(data)
    remarks = str(data.get("remarks") or "").strip()
    tag = remarks or f"Xray-JSON-{host}"
    return [{
        "type": "xray_json",
        "tag": tag,
        "server": host,
        "server_port": port,
        "raw_config": data,
    }]


def parse_raw_text(raw_text: str):
    """Extracts all supported proxy links from raw or base64 text."""
    raw_text = (raw_text or "").lstrip("\ufeff").strip()
    if not raw_text:
        return []

    # 1. Try Clash YAML
    if "proxies:" in raw_text:
        clash_servers = parse_clash_yaml(raw_text)
        if clash_servers:
            return clash_servers

    # 2. Try Sing-box JSON (ahead of raw Xray JSON so multi-outbound Sing-box subs stay split)
    sb_servers = _try_parse_singbox_json(raw_text)
    if sb_servers:
        return sb_servers

    # 3. Try raw Xray JSON config passthrough
    xray_servers = _try_parse_raw_xray_json(raw_text)
    if xray_servers:
        return xray_servers

    # 4. Try Base64 decoding
    working_text = raw_text
    try:
        decoded = decode_base64(raw_text).lstrip("\ufeff").strip()
        if decoded and (
            any(
                scheme in decoded.lower()
                for scheme in (
                    "vless://", "vmess://", "trojan://", "ss://",
                    "hy2://", "hysteria2://", "tuic://", "aether://", "proxies:",
                )
            )
            or (decoded.startswith("{") and "outbounds" in decoded)
        ):
            working_text = decoded
    except Exception:
        pass

    if "proxies:" in working_text:
        clash_servers = parse_clash_yaml(working_text)
        if clash_servers:
            return clash_servers

    sb_servers = _try_parse_singbox_json(working_text)
    if sb_servers:
        return sb_servers

    xray_servers = _try_parse_raw_xray_json(working_text)
    if xray_servers:
        return xray_servers

    # 5. Parse line-by-line URI links
    servers = []
    for line in working_text.splitlines():
        line = line.lstrip("\ufeff").strip()
        if not line:
            continue
        try:
            low = line.lower()
            if low.startswith("vless://"):
                servers.append(parse_vless(line))
            elif low.startswith("vmess://"):
                servers.append(parse_vmess(line))
            elif low.startswith("trojan://"):
                servers.append(parse_trojan(line))
            elif low.startswith("ss://"):
                servers.append(parse_ss(line))
            elif low.startswith("hy2://") or low.startswith("hysteria2://"):
                servers.append(parse_hysteria2(line))
            elif low.startswith("tuic://"):
                servers.append(parse_tuic(line))
            elif low.startswith("aether://"):
                servers.append(parse_aether(line))
        except Exception as e:
            print(f"Skipping line: {e}")
            continue

    return servers


def _decode_http_body(resp) -> str:
    """Decodes HTTP response body as UTF-8 when charset is absent or erroneously ISO-8859-1."""
    encoding = (getattr(resp, "encoding", None) or "").lower()
    content = getattr(resp, "content", None)
    if isinstance(content, (bytes, bytearray)):
        if not encoding or encoding in ("iso-8859-1", "latin-1", "ascii"):
            return content.decode("utf-8-sig", errors="replace").strip()
        try:
            return content.decode(encoding, errors="replace").lstrip("\ufeff").strip()
        except Exception:
            return content.decode("utf-8-sig", errors="replace").strip()
    return (getattr(resp, "text", "") or "").lstrip("\ufeff").strip()


def fetch_subscription_url(url: str, verify_tls: bool = True):
    """Fetches a subscription link with multi-User-Agent failover and strict TLS by default."""
    if requests is None:
        return "", "Python 'requests' package is not installed."

    user_agents = [
        "PattN/8.0.6",
        "v2rayN/8.0.6",
        "ClashMeta/v1.18.0",
        "sing-box/1.12.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    ]

    last_error = ""
    fallback_body = ""
    proxy_error_cls = getattr(requests.exceptions, "ProxyError", ())
    fatal_network_cls = (
        getattr(requests.exceptions, "ConnectionError", ()),
        getattr(requests.exceptions, "Timeout", ()),
    )
    ssl_error_cls = getattr(requests.exceptions, "SSLError", ())

    for trust_env in (True, False):
        session = requests.Session()
        session.trust_env = trust_env
        try:
            retry_without_proxy = False
            for ua in user_agents:
                try:
                    headers = {"User-Agent": ua, "Accept": "*/*"}
                    resp = session.get(
                        url,
                        headers=headers,
                        timeout=(8, 15),
                        verify=verify_tls,
                        allow_redirects=True,
                    )
                    if resp.status_code == 200:
                        body = _decode_http_body(resp)
                        if body:
                            if parse_raw_text(body):
                                return body, ""
                            fallback_body = fallback_body or body
                            last_error = "HTTP 200 returned unrecognized subscription format"
                            continue
                        last_error = "HTTP 200 returned empty response"
                    else:
                        last_error = f"HTTP status {resp.status_code}"
                except proxy_error_cls as e:
                    last_error = str(e)
                    if trust_env:
                        retry_without_proxy = True
                    break
                except ssl_error_cls as e:
                    last_error = str(e)
                    break
                except fatal_network_cls as e:
                    last_error = str(e)
                    break
                except Exception as e:
                    last_error = str(e)

            if not retry_without_proxy:
                break
        finally:
            try:
                session.close()
            except Exception:
                pass

    return fallback_body, last_error


def fetch_subscription(url_or_config: str):
    """Unified handler that fetches links or parses direct config blocks."""
    url_or_config = (url_or_config or "").lstrip("\ufeff").strip()
    if not url_or_config:
        return [], "Please enter a subscription link or paste config text."

    content = url_or_config
    low_input = url_or_config.lower()
    if low_input.startswith("http://") or low_input.startswith("https://"):
        content, err = fetch_subscription_url(url_or_config)
        if not content:
            friendly_hint = ""
            if "timed out" in err.lower() or "connection" in err.lower():
                friendly_hint = (
                    "\n\n💡 HINT: Your internet provider (ISP) appears to be blocking direct connection to this panel/port.\n"
                    "👉 Solution: Open the link in a browser (with VPN enabled), copy the config text (vless://, vmess://, etc.), "
                    "and use the '📋 Paste' button!"
                )
            return [], f"Failed to fetch subscription URL:\n{err}{friendly_hint}"

    servers = parse_raw_text(content)
    if not servers:
        return [], "No valid servers found. Supported: VLESS, VMess, Trojan, Shadowsocks, Hysteria2, TUIC, Aether, Clash YAML, Sing-box JSON, Xray JSON."

    return servers, ""


def get_combined_servers(subscriptions: list, active_sub_id: str = "all") -> list:
    """Returns servers filtered by active_sub_id (or all enabled subscriptions)."""
    combined = []
    if not isinstance(subscriptions, list):
        return combined
    for sub in subscriptions:
        if not isinstance(sub, dict):
            continue
        sub_id = sub.get("id", "")
        if active_sub_id != "all" and sub_id != active_sub_id:
            continue
        if not sub.get("enabled", True):
            continue

        sub_name = sub.get("name", "Sub")
        sub_servers = sub.get("servers")
        if not isinstance(sub_servers, list):
            continue
        for s in sub_servers:
            if not isinstance(s, dict):
                continue
            s_copy = dict(s)
            s_copy["sub_id"] = sub_id
            s_copy["sub_name"] = sub_name
            clean_tag = str(s.get("tag") or "Server").strip()
            proto = str(s.get("type") or "vless").upper()
            s_copy["full_display_tag"] = f"[{sub_name}] [{proto}] {clean_tag}"
            combined.append(s_copy)
    return combined


def _default_data():
    return {
        "url": "",
        "servers": [],
        "subscriptions": [],
        "active_sub_id": "all",
        "settings": {
            "auto_update_sub": True,
            "auto_update_components": True,
            "advanced_mode": False,
            "tunnel_mode": "tun",
            "routing_mode": "global",
            "enable_fragment": False,
            "enable_mux": False,
            "enable_noise": False,
            "fragment_preset": "standard",
            "fragment_packets": "tlshello",
            "fragment_length": "100-200",
            "fragment_interval": "10-20",
            "aether_mode": "masque",
            "aether_scan": "balanced",
            "language": "fa",
        },
    }


def _load_servers_unlocked():
    default_data = _default_data()
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8-sig") as f:
                d = json.load(f)
            if not isinstance(d, dict):
                raise ValueError("servers.json root must be a JSON object")

            if not isinstance(d.get("settings"), dict):
                d["settings"] = dict(default_data["settings"])
            else:
                for k, v in default_data["settings"].items():
                    if k not in d["settings"]:
                        d["settings"][k] = v

            if not isinstance(d.get("subscriptions"), list):
                d["subscriptions"] = []
                if d.get("url") or d.get("servers"):
                    legacy_servers = d.get("servers") if isinstance(d.get("servers"), list) else []
                    d["subscriptions"].append({
                        "id": "sub_1",
                        "name": "Main Subscription",
                        "url": d.get("url", ""),
                        "servers": legacy_servers,
                        "updated_at": "Imported",
                        "enabled": True,
                    })
            else:
                for sub in d["subscriptions"]:
                    if isinstance(sub, dict) and not isinstance(sub.get("servers"), list):
                        sub["servers"] = []

            if "active_sub_id" not in d:
                d["active_sub_id"] = "all"

            if d.get("subscriptions"):
                d["servers"] = get_combined_servers(d["subscriptions"], d.get("active_sub_id", "all"))
            elif not isinstance(d.get("servers"), list):
                d["servers"] = []

            return d
        except Exception:
            try:
                backup_path = f"{DATA_FILE}.corrupt.{int(time.time())}"
                shutil.copy2(DATA_FILE, backup_path)
            except Exception:
                pass
    return default_data


def _atomic_write_json(path: str, payload: dict):
    parent = os.path.dirname(os.path.abspath(path))
    os.makedirs(parent, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=parent,
            prefix=".servers_",
            suffix=".tmp",
            delete=False,
        ) as tf:
            tmp_path = tf.name
            json.dump(payload, tf, indent=4, ensure_ascii=False)
            tf.flush()
            try:
                os.fsync(tf.fileno())
            except Exception:
                pass
        os.replace(tmp_path, path)
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.remove(tmp_path)
            except Exception:
                pass


def save_servers(url: str, servers: list, settings: dict = None, subscriptions: list = None, active_sub_id: str = None):
    with _STORAGE_LOCK:
        data = _load_servers_unlocked()
        if subscriptions is not None:
            data["subscriptions"] = subscriptions
        if active_sub_id is not None:
            data["active_sub_id"] = active_sub_id

        subs = data.get("subscriptions", [])
        if subs:
            cur_active = data.get("active_sub_id", "all")
            data["servers"] = get_combined_servers(subs, cur_active)
            first_sub = next((s for s in subs if isinstance(s, dict) and s.get("id") == cur_active), subs[0])
            data["url"] = first_sub.get("url", url) if isinstance(first_sub, dict) else url
        else:
            data["url"] = url
            data["servers"] = servers if isinstance(servers, list) else []

        if settings:
            if not isinstance(data.get("settings"), dict):
                data["settings"] = {}
            data["settings"].update(settings)

        _atomic_write_json(DATA_FILE, data)


def load_servers():
    with _STORAGE_LOCK:
        return _load_servers_unlocked()
