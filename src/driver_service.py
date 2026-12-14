import ctypes
from ctypes import wintypes

SERVICE_QUERY_STATUS = 0x0004
SC_MANAGER_CONNECT = 0x0001
ERROR_SERVICE_DOES_NOT_EXIST = 1060

SERVICE_STATES = {
    1: "STOPPED",
    2: "START_PENDING",
    3: "STOP_PENDING",
    4: "RUNNING",
    5: "CONTINUE_PENDING",
    6: "PAUSE_PENDING",
    7: "PAUSED",
}


class SERVICE_STATUS(ctypes.Structure):
    _fields_ = [
        ("dwServiceType", wintypes.DWORD),
        ("dwCurrentState", wintypes.DWORD),
        ("dwControlsAccepted", wintypes.DWORD),
        ("dwWin32ExitCode", wintypes.DWORD),
        ("dwServiceSpecificExitCode", wintypes.DWORD),
        ("dwCheckPoint", wintypes.DWORD),
        ("dwWaitHint", wintypes.DWORD),
    ]


def query_driver():
    api = ctypes.WinDLL("advapi32", use_last_error=True)

    api.OpenSCManagerW.argtypes = [wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD]
    api.OpenSCManagerW.restype = wintypes.HANDLE

    api.OpenServiceW.argtypes = [wintypes.HANDLE, wintypes.LPCWSTR, wintypes.DWORD]
    api.OpenServiceW.restype = wintypes.HANDLE

    api.QueryServiceStatus.argtypes = [wintypes.HANDLE, ctypes.POINTER(SERVICE_STATUS)]
    api.QueryServiceStatus.restype = wintypes.BOOL

    api.CloseServiceHandle.argtypes = [wintypes.HANDLE]
    api.CloseServiceHandle.restype = wintypes.BOOL

    manager = api.OpenSCManagerW(None, None, SC_MANAGER_CONNECT)

    if not manager:
        raise ctypes.WinError(ctypes.get_last_error())

    try:
        service = api.OpenServiceW(manager, "WinDivert", SERVICE_QUERY_STATUS)

        if not service:
            error = ctypes.get_last_error()

            if error == ERROR_SERVICE_DOES_NOT_EXIST:
                return {
                    "returncode": 1060,
                    "installed": False,
                    "state": 0,
                    "output": "ABSENT",
                }

            raise ctypes.WinError(error)

        try:
            status = SERVICE_STATUS()

            if not api.QueryServiceStatus(service, ctypes.byref(status)):
                raise ctypes.WinError(ctypes.get_last_error())

            state = status.dwCurrentState

            return {
                "returncode": 0,
                "installed": True,
                "state": state,
                "output": SERVICE_STATES.get(state, "UNKNOWN"),
            }

        finally:
            api.CloseServiceHandle(service)

    finally:
        api.CloseServiceHandle(manager)


if __name__ == "__main__":
    print(query_driver())
