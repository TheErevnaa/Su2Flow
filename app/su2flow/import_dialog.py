"""Dialog that stays open, with its entries, while its OK button imports results."""
import asyncio
import threading

from PySide6.QtWidgets import QDialog


class ImportDialog(QDialog):
    _stop = None
    _task = None

    def begin(self, work, report):
        """Start ``work(stop)`` as a task. Accept when it returns a value, report an error."""
        if self._stop is None:
            self._stop = threading.Event()
            self._task = asyncio.ensure_future(self.finish(work, report))
        return self._task

    async def finish(self, work, report):
        error = None
        self.setEnabled(False)
        try:
            result = await work(self._stop)
        except Exception as exc:    # noqa: BLE001 - shown in the dialog
            error = str(exc) or type(exc).__name__
        finally:
            self._stop = None
            self.setEnabled(True)
        if error is not None:
            report(error)
        elif result is not None:
            self.accept()

    def reject(self):
        """Closing while files are read cancels the import first."""
        if self._stop is not None:
            self._stop.set()
            return
        super().reject()


def show(window, dialog):
    """Open without a nested event loop, which would block the import task."""
    dialog.finished.connect(dialog.deleteLater)
    dialog.open()
