"""Give FoamFlow 1.1.7 graphics an SU2 frame with the names they read.

The reader hands every graphic, surface and trace a prepared copy: ``U`` and
``p`` next to the SU2 arrays, cell means for cell-centred contours, and ``Q``
when it is needed. ``Snapshot.GetOutput`` keeps the raw solution for reports
and exported surfaces. With the data server on, the server holds the prepared
volume and this module only asks it for ranges and names.
"""
from collections import OrderedDict
from contextvars import ContextVar
from functools import wraps
import math
import weakref

from . import graphic_units, graphic_vectors, surface_units, vortex
from .held_volume import complete_block, on_worker
from .prepared_volume import SAME, prepare, with_cell_means

KEEP = 2  # each entry holds its raw frame too
NO_VELOCITY = "needs finite Velocity: a velocity field, or momentum and density. Add them in the volume output fields and run again."
READING = ContextVar("su2_graphic_field", default=None)  # the field of the graphic being read
_frames = OrderedDict()
_by_cell = OrderedDict()
_wanted = False   # Q
_vortex = False   # Lambda2, swirling strength and helicity
_owner = None
_asked = {}       # "Q" or "vortex" -> the solution whose field the data server was asked for


def _window(reader):
    import su2_results
    from su2flow_ui.app import app
    window = app.window
    if isinstance(reader, su2_results.Snapshot) and su2_results.active(window):
        return window
    return None


def dimension(window):
    return max(zone.ndime for zone in window.su2_geometry[1].zones)


def needs_q():
    """A saved graphic or surface of Q asks for it after a project is reopened."""
    return _wanted or _in_use(("Q",))


def needs_vortex():
    """The same for Lambda2, the swirling strength and helicity."""
    return _vortex or _in_use(vortex.ARRAYS)


def _in_use(codes):
    try:
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
        records = [*GraphicsDB().getVisualReports().values(), *ScaffoldsDB().getScaffolds().values()]
    except Exception:  # no project
        return False
    return any(getattr(getattr(r, "field", None), "codeName", "") in codes for r in records)


def _lookup(window, block, q=None, swirl=None):
    """(cache key, (Q wanted, vortex wanted), prepared copy or None). A new solution drops the old copies."""
    global _owner
    snapshot = getattr(window, "su2_snapshot", None)
    if _owner is None or _owner() is not snapshot:
        clear()
        _owner = weakref.ref(snapshot) if snapshot is not None else None
    q = needs_q() if q is None else q
    swirl = needs_vortex() if swirl is None else swirl
    key = id(block), block.GetMTime(), q, swirl
    if key not in _frames:
        return key, (q, swirl), None
    _frames.move_to_end(key)
    return key, (q, swirl), _frames[key][1]


def _stored(block, key, made):
    # The raw block is kept with its copy, so its id cannot be reused.
    _frames[key] = (block, made)
    while len(_frames) > KEEP:
        _frames.popitem(last=False)
    return made


def frame(window, block):
    """The prepared copy of a raw frame, made in the calling thread."""
    key, (q, swirl), made = _lookup(window, block)
    return made if made is not None else _stored(block, key, prepare(block, dimension(window), q, (), swirl))


async def frame_async(window, block):
    """The same copy, made in the FoamFlow VTK worker."""
    return await _made(window, block)


async def _made(window, block, q=None, swirl=None):
    key, (q, swirl), made = _lookup(window, block, q, swirl)
    if made is not None:
        return made
    return _stored(block, key, await on_worker(prepare, block, dimension(window), q, (), swirl))


async def frame_with(window, block, name):
    """The copy with the computed field ``name``, whether or not a saved object asks for it yet."""
    if name == "Q":
        return await _made(window, block, q=True)
    return await _made(window, block, swirl=True if name in vortex.NAMES else None)


def clear():
    _frames.clear()
    _by_cell.clear()


async def cell_values(block):
    """``block`` with cell means of the fields in use, so a contour can show values by cell.

    Every field of a large result would double its memory, so only fields in use are added."""
    from su2flow_ui.base.graphic.internal_mesh_cache import allLeaves, leavesKey
    from .result_fields import cell_fields
    names = cell_fields(READING.get())
    if not names or server_ref(block) is not None or not hasattr(block, "NewIterator"):
        return block
    key = names, leavesKey(allLeaves(block))
    if key not in _by_cell:
        # The source is kept too: the key holds the addresses of its arrays.
        _by_cell[key] = block, await on_worker(with_cell_means, block, names)
        while len(_by_cell) > KEEP:
            _by_cell.popitem(last=False)
    return _by_cell[key][1]


