import ctypes
import os
import sys

def is_admin():
    try:
        return ctypes.windll.shell32.IsUserAnAdmin()
    except Exception:
        return False

def elevate():
    """Relaunches the application with administrative privileges if not already admin."""
    if not is_admin():
        try:
            if getattr(sys, 'frozen', False):
                # In compiled mode (e.g. AnitaVPN.exe)
                exe_path = sys.executable
                args = " ".join(f'"{arg}"' for arg in sys.argv[1:])
                ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe_path, args, None, 1)
            else:
                # In script mode (python main.py)
                exe_path = sys.executable
                script_path = os.path.abspath(sys.argv[0])
                args = f'"{script_path}" ' + " ".join(f'"{arg}"' for arg in sys.argv[1:])
                ret = ctypes.windll.shell32.ShellExecuteW(None, "runas", exe_path, args, None, 1)
            if ret > 32:
                sys.exit(0)
            return False
        except Exception:
            return False
    return True
