import hashlib
import json
import os
import sqlite3
import time

# v2rayN / PattN EConfigType enum values (ServiceLib/Enums/EConfigType.cs)
_CONFIG_TYPE_MAP = {
    "vmess": 1,
    "xray_json": 2,   # Custom
    "shadowsocks": 3,
    "ss": 3,
    "vless": 5,
    "trojan": 6,
    "hysteria2": 7,
    "hy2": 7,
    "tuic": 8,
}

# v2rayN ECoreType.Xray = 2
_CORE_TYPE_XRAY = 2

_SUB_ITEM_DDL = """
CREATE TABLE IF NOT EXISTS SubItem (
    Id TEXT PRIMARY KEY,
    Remarks TEXT,
    Url TEXT,
    MoreUrl TEXT,
    Enabled INTEGER,
    UserAgent TEXT,
    RequestHeaders TEXT,
    Sort INTEGER,
    Filter TEXT,
    AutoUpdateInterval INTEGER,
    UpdateTime INTEGER,
    ConvertTarget TEXT,
    PrevProfile TEXT,
    NextProfile TEXT,
    PreSocksPort INTEGER,
    Memo TEXT,
    CustomCoreType INTEGER
)
"""

_PROFILE_ITEM_DDL = """
CREATE TABLE IF NOT EXISTS ProfileItem (
    IndexId TEXT PRIMARY KEY,
    ConfigType INTEGER,
    CoreType INTEGER,
    ConfigVersion INTEGER,
    Subid TEXT,
    IsSub INTEGER,
    PreSocksPort INTEGER,
    DisplayLog INTEGER,
    Remarks TEXT,
    Address TEXT,
    Port INTEGER,
    Password TEXT,
    Username TEXT,
    Network TEXT,
    HeaderType TEXT,
    RequestHost TEXT,
    Path TEXT,
    StreamSecurity TEXT,
    AllowInsecure TEXT,
    Sni TEXT,
    Alpn TEXT,
    Fingerprint TEXT,
    PublicKey TEXT,
    ShortId TEXT,
    SpiderX TEXT,
    Mldsa65Verify TEXT,
    Extra TEXT,
    MuxEnabled INTEGER,
    Cert TEXT,
    CertSha TEXT,
    EchConfigList TEXT,
    VerifyPeerCertByName TEXT,
    Finalmask TEXT,
    ProtoExtra TEXT,
    TransportExtra TEXT,
    Ports TEXT,
    AlterId INTEGER,
    Flow TEXT,
    Id TEXT,
    Security TEXT
)
"""


def _hash_id(prefix: str, *parts) -> str:
    raw = "|".join(str(p or "") for p in parts)
    digest = hashlib.sha256(raw.encode("utf-8", errors="replace")).hexdigest()[:12]
    return f"{prefix}{digest}"


def _table_columns(conn: sqlite3.Connection, table_name: str) -> set:
    cur = conn.execute(f"PRAGMA table_info({table_name})")
    return {row[1] for row in cur.fetchall()}


def _insert_row(conn: sqlite3.Connection, table_name: str, valid_cols: set, row: dict):
    filtered = {k: v for k, v in row.items() if k in valid_cols}
    if not filtered:
        return
    cols = list(filtered.keys())
    placeholders = ", ".join("?" for _ in cols)
    col_sql = ", ".join(cols)
    vals = [filtered[c] for c in cols]
    conn.execute(f"INSERT OR REPLACE INTO {table_name} ({col_sql}) VALUES ({placeholders})", vals)


def _safe_int(val, default: int = 0) -> int:
    try:
        if val is None or str(val).strip() == "":
            return default
        return int(val)
    except (ValueError, TypeError):
        return default