async def serve_cells(window):
    """Register the case again when the data server lacks the cell means of a field in use."""
    from su2flow_ui.volume_ops import client
    from .result_fields import cell_fields
    names = cell_fields(READING.get())
    if (not names or not client.serverActive() or not getattr(window, "su2_frames", None)
            or set(names) <= getattr(window, "_su2_served_cells", set())):
        return
    from su2flow_ui.services.results.results_service import ResultsService
    from . import data_service_window
    data_service_window.sync(window)
    ResultsService.instance().fields_written(None, "Cell values")


def _leaves(block):
    from vtkmodules.vtkCommonDataModel import vtkMultiBlockDataSet
    for i in range(block.GetNumberOfBlocks() if block is not None else 0):
        child = block.GetBlock(i)
        if isinstance(child, vtkMultiBlockDataSet):
            yield from _leaves(child)
        elif child is not None and child.GetNumberOfPoints():
            yield child


def has_field(block, name):
    return any(d.GetPointData().HasArray(name) or d.GetCellData().HasArray(name) for d in _leaves(block))


def value_range(block, name):
    """Finite range of a scalar over the volumes of a prepared frame."""
    from vtkmodules.vtkCommonDataModel import vtkUnstructuredGrid
    lo, hi = math.inf, -math.inf
    for data in _leaves(block):
        array = data.GetPointData().GetArray(name)
        if isinstance(data, vtkUnstructuredGrid) and array is not None:
            a, b = array.GetFiniteRange(0)
            lo, hi = min(lo, a), max(hi, b)
    return (lo, hi) if lo <= hi else None


def unit(window, name, region=None):
    """The unit of the stored numbers, from the settings of the run that wrote the file, else no unit."""
    from .scaled_results import shown
    return shown(window, name, region).stored


def _shown(time):
    """The solution on screen: no time is given, or the graphic is of an untimed solution."""
    from .desktop_snapshot_context import MARKER
    return time in (None, "", MARKER)


def _raw_at(window, time):
    snapshot = window.su2_snapshot
    wanted = snapshot.time if _shown(time) else float(time)
    for known in snapshot.frames:
        if math.isclose(known, wanted, rel_tol=1e-9, abs_tol=1e-12):
            return snapshot.frames[known]
    raise ValueError(f"No data for time {time}.")


def _fields_at(window, time):
    """Data with the fields of ``time``. Every time of a series has the same ones, so no file is read for it."""
    frames = getattr(window, "su2_frames", None)
    if not _shown(time) and hasattr(frames, "held"):
        key = next((k for k in frames if math.isclose(float(k), float(time), rel_tol=1e-9, abs_tol=1e-12)), None)
        if key is not None and frames.info(key)["state"] != "failed" and frames.held(key) is None:
            return _raw_at(window, None)
    return _raw_at(window, time)


async def _raw_ahead(window, time):
    """_raw_at with a large time read in a worker first."""
    if not _shown(time):
        await _read_ahead(window, time)
    return _raw_at(window, time)


def server_ref(block):
    """The reference of a volume the data server holds, else None."""
    from su2flow_ui.volume_ops import client
    ref = client.refOf(block)
    return ref if ref is not None and client.isRemote(ref) else None


def volume_block(window, block):
    """The block with its cells, for the SU2 surfaces no server operation covers.

    The desktop process still has the loaded solution, so nothing is fetched."""
    ref = server_ref(block)
    if ref is None:
        return complete_block(block)
    return frame(window, _raw_at(window, ref.time))


async def _server_range(window, time, name):
    """Limits of a computed field from the volume the data server holds. Only two numbers cross."""
    from su2flow_ui.case_io.file_system import FileSystem
    from su2flow_ui.volume_ops import client
    from su2flow_ui.volume_ops._case_volume import volumeAt
    ref = await volumeAt(FileSystem.caseRoot(), window.su2_snapshot.time if _shown(time) else time)
    if name not in ref.meta.pointFields:
        return None
    found = await client.request("field.range", dict(field=name, component=None, points=True), ref)
    return found.value["min"], found.value["max"]


async def require_q(window, time):
    """(least, largest) Q at ``time``. ValueError says why there is none."""
    return await require(window, time, "Q")


def _want(name, on=True):
    global _wanted, _vortex
    if name == "Q":
        before, _wanted = _wanted, on
    else:
        before, _vortex = _vortex, on
    return before


