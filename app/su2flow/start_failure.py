"""A start that fails says so. Before, the start card went away and the program ended without a word.

main.py runs the start inside told(). The exit code of a start that failed stays 1. Only the standard library is
imported here, because the reason can be that Qt itself does not load."""
import contextlib
import logging
import sys
import tempfile
import traceback
from datetime import datetime
from pathlib import Path

logger = logging.getLogger(__name__)


def write_log(exc):
    """The file that holds the whole error, or None. It is the usual log of the program."""
    diagnostics = sys.modules.get('su2flow_ui.core_utils.diagnostics')
    folder = diagnostics and diagnostics._state['logDir']
    if folder:
        logger.critical('SU2Flow could not start', exc_info=exc)
        return Path(folder)/diagnostics.LOG_FILE_NAME
    text = f'{datetime.now():%Y-%m-%d %H:%M:%S} SU2Flow could not start\n'+''.join(traceback.format_exception(exc))
    for folder in (Path.home()/'.SU2Flow'/'logs', Path(tempfile.gettempdir())):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            with open(folder/'su2flow.log', 'a', encoding='utf8', errors='backslashreplace') as out:
                out.write(text)
            return folder/'su2flow.log'
        except OSError:
            continue
    return None


def message(exc, log, opened=False):
    reason = str(exc).strip() or type(exc).__name__
    if len(reason) > 600:
        reason = reason[:600]+' …'
    first = 'SU2Flow has to close because of an error.' if opened else 'SU2Flow could not open its main window.'
    where = f'The details are in this file:\n{log}' if log else 'The details could not be written to a file.'
    return f'{first}\n\nReason: {reason}\n\n{where}'


def qt_box(text):
    from PySide6.QtWidgets import QApplication, QMessageBox
    if QApplication.instance() is None:
        raise RuntimeError('Qt has not started')
    box = QMessageBox(QMessageBox.Icon.Critical, 'SU2Flow', text.replace(':\\', ':\u2060\\'))
    box.exec()


def system_box(text):
    """Without Qt: the message box of Windows. On Linux the text goes to the terminal."""
    if sys.platform == 'win32':
        import ctypes
        from ctypes import wintypes
        show = ctypes.windll.user32.MessageBoxW
        show.argtypes = wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT
        if show(None, text, 'SU2Flow', 0x10 | 0x10000):      # error sign, in front of the other windows
            return
    if sys.stderr is not None:
        print(text, file=sys.stderr, flush=True)


def tell(exc):
    log = write_log(exc)
    if sys.stderr is not None:      # pythonw has none
        with contextlib.suppress(OSError, ValueError):
            traceback.print_exception(exc)
    app = sys.modules.get('su2flow_ui.app')
    text = message(exc, log, app is not None and _shown(app.app.window))
    with contextlib.suppress(Exception):
        from .early_start import card
        if card is not None:
            card.close()        # it stays above other windows
    try:
        qt_box(text)
    except Exception:
        logger.debug('No message box of Qt', exc_info=True)
        system_box(text)


def _shown(window):
    try:
        return window is not None and window.isVisible()
    except RuntimeError:        # deleted
        return False


@contextlib.contextmanager
def told(argv):
    """Around a part of the start. A check keeps its plain error: nobody is there to close a message."""
    try:
        yield
    except Exception as exc:
        if '--verify' in argv or '--check-install' in argv:
            raise
        try:
            tell(exc)
        except Exception:
            raise exc
        sys.exit(1)
