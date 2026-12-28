import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

UDP_ONLY_PROTOCOLS = ("hysteria2", "tuic", "wireguard")
SKIP_TCP_PING_PROTOCOLS = UDP_ONLY_PROTOCOLS + ("aether",)


def get_server_key(server_dict: dict, idx: int = 0) -> str:
    """Returns a unique stable key for a server to avoid duplicate-tag ping collisions."""
    if not isinstance(server_dict, dict):
        return f"server-{idx}"
    sub_id = str(server_dict.get("sub_id") or "")
    tag = str(server_dict.get("tag") or f"server-{idx}")
    host = str(server_dict.get("server") or "").strip()
    port = str(server_dict.get("server_port") or "")
    return f"{sub_id}|{tag}|{host}|{port}"


def tcp_ping(host: str, port: int, timeout: float = 4.5) -> int:
    """Measures TCP connection latency in milliseconds with single deadline and IPv4/IPv6 support."""
    clean_host = str(host or "").strip().strip("[]")
    if not clean_host:
        return -1
    try:
        port_num = int(port)
        if port_num <= 0 or port_num > 65535:
            return -1
    except (ValueError, TypeError):
        return -1

    try:
        addr_infos = socket.getaddrinfo(clean_host, port_num, type=socket.SOCK_STREAM)
    except Exception:
        return -1
    if not addr_infos:
        return -1

    deadline = time.perf_counter() + max(0.1, float(timeout))
    for af, socktype, proto, _, sa in addr_infos:
        remaining = deadline - time.perf_counter()
        if remaining <= 0:
            break
        start = time.perf_counter()
        try:
            with socket.socket(af, socktype, proto) as s:
                s.settimeout(remaining)
                try:
                    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except Exception:
                    pass
                s.connect(sa)
                return max(1, int((time.perf_counter() - start) * 1000))
        except Exception:
            continue
    return -1


def ping_servers(servers: list) -> dict:
    """Pings a list of servers concurrently, skipping UDP-only protocols and keying uniquely."""
    results = {}
    if not servers:
        return results

    def _worker(idx, server_dict):
        key = get_server_key(server_dict, idx)
        proto = str(server_dict.get("type") or "").lower()
        if proto in SKIP_TCP_PING_PROTOCOLS:
            return key, -1
        host = str(server_dict.get("server") or "").strip()
        if proto == "xray_json" and host in ("", "custom-xray"):
            return key, -1
        port = server_dict.get("server_port", 443)
        ms = tcp_ping(host, port)
        return key, ms

    workers = min(32, max(6, len(servers)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {
            executor.submit(_worker, i, s): i
            for i, s in enumerate(servers)
            if isinstance(s, dict)
        }
        for f in as_completed(futures):
            try:
                key, ms = f.result()
                results[key] = ms
            except Exception:
                pass

    return results