async def require(window, time, name):
    """(least, largest) value of Q or of a vortex measure at ``time``, computed when it is not there yet.

    ValueError says why there is none."""
    if name not in ("Q", *vortex.allowed(dimension(window))):
        raise ValueError(vortex.NO_HELICITY)
    from su2flow_ui.services.results.results_service import ResultsService
    from su2flow_ui.volume_ops import client
    kind = "Q" if name == "Q" else "vortex"
    first = not (needs_q() if name == "Q" else needs_vortex())

    def changed():
        ResultsService.instance().fields_written(None, f"{name} computed")

    # An untimed solution is read in this process, never through the server.
    if client.serverActive() and getattr(window, "su2_frames", None):
        before = _want(name)  # the server is asked for the field below
        limits = await _server_range(window, time, name)
        snapshot = window.su2_snapshot
        if limits is None and (kind not in _asked or _asked[kind]() is not snapshot):
            # The server computes the field itself: register the case again with it asked for, once.
            from . import data_service_window
            _asked[kind] = weakref.ref(snapshot)
            data_service_window.sync(window)
            changed()
            limits = await _server_range(window, time, name)
        first = False
        if limits is None:
            _want(name, before)
    else:
        limits = value_range(await frame_with(window, await _raw_ahead(window, time), name), name)
    if limits is None:
        raise ValueError(f"{vortex.TEXT.get(name, name)} {NO_VELOCITY}")
    _want(name)
    if first:
        changed()
    return limits


async def vortex_iso(graphic, name, value=None):
    """A value inside the range of Q or a vortex measure at the graphic's time, as text. The default is a tenth
    of the largest value. ``Lambda2Error`` says why no surface can be drawn."""
    from su2flow_ui.services.results import vortex_fields
    from .graphic_volume import point_fields
    window, text = _active(), str(value or "").strip()
    if window is None:
        raise vortex_fields.Lambda2Error("Load a result first.")
    try:
        number = float(text) if text else None
        limits = await require(window, getattr(graphic, "time", None), name)
    except ValueError as exc:
        raise vortex_fields.Lambda2Error(str(exc)) from exc
    if getattr(graphic, "internalMesh", None) is not None and name not in point_fields(graphic):
        await graphic.updatePolyMesh()  # read before the field was asked for
    label = vortex.TEXT.get(name, name)
    number = vortex_fields.default_iso(*limits, label) if number is None else number
    factor = surface_units.of(name)[0]     # a refusal names the numbers of the legend
    vortex_fields.check_iso(limits[0] * factor, limits[1] * factor, number * factor, label)
    return text or repr(number)


async def ensure_field(graphic, name):
    """The computed field ``name`` in the volume the graphic holds."""
    from su2flow_ui.services.results.vortex_fields import Lambda2Error
    from .graphic_volume import point_fields
    window = _active()
    try:
        if window is None:
            raise ValueError("Load a result first.")
        await require(window, getattr(graphic, "time", None), name)
    except ValueError as exc:
        raise Lambda2Error(str(exc)) from exc
    if name not in point_fields(graphic):
        await graphic.updatePolyMesh()


async def _read_ahead(window, value):
    """Read a time of a series in a worker. The reader then finds it in memory."""
    from .desktop_series import ready, times
    from .time_sync import key_of
    key = key_of(window, value)
    if key is not None and times(window)["seconds"]:
        await ready(window, key)
    _bound_time_cache(window)


def _bound_time_cache(window):
    """The time cache of the reader counts cells, not arrays. It must not keep frames alive that the
    memory limit of the series has dropped."""
    from su2flow_ui.base.render.time_cache import GLOBAL_TIME_CACHE as cache
    frames = getattr(window, "su2_frames", None)
    if not hasattr(frames, "usage"):
        return
    kept = {float(key) for key in frames.usage()["resident"]}
    for key in [key for key in cache._items if float(key[1]) not in kept]:
        cache._drop(key)


def _install_reader():
    from su2flow_ui.case_io.case_reader import CaseReader
    read, output = CaseReader.readResolved, CaseReader.getOutput

    @wraps(read)
    async def resolved(self, *args, **kwargs):
        resolution = args[0] if args else kwargs.get("resolution")
        window = _active()
        if window is not None and resolution is not None:
            await _read_ahead(window, resolution.value)
        block = await read(self, *args, **kwargs)
        window = _window(self._reader)
        return block if window is None else await frame_async(window, block)

    @wraps(output)
    def current(self):
        block = output(self)
        window = _window(self._reader)
        return block if window is None else frame(window, block)

    CaseReader.readResolved = resolved
    CaseReader.getOutput = current


def _active():
    import su2_results
    from su2flow_ui.app import app
    return app.window if su2_results.active(app.window) else None


