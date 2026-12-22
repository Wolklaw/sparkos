"""The Anaconda log files the Failed page lists and reads. Shared by the backend (anaconda.py) and the
window, so safe mode (--failed-only, which has no backend) shows the same logs."""

import os

LOG_PATHS = ("/tmp/anaconda.log", "/tmp/storage.log", "/tmp/packaging.log", "/tmp/program.log")


def existing() -> list:
    return [p for p in LOG_PATHS if os.path.exists(p)]
