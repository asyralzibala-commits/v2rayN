import base64
import json
import os
import re
import urllib.parse
import urllib3
import requests
import yaml

from core.paths import get_data_dir

# Suppress insecure SSL warnings for self-signed proxy nodes
urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)

DATA_FILE = os.path.join(get_data_dir(), "servers.json")


def decode_base64(data: str) -> str:
    """Safely decodes standard or URL-safe base64 strings with loose padding."""
    clean = re.sub(r"\s+", "", data)
    clean = clean.replace("-", "+").replace("_", "/")
    missing = len(clean) % 4
    if missing:
        clean += "=" * (4 - missing)
    try:
        return base64.b64decode(clean).decode("utf-8")
    except Exception:
        return base64.b64decode(clean).decode("latin-1", errors="ignore")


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


def _split_host_port(host_port: str):
    """Splits IPv4/domain:port or [IPv6]:port safely."""
    host_port = host_port.strip()
    if host_port.startswith("["):
        if "]:" not in host_port:
            raise ValueError(f"Missing port in IPv6 address: {host_port}")
        host, port = host_port[1:].split("]:", 1)
        return host, int(port.split("/")[0])
    if ":" not in host_port:
        raise ValueError(f"Missing port in server address: {host_port}")
    host, port = host_port.rsplit(":", 1)
    return host.strip(), int(port.split("/")[0])


def _parse_alpn(val: str):
    if not val:
        return []
    return [item.strip() for item in urllib.parse.unquote(val).split(",") if item.strip()]


def _parse_extra_json(val: str):
    if not val:
        return None
    raw = urllib.parse.unquote(val).strip()
    try:
        parsed = json.loads(raw)
        if isinstance(parsed, dict):
            return parsed
    except Exception:
        pass
    return None


def _parse_query_transport(query: dict, server: str):
    """Builds a normalized transport dict from URI query parameters."""
    transport_type = (query.get("type", ["tcp"])[0] or "tcp").lower()
    path_raw = query.get("path", [""])[0]
    host_raw = query.get("host", [""])[0]
    header_type = (query.get("headerType", [""])[0] or "").lower()

    if transport_type in ("tcp", "raw"):
        if header_type == "http":
            return {
                "type": "tcp",
                "header_type": "http",
                "path": urllib.parse.unquote(path_raw or "/"),
                "headers": {"Host": urllib.parse.unquote(host_raw)} if host_raw else {},
            }
        return None

    if transport_type == "ws":
        host = urllib.parse.unquote(host_raw) or server
        return {
            "type": "ws",
            "path": urllib.parse.unquote(path_raw or "/"),
            "headers": {"Host": host},
        }

    if transport_type == "grpc":
        svc = urllib.parse.unquote(query.get("serviceName", [""])[0] or path_raw)
        tr_obj = {
            "type": "grpc",
            "service_name": svc,
        }
        mode = (query.get("mode", [""])[0] or "").lower()
        if mode:
            tr_obj["mode"] = mode
        authority = urllib.parse.unquote(query.get("authority", [""])[0])
        if authority:
            tr_obj["authority"] = authority
        return tr_obj

    if transport_type == "httpupgrade":
        return {
            "type": "httpupgrade",
            "path": urllib.parse.unquote(path_raw or "/"),
            "host": urllib.parse.unquote(host_raw) or server,
        }

    if transport_type in ("xhttp", "splithttp"):
        tr_obj = {
            "type": "xhttp",
            "path": urllib.parse.unquote(path_raw or "/"),
            "host": urllib.parse.unquote(host_raw) or server,
            "mode": (query.get("mode", ["auto"])[0] or "auto"),
        }
        extra = _parse_extra_json(query.get("extra", [""])[0])
        if extra:
            tr_obj["extra"] = extra
        return tr_obj

    if transport_type in ("h2", "http"):
        hosts = [h.strip() for h in urllib.parse.unquote(host_raw).split(",") if h.strip()]
        return {
            "type": "http",
            "path": urllib.parse.unquote(path_raw or "/"),
            "host": hosts or [server],
        }

    return None


