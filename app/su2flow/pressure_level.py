"""Level of the pressure fluctuation that SU2 averages over the time steps, as an extra field in dB.

``level = 10 log10(p'p' / pref^2)`` with p'p' in Pa^2. SU2 8.6.0 writes p'p' (PPRIME) with the
output group TIME_AVERAGE: the running mean of p^2 minus the square of the running mean of p
(CFlowOutput.cpp 4197-4219). It is the local fluctuation and includes hydrodynamic pressure. It is
not far-field sound. SU2 has no acoustic analogy.

The field exists only where the run that wrote the result proves the conversion to Pa
(``run_units.pressure_to_pa``). The array is added to the volume and marker data, so contours,
planes, probes, plots, reports and the commands find it by name. The solver files are not changed.
Each other time step must come from the same run, or it stays without the field.
"""
from functools import wraps
from types import SimpleNamespace
import math
import weakref

from .boundary_names import shown as plain_text
from .run_units import LEVEL as FIELD, VARIANCE, Unknown

REFERENCE = 20e-6       # Pa, the usual reference for sound in air
SWITCH_ON = ("The loaded result has no p'p'. Switch on time-dependent output: set TIME_DOMAIN to YES, add TIME_AVERAGE to "
             "VOLUME_OUTPUT on the output page and run again.")


# ---- numbers -----------------------------------------------------------------
def level(variance, to_pa, reference=REFERENCE):
    """dB of p'p' in solver units. ``to_pa`` is Pa per unit of pressure. Zero or less gives NaN, a blank."""
    import numpy as np
    values = np.asarray(variance, dtype=float)
    out = np.full(values.shape, np.nan)
    good = np.isfinite(values) & (values > 0)
    out[good] = 10. * np.log10(values[good]) + 20. * math.log10(to_pa / reference)
    return out


def checked(reference):
    if type(reference) not in (int, float) or not math.isfinite(reference) or reference <= 0:
        raise ValueError('Reference pressure must be a number greater than 0 Pa.')
    return float(reference)


def _datasets(block):
    return [block['internalMesh'].dataSet, *(actor.dataSet for actor in block.get('boundary', {}).values())]


def _variance(data):
    array = data.GetPointData().GetArray(VARIANCE)
    return array if array is not None and array.GetNumberOfComponents() == 1 else None


def blank(name):
    """Whether empty values belong to this field. They stand where p'p' is zero and the level does not exist."""
    return name == FIELD


NOT_HERE = "There is no level here, because p'p' is zero."
NOTE = ("Points where p'p' is zero have no level and are left out. Averages and sums use the dB values themselves. "
        "Report p'p' for the mean energy.")


