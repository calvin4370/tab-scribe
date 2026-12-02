"""Run an optional model in its own Python environment, without leaving it behind.

The helper is told which process started it and stops when that process ends (see
watch_parent.py). Otherwise a closed app could leave a model running on the graphics card.
"""

from __future__ import annotations

import os
import subprocess
import tempfile


def run_helper(cmd: list[str], env: dict[str, str], timeout: float) -> tuple[int, str]:
    """Returns (exit code, error text). Kills the helper on timeout or interruption."""
    with tempfile.TemporaryFile() as err:
        proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=err, env={**env, "TABSCRIBE_PARENT_PID": str(os.getpid())},
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        try:
            code = proc.wait(timeout=timeout)
        except BaseException:
            proc.kill()
            proc.wait()
            raise
        err.seek(0)
        return code, err.read().decode("utf-8", errors="replace").strip()
