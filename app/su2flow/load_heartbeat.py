"""Qt heartbeat and stall watchdog, started only while load tracing is on."""
import sys
import threading
import time
import traceback

from PySide6.QtCore import QObject, QTimer

from core import load_trace

INTERVAL_MS = 50
STALL_SECONDS = 2.0


class Heartbeat(QObject):
    """A window-thread timer notes late ticks. A daemon thread records stacks during a stall."""

    def __init__(self, parent=None, stall=STALL_SECONDS):
        super().__init__(parent)
        self.stall = stall
        self.owner = threading.get_ident()
        self.last = time.perf_counter()
        self.stopped = threading.Event()
        self.timer = QTimer(self)
        self.timer.setInterval(INTERVAL_MS)
        self.timer.timeout.connect(self.beat)
        self.timer.start()
        self.thread = threading.Thread(target=self.watch, name='su2flow-load-watchdog', daemon=True)
        self.thread.start()

    def beat(self):
        now = time.perf_counter()
        late = now - self.last - INTERVAL_MS / 1000
        self.last = now
        if late > .1:
            load_trace.event('heartbeat', late=round(late, 4))

    def watch(self):
        reported = None
        while not self.stopped.wait(self.stall / 4):
            last = self.last
            waited = time.perf_counter() - last
            if waited < self.stall or reported == last:
                continue
            reported = last
            names = {t.ident: t.name for t in threading.enumerate()}
            stacks = {names.get(key, str(key)): traceback.format_stack(frame)[-12:]
                      for key, frame in sys._current_frames().items() if key != threading.get_ident()}
            load_trace.event('stall', waited=round(waited, 3),
                             window_thread=names.get(self.owner), stacks=stacks)

    def stop(self):
        self.stopped.set()
        self.timer.stop()


def start(window):
    if load_trace.enabled() and getattr(window, '_su2_heartbeat', None) is None:
        window._su2_heartbeat = Heartbeat(window)
        window.destroyed.connect(window._su2_heartbeat.stopped.set)
