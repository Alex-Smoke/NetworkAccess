from app_paths import ROOT as APP_ROOT
import winreg
import os


class DriverInspector:
    def __init__(self):
        self.expected = APP_ROOT / "engine_v72" / "bin" / "WinDivert64.sys"

    def inspect(self):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE,
                r"SYSTEM\CurrentControlSet\Services\WinDivert",
            ) as key:
                path, _ = winreg.QueryValueEx(key, "ImagePath")

        except FileNotFoundError:
            return {"status": "ABSENT", "path": None}

        except OSError as error:
            return {"status": "UNKNOWN", "error": str(error)}

        path = os.path.expandvars(path.strip('"'))

        for prefix in ("\\??\\", "\\\\?\\"):
            if path.startswith(prefix):
                path = path[len(prefix) :]
                break

        actual = os.path.normcase(os.path.abspath(path))
        expected = os.path.normcase(os.path.abspath(str(self.expected)))

        return {"status": "OWN" if actual == expected else "FOREIGN", "path": path}