def _parse_query_tls(query: dict, server: str, force_tls: bool = False):
    """Builds a normalized TLS/Reality dict from URI query params (including PattN fields)."""
    security = (query.get("security", [""])[0] or "").lower()
    if force_tls and security not in ("tls", "reality"):
        security = "tls"
    if security not in ("tls", "reality"):
        return None

    sni = urllib.parse.unquote(query.get("sni", [""])[0]) or server
    insecure_val = (query.get("allowInsecure", ["0"])[0] or "0").lower()
    tls = {
        "enabled": True,
        "server_name": sni,
        "insecure": insecure_val in ("1", "true", "yes"),
    }

    fp = (query.get("fp", ["chrome"])[0] or "").strip()
    if fp:
        tls["utls"] = {
            "enabled": True,
            "fingerprint": fp,
        }

    alpn = _parse_alpn(query.get("alpn", [""])[0])
    if alpn:
        tls["alpn"] = alpn

    cipher_suites = urllib.parse.unquote(
        query.get("cipherSuites", [""])[0] or query.get("cipher_suites", [""])[0]
    ).strip()
    if cipher_suites:
        tls["cipher_suites"] = cipher_suites

    if security == "reality":
        tls["reality"] = {
            "enabled": True,
            "public_key": query.get("pbk", [""])[0].strip(),
            "short_id": query.get("sid", [""])[0].strip(),
            "spider_x": urllib.parse.unquote(query.get("spx", [""])[0]),
        }

    return tls


def parse_vless(url: str):
    netloc, query_str, name = extract_netloc(url, "vless")
    if "@" not in netloc:
        raise ValueError("Missing '@' separator in VLESS link")

    uuid, server_port = netloc.split("@", 1)
    server, port = _split_host_port(server_port)

    query = urllib.parse.parse_qs(query_str, keep_blank_values=True)
    tag = name or f"VLESS-{server}"

    outbound = {
        "type": "vless",
        "tag": tag,
        "server": server,
        "server_port": port,
        "uuid": urllib.parse.unquote(uuid.strip()),
        "encryption": (query.get("encryption", ["none"])[0] or "none").strip(),
        "packet_encoding": "xudp",
        "raw_uri": url.strip(),
    }

    # Vision/XTLS flow — ONLY set when explicitly present
    flow = (query.get("flow", [""])[0] or "").strip()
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
    json_str = decode_base64(b64_str)
    data = json.loads(json_str)

    server = str(data.get("add", "")).strip()
    port = int(data.get("port", 443))
    tag = str(data.get("ps", "")).strip() or f"VMess-{server}"

    outbound = {
        "type": "vmess",
        "tag": tag,
        "server": server,
        "server_port": port,
        "uuid": str(data.get("id", "")).strip(),
        "security": str(data.get("scy", "") or "auto").strip(),
        "alter_id": int(data.get("aid", 0) or 0),
        "packet_encoding": "xudp",
        "raw_uri": url.strip(),
    }

    tls_type = str(data.get("tls", "")).lower()
    if tls_type in ("tls", "1", "true"):
        tls_cfg = {
            "enabled": True,
            "server_name": str(data.get("sni", "") or data.get("host", "") or server).strip(),
            "insecure": str(data.get("allowInsecure", "0")).lower() in ("1", "true"),
        }
        fp = str(data.get("fp", "chrome") or "").strip()
        if fp:
            tls_cfg["utls"] = {"enabled": True, "fingerprint": fp}
        alpn = _parse_alpn(str(data.get("alpn", "") or ""))
        if alpn:
            tls_cfg["alpn"] = alpn
        cs = str(data.get("cipherSuites", "") or data.get("cipher_suites", "") or "").strip()
        if cs:
            tls_cfg["cipher_suites"] = cs
        outbound["tls"] = tls_cfg

    net_type = str(data.get("net", "tcp") or "tcp").lower()
    host = str(data.get("host", "") or server).strip()
    path = str(data.get("path", "/") or "/").strip()
    header_type = str(data.get("type", "") or "").lower()

    if net_type == "ws":
        outbound["transport"] = {
            "type": "ws",
            "path": path,
            "headers": {"Host": host},
        }
    elif net_type == "grpc":
        outbound["transport"] = {
            "type": "grpc",
            "service_name": str(data.get("path", "") or "").strip(),
            "mode": str(data.get("type", "") or "").lower(),
        }
    elif net_type == "httpupgrade":
        outbound["transport"] = {
            "type": "httpupgrade",
            "path": path,
            "host": host,
        }
    elif net_type in ("xhttp", "splithttp"):
        outbound["transport"] = {
            "type": "xhttp",
            "path": path,
            "host": host,
            "mode": str(data.get("type", "auto") or "auto"),
        }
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
    password, server_port = netloc.split("@", 1)
    server, port = _split_host_port(server_port)

    query = urllib.parse.parse_qs(query_str, keep_blank_values=True)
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
    if "@" in netloc:
        userinfo, server_port = netloc.split("@", 1)
        if ":" not in userinfo:
            try:
                userinfo = decode_base64(userinfo)
            except Exception:
                pass
    else:
        try:
            decoded = decode_base64(netloc)
            if "@" in decoded:
                userinfo, server_port = decoded.split("@", 1)
            else:
                raise ValueError("Invalid base64 payload in Shadowsocks URL")
        except Exception:
            raise ValueError("Invalid Shadowsocks URL structure")

    if ":" not in userinfo:
        raise ValueError("Shadowsocks method and password missing ':'")
    method, password = userinfo.split(":", 1)
    server, port = _split_host_port(server_port)

    tag = name or f"SS-{server}"
    return {
        "type": "shadowsocks",
        "tag": tag,
        "server": server,
        "server_port": port,
        "method": method.strip(),
        "password": password.strip(),
        "raw_uri": url.strip(),
    }


