"""Report a problem: runs the SparkOS report helper and opens what it wrote.

The helper (/usr/libexec/spark-report) collects one redacted text file in the home folder and
prints JSON. Nothing is sent from here. The caller shows the file first, then asks whether to
open GitHub's new-issue page, which the browser loads with a short summary already filled in.
"""

import json
import os
import subprocess
from typing import Dict, Optional

HELPER = os.environ.get('SPARK_REPORT_HELPER', '/usr/libexec/spark-report')
TIMEOUT_S = 90


def available() -> bool:
    return os.access(HELPER, os.X_OK)


def make_report(app_slug: str = '') -> Dict[str, str]:
    """Write the report. Returns {file, summary, url, ...}. Raises RuntimeError with a plain reason."""
    if not available():
        raise RuntimeError(HELPER)
    cmd = [HELPER] + (['--app', app_slug] if app_slug else [])
    try:
        done = subprocess.run(cmd, capture_output=True, text=True, timeout=TIMEOUT_S, check=False)
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(str(exc)) from exc
    if done.returncode != 0:
        raise RuntimeError((done.stderr or '').strip()[-300:] or f'exit {done.returncode}')
    try:
        data = json.loads(done.stdout)
        if not isinstance(data, dict) or not data.get('file'):
            raise ValueError('no file in the answer')
    except ValueError as exc:
        raise RuntimeError(str(exc)) from exc
    return {k: str(v) for k, v in data.items()}


def open_with_desktop(target: str) -> bool:
    """Open a file or a link with the desktop's default program. False if nothing could."""
    try:
        subprocess.Popen(['xdg-open', target], stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         start_new_session=True)
        return True
    except OSError:
        return False


def short_path(path: str, home: Optional[str] = None) -> str:
    home = home or os.path.expanduser('~')
    return '~' + path[len(home):] if path.startswith(home + os.sep) else path
