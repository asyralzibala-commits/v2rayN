import ctypes
import os
import subprocess
import sys


def is_admin():
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except Exception:
        return False


def elevate():
    """Relaunches the application with administrative privileges if not already admin."""
    if not is_admin():
        try:
            shell32 = ctypes.windll.shell32
            shell32.ShellExecuteW.restype = ctypes.c_void_p
            if getattr(sys, "frozen", False):
                exe_path = sys.executable
                args = subprocess.list2cmdline(sys.argv[1:])
                cwd = os.path.dirname(os.path.abspath(exe_path))
                ret = shell32.ShellExecuteW(None, "runas", exe_path, args, cwd, 1)
            else:
                exe_path = sys.executable
                script_path = os.path.abspath(sys.argv[0])
                args = subprocess.list2cmdline([script_path, *sys.argv[1:]])
                cwd = os.path.dirname(script_path)
                ret = shell32.ShellExecuteW(None, "runas", exe_path, args, cwd, 1)
            if ret and int(ret) > 32:
                sys.exit(0)
            return False
        except Exception:
            return False
    return True