def parse_hysteria2(url: str):
    scheme = "hy2" if url.lower().startswith("hy2://") else "hysteria2"
    netloc, query_str, name = extract_netloc(url, scheme)
    if "@" in netloc:
        auth, server_port = netloc.split("@", 1)
    else:
        auth = ""
        server_port = netloc

    server, port = _split_host_port(server_port)
    query = urllib.parse.parse_qs(query_str, keep_blank_values=True)
    tag = name or f"Hy2-{server}"

    tls = {
        "enabled": True,
        "server_name": urllib.parse.unquote(query.get("sni", [""])[0]) or server,
        "insecure": (query.get("insecure", ["0"])[0] or "0").lower() in ("1", "true"),
    }
    alpn = _parse_alpn(query.get("alpn", [""])[0])
    if alpn:
        tls["alpn"] = alpn
    pin = urllib.parse.unquote(query.get("pinSHA256", [""])[0]).strip()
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

    obfs = (query.get("obfs", [""])[0] or "").strip()
    if obfs:
        outbound["obfs"] = {
            "type": obfs,
            "password": urllib.parse.unquote(query.get("obfs-password", [""])[0]),
        }

    mport = (query.get("mport", [""])[0] or "").strip()
    if mport:
        outbound["server_ports"] = mport

    return outbound


