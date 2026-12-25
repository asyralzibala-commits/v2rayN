import socket
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

def tcp_ping(host: str, port: int, timeout: float = 4.5) -> int:
    """Measures TCP connection latency in milliseconds with IPv4/IPv6-safe socket."""
    try:
        port_num = int(port)
        start = time.perf_counter()
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
                s.settimeout(timeout)
                s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                s.connect((host, port_num))
                return max(1, int((time.perf_counter() - start) * 1000))
        except Exception:
            start = time.perf_counter()
            with socket.create_connection((host, port_num), timeout=timeout) as s:
                try:
                    s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
                except Exception:
                    pass
                return max(1, int((time.perf_counter() - start) * 1000))
    except Exception:
        return -1

def ping_servers(servers: list) -> dict:
    """Pings a list of servers concurrently with optimized worker pool and early result collection."""
    results = {}
    if not servers:
        return results

    def _worker(idx, server_dict):
        host = server_dict.get('server', '')
        port = server_dict.get('server_port', 443)
        tag = server_dict.get('tag', f"server-{idx}")
        ms = tcp_ping(host, port)
        return tag, ms

    workers = min(32, max(6, len(servers)))
    with ThreadPoolExecutor(max_workers=workers) as executor:
        futures = {executor.submit(_worker, i, s): s for i, s in enumerate(servers) if 'server' in s}
        for f in as_completed(futures):
            try:
                tag, ms = f.result()
                results[tag] = ms
            except Exception:
                pass

    return results
