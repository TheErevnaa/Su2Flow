"""Linux desktop details that the Windows-first base leaves to chance.

The base asks for Windows fonts by name. fontconfig answers a missing Consolas
with a proportional face, which breaks the columns of the SU2 configuration
preview. Qt uses a substitute only when the named family is not installed.
"""
import os
from pathlib import Path
import shutil
import sys

MONO = ['Cascadia Mono', 'DejaVu Sans Mono', 'Liberation Mono', 'Noto Sans Mono', 'Ubuntu Mono', 'monospace']
FONTS = {
    'Consolas': MONO,
    'Courier New': ['Liberation Mono', *MONO],
    'Segoe UI Symbol': ['Noto Sans Symbols 2', 'Noto Sans Symbols', 'DejaVu Sans'],
    'Cambria Math': ['Noto Sans Math', 'STIX Two Math', 'DejaVu Sans'],
    'Segoe UI Emoji': ['Noto Color Emoji', 'DejaVu Sans'],
}


def entry(name):
    """True when open_with.py registered this name for the user."""
    base = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local/share')
    return base.is_absolute() and (base / 'applications' / (name + '.desktop')).is_file()


def open_link(url):
    """The program that opens images, folders and pages is optional on Linux. Say so when there is none."""
    from PySide6.QtGui import QDesktopServices
    done = QDesktopServices.openUrl(url)        # inside the handler Qt uses the desktop itself
    missing = shutil.which('xdg-open') is None
    if done and not missing:                    # on Wayland Qt answers True before it looks for a program
        return True
    from .desktop_volume import _active
    target = url.toLocalFile() if url.isLocalFile() else url.toString()
    text = (f'{target}: xdg-open was not found. If nothing opens, install the package xdg-utils.' if missing else
            f'{target} could not be opened.')
    window = _active()
    print(text, file=sys.stderr) if window is None else window.appendConsole(text)
    return False


def handle_links():
    from PySide6.QtCore import QObject, QUrl, Slot
    from PySide6.QtGui import QDesktopServices

    class Links(QObject):
        @Slot(QUrl)
        def open(self, url):
            open_link(url)
    links = Links()
    for scheme in ('file', 'http', 'https'):
        QDesktopServices.setUrlHandler(scheme, links, 'open')
    return links


def choose_display(env, load):
    """The 3D view draws into an X11 window. Qt takes Wayland where it can, and the program then ended with an X error.

    A platform that the user chose stays. load opens a shared library and raises OSError if there is none."""
    if env.get('QT_QPA_PLATFORM'):
        return
    if not env.get('DISPLAY'):
        if env.get('WAYLAND_DISPLAY'):
            raise RuntimeError('The 3D view needs X11. Install Xwayland, sign in again and start SU2Flow.')
        return
    try:
        load('libxcb-cursor.so.0')
    except OSError:
        raise RuntimeError('The library libxcb-cursor is missing. On Ubuntu and Debian install the package libxcb-cursor0, '
                           'on Fedora xcb-util-cursor. Then start SU2Flow again.') from None
    env['QT_QPA_PLATFORM'] = 'xcb'


def prepare():
    """Call before QApplication. Does nothing on Windows."""
    if not sys.platform.startswith('linux'):
        return
    from ctypes import CDLL
    choose_display(os.environ, CDLL)
    from PySide6.QtGui import QFont, QGuiApplication
    from .open_with import APP
    global _links
    _links = handle_links()
    for family, substitutes in FONTS.items():
        QFont.insertSubstitutions(family, substitutes)
    # Wayland finds the window icon through this name. An unknown name only causes a warning.
    if entry(APP):
        QGuiApplication.setDesktopFileName(APP)