def _build_transport_fields(server: dict) -> tuple:
    """Returns (network, header_type, request_host, path, extra, transport_extra_dict)."""
    transport = server.get("transport") or {}
    net_type = str(transport.get("type") or "tcp").strip().lower()
    if net_type == "splithttp":
        net_type = "xhttp"
    elif net_type == "h2":
        net_type = "http"

    header_type = ""
    request_host = ""
    path = ""
    extra = ""
    tr_extra = {}

    if net_type == "ws":
        headers = transport.get("headers") or {}
        request_host = str(headers.get("Host") or transport.get("host") or "").strip()
        path = str(transport.get("path") or "/").strip()
        tr_extra = {"Host": request_host, "Path": path}
    elif net_type == "grpc":
        svc = str(transport.get("service_name") or "").strip()
        mode = str(transport.get("mode") or "").strip()
        authority = str(transport.get("authority") or "").strip()
        path = svc
        header_type = mode
        request_host = authority
        tr_extra = {
            "GrpcServiceName": svc,
            "GrpcMode": mode,
            "GrpcAuthority": authority,
        }
    elif net_type == "httpupgrade":
        request_host = str(transport.get("host") or "").strip()
        path = str(transport.get("path") or "/").strip()
        tr_extra = {"Host": request_host, "Path": path}
    elif net_type == "xhttp":
        request_host = str(transport.get("host") or "").strip()
        path = str(transport.get("path") or "/").strip()
        mode = str(transport.get("mode") or "auto").strip()
        extra_obj = transport.get("extra")
        if isinstance(extra_obj, dict):
            extra = json.dumps(extra_obj, ensure_ascii=False)
        elif isinstance(extra_obj, str):
            extra = extra_obj.strip()
        tr_extra = {
            "Host": request_host,
            "Path": path,
            "XhttpMode": mode,
            "XhttpExtra": extra,
        }
    elif net_type == "http":
        host_val = transport.get("host")
        if isinstance(host_val, list):
            request_host = ",".join(str(h).strip() for h in host_val if str(h).strip())
        elif host_val:
            request_host = str(host_val).strip()
        path = str(transport.get("path") or "/").strip()
        tr_extra = {"Host": request_host, "Path": path}
    else:
        net_type = "tcp"
        hdr = str(transport.get("header_type") or "").strip().lower()
        if hdr == "http":
            headers = transport.get("headers") or {}
            header_type = "http"
            request_host = str(headers.get("Host") or "").strip()
            path = str(transport.get("path") or "/").strip()
            tr_extra = {"RawHeaderType": "http", "Host": request_host, "Path": path}

    return net_type, header_type, request_host, path, extra, tr_extra


