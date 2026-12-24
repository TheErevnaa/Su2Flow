"""Keep SU2 screenshot and montage macros aligned with successful desktop actions."""
from functools import wraps
from pathlib import Path
import stat


class _Missing(RuntimeError):
    """The original action returned without creating its expected output."""


def _checked_result(action, result):
    if isinstance(result, Exception):
        return result
    if action == "montageAdd" and not result:
        return _Missing("No view was added to the montage.")
    if action in ("screenshot", "montageSave", "export3d"):
        try:
            info = Path(result).lstat()
            if stat.S_ISREG(info.st_mode) and info.st_size:
                return result
        except (OSError, TypeError, ValueError):
            pass
        return _Missing("No output file was written.")
    return result


def _settings(page):
    # Read widgets directly, without resolving the user's screenshot folder.
    return dict(format=page._shotSuffix(), scale=page._shotScale.value(),
                dpi=page._shotDpi.value(), quality=page._shotQuality.value(),
                samples=page._shotSamples.value(), transparent=page._shotTransparent.isChecked(),
                whitePaper=page._shotWhite.isChecked(), includeLegend=page._shotLegend.isChecked(),
                includeAnnotations=page._shotAnnotations.isChecked())


def record_success(page, op, action):
    """Called once after a managed API action succeeds, outside the button path."""
    recorder = page._macroRecorder
    if not recorder.isRecording() or page._macroPlaying:
        return
    if op == "results.scenes.shot" and action == "save":
        recorder.add("screenshot", options=_settings(page))
    elif op == "results.scenes.montage":
        if action == "save":
            recorder.add("montageSave", columns=page._montageColumns.value(),
                         captions=page._montageCaptions.isChecked())
        elif action in ("add", "clear"):
            recorder.add("montageAdd" if action == "add" else "montageClear")


def install():
    import su2_results
    from su2flow_ui.view.results.workspace import scene_macros as macros
    from .modal_tasks import aside
    from .scene_su2_state import wait_for_time

    play, selected = macros.play, macros.playSelected
    options, capture = macros._shotOptions, macros._screenshot
    if getattr(play, "_su2Checked", False):
        return

    @wraps(options)
    def shot_options(page):
        return _settings(page) if su2_results.active(page.window()) else options(page)

    @wraps(capture)
    def screenshot(page, options):
        if not su2_results.active(page.window()) or "format" not in options:
            return capture(page, options)
        combo = page._shotFormat
        old = combo.currentIndex()
        target = combo.findData(options["format"])
        if target < 0:
            raise ValueError("This screenshot format is unavailable.")
        try:
            combo.setCurrentIndex(target)
            return capture(page, options)
        finally:
            combo.setCurrentIndex(old)

    @wraps(play)
    def checked_play(page, steps, settle=None):
        active = su2_results.active(page.window())
        apply = page._macroApplyScene

        def read_first(scene):
            wait_for_time(page.window(), scene)
            return apply(scene)
        if active:
            page._macroApplyScene = read_first
        try:
            done = play(page, steps, settle)
        finally:
            page._macroApplyScene = apply
        if not active:
            return done
        return [(action, _checked_result(action, result)) for action, result in done]

    @wraps(selected)
    def checked_selection(page):
        done = selected(page)
        if any(isinstance(result, _Missing) for _, result in done):
            page._macroStatus.setText(page._macroStatus.text() + " " + page.tr(
                "A capture produced no output. Check the current view and screenshot folder."))
        return done

    macros._settle = aside(macros._settle)      # tasks of the view go on while a step settles
    checked_play._su2Checked = True
    macros.play = checked_play
    macros.playSelected = checked_selection
    macros._shotOptions = shot_options
    macros._screenshot = screenshot