def parse_tuic(url: str):
    netloc, query_str, name = extract_netloc(url, "tuic")
    if "@" not in netloc:
        raise ValueError("Missing '@' in TUIC link")
    userinfo, server_port = netloc.split("@", 1)
    if ":" in userinfo:
        uuid, password = userinfo.split(":", 1)
    else:
        uuid, password = userinfo, ""

    server, port = _split_host_port(server_port)
    query = urllib.parse.parse_qs(query_str, keep_blank_values=True)
    tag = name or f"TUIC-{server}"

    tls = {
        "enabled": True,
        "server_name": urllib.parse.unquote(query.get("sni", [""])[0]) or server,
        "insecure": (query.get("allow_insecure", query.get("insecure", ["0"]))[0] or "0").lower() in ("1", "true"),
    }
    alpn = _parse_alpn(query.get("alpn", ["h3"])[0])
    if alpn:
        tls["alpn"] = alpn

    return {
        "type": "tuic",
        "tag": tag,
        "server": server,
        "server_port": port,
        "uuid": urllib.parse.unquote(uuid.strip()),
        "password": urllib.parse.unquote(password.strip()),
        "congestion_control": (query.get("congestion_control", ["bbr"])[0] or "bbr").strip(),
        "udp_relay_mode": (query.get("udp_relay_mode", ["native"])[0] or "native").strip(),
        "tls": tls,
        "raw_uri": url.strip(),
    }


def parse_clash_yaml(content: str):
    """Parses Clash YAML proxies into normalized outbounds."""
    try:
        data = yaml.safe_load(content)
        if not isinstance(data, dict) or "proxies" not in data:
            return []
        proxies = data.get("proxies", [])
        servers = []
        for p in proxies:
            if not isinstance(p, dict):
                continue
            p_type = str(p.get("type", "")).lower()
            tag = str(p.get("name", p.get("server", "Clash-Node")))
            server = str(p.get("server", "")).strip()
            port = int(p.get("port", 443))

            if p_type == "vless":
                ob = {
                    "type": "vless",
                    "tag": tag,
                    "server": server,
                    "server_port": port,
                    "uuid": str(p.get("uuid", "")),
                    "encryption": str(p.get("encryption", "none") or "none"),
                }
                if p.get("flow"):
                    ob["flow"] = p.get("flow")
                if p.get("tls"):
                    ob["tls"] = {
                        "enabled": True,
                        "server_name": p.get("servername", server),
                        "insecure": bool(p.get("skip-cert-verify", False)),
                    }
                    if p.get("client-fingerprint"):
                        ob["tls"]["utls"] = {"enabled": True, "fingerprint": p.get("client-fingerprint")}
                    if p.get("alpn"):
                        ob["tls"]["alpn"] = list(p.get("alpn"))
                    if p.get("reality-opts"):
                        ro = p.get("reality-opts")
                        ob["tls"]["reality"] = {
                            "enabled": True,
                            "public_key": ro.get("public-key", ""),
                            "short_id": ro.get("short-id", ""),
                        }
                net = str(p.get("network", "tcp")).lower()
                if net == "ws":
                    ws_opts = p.get("ws-opts", {}) or {}
                    ob["transport"] = {
                        "type": "ws",
                        "path": ws_opts.get("path", "/"),
                        "headers": ws_opts.get("headers", {}),
                    }
                elif net == "grpc":
                    grpc_opts = p.get("grpc-opts", {}) or {}
                    ob["transport"] = {
                        "type": "grpc",
                        "service_name": grpc_opts.get("grpc-service-name", ""),
                    }
                servers.append(ob)

            elif p_type == "vmess":
                ob = {
                    "type": "vmess",
                    "tag": tag,
                    "server": server,
                    "server_port": port,
                    "uuid": str(p.get("uuid", "")),
                    "security": p.get("cipher", "auto"),
                    "alter_id": int(p.get("alterId", 0)),
                }
                if p.get("tls"):
                    ob["tls"] = {
                        "enabled": True,
                        "server_name": p.get("servername", server),
                        "insecure": bool(p.get("skip-cert-verify", False)),
                    }
                if p.get("network") == "ws":
                    ws_opts = p.get("ws-opts", {}) or {}
                    ob["transport"] = {
                        "type": "ws",
                        "path": ws_opts.get("path", "/"),
                        "headers": ws_opts.get("headers", {}),
                    }
                servers.append(ob)

            elif p_type == "trojan":
                ob = {
                    "type": "trojan",
                    "tag": tag,
                    "server": server,
                    "server_port": port,
                    "password": str(p.get("password", "")),
                    "tls": {
                        "enabled": True,
                        "server_name": p.get("sni", server),
                        "insecure": bool(p.get("skip-cert-verify", False)),
                    },
                }
                if p.get("network") == "ws":
                    ws_opts = p.get("ws-opts", {}) or {}
                    ob["transport"] = {
                        "type": "ws",
                        "path": ws_opts.get("path", "/"),
                        "headers": ws_opts.get("headers", {}),
                    }
                elif p.get("network") == "grpc":
                    grpc_opts = p.get("grpc-opts", {}) or {}
                    ob["transport"] = {
                        "type": "grpc",
                        "service_name": grpc_opts.get("grpc-service-name", ""),
                    }
                servers.append(ob)

            elif p_type in ("ss", "shadowsocks"):
                servers.append({
                    "type": "shadowsocks",
                    "tag": tag,
                    "server": server,
                    "server_port": port,
                    "method": str(p.get("cipher", "")),
                    "password": str(p.get("password", "")),
                })

            elif p_type in ("hysteria2", "hy2"):
                ob = {
                    "type": "hysteria2",
                    "tag": tag,
                    "server": server,
                    "server_port": port,
                    "password": str(p.get("password", "")),
                    "tls": {
                        "enabled": True,
                        "server_name": p.get("sni", server),
                        "insecure": bool(p.get("skip-cert-verify", False)),
                    },
                }
                if p.get("obfs"):
                    ob["obfs"] = {
                        "type": str(p.get("obfs")),
                        "password": str(p.get("obfs-password", "")),
                    }
                servers.append(ob)

            elif p_type == "tuic":
                servers.append({
                    "type": "tuic",
                    "tag": tag,
                    "server": server,
                    "server_port": port,
                    "uuid": str(p.get("uuid", "")),
                    "password": str(p.get("password", "")),
                    "congestion_control": str(p.get("congestion-controller", "bbr")),
                    "udp_relay_mode": str(p.get("udp-relay-mode", "native")),
                    "tls": {
                        "enabled": True,
                        "server_name": p.get("sni", server),
                        "insecure": bool(p.get("skip-cert-verify", False)),
                        "alpn": list(p.get("alpn", ["h3"])),
                    },
                })

        return servers
    except Exception:
        return []