def _server_to_profile_row(server: dict, sub_id: str, index_id: str, is_sub: bool, gui_dir: str):
    """Maps an Anita server dict to a PattN/v2rayN ProfileItem dict, or None if skipped."""
    if not isinstance(server, dict):
        return None
    proto = str(server.get("type") or "").strip().lower()
    cfg_type = _CONFIG_TYPE_MAP.get(proto)
    if cfg_type is None:
        return None

    address = str(server.get("server") or "").strip()
    port = _safe_int(server.get("server_port"), 443)
    remarks = str(server.get("tag") or f"{proto.upper()}-{address}").strip()

    row = {
        "IndexId": index_id,
        "ConfigType": cfg_type,
        "CoreType": None,
        "ConfigVersion": 4,
        "Subid": sub_id,
        "IsSub": 1 if is_sub else 0,
        "PreSocksPort": None,
        "DisplayLog": 1,
        "Remarks": remarks,
        "Address": address,
        "Port": port,
        "Password": "",
        "Username": "",
        "Network": "",
        "HeaderType": "",
        "RequestHost": "",
        "Path": "",
        "StreamSecurity": "",
        "AllowInsecure": "",
        "Sni": "",
        "Alpn": "",
        "Fingerprint": "",
        "PublicKey": "",
        "ShortId": "",
        "SpiderX": "",
        "Mldsa65Verify": "",
        "Extra": "",
        "MuxEnabled": None,
        "Cert": "",
        "CertSha": "",
        "EchConfigList": "",
        "VerifyPeerCertByName": "",
        "Finalmask": "",
        "ProtoExtra": "",
        "TransportExtra": "",
        "Ports": "",
        "AlterId": 0,
        "Flow": "",
        "Id": "",
        "Security": "",
    }

    if proto == "xray_json":
        raw_cfg = server.get("raw_config")
        if not isinstance(raw_cfg, dict):
            return None
        cfg_filename = f"{index_id}.json"
        cfg_path = os.path.join(gui_dir, cfg_filename)
        with open(cfg_path, "w", encoding="utf-8") as f:
            json.dump(raw_cfg, f, indent=2, ensure_ascii=False)
        row["ConfigType"] = 2
        row["CoreType"] = _CORE_TYPE_XRAY
        row["Address"] = cfg_filename
        row["Port"] = 0
        return row

    proto_extra = {}
    if proto == "vless":
        uuid = str(server.get("uuid") or "").strip()
        flow = str(server.get("flow") or "").strip()
        enc = str(server.get("encryption") or "none").strip() or "none"
        row["Password"] = uuid
        row["Id"] = uuid
        row["Flow"] = flow
        row["Security"] = enc
        proto_extra = {"Flow": flow, "VlessEncryption": enc}
    elif proto == "vmess":
        uuid = str(server.get("uuid") or "").strip()
        alter_id = _safe_int(server.get("alter_id"), 0)
        sec = str(server.get("security") or "auto").strip() or "auto"
        row["Password"] = uuid
        row["Id"] = uuid
        row["AlterId"] = alter_id
        row["Security"] = sec
        proto_extra = {"AlterId": str(alter_id), "VmessSecurity": sec}
    elif proto == "trojan":
        pwd = str(server.get("password") or "").strip()
        row["Password"] = pwd
        row["Id"] = pwd
    elif proto in ("shadowsocks", "ss"):
        pwd = str(server.get("password") or "").strip()
        method = str(server.get("method") or "").strip()
        row["Password"] = pwd
        row["Id"] = pwd
        row["Security"] = method
        proto_extra = {"SsMethod": method}
    elif proto in ("hysteria2", "hy2"):
        pwd = str(server.get("password") or "").strip()
        row["Password"] = pwd
        row["Id"] = pwd
        obfs = server.get("obfs") or {}
        obfs_pass = str(obfs.get("password") or "").strip() if isinstance(obfs, dict) else ""
        ports_raw = server.get("server_ports") or []
        ports_str = ",".join(str(p).strip() for p in ports_raw if str(p).strip()) if isinstance(ports_raw, list) else str(ports_raw or "").strip()
        row["Ports"] = ports_str
        if obfs_pass:
            proto_extra["SalamanderPass"] = obfs_pass
        if ports_str:
            proto_extra["Ports"] = ports_str
    elif proto == "tuic":
        uuid = str(server.get("uuid") or "").strip()
        pwd = str(server.get("password") or "").strip()
        cc = str(server.get("congestion_control") or "bbr").strip()
        row["Username"] = uuid
        row["Password"] = pwd
        row["Id"] = uuid
        proto_extra = {"CongestionControl": cc}

    if proto_extra:
        row["ProtoExtra"] = json.dumps(proto_extra, ensure_ascii=False)

    # Transport fields (skip for UDP-only protocols)
    if proto not in ("shadowsocks", "ss", "hysteria2", "hy2", "tuic"):
        net_type, header_type, req_host, path, extra, tr_extra = _build_transport_fields(server)
        row["Network"] = net_type
        row["HeaderType"] = header_type
        row["RequestHost"] = req_host
        row["Path"] = path
        row["Extra"] = extra
        if tr_extra:
            row["TransportExtra"] = json.dumps(tr_extra, ensure_ascii=False)

    # TLS / Reality fields
    tls = server.get("tls") or {}
    if isinstance(tls, dict):
        reality = tls.get("reality") or {}
        if isinstance(reality, dict) and reality.get("enabled"):
            row["StreamSecurity"] = "reality"
            row["PublicKey"] = str(reality.get("public_key") or "").strip()
            row["ShortId"] = str(reality.get("short_id") or "").strip()
            row["SpiderX"] = str(reality.get("spider_x") or "")
        elif tls.get("enabled"):
            row["StreamSecurity"] = "tls"

        if row["StreamSecurity"]:
            row["Sni"] = str(tls.get("server_name") or "").strip()
            alpn = tls.get("alpn")
            if isinstance(alpn, list):
                row["Alpn"] = ",".join(str(a).strip() for a in alpn if str(a).strip())
            elif alpn:
                row["Alpn"] = str(alpn).strip()
            utls = tls.get("utls") or {}
            if isinstance(utls, dict) and utls.get("fingerprint") is not None:
                row["Fingerprint"] = str(utls.get("fingerprint") or "").strip()
            row["AllowInsecure"] = "true" if tls.get("insecure") else "false"
            if tls.get("pin_sha256"):
                row["CertSha"] = str(tls.get("pin_sha256")).strip()
            if tls.get("cipher_suites"):
                # Written dynamically only when the PattN DB schema includes CipherSuites
                row["CipherSuites"] = str(tls.get("cipher_suites")).strip()

    return row


