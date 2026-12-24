"""Names and folders of SU2Flow on the computer: taskbar group, software drawing, error reports.

Settings, locks, discovery files and temporary projects follow the settings folder.
"""
import os
from pathlib import Path
import sys
import tempfile

APP_USER_MODEL_ID='su2flow.app'


def local_folder():
    if sys.platform=='win32':
        return Path(os.environ.get('LOCALAPPDATA') or tempfile.gettempdir())/'SU2Flow'
    return Path(os.environ.get('XDG_CACHE_HOME') or Path.home()/'.cache')/'SU2Flow'


def set_taskbar_identity():
    """Own taskbar group on Windows. Call before the first window."""
    if sys.platform!='win32':
        return
    import ctypes
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(APP_USER_MODEL_ID)
    except (AttributeError,OSError):
        pass


def install_error_reports():
    """Call before diagnostics.install()."""
    from su2flow_ui.core_utils import diagnostics
    # The file keeps its name (the error notice mentions it) in SU2Flow's own folder.
    # SU2Flow sends no error reports anywhere.
    diagnostics._sendAnalytics=lambda *_:None
    diagnostics._sendAnalyticsEvent=lambda *_:None


def install():
    """Call before the main window is built."""
    from su2flow_ui.base.render import gl_check
    from su2flow_ui.tools import gpu_preference
    gl_check._softwareDir=lambda:local_folder()/'software_opengl'
    gpu_preference.markerPath=lambda:local_folder()/gpu_preference.MARKER_NAME