def parse_raw_text(raw_text: str):
    """Extracts all supported proxy links from raw or base64 text."""
    raw_text = raw_text.strip()
    if not raw_text:
        return []

    # 1. Try Clash YAML
    if "proxies:" in raw_text:
        clash_servers = parse_clash_yaml(raw_text)
        if clash_servers:
            return clash_servers

    # 2. Try Sing-box JSON
    if raw_text.startswith("{") and "outbounds" in raw_text:
        try:
            sb_data = json.loads(raw_text)
            supported = ("vless", "vmess", "trojan", "shadowsocks", "hysteria2", "tuic")
            valid = [o for o in sb_data.get("outbounds", []) if o.get("type") in supported]
            if valid:
                return valid
        except Exception:
            pass

    # 3. Try Base64 decoding
    working_text = raw_text
    try:
        decoded = decode_base64(raw_text)
        if any(
            scheme in decoded.lower()
            for scheme in ("vless://", "vmess://", "trojan://", "ss://", "hy2://", "hysteria2://", "tuic://", "proxies:")
        ):
            working_text = decoded
    except Exception:
        pass

    if "proxies:" in working_text:
        clash_servers = parse_clash_yaml(working_text)
        if clash_servers:
            return clash_servers

    # 4. Parse line-by-line URI links
    servers = []
    for line in working_text.splitlines():
        line = line.strip()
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
        except Exception as e:
            print(f"Skipping line: {e}")
            continue

    return servers