def sync_to_patten_db(patten_dir: str, data: dict):
    """Syncs Anita VPN subscriptions & servers into PattN's guiConfigs/guiNDB.db.

    Only manages rows with deterministic 'anita_sub_' / 'anita_srv_' IDs so any
    profiles the user created manually in PattN are preserved untouched.
    Returns (ok, synced_count, message).
    """
    if not patten_dir or not isinstance(data, dict):
        return False, 0, "Invalid PattN directory or data payload."

    gui_dir = os.path.join(patten_dir, "guiConfigs")
    db_path = os.path.join(gui_dir, "guiNDB.db")
    conn = None
    try:
        os.makedirs(gui_dir, exist_ok=True)
        conn = sqlite3.connect(db_path, timeout=3.0)
        conn.execute(_SUB_ITEM_DDL)
        conn.execute(_PROFILE_ITEM_DDL)

        sub_cols = _table_columns(conn, "SubItem")
        prof_cols = _table_columns(conn, "ProfileItem")

        subs = data.get("subscriptions")
        has_subs = isinstance(subs, list) and len(subs) > 0
        now_ts = int(time.time())
        synced_count = 0

        with conn:
            conn.execute("DELETE FROM ProfileItem WHERE IndexId LIKE 'anita_srv_%'")
            conn.execute("DELETE FROM SubItem WHERE Id LIKE 'anita_sub_%'")

            if has_subs:
                for sort_idx, sub in enumerate(subs):
                    if not isinstance(sub, dict) or not sub.get("enabled", True):
                        continue
                    orig_sub_id = str(sub.get("id") or f"sub_{sort_idx}")
                    sub_name = str(sub.get("name") or f"Anita Sub {sort_idx + 1}").strip()
                    sub_url = str(sub.get("url") or "").strip()
                    anita_sub_id = _hash_id("anita_sub_", orig_sub_id, sub_name)
                    sub_servers = sub.get("servers") or []

                    # Build profile rows first so empty/aether-only subscriptions are skipped cleanly
                    profile_rows = []
                    for s_idx, srv in enumerate(sub_servers):
                        if not isinstance(srv, dict):
                            continue
                        index_id = _hash_id(
                            "anita_srv_",
                            orig_sub_id,
                            s_idx,
                            srv.get("tag"),
                            srv.get("type"),
                            srv.get("server"),
                            srv.get("server_port"),
                            srv.get("raw_uri", ""),
                        )
                        row = _server_to_profile_row(srv, anita_sub_id, index_id, is_sub=True, gui_dir=gui_dir)
                        if row is not None:
                            profile_rows.append(row)

                    if not profile_rows:
                        continue

                    _insert_row(
                        conn,
                        "SubItem",
                        sub_cols,
                        {
                            "Id": anita_sub_id,
                            "Remarks": sub_name,
                            "Url": sub_url,
                            "MoreUrl": "",
                            "Enabled": 1,
                            "UserAgent": "",
                            "RequestHeaders": "",
                            "Sort": sort_idx,
                            "Filter": "",
                            "AutoUpdateInterval": 0,
                            "UpdateTime": now_ts,
                        },
                    )
                    for row in profile_rows:
                        _insert_row(conn, "ProfileItem", prof_cols, row)
                        synced_count += 1
            else:
                raw_servers = data.get("servers") or []
                for s_idx, srv in enumerate(raw_servers):
                    if not isinstance(srv, dict):
                        continue
                    index_id = _hash_id(
                        "anita_srv_",
                        "default",
                        s_idx,
                        srv.get("tag"),
                        srv.get("type"),
                        srv.get("server"),
                        srv.get("server_port"),
                        srv.get("raw_uri", ""),
                    )
                    row = _server_to_profile_row(srv, "", index_id, is_sub=False, gui_dir=gui_dir)
                    if row is not None:
                        _insert_row(conn, "ProfileItem", prof_cols, row)
                        synced_count += 1

        return True, synced_count, f"Synced {synced_count} profiles to PattN."
    except (OSError, sqlite3.Error) as e:
        return False, 0, f"PattN DB sync failed: {e}"
    finally:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
