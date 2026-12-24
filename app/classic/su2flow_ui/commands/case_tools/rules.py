# -*- coding: utf-8 -*-
"""Shows the case folder in the system's file browser."""
from __future__ import annotations

import os
import platform
import subprocess
from pathlib import Path

from su2flow_core.no_window import no_window_kwargs


def open_folder(root: Path) -> str:
    """Show the folder in the system's file browser; returns how."""
    if platform.system() == 'Windows':
        os.startfile(str(root))
        return 'startfile'
    if platform.system() == 'Darwin':
        subprocess.Popen(['open', str(root)], **no_window_kwargs())
        return 'open'
    subprocess.Popen(['xdg-open', str(root)], **no_window_kwargs())
    return 'xdg-open'
