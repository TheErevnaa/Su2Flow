"""Tell the data server which SU2 data the window shows.

install() must run after su2_results.install, so it wraps the final publish functions.
It is the only switch: the process starts with the first SU2 result that fits in memory
and ends with the program. Without it, or after a failure, the window reads everything.
"""
from functools import wraps


def _case():
    from su2flow_ui.case_io.file_system import FileSystem
    root = FileSystem.caseRoot()
    return None if root is None else str(root)


def _quality(window):
    """True while the shown single-zone mesh has generated quality fields."""
    cache, zones = getattr(window, 'su2_quality_cache', None), window.su2_geometry[1].zones
    return bool(cache) and len(zones) == 1 and cache[0] is zones[0]


def sync(window):
    """Register the window's mesh and solution. A failure is reported, never hidden.

    A shown expression, a mesh quality field or the pressure level is an array of the window's frames only. The process
    reads the SU2 files, so it would answer without that field. The window reads everything while
    such a field exists."""
    import su2_results
    from su2flow_ui.services.data_server.client import DataServerClient
    from .data_service_client import Su2DataServerClient, describe_case
    from .data_service_dataset import region_names
    from .desktop_rotating import view
    from .desktop_volume import READING, needs_q, needs_vortex
    from .mesh_scale import shown_in_feet
    from .pressure_level import FIELD
    from .result_fields import cell_fields
    client = DataServerClient._instance
    case = _case()
    if not isinstance(client, Su2DataServerClient) or case is None:
        return
    previous = getattr(window, '_su2_served_case', None)
    if previous not in (None, case):
        client.unregister(previous)
        window._su2_served_case = None
    client.told = window.appendConsole
    if not su2_results.active(window) or getattr(window, 'su2_raw_mesh', None) is None:
        client.unregister(case)
        return
    only_here = ('Expression fields' if getattr(getattr(window, 'su2_expression_fields', None), 'plans', ())
                 else 'Mesh quality fields' if _quality(window)
                 else FIELD if getattr(getattr(window, 'su2_pressure_level', None), 'scales', None) else None)
    if only_here:
        if client.enabled or client.off is None:
            client.fall_back(f'{only_here} {"exists" if only_here == FIELD else "exist"} only in the window.')
        window._su2_served_case = None
        return
    document = getattr(window, 'su2_document', None)
    try:
        solver = document.session.case.get('SOLVER').value if document else None
        rules = getattr(getattr(window, 'su2_frames', None), 'rules', None)
        zones = window.su2_geometry[1].zones
        counts = sum(len(z.elements) for z in zones), sum(len(z.points) for z in zones)
        scaled = [shown_in_feet(window, name) for name in window.su2_blocks]
        feet = [name for name, yes in zip(region_names(z.zone_id for z in zones), scaled) if yes] if any(scaled) else ()
        served = client.offer(*describe_case(case, window.su2_raw_mesh, window.su2_solution, solver, rules=rules,
                                             q=needs_q(), view=view(window), counts=counts,
                                             cells=cell_fields(READING.get()), vortex=needs_vortex(), feet=feet,
                                             surface=sum(len(m.cells) for z in zones for m in z.markers)))
    except (ValueError, MemoryError, OSError, RuntimeError) as exc:
        client.fall_back(f'{exc}'.rstrip('.') + '.')
        served = False
    if served:
        window._su2_served_case = case
        window._su2_served_cells = set(cell_fields(READING.get()))


def release(window):
    from su2flow_ui.services.data_server.client import DataServerClient
    from .data_service_client import Su2DataServerClient
    client = DataServerClient._instance
    case = window.__dict__.pop('_su2_served_case', None)
    if case is not None and isinstance(client, Su2DataServerClient):
        client.unregister(case)


def install(window_type):
    from PySide6.QtCore import QCoreApplication
    from su2flow_ui.services.data_server.client import DataServerClient
    import su2_results
    from . import desktop_quality_fields, desktop_series, result_expressions_field
    from .data_service_client import Su2DataServerClient, install_fallback
    if isinstance(DataServerClient._instance, Su2DataServerClient):
        return
    if DataServerClient._instance is not None:
        raise RuntimeError('Install the SU2 data server before the original one starts.')
    client = DataServerClient._instance = Su2DataServerClient()
    install_fallback()
    if QCoreApplication.instance() is not None:
        QCoreApplication.instance().aboutToQuit.connect(client.stop)

    def after(function):
        @wraps(function)
        def call(window, *args, **kwargs):
            result = function(window, *args, **kwargs)
            sync(window)
            return result
        return call

    su2_results.publish = after(su2_results.publish)
    desktop_series.publish_series = after(desktop_series.publish_series)
    desktop_quality_fields.generate = after(desktop_quality_fields.generate)
    result_expressions_field._change = after(result_expressions_field._change)     # shown, edited or hidden
    reset = window_type._resetForReload

    @wraps(reset)
    def clear(window, *args, **kwargs):
        release(window)
        return reset(window, *args, **kwargs)
    window_type._resetForReload = clear

    # Saving moves the project folder. The process knows a case by its folder, so tell it the new one.
    # The same rule covers a save that fails: the old folder is set again and served again. While the
    # folder stays the same, nothing is sent.
    from su2flow_ui.app import app
    from su2flow_ui.case_io.file_system import FileSystem
    move = FileSystem.setCaseRoot

    @wraps(move)
    def moved(path):
        move(path)
        window = getattr(app, 'window', None)
        if getattr(window, '_su2_served_case', None) not in (None, _case()):
            sync(window)
    FileSystem.setCaseRoot = staticmethod(moved)     # callable on the class and on an instance, as before
