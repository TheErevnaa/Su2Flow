"""The profile file of an inlet without the window: what the case holds, and the check before a run."""
import sys

from . import profile_shapes as shapes, species_profiles as files

USE, FILE, MG = 'SPECIFIED_INLET_PROFILE', 'INLET_FILENAME', 'MGLEVEL'
MULTIGRID = ('The solver mixes up the rows of an inlet profile on the coarse grids of multigrid, which can stop the solution from '
             'converging.')          # CSolver.cpp 4210-4252: GetInletAtVertex gets the vertex of the coarse grid for the fine one
# CDriver.cpp 1110: SU2 reads the file for these two conditions only.
KINDS = {'inlet': 'MARKER_INLET', 'supersonic_inlet': 'MARKER_SUPERSONIC_INLET'}


def file_name(case, scope):
    from .config_rules_files import structural_name
    return structural_name(case, scope, FILE)


def from_file(case, scope, kind):
    """The profile file that gives the values of this condition, or ''."""
    return str(file_name(case, scope) or '') if kind in KINDS and case.get(USE, scope).value is True else ''


def grids(case, scope):
    """The number of coarse grids."""
    try:
        return int(case.get(MG, scope).value or 0)
    except (TypeError, ValueError):
        return 0


def _zone(session, scope):
    """The zone of the loaded mesh when this case is the open one, or None."""
    if 'su2flow_ui.app' not in sys.modules:
        return None
    from su2flow_ui.app import app
    from .setup_ops import mesh_zones
    window = getattr(app, 'window', None)
    document = getattr(window, 'su2_document', None)
    if document is None or document.session.case is not session.case:
        return None
    try:
        found = mesh_zones(window, scope)
    except (ValueError, AttributeError, TypeError):
        return None
    return found[0] if len(found) == 1 else None


_last = {}


def misfit(case, scope, zone, project):
    """() while the file belongs to the case and the mesh, else (level, sentence)."""
    from .input_folder import candidates
    inputs = shapes.inputs_of(case, scope)
    if not inputs:
        return ()
    path = next(iter(candidates(case, files.opened_name(case, scope), project=project)), None)
    if path is None:
        return ()                               # the list of input files names a missing file
    key = case.to_bytes(scope), case.to_bytes('master'), path, path.stat().st_mtime_ns
    held = _last.get(scope)
    if held is not None and held[0] == key and held[1] is zone:
        return held[2]
    what = 'The built inlet profile'
    todo = f' Open the boundary window of {next(iter(inputs))} and press OK. This makes the file again.'
    try:
        made = shapes.make(case, scope, zone, inputs)
        found = '' if path.read_bytes() == made.text.encode() else shapes.compare(
            made, path.read_text(encoding='utf-8', errors='replace'), float(case.get('INLET_MATCHING_TOLERANCE', scope).value))
        said = {'': '', 'nodes': f'{what} was made for another mesh or for other models.{todo}',
                'values': f'{what} was made with other numbers than the case has now.{todo}'}[found]
        level = 'error' if found == 'nodes' else 'warning'
    except ValueError as exc:
        level, said = 'error', f'{what} does not fit this case: {exc}'
    result = (level, said) if said else ()
    _last[scope] = key, zone, result
    return result


def checks(session):
    from . import input_folder
    case, found = session.case, []
    for scope in case.zone_scopes() or ['master']:
        if not any(from_file(case, scope, kind) and case.get(key, scope).value for kind, key in KINDS.items()):
            continue
        if grids(case, scope):
            found.append(('warning', MULTIGRID+' Set the number of coarse grids to 0.'))
        zone = _zone(session, scope) if shapes.built(case, scope) else None
        if zone is not None:
            from su2flow_ui.app import app
            row = misfit(case, scope, zone, input_folder._project(app.window))
            found += [row] if row else []
    return found
