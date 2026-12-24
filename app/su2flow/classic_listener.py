"""Keep the retained listener on a separate event loop under Python 3.11."""
import asyncio
import sys


def install():
    if sys.version_info >= (3, 12):
        return
    from su2flow_ui.local_api import launch
    start = launch.LocalApi.start
    if getattr(start, '_runner_compat', False):
        return

    def compatible_start(self):
        try:
            from su2flow_ui.local_api import server
        except ImportError:
            return start(self)  # Keep the original dependency diagnostic.

        def run(listener):
            try:
                with asyncio.Runner(loop_factory=server._loop_factory()) as runner:
                    runner.run(listener._server.serve(sockets=[listener._sock]))
            except BaseException as error:
                listener.error = error

        server.LocalApiServer._run = run
        return start(self)

    compatible_start._runner_compat = True
    launch.LocalApi.start = compatible_start
