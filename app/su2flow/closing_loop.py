"""The event loop of the window. It ends what is still running before it closes.

A widget cancels its own tasks when Qt deletes it. That may come after the loop has closed, and
cancelling a task there raises "Internal C++ object (_SimpleTimer) already deleted".
"""
import asyncio
import logging

import qasync

logger = logging.getLogger(__name__)


class ClosingLoop(qasync.QEventLoop):
    def run_from(self, start, begun):
        """Run until the program quits. `start` is the first task, `begun` is called once it is done.

        A second loop after a first one would not do: Qt sends aboutToQuit at the end of each."""
        first = self.create_task(start)

        def done(task):
            if task.cancelled() or task.exception() is not None:
                self.stop()
            else:
                begun()
        first.add_done_callback(done)
        self.run_forever()
        if first.done():
            first.result()      # a start that failed says so, as before

    def close(self):
        try:
            self._end_tasks()
        except Exception:       # the loop closes in any case
            logger.warning('Tasks were still running at close', exc_info=True)
        super().close()

    def _end_tasks(self):
        from su2flow_ui.core_utils import tasks
        for _ in range(3):      # a task may start another one as it ends
            left = {t for t in tasks.pending() if t.get_loop() is self}
            if self.is_closed() or self.is_running() or not left:
                return
            logger.info('Tasks ended at close: %s', ', '.join(sorted(t.get_name() for t in left)))
            tasks.cancel_all()
            ended, _ = self.run_until_complete(asyncio.wait(left, timeout=2))
            if not ended:       # a task that lost its step never ends
                return