def fetch_subscription_url(url: str):
    """Fetches a subscription link with multi-User-Agent failover."""
    user_agents = [
        "PattN/8.0.6",
        "v2rayN/8.0.6",
        "ClashMeta/v1.18.0",
        "sing-box/1.12.0",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36",
    ]

    last_error = ""
    for ua in user_agents:
        try:
            headers = {"User-Agent": ua, "Accept": "*/*"}
            resp = requests.get(url, headers=headers, timeout=25, verify=False, allow_redirects=True)
            if resp.status_code == 200 and resp.text.strip():
                return resp.text.strip(), ""
            last_error = f"HTTP status {resp.status_code}"
        except Exception as e:
            last_error = str(e)

    return "", last_error


def fetch_subscription(url_or_config: str):
    """Unified handler that fetches links or parses direct config blocks."""
    url_or_config = url_or_config.strip()
    if not url_or_config:
        return [], "Please enter a subscription link or paste config text."

    content = url_or_config
    if url_or_config.startswith("http://") or url_or_config.startswith("https://"):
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
        return [], "No valid servers found. Supported: VLESS, VMess, Trojan, Shadowsocks, Hysteria2, TUIC, Clash YAML, Sing-box JSON."

    return servers, ""


def get_combined_servers(subscriptions: list, active_sub_id: str = "all") -> list:
    """Returns servers filtered by active_sub_id (or all enabled subscriptions)."""
    combined = []
    for sub in subscriptions:
        sub_id = sub.get("id", "")
        if active_sub_id != "all" and sub_id != active_sub_id:
            continue
        if not sub.get("enabled", True):
            continue

        sub_name = sub.get("name", "Sub")
        for s in sub.get("servers", []):
            s_copy = dict(s)
            s_copy["sub_id"] = sub_id
            s_copy["sub_name"] = sub_name
            clean_tag = s.get("tag", "Server").strip()
            proto = s.get("type", "vless").upper()
            s_copy["full_display_tag"] = f"[{sub_name}] [{proto}] {clean_tag}"
            combined.append(s_copy)
    return combined


def save_servers(url: str, servers: list, settings: dict = None, subscriptions: list = None, active_sub_id: str = None):
    data = load_servers()
    if subscriptions is not None:
        data["subscriptions"] = subscriptions
    if active_sub_id is not None:
        data["active_sub_id"] = active_sub_id

    subs = data.get("subscriptions", [])
    if subs:
        cur_active = data.get("active_sub_id", "all")
        data["servers"] = get_combined_servers(subs, cur_active)
        first_sub = next((s for s in subs if s.get("id") == cur_active), subs[0])
        data["url"] = first_sub.get("url", url)
    else:
        data["url"] = url
        data["servers"] = servers

    if settings:
        if "settings" not in data:
            data["settings"] = {}
        data["settings"].update(settings)

    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=4, ensure_ascii=False)


def load_servers():
    default_data = {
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
            "language": "fa",
        },
    }
    if os.path.exists(DATA_FILE):
        try:
            with open(DATA_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
                if "settings" not in d:
                    d["settings"] = default_data["settings"]
                else:
                    for k, v in default_data["settings"].items():
                        if k not in d["settings"]:
                            d["settings"][k] = v

                if "subscriptions" not in d or not isinstance(d.get("subscriptions"), list):
                    d["subscriptions"] = []
                    if d.get("url") or d.get("servers"):
                        d["subscriptions"].append({
                            "id": "sub_1",
                            "name": "Main Subscription",
                            "url": d.get("url", ""),
                            "servers": d.get("servers", []),
                            "updated_at": "Imported",
                            "enabled": True,
                        })

                if "active_sub_id" not in d:
                    d["active_sub_id"] = "all"

                if d.get("subscriptions"):
                    d["servers"] = get_combined_servers(d["subscriptions"], d.get("active_sub_id", "all"))

                return d
        except Exception:
            pass
    return default_data
