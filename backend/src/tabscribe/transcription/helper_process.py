"""Run an optional model in its own Python environment, without leaving it behind.

The helper watches its standard input: when this process ends for any reason, Windows closes
the pipe and the helper stops too (see watch_parent.py). Otherwise a closed app could leave a
model running on the graphics card.
"""

from __future__ import annotations

import subprocess
import tempfile


def run_helper(cmd: list[str], env: dict[str, str], timeout: float) -> tuple[int, str]:
    """Returns (exit code, error text). Kills the helper on timeout or interruption."""
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=err,
                                env={**env, "TABSCRIBE_WATCH_STDIN": "1"},
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            code = proc.wait(timeout=timeout)
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        finally:
            if proc.stdin:
                proc.stdin.close()
        err.seek(0)
        return code, err.read().decode("utf-8", errors="replace").strip()