def attach(blocks, scales, reference):
    """Add the field to the zones in ``scales`` (region: Pa per unit) of one frame and drop an old one."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    for region, block in blocks.items():
        for data in _datasets(block):
            points = data.GetPointData()
            had = points.HasArray(FIELD)
            if had:
                points.RemoveArray(FIELD)
            source = _variance(data)
            if region in scales and source is not None:
                array = numpy_to_vtk(level(vtk_to_numpy(source), scales[region], reference), deep=True)
                array.SetName(FIELD)
                points.AddArray(array)
                had = True
            if had:
                data.Modified()


# ---- which zones and times can have it ---------------------------------------
def _new(reference=REFERENCE):
    # keys: times of the run that wrote the shown one. None: the result is no time series.
    return SimpleNamespace(reference=reference, scales={}, reasons={}, keys=None, skipped=(), store=None, start=None)


def state(window):
    found = window.__dict__.get('su2_pressure_level')
    if found is None:
        found = window.su2_pressure_level = _new()
    return found


def _frames(solution, region):
    """[(time, suffix, content)] of one zone of a series, else []."""
    out = []
    for frame in getattr(solution, 'frames', None) or ():
        if len(frame) == 3:
            out.append(tuple(frame))
        else:
            out += [(frame[0], suffix, raw) for name, suffix, raw in frame[1] if name == region]
    return out


def _plan(window, solution, blocks, content, reference):
    """The zones with p'p' and a proven conversion, with the reason for every other one."""
    from . import run_units
    made = _new(reference)
    series = bool(getattr(solution, 'frames', None))
    if series:
        made.keys, made.store = {key for key in content}, weakref.ref(content) if hasattr(content, 'resident') else None
    # run_of reads the solution from the window, which still shows the previous one.
    view = SimpleNamespace(su2_solution=solution, su2_job=getattr(window, 'su2_job', None),
                           _project=getattr(window, '_project', None),
                           _su2_unit_runs=window.__dict__.setdefault('_su2_unit_runs', {}))
    starts = set()
    for region, block in blocks.items():
        if _variance(block['internalMesh'].dataSet) is None:
            made.reasons[region] = SWITCH_ON
            continue
        try:
            run = run_units.run_of(view, region)
            made.scales[region] = run_units.pressure_to_pa(run)
        except Unknown as exc:
            made.scales.pop(region, None)
            made.reasons[region] = f'{exc}'.replace('No unit: ', 'No conversion to Pa: ', 1)
            continue
        try:
            case = run.case
            starts.add(int(case.value('WINDOW_START_ITER')) if case.get('WINDOW_START_ITER').is_set else None)
        except (AttributeError, TypeError, ValueError, KeyError):
            starts.add(None)
        if series:
            made.keys &= run_units.same_run(run, _frames(solution, region))
    if len(starts) == 1:
        made.start = starts.pop()
    if series:
        made.skipped = tuple(key for key in content if key not in made.keys) if made.scales else ()
    return made


def _locked(content):
    from .result_expressions_field import _locked as locked
    return locked(content)


def _rows(content):
    """[(time or None, blocks)] of the decoded frames."""
    if hasattr(content, 'resident'):
        return list(content.resident().items())
    first = next(iter(content.values()), None)
    # A plain series maps times to {region: block}. One solution maps regions to blocks.
    return list(content.items()) if first is not None and 'internalMesh' not in first else [(None, content)]


def _fill(content, made):
    for key, blocks in _rows(content):
        attach(blocks, made.scales if made.keys is None or key in made.keys else {}, made.reference)
        if hasattr(blocks, 'derived'):
            blocks.derived.clear()
    if hasattr(content, '_ranges'):
        for token in [t for t in content._ranges if t[3] == FIELD]:
            del content._ranges[token]
        for key, (blocks, _) in list(content._resident.items()):
            content._resident[key] = blocks, content._cost(blocks)
        content.changed()


def _set(window, solution, content, reference):
    """Compute the field for ``content``. Returns the previous state."""
    old = state(window)
    selected = getattr(solution, 'time', None) or getattr(solution, 'selected', None)
    with _locked(content):
        rows = dict(_rows(content))
        blocks = rows.get(None) or rows.get(selected) or next(iter(rows.values()), None)
        if blocks is None:                          # nothing decoded yet
            blocks = dict(next(iter(content.values())))
        made = window.su2_pressure_level = _plan(window, solution, blocks, content, reference)
        _fill(content, made)
    return old


def why(window, region=''):
    """Why the loaded result has no such field, else ''."""
    if getattr(window, 'su2_solution', None) is None:
        return 'Load a result first.'
    made = state(window)
    regions = [region] if region and region in (getattr(window, 'su2_blocks', None) or {}) else list(
        getattr(window, 'su2_blocks', None) or {})
    if any(name in made.scales for name in regions):
        shown = getattr(window.su2_solution, 'time', None) or getattr(window.su2_solution, 'selected', None)
        if made.keys is not None and shown not in made.keys:
            return 'This time step was not written by the run of the other steps, so its conversion to Pa is not proven.'
        return ''
    return next((made.reasons[name] for name in regions if name in made.reasons), SWITCH_ON)


def _tell(window):
    made = state(window)
    told = {text for text in made.reasons.values() if text != SWITCH_ON}
    if made.skipped:
        told.add(f'{len(made.skipped)} time steps come from another run and stay without the field.')
    for text in sorted(told):
        window.appendConsole(f'{FIELD} not available. {text}\n')


# ---- changes -----------------------------------------------------------------
def _content(window):
    return getattr(window, 'su2_frames', None) or window.su2_blocks


def change(window, reference):
    """Use another reference pressure in Pa. An error keeps the previous field."""
    import su2_results
    from .result_expressions_field import _redraw
    reference = checked(reference)
    if not su2_results.active(window) or getattr(window, 'su2_solution', None) is None:
        raise ValueError('Load a result first.')
    old = _set(window, window.su2_solution, _content(window), reference)
    try:
        _redraw(window)
    except BaseException:
        window.su2_pressure_level = old
        with _locked(_content(window)):
            _fill(_content(window), old)
        raise
    return details(window)


def refresh(window):
    """Look for the run again, for example after the saved runs were listed. True when something changed."""
    import su2_results
    if not su2_results.active(window) or getattr(window, 'su2_solution', None) is None:
        return False
    old = state(window)
    if old.scales or all(text == SWITCH_ON for text in old.reasons.values()):
        return False
    window.__dict__.pop('_su2_unit_runs', None)
    _set(window, window.su2_solution, _content(window), old.reference)
    if not state(window).scales:
        return False
    from .result_expressions_field import _redraw
    _redraw(window)
    return True


def details(window):
    from .run_units import about
    made, reason = state(window), why(window)
    return dict(field=FIELD, unit='dB', reference_pressure=made.reference, available=not reason, reason=reason or None,
                pa_per_unit=dict(made.scales), window_start_iter=made.start, times_without=list(made.skipped),
                meaning=about(FIELD))


# ---- the window --------------------------------------------------------------
def _dialog(window):
    from PySide6.QtWidgets import QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit
    now = details(window)

    class LevelDialog(QDialog):
        def __init__(self):
            super().__init__(window)
            self.setWindowTitle(FIELD)
            self.resize(460, 260)
            form = QFormLayout(self)
            self.reference = QLineEdit(f'{now["reference_pressure"]:g}')
            self.reference.setToolTip('Greater than 0. 0.00002 Pa is usual for air, 0.000001 Pa for water.')
            form.addRow('Reference pressure (Pa)', self.reference)
            self.status = QLabel(now['reason'] or f'{FIELD} is in the field lists, in dB.', wordWrap=True)
            form.addRow(self.status)
            form.addRow(QLabel(now['meaning'], wordWrap=True))
            buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
            buttons.accepted.connect(self.apply)
            buttons.rejected.connect(self.reject)
            form.addRow(buttons)

        def apply(self):
            try:
                value = float(self.reference.text().strip())
            except ValueError:
                value = None
            try:
                change(window, value)
            except ValueError as exc:
                self.status.setText(plain_text(exc))
                self.reference.setFocus()
                return
            self.accept()
    return LevelDialog()


def _open(window):
    window.su2_level_dialog = _dialog(window)
    window.su2_level_dialog.finished.connect(window.su2_level_dialog.deleteLater)
    window.su2_level_dialog.open()


def _finishing(original):
    """Frames decoded later get the field too, in the thread that decodes them."""
    @wraps(original)
    def quality(window):
        from .result_expressions_field import _owner
        finish, held = original(window), weakref.ref(window)

        def both(blocks):
            finish(blocks)
            owner = _owner(held()) if held() is not None else None
            made = getattr(owner, 'su2_pressure_level', None)
            # An import runs while the window still shows another result. publish() does those frames.
            if made is None or not made.scales or made.store is None or made.store() is not blocks.store():
                return
            if blocks.key in made.keys:
                attach(blocks, made.scales, made.reference)
        return both
    return quality


def _publishing(original, series=False):
    """Compute the field of a new solution before its first display is built."""
    @wraps(original)
    def publish(window, content, *args, **kwargs):
        old = state(window)
        # publish_series(window, frames, selected, solution, restore)
        solution = args[1] if series else getattr(window, 'su2_solution', None)
        if solution is None:        # a mesh without a solution
            window.su2_pressure_level = _new(old.reference)
            return original(window, content, *args, **kwargs)
        try:
            _set(window, solution, content, old.reference)
            result = original(window, content, *args, **kwargs)
        except BaseException:
            window.su2_pressure_level = old
            raise
        _tell(window)
        return result
    return publish


def _saving(original):
    """Keep a changed reference pressure with the display settings of the project."""
    @wraps(original)
    def saved(window):
        data = original(window)
        reference = state(window).reference
        if data is None or reference == REFERENCE:
            return data
        display = data[3]
        display = dict(display) if isinstance(display, dict) else dict(point=display)
        display['pressureReference'] = reference
        return (*data[:3], display, *data[4:])
    return saved


def _restoring(original):
    @wraps(original)
    def commit(window, found):
        key = found.key if isinstance(found.key, dict) else {}
        before = window.__dict__.get('su2_pressure_level')
        window.su2_pressure_level = _new(checked(key.get('pressureReference', REFERENCE)))
        try:
            original(window, found)
        except BaseException:
            window.su2_pressure_level = before
            raise
    return commit


def install(cls):
    """After result_expressions_field, so a computed field and this one follow the same order."""
    import su2_results
    from . import desktop_project, desktop_restore, desktop_series, frame_series
    if getattr(su2_results.publish, '_su2_level', False):
        return
    su2_results.publish = _publishing(su2_results.publish)
    su2_results.publish._su2_level = True
    desktop_series.publish_series = _publishing(desktop_series.publish_series, True)
    frame_series._quality = _finishing(frame_series._quality)
    desktop_project.state = _saving(desktop_project.state)
    desktop_restore._commit_mesh = _restoring(desktop_restore._commit_mesh)
    rediscover = desktop_project.rediscover

    @wraps(rediscover)
    def again(window):
        rediscover(window)
        refresh(window)
    desktop_project.rediscover = again
    init, reset = cls.__init__, cls._resetForReload

    @wraps(init)
    def setup(window):
        init(window)
        menu = window._ui.menuView
        action = menu.addAction(FIELD + '…')
        action.setToolTip("Reference pressure of the field in dB that is made from the solver's p'p'.")
        action.triggered.connect(lambda: _open(window))
        menu.aboutToShow.connect(lambda: action.setEnabled(
            su2_results.active(window) and getattr(window, 'su2_solution', None) is not None))

    @wraps(reset)
    def clear(window, *args, **kwargs):
        window.__dict__.pop('su2_pressure_level', None)
        return reset(window, *args, **kwargs)
    cls.__init__, cls._resetForReload = setup, clear


# ---- the commands ------------------------------------------------------------
def commands(window):
    from .results_ops import _described, _s

    def get():
        return details(window)

    def set_reference(reference_pressure):
        return change(window, reference_pressure)
    result = dict(type='object', description="field, unit (dB), reference_pressure in Pa, available, reason, pa_per_unit for "
                                             "each zone, window_start_iter, times_without and meaning.")
    return {
        'results.pressure_level.get': _described(get, result),
        'results.pressure_level.set': _described(
            set_reference, result, reference_pressure=_s('number', 'Reference pressure in Pa, for example 2e-5 for air.',
                                                         exclusiveMinimum=0)),
    }
