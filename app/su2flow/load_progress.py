"""Progress and Cancel around file work that runs off the window thread."""
from contextlib import contextmanager, nullcontext
import threading

from .import_cancel import running

MESH = 'SU2 mesh'       # the title su2_mesh.load gives: the import that mesh.import.cancel can stop


@contextmanager
def loading(window, title, text, stop=None):
    """Yield (stop event, dialog). Edits, runs and autosave wait until the block ends."""
    if getattr(window, 'su2_transform_busy', False):
        raise ValueError('Finish the current load or mesh edit first.')
    from widgets.progress_dialog import ProgressDialog
    stop = threading.Event() if stop is None else stop
    progress = ProgressDialog(window, title, cancelable=True, openDelay=500)
    progress.setLabelText(text)
    progress.cancelClicked.connect(stop.set)
    window.su2_transform_busy = True
    try:
        with running(window, text.removeprefix('Reading ').rstrip('…'), stop) if title == MESH else nullcontext():
            progress.open()
            yield stop, progress
    finally:
        window.su2_transform_busy = False
        progress.close()
        progress.deleteLater()
