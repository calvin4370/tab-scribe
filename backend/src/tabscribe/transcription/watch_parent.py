"""Imported by the helper programs: stop when the app that started them is gone.

Waits on the app's process itself. It must not read standard input: on Windows a blocked read
there freezes the import of numpy and torch. Uses only the standard library, because helpers
run in their own Python environments.
"""

import os
import threading
import time


def _wait_windows(pid: int) -> None:
    import ctypes

    k = ctypes.WinDLL("kernel32", use_last_error=True)
    k.OpenProcess.restype = ctypes.c_void_p
    k.WaitForSingleObject.argtypes = (ctypes.c_void_p, ctypes.c_uint32)
    handle = k.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
    if not handle:
        if ctypes.get_last_error() == 5:  # not allowed to watch it: keep working
            return
        os._exit(3)
    if k.WaitForSingleObject(handle, 0xFFFFFFFF) == 0:
        os._exit(3)


def _wait_posix(pid: int) -> None:
    while True:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            os._exit(3)
        except PermissionError:
            pass
        time.sleep(1)


_pid = os.environ.get("TABSCRIBE_PARENT_PID", "")
if _pid.isdigit():
    threading.Thread(target=_wait_windows if os.name == "nt" else _wait_posix,
                     args=(int(_pid),), daemon=True).start()
