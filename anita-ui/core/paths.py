import os
import sys


def _is_dir_writable(path: str) -> bool:
    """Returns True if directory exists (or can be created) and is writable."""
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, f".write_probe_{os.getpid()}")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("")
        os.remove(probe)
        return True
    except Exception:
        return False


def get_base_dir():
    """Returns the base directory of the running script or frozen executable."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def get_asset_path(rel_path: str) -> str:
    """Resolves a bundled asset across top-level base dir and PyInstaller _MEIPASS."""
    candidates = [
        os.path.join(get_base_dir(), rel_path),
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, rel_path))
    for c in candidates:
        if os.path.isfile(c):
            return os.path.abspath(c)
    return os.path.abspath(candidates[0])


def get_data_dir():
    """Returns writable data directory for configs, server cache, and logs."""
    appdata = os.environ.get("APPDATA")
    if appdata and os.path.isdir(appdata):
        data_dir = os.path.join(appdata, "AnitaVPN")
        if _is_dir_writable(data_dir):
            return data_dir

    home = os.path.expanduser("~")
    if home and home != "~" and os.path.isdir(home):
        data_dir = os.path.join(home, ".local", "share", "AnitaVPN")
        if _is_dir_writable(data_dir):
            return data_dir

    data_dir = os.path.join(get_base_dir(), "data")
    os.makedirs(data_dir, exist_ok=True)
    return data_dir


def get_user_patten_dir(create: bool = False):
    """Returns writable per-user PattN directory under user data dir."""
    user_patten = os.path.join(get_data_dir(), "patten")
    if create:
        os.makedirs(user_patten, exist_ok=True)
    return os.path.abspath(user_patten)


def get_patten_dir(create: bool = False):
    """Returns the PattN engine directory, falling back to user data dir if base is read-only."""
    patten_dir = os.path.join(get_base_dir(), "patten")
    if create:
        if _is_dir_writable(patten_dir):
            return os.path.abspath(patten_dir)
        return get_user_patten_dir(create=True)
    return os.path.abspath(patten_dir)


def get_patten_bin_dir(create: bool = False):
    """Returns the PattN bin directory (<patten>/bin)."""
    bin_dir = os.path.join(get_patten_dir(create=create), "bin")
    if create:
        if _is_dir_writable(bin_dir):
            return os.path.abspath(bin_dir)
        user_bin = os.path.join(get_user_patten_dir(create=True), "bin")
        os.makedirs(user_bin, exist_ok=True)
        return os.path.abspath(user_bin)
    return os.path.abspath(bin_dir)


def get_bin_path(binary_name):
    """Finds a binary (PattN.exe, xray.exe, sing-box.exe, aether.exe, wintun.dll, geo*.dat).

    Prefers writable per-user PattN overrides over bundled <base>/patten, and within each
    root checks canonical per-core directories before top-level fallbacks for core binaries
    so updated binaries are never shadowed by stale copies.
    """
    base = get_base_dir()
    user_patten = os.path.join(get_data_dir(), "patten")
    base_patten = os.path.join(base, "patten")
    is_core_bin = str(binary_name).lower() in ("xray.exe", "sing-box.exe", "aether.exe", "mihomo.exe", "xray", "sing-box")

    def _candidates_for_root(patten_root):
        patten_bin = os.path.join(patten_root, "bin")
        core_dirs = [
            os.path.join(patten_bin, "xray", binary_name),
            os.path.join(patten_bin, "sing_box", binary_name),
            os.path.join(patten_bin, "aether", binary_name),
            os.path.join(patten_bin, "mihomo", binary_name),
        ]
        top_dirs = [
            os.path.join(patten_root, binary_name),
            os.path.join(patten_bin, binary_name),
        ]
        return (core_dirs + top_dirs) if is_core_bin else (top_dirs + core_dirs)

    candidates = []
    if os.path.isdir(user_patten) and os.path.abspath(user_patten) != os.path.abspath(base_patten):
        candidates.extend(_candidates_for_root(user_patten))
    candidates.extend(_candidates_for_root(base_patten))

    # Legacy v2rayN layout fallbacks
    candidates.extend([
        os.path.join(base, "bin", binary_name),
        os.path.join(base, binary_name),
        os.path.join(base, "bin", "xray", binary_name),
        os.path.join(base, "bin", "sing_box", binary_name),
    ])

    for c in candidates:
        if os.path.isfile(c):
            return os.path.abspath(c)
    return os.path.abspath(candidates[0])
