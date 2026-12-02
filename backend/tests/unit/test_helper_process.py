import os
import subprocess
import sys
import textwrap
import time
from pathlib import Path

import psutil
import pytest

import tabscribe.transcription.helper_process as hp

SRC = Path(hp.__file__).parent


def _helper(tmp_path, body: str) -> Path:
    f = tmp_path / "helper.py"
    f.write_text(f"import sys\nsys.path.insert(0, {str(SRC)!r})\nimport watch_parent\n"
                 + textwrap.dedent(body))
    return f


def test_exit_code_and_error_text(tmp_path):
    f = _helper(tmp_path, """
        print("bad thing", file=sys.stderr)
        sys.exit(5)
    """)
    code, err = hp.run_helper([sys.executable, str(f)], dict(os.environ), 30)
    assert code == 5 and "bad thing" in err


def test_timeout_stops_the_helper(tmp_path):
    pid = tmp_path / "pid"
    f = _helper(tmp_path, f"""
        import os, time
        open({str(pid)!r}, "w").write(str(os.getpid()))
        time.sleep(60)
    """)
    t0 = time.time()
    with pytest.raises(subprocess.TimeoutExpired):
        hp.run_helper([sys.executable, str(f)], dict(os.environ), 1.5)
    assert time.time() - t0 < 20
    for _ in range(50):
        if not psutil.pid_exists(int(pid.read_text())):
            return
        time.sleep(0.1)
    raise AssertionError("the helper kept running")


def test_watching_the_app_does_not_freeze_imports(tmp_path):
    # reading stdin in a thread froze numpy and torch while they loaded
    f = _helper(tmp_path, """
        import numpy
        import torch
    """)
    code, err = hp.run_helper([sys.executable, str(f)], dict(os.environ), 90)
    assert code == 0, err


def test_helper_stops_when_the_app_dies(tmp_path):
    f = _helper(tmp_path, f"""
        import os, time
        open({str(tmp_path / "pid")!r}, "w").write(str(os.getpid()))
        time.sleep(60)
    """)
    app = tmp_path / "app.py"
    app.write_text("import os, sys\nfrom tabscribe.transcription.helper_process import run_helper\n"
                   f"run_helper([sys.executable, {str(f)!r}], dict(os.environ), 60)\n")
    proc = subprocess.Popen([sys.executable, str(app)],
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    pid_file = tmp_path / "pid"
    for _ in range(150):
        if pid_file.exists() and pid_file.read_text():
            break
        time.sleep(0.1)
    helper = int(pid_file.read_text())
    for child in psutil.Process(proc.pid).children(recursive=True):
        if child.pid != helper and "app.py" in " ".join(child.cmdline()):
            child.kill()  # the venv launcher starts the real Python as its child
    proc.kill()
    for _ in range(100):
        if not psutil.pid_exists(helper):
            return
        time.sleep(0.1)
    psutil.Process(helper).kill()
    raise AssertionError("the helper kept running")
