"""End a check that takes too long, with the Python stacks of all threads.

``faulthandler.dump_traceback_later`` reads the frames of running threads without the interpreter lock. In a busy
program it reads frames that just ended and can itself fail with an access violation. The stacks here are taken with
the lock. Its dump remains for a program that does not give the lock back, whose frames then stand still."""
import faulthandler
import os
import sys
import threading
import traceback

GRACE = 20
_ended = threading.Event()


def stacks(skip=()):
    """{thread ID: the text of its stack} of the other threads."""
    names = {t.ident: t.name for t in threading.enumerate()}
    return {key: f'Thread {key:#x} {names.get(key, "")}\n'+''.join(traceback.format_stack(frame))
            for key, frame in sys._current_frames().items() if key != threading.get_ident() and key not in skip}


def end(code):
    """``os._exit`` on Windows still runs the clean-up of Qt, VTK and HDF5 here, after the window thread was cut off."""
    if os.name == 'nt':
        import ctypes
        kernel = ctypes.WinDLL('kernel32')
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.TerminateProcess(ctypes.c_void_p(kernel.GetCurrentProcess()), code)
    os._exit(code)


def start(seconds):
    global _ended
    stop()
    _ended = ended = threading.Event()
    faulthandler.dump_traceback_later(seconds+GRACE, exit=True)

    def watch():
        if ended.wait(seconds):
            return
        faulthandler.cancel_dump_traceback_later()
        print(f'Timeout ({seconds} s)!', *stacks().values(), sep='\n', file=sys.stderr, flush=True)
        sys.stdout.flush()
        end(1)
    threading.Thread(target=watch, daemon=True, name='check watchdog').start()


def stop():
    _ended.set()
    faulthandler.cancel_dump_traceback_later()
