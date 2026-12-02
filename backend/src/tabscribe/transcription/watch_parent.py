"""Imported by the helper programs: stop when the app that started them is gone.

Uses only the standard library, because helpers run in their own Python environments.
"""

import os
import sys
import threading


def _wait_for_eof() -> None:
    try:
        while os.read(0, 1024):
            pass
    except OSError:
        pass
    os._exit(3)


if os.environ.get("TABSCRIBE_WATCH_STDIN") == "1" and sys.stdin is not None:
    threading.Thread(target=_wait_for_eof, daemon=True).start()
