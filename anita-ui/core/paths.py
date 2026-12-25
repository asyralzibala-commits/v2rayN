import os
import sys


def get_base_dir():
    """Returns the base directory of the running script or frozen executable."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))


def get_patten_dir(create: bool = False):
    """Returns the directory containing the bundled PattN engine (<base>/patten)."""
    patten_dir = os.path.join(get_base_dir(), "patten")
    if create:
        os.makedirs(patten_dir, exist_ok=True)
    return os.path.abspath(patten_dir)


def get_patten_bin_dir(create: bool = False):
    """Returns the PattN bin directory (<base>/patten/bin)."""
    bin_dir = os.path.join(get_patten_dir(create=create), "bin")
    if create:
        os.makedirs(bin_dir, exist_ok=True)
    return os.path.abspath(bin_dir)


def get_bin_path(binary_name):
    """Finds a binary (PattN.exe, xray.exe, sing-box.exe, aether.exe, wintun.dll, geo*.dat) in PattN or legacy paths."""
    base = get_base_dir()
    patten_dir = os.path.join(base, "patten")
    patten_bin = os.path.join(patten_dir, "bin")

    candidates = [
        # PattN engine layout (primary)
        os.path.join(patten_dir, binary_name),
        os.path.join(patten_bin, binary_name),
        os.path.join(patten_bin, "xray", binary_name),
        os.path.join(patten_bin, "sing_box", binary_name),
        os.path.join(patten_bin, "aether", binary_name),
        os.path.join(patten_bin, "mihomo", binary_name),
        # Legacy v2rayN layout fallbacks
        os.path.join(base, "bin", binary_name),
        os.path.join(base, binary_name),
        os.path.join(base, "bin", "xray", binary_name),
        os.path.join(base, "bin", "sing_box", binary_name),
    ]
    for c in candidates:
        if os.path.exists(c):
            return os.path.abspath(c)
    return os.path.abspath(candidates[0])


def get_data_dir():
    """Returns writable data directory for configs, server cache, and logs."""
    appdata = os.environ.get("APPDATA")
    if appdata and os.path.isdir(appdata):
        data_dir = os.path.join(appdata, "AnitaVPN")
    else:
        data_dir = os.path.join(get_base_dir(), "data")

    os.makedirs(data_dir, exist_ok=True)
    return data_dir