def _install_units():
    from su2flow_ui.base.units import field_units as units
    case_units, display, report = units.caseUnits, units.displayForField, units.reportDisplay

    @wraps(case_units)
    def current():
        return units.CaseUnits() if _active() is not None else case_units()

    @wraps(display)
    def shown(field, time=None, caseRoot=None, region="", *args, **kwargs):
        window = _active()
        if window is None:
            return display(field, time, caseRoot, region, *args, **kwargs)
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        try:
            name = getSolverFieldName(field)
        except Exception:  # an expression without a solver name
            return units.Display()
        from .run_units import about
        from .scaled_results import shown as shown_of
        found = shown_of(window, name, region)
        return units.Display(unit=found.unit, factor=found.factor, converted=found.factor != 1.0,
                             tooltip=' '.join(filter(None, (found.note, about(name)))))

    @wraps(report)
    def by_name(fieldName, operation="", region="", *args, **kwargs):
        """The probe, the table of values at a point and the legends of a second field."""
        window = _active()
        if window is None or operation or not fieldName:
            return report(fieldName, operation, region, *args, **kwargs)
        from .run_units import about
        from .scaled_results import shared
        found = shared(window, fieldName, region)
        return units.Display(unit=found.unit, factor=found.factor, converted=found.factor != 1.0,
                             tooltip=' '.join(filter(None, (found.note, about(fieldName)))))

    units.caseUnits = current
    units.displayForField = shown
    units.reportDisplay = by_name
    graphic_units.install(units)


def _install_fields():
    from su2flow_ui.base.graphic import graphic_fields
    from su2flow_ui.core_utils import collateral_fields
    from su2flow_ui.view.results.graphics import graphic_dialog, results_notice
    from su2flow_ui.view.results.reports import collateral_fields_report_dialog
    from su2flow_ui.view.results.scaffolds import iso_surface_dialog
    from su2flow_ui.view.results.workspace import quick_graphic

    calculate = collateral_fields.calculateCollateralField
    missing = graphic_fields.fieldNotWritten
    offered = quick_graphic._availableFields

    @wraps(calculate)
    async def collateral(fields, times=None):
        window = _active()
        if window is None:
            return await calculate(fields, times)
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        try:
            for time in times or [None]:
                for field in fields:
                    name = getSolverFieldName(field)
                    if name == "Q" or name in vortex.NAMES:
                        await require(window, time, name)
                    elif not has_field(await frame_async(window, await _raw_ahead(window, time)), name):
                        raise ValueError(f"SU2Flow cannot compute {field.text}. {_request(field.codeName)}")
        except ValueError as exc:
            collateral_fields.lastRunLog.set(str(exc))
            results_notice.tell(str(exc))
            return 1
        return 0

    @wraps(missing)
    def not_written(field, caseRoot, timeName, region=""):
        window = _active()
        if window is None:
            return missing(field, caseRoot, timeName, region)
        if field is None or not timeName:
            return False
        from su2flow_ui.case_io.solver_field import getSolverFieldName
        try:
            name = getSolverFieldName(field)
            here = _fields_at(window, timeName)
        except Exception:  # an expression, or a time that has gone
            return False
        source = {"U": "Velocity", "p": "Pressure", "Q": "Velocity", **dict.fromkeys(vortex.NAMES, "Velocity"),
                  **SAME}.get(name, name)
        # A saved graphic can also name a field that the loaded result does not have at all.
        return not (has_field(here, source) or has_field(here, name))

    @wraps(offered)
    def available():
        window = _active()
        fields = offered()
        if window is None:
            return fields
        return present(fields, frame(window, window.su2_snapshot.GetOutput()))

    collateral_fields.calculateCollateralField = collateral
    for module in (graphic_dialog, collateral_fields_report_dialog, iso_surface_dialog):
        module.calculateCollateralField = collateral
    graphic_fields.fieldNotWritten = not_written
    quick_graphic._availableFields = available


def _request(name):
    from .quantity_collateral import NAMES
    if name == "wallShearStress":
        return "The result holds Skin_Friction, a coefficient, not a stress."
    array = NAMES.get(name)
    return f"Add {array} to VOLUME_OUTPUT and run again." if array else "The solver has no matching output."


def present(fields, block):
    """The fields whose array is in the prepared frame; coordinates always are."""
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    kept = []
    for field in fields:
        try:
            name = getSolverFieldName(field)
        except Exception:  # an expression: its own check applies when it is drawn
            continue
        if getattr(field, "codeName", "") == "Coordinate" or has_field(block, name):
            kept.append(field)
    return kept


def install():
    from su2flow_ui.case_io.case_reader import CaseReader
    if getattr(CaseReader, "_su2_prepared", False):
        return
    _install_reader()
    _install_units()
    _install_fields()
    from . import length_labels, q_surface, results_ops_oil, results_ops_outline, snapshot_graphics
    length_labels.install()
    q_surface.install()
    snapshot_graphics.install()
    results_ops_oil.install()
    results_ops_outline.install()
    from . import result_fields
    result_fields.install()
    CaseReader._su2_prepared = True
