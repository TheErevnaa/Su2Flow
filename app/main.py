"""Desktop launcher. Keep the original app resource paths first."""
import sys
from pathlib import Path


def check_log():
    """SU2Flow.exe and pythonw have no console, so a check writes its messages to SU2Flow-check.log in the temp folder."""
    if sys.stdout is None or sys.stderr is None:
        import os
        import tempfile
        out = open(os.path.join(tempfile.gettempdir(), "SU2Flow-check.log"), "w", encoding="utf8",
                   errors="backslashreplace", buffering=1)
        sys.stdout, sys.stderr = sys.stdout or out, sys.stderr or out


def private_temp():
    """A check gets its own temp folder. It must never see, offer or discard a user's unsaved project.

    The recovery checks name their own folder in SU2FLOW_RECOVERY_TEST, which already is the temp folder."""
    import atexit
    import os
    import shutil
    import tempfile
    if os.environ.get("SU2FLOW_RECOVERY_TEST"):
        return
    folder = tempfile.mkdtemp(prefix="su2check_")
    for name in ("TMPDIR", "TEMP", "TMP"):
        os.environ[name] = folder
    tempfile.tempdir = folder
    atexit.register(shutil.rmtree, folder, ignore_errors=True)


def private_settings(folder=None):
    """A check keeps its settings in its temp folder, never in the user's own store (registry on Windows)."""
    import os
    import tempfile
    from PySide6 import QtCore
    base = QtCore.QSettings

    class Settings(base):
        def __init__(self, *args):
            names = [value for value in args if isinstance(value, str)]
            if len(names) == 1:     # a named file
                super().__init__(*args)
            else:
                super().__init__(os.path.join(folder or tempfile.gettempdir(), "settings-" + "-".join(names) + ".ini"),
                                 base.Format.IniFormat)
    QtCore.QSettings = Settings


if __name__ == "__main__":
    if "--verify" in sys.argv or "--check-install" in sys.argv:
        check_log()
        private_temp()
        private_settings()
    # A redirected Windows verification log can default to a legacy code page.
    # Keep its encoding and escape unsupported symbols in the solver preview.
    if (sys.platform == "win32" and "--verify" in sys.argv
            and hasattr(sys.stdout, "reconfigure") and not sys.stdout.isatty()
            and sys.stdout.errors in ("strict", "surrogateescape")):
        sys.stdout.reconfigure(errors="backslashreplace")
    sys.path.insert(0, str(Path(__file__).resolve().parent / "classic"))
    from su2flow.blas_threads import limit
    limit()
    from su2flow.start_failure import told
    from su2flow.linux_desktop import prepare
    from su2flow_ui.legacy_names import adopt_environment
    adopt_environment()
    with told(sys.argv):
        prepare()
    if "--verify" not in sys.argv and "--check-install" not in sys.argv:
        import gc
        gc.disable()  # su2flow_ui.base.gui_thread_gc takes over once the settings are read
        from su2flow import early_start, open_window
        if open_window.passed_on(sys.argv):     # a window is open and goes on with this start
            sys.exit(0)
        with told(sys.argv):
            early_start.begin(sys.argv)
    with told(sys.argv):
        from desktop import main
        main()
