import os
import sys

from core.paths import get_base_dir

_FALLBACK_VERSION = "3.1.1"


def read_version_number() -> str:
    """Reads the canonical Anita VPN version number from anita-ui/VERSION."""
    candidates = [
        os.path.join(get_base_dir(), "VERSION"),
    ]
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        candidates.append(os.path.join(meipass, "VERSION"))
    candidates.append(
        os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "VERSION")
    )

    for path in candidates:
        try:
            if os.path.isfile(path):
                with open(path, "r", encoding="utf-8-sig") as f:
                    raw = f.read().strip().lstrip("vV")
                if raw:
                    return raw
        except OSError:
            continue
    return _FALLBACK_VERSION


VERSION_NUMBER: str = read_version_number()
APP_VERSION: str = f"v{VERSION_NUMBER}"
CURRENT_VERSION: str = APP_VERSION
