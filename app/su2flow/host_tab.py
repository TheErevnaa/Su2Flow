"""This window in a tab of a host program.

The host may set, each on its own:

EREVNAA_TAB_ID   32 lower-case hex characters. Other windows may start and run at the same moment, so this window
                 keeps its own log files. open_window.py leaves out the hand-over between windows.
EREVNAA_TAB_DIR  a folder for this tab. The window takes files from <folder>/open (host_open.py) and tells what it
                 holds in <folder>/state.json (host_state.py).

Without them nothing here acts. Only the main window calls begin().
"""
import logging
import os
from pathlib import Path
import re
import time

logger = logging.getLogger(__name__)

ID, DIR = 'EREVNAA_TAB_ID', 'EREVNAA_TAB_DIR'
KEEP_LOGS = 7*86400         # s


def tab_id(environ=os.environ):
    """The id, or None when it is missing or no plain id."""
    text = environ.get(ID, '').strip()
    return text if re.fullmatch('[0-9a-f]{32}', text) else None


def tab_folder(environ=os.environ):
    """The folder of this tab, or None."""
    text = environ.get(DIR, '').strip()
    if not text or any(ord(c) < 32 for c in text) or not Path(text).is_absolute():
        return None
    return Path(text)


def write(path, data):
    """Replace a file as a whole. The reader may have the old one open for a moment."""
    fresh = path.with_suffix('.tmp')
    fresh.write_bytes(data)
    for attempt in range(6):
        try:
            os.replace(fresh, path)
            return
        except PermissionError:
            if attempt == 5:
                fresh.unlink(missing_ok=True)
                raise
            time.sleep(.05*(attempt+1))


def own_logs(folder):
    """Two processes cannot turn over one log file. Each tab gets its own, and logs of ended ones go after a week."""
    from su2flow_ui.core_utils import diagnostics
    from su2flow_ui.local_api.discovery import pid_alive
    diagnostics.LOG_FILE_NAME = f'su2flow-{os.getpid()}.log'
    diagnostics.CRASH_FILE_NAME = f'crash-{os.getpid()}.log'
    for path in Path(folder).glob('*.log*'):
        found = re.fullmatch(r'(?:su2flow|crash)-(\d{1,10})\.log(?:\.\d)?', path.name)
        try:
            if found and time.time()-path.stat().st_mtime > KEEP_LOGS and not pid_alive(int(found[1])):
                path.unlink()
        except OSError:
            pass


def begin(logs):
    """Called once by the main window, before its log files are opened."""
    if os.environ.get(ID, '').strip():
        own_logs(logs)
    folder = tab_folder()
    # A program started from this window must not write into its tab.
    given = os.environ.pop(DIR, '')
    if folder is None:
        if given.strip():
            logger.warning('%s is no absolute path. This window does not report to its host', DIR)
        return
    from . import host_open, host_state
    host_state.begin(folder, tab_id())
    host_open.begin(folder/'open')
