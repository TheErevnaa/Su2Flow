"""Keep the other tasks of the window alive while a coroutine shows a blocking dialog.

QDialog.exec() and the static question and file boxes run a second Qt loop inside the
current asyncio task. asyncio refuses to step another task meanwhile, and the refused
step is lost: meters, log readers and commands that wake up then never run again.
The current task is therefore set aside while the box is open.
"""
import asyncio
from asyncio.tasks import _enter_task, _leave_task
import functools

from PySide6.QtWidgets import QDialog, QFileDialog, QInputDialog, QMessageBox

from .file_places import placed, shown

STATIC = {
    QMessageBox: ('question', 'information', 'warning', 'critical', 'about'),
    QFileDialog: ('getOpenFileName', 'getOpenFileNames', 'getSaveFileName', 'getExistingDirectory'),
    QInputDialog: ('getText', 'getMultiLineText', 'getItem', 'getInt', 'getDouble'),
}


def aside(call):
    @functools.wraps(call, assigned=('__name__', '__doc__'))
    def run(*args, **kwargs):
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return call(*args, **kwargs)
        task = asyncio.current_task(loop)
        if task is None:
            return call(*args, **kwargs)
        _leave_task(loop, task)
        try:
            return call(*args, **kwargs)
        finally:
            _enter_task(loop, task)
    run.su2_aside = True
    return run


def install():
    if getattr(QDialog.exec, 'su2_aside', False):
        return
    for kind in (QDialog, QMessageBox, QFileDialog, QInputDialog):
        if kind is QDialog or 'exec' in vars(kind):
            kind.exec = aside(kind.exec)
    QFileDialog.open = shown(QFileDialog.open)
    for kind, names in STATIC.items():
        for name in names:
            call = getattr(kind, name)
            setattr(kind, name, staticmethod(aside(placed(call, name) if kind is QFileDialog else call)))
