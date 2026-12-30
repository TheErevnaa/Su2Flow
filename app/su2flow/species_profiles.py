"""Inlet profile files, as SU2 8.6.0 reads them.

Sources: CSolver::LoadInletProfile (CSolver.cpp 3807), CMarkerProfileReaderFVM::ReadMarkerProfile,
CConfig::GetInlet_FileName (CConfig.hpp 6046) and CSpeciesSolver (CSpeciesSolver.cpp 177, 510).
"""
import math
import re
from typing import NamedTuple

import numpy as np

from .thermal_driver import expression

COMPRESSIBLE = ('EULER', 'NAVIER_STOKES', 'RANS', 'NEMO_EULER', 'NEMO_NAVIER_STOKES')
INCOMPRESSIBLE = ('INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')
# Species columns lie at nDim+2+nDim+nTurbVar, so a missing column shifts nothing: it reads as zero.
TURBULENCE = {'NONE': (), 'SA': (('NU_TILDE', 'm²/s', 'nonnegative'),),
              'SST': (('TKE', 'm²/s²', 'nonnegative'), ('DISSIPATION', '1/s', 'positive'))}
FLOW = {
    'TOTAL_CONDITIONS': (('TOTAL_TEMPERATURE', 'K', 'positive'), ('TOTAL_PRESSURE', 'Pa', 'positive')),
    'MASS_FLOW': (('DENSITY', 'kg/m³', 'positive'), ('VELOCITY', 'm/s', 'finite')),
    'VELOCITY_INLET': (('TEMPERATURE', 'K', 'positive'), ('VELOCITY', 'm/s', 'finite')),
    'PRESSURE_INLET': (('TEMPERATURE', 'K', 'positive'), ('PRESSURE', 'Pa', 'finite')),
    'SUPERSONIC': (('TEMPERATURE', 'K', 'positive'), ('PRESSURE', 'Pa', 'positive'))}
ROWS = 2_000_000


class Column(NamedTuple):
    name: str
    unit: str
    rule: str


class Layout(NamedTuple):
    marker: str
    kind: str
    columns: tuple


def _list(value):
    return list(value) if isinstance(value, (list, tuple)) else []


def opened_name(case, scope='master'):
    """The file SU2 opens for INLET_FILENAME. It adds the zone and restart numbers and always uses .dat."""
    def value(key):
        return case.get(key, scope).value
    name = str(value('INLET_FILENAME'))
    for ending in ('.dat', '.csv'):
        name = name[:-4] if name.endswith(ending) else name
    zones = list(case.zone_scopes())
    if zones:
        if scope not in zones:
            raise ValueError('Choose the zone that reads the profile. The solver adds its number to the file name.')
        name += f'_{zones.index(scope)}'
    elif value('MULTIZONE') is True:        # one zone: CConfig.hpp 6056
        name += '_0'
    if value('TIME_DOMAIN') and value('RESTART_SOL'):
        name += f"_{int(value('RESTART_ITER')):05d}"
    return name+'.dat'


def configured_name(case, scope, path):
    """INLET_FILENAME that makes SU2 open path."""
    marks = opened_name(case, scope)[:-4]
    stem = str(case.get('INLET_FILENAME', scope).value)
    for ending in ('.dat', '.csv'):
        stem = stem[:-4] if stem.endswith(ending) else stem
    suffix = marks[len(stem):]+'.dat'
    if not path.endswith(suffix):
        raise ValueError(f'The solver adds {suffix} to the name in this case. Name the file so that it ends with {suffix}.')
    return path[:-len(suffix)]+'.dat'


def layouts(case, scope, ndim):
    """Columns after the coordinates for every inlet that SU2 fills from the file."""
    def value(key):
        return case.get(key, scope).value
    solver, model, scalars = value('SOLVER'), value('KIND_TURB_MODEL'), value('KIND_SCALAR_MODEL')
    if solver not in COMPRESSIBLE+INCOMPRESSIBLE:
        raise ValueError(f'The solver reads inlet profiles for finite-volume flow only, not SOLVER= {solver}.')
    if value('SYSTEM_MEASUREMENTS') != 'SI':
        raise ValueError('Use SI units. The US template of the solver mixes units between columns.')
    if ndim not in (2, 3):
        raise ValueError('The mesh needs two or three dimensions.')
    if value('INLET_INTERPOLATION_FUNCTION') != 'NONE':
        raise ValueError('Set INLET_INTERPOLATION_FUNCTION= NONE. With interpolation drops the species columns '
                         '(CorrectedInletValues, C1DInterpolation.cpp 157), and this check covers matched nodes only.')
    if model not in TURBULENCE:
        raise ValueError(f'The profile columns of KIND_TURB_MODEL= {model} are not known.')
    extra = [Column(*c) for c in TURBULENCE[model]]
    species = _list(value('SPECIES_INIT'))
    if scalars == 'SPECIES_TRANSPORT':
        extra += [Column(f'SPECIES_{i}', 'mass fraction', 'fraction') for i in range(len(species))]
    elif scalars == 'FLAMELET':
        users = [str(n) for n in _list(value('USER_SCALAR_NAMES'))]
        controls = len(species)-len(users)
        if controls not in (2, 3):
            raise ValueError('SPECIES_INIT needs the progress variable, the enthalpy, an optional mixture fraction and '
                             'one value per user scalar.')
        extra += [Column('PROGRESSVAR', 'table unit', 'finite'), Column('ENTHALPYTOT', 'J/kg', 'finite'),
                  Column('MIXTURE_FRACTION', 'table unit', 'finite')][:controls]
        extra += [Column(name, 'table unit', 'finite') for name in users]
    elif scalars not in (None, 'NONE'):
        raise ValueError(f'The profile columns of KIND_SCALAR_MODEL= {scalars} are not known.')
    if scalars not in (None, 'NONE') and not species:
        raise ValueError('Set SPECIES_INIT first. It fixes the number of species columns.')

    subsonic, supersonic = (_list(value(k)) for k in ('MARKER_INLET', 'MARKER_SUPERSONIC_INLET'))
    if solver in INCOMPRESSIBLE:
        kinds = _list(value('INC_INLET_TYPE'))
        if len(kinds) != len(subsonic):
            raise ValueError('INC_INLET_TYPE needs one type for each inlet in MARKER_INLET.')
    else:
        kinds = [value('INLET_TYPE')]*len(subsonic)
    if supersonic and solver.startswith('NEMO'):
        raise ValueError('The solver ignores profiles on NEMO supersonic inlets. It keeps the values of MARKER_SUPERSONIC_INLET '
                         '(CNEMOEulerSolver.cpp, BC_Supersonic_Inlet).')
    result = []
    for record, kind in [*zip(subsonic, kinds), *((r, 'SUPERSONIC') for r in supersonic)]:
        if kind not in FLOW:
            raise ValueError(f'The solver has no profile columns for the inlet type {kind} on {record.marker}.')
        vector = 'VELOCITY' if kind == 'SUPERSONIC' else 'NORMAL'
        unit, rule = ('m/s', 'finite') if kind == 'SUPERSONIC' else ('direction', 'finite')
        result.append(Layout(record.marker, kind, (*(Column(*c) for c in FLOW[kind]),
                      *(Column(f'{vector}-{a}', unit, rule) for a in 'XYZ'[:ndim]), *extra)))
    if not result:
        raise ValueError('Add an inlet to MARKER_INLET or MARKER_SUPERSONIC_INLET first. The solver fills no other boundary from this file.')
    if len({r.marker for r in result}) != len(result):
        raise ValueError('An inlet is listed twice.')
    return result


def missing_rows(case, scope, inlets):
    """Inlets without MARKER_INLET_SPECIES. SU2 reads that list for each inlet even with a profile."""
    if case.get('KIND_SCALAR_MODEL', scope).value in (None, 'NONE'):
        return []
    known = {r.marker for r in _list(case.get('MARKER_INLET_SPECIES', scope).value)}
    return sorted(set(inlets)-known)


def notes(case, scope):
    def value(key):
        return case.get(key, scope).value
    result = []
    if value('INLET_USE_NORMAL') and _list(value('MARKER_INLET')):
        result.append('INLET_USE_NORMAL can replace the direction columns with the boundary normal.')
    if value('KIND_SCALAR_MODEL') == 'FLAMELET':
        result.append('The solver replaces the ENTHALPYTOT column on every inlet with one value per boundary '
                      '(CSpeciesFlameletSolver.cpp, BC_Inlet).')
    if value('KIND_SCALAR_MODEL') not in (None, 'NONE') and _list(value('MARKER_RIEMANN')):
        result.append('With a profile, Riemann inlets take the composition of SPECIES_INIT, not MARKER_INLET_SPECIES.')
    if value('KIND_TRANS_MODEL') not in (None, 'NONE'):
        result.append('The file has no transition columns. The solver keeps the freestream values and scales them as if they were read '
                      'from the file (CTransLMSolver.cpp 431). Use a dimensional flow setup.')
    if str(value('SOLVER')).startswith('NEMO'):
        result.append('The file has no columns for the NEMO gas composition.')
    return result


def _check(layout, ndim, data):
    """Every value of one marker. Rows are counted from one, as a user sees them."""
    def fail(mask, name, text):
        rows = np.flatnonzero(mask)
        if len(rows):
            raise ValueError(f'{layout.marker} / {name} / row {rows[0]+1} {text}')
    fail(~np.isfinite(data[:, :ndim]).all(axis=1), 'coordinates', 'needs finite numbers.')
    fractions = []
    for i, column in enumerate(layout.columns, ndim):
        values = data[:, i]
        fail(~np.isfinite(values), column.name, 'needs a finite number.')
        if column.rule == 'positive':
            fail(values <= 0, column.name, 'must be positive.')
        elif column.rule == 'nonnegative':
            fail(values < 0, column.name, 'cannot be negative.')
        elif column.rule == 'fraction':
            fail((values < 0) | (values > 1), column.name, 'must be between zero and one.')
            fractions.append(values)
    if fractions:
        fail(np.sum(fractions, axis=0) > 1+1e-12, 'species', 'has mass fractions that sum to more than one.')
    fail(~data[:, ndim+2:2*ndim+2].any(axis=1), 'direction', 'has a zero vector.')


def parse(text):
    """{marker: rows}. Follows the reader of SU2 and refuses what it would misread."""
    lines = text.lstrip('\ufeff').split('\n')
    start = next((i for i, line in enumerate(lines) if 'NMARK=' in line), None)
    if start is None:
        raise ValueError('The file has no NMARK= line.')

    def header(i, key):
        line = lines[i].rstrip('\r') if i < len(lines) else ''
        if not line.startswith(key):
            raise ValueError(f'Line {i+1} must start with {key}')
        return line[len(key):].strip()

    def count(i, key):
        value = header(i, key)
        if not re.fullmatch('[0-9]{1,9}', value) or int(value) < 1:
            raise ValueError(f'Line {i+1} needs a positive whole number after {key}')
        return int(value)
    number, at, result, titled = count(start, 'NMARK='), start+1, {}, set()
    for _ in range(number):
        name = header(at, 'MARKER_TAG=').replace(' ', '')
        rows, width = count(at+1, 'NROW='), count(at+2, 'NCOL=')
        if not name or name in result:
            raise ValueError(f'Line {at+1} needs a boundary name that is used once.')
        if rows > ROWS or width > 64:
            raise ValueError(f'{name} is too large.')
        at += 3
        head = at < len(lines) and lines[at].startswith('# COORD')
        titled.add(head)
        at += head
        if at+rows > len(lines):
            raise ValueError(f'{name} has fewer rows than NROW= {rows}.')
        try:
            table = [[float(v) for v in line.split()] for line in lines[at:at+rows]]
        except ValueError as exc:
            raise ValueError(f'{name} needs plain numbers separated by spaces in lines {at+1} to {at+rows}.') from exc
        for i, row in enumerate(table):
            if len(row) != width:
                raise ValueError(f'Line {at+i+1} has {len(row)} values. NCOL= is {width}.')
        result[name] = np.array(table)
        at += rows
    if any(line.strip() for line in lines[at:]):
        raise ValueError(f'Line {at+1} and later hold data that no boundary counts. Check NMARK= and NROW=.')
    if len(titled) > 1:
        raise ValueError('Give every boundary a "# COORD" line or none. The solver keeps one setting for the whole file.')
    return result


def nodes_of(zone, marker):
    """Node ids and coordinates of one marker of the mesh."""
    found = [m for m in zone.markers if m.name == marker]
    if len(found) != 1 or not len(found[0].cells):
        raise ValueError(f'The mesh needs one nonempty boundary named {marker}.')
    from core.mesh_arrays import table as cells
    ids = np.unique(cells(found[0].cells).connectivity)
    held = getattr(zone.points, 'array', None)
    points = held[ids] if held is not None else [tuple(zone.points[i]) for i in ids]
    return ids.tolist(), np.array(points, dtype=float)[:, :zone.ndime]


def check(items, data, ndim, zone, tolerance):
    """Raises for anything SU2 would refuse or misread. Returns one summary per inlet."""
    from scipy.spatial import cKDTree
    tolerance = float(tolerance)
    if not 0 < tolerance < math.inf:
        raise ValueError('INLET_MATCHING_TOLERANCE must be positive.')
    absent = [r.marker for r in items if r.marker not in data]
    if absent:
        raise ValueError(f"The file has no data for {', '.join(absent)}. The solver leaves the flow values of a missing inlet at zero.")
    result = []
    for layout in items:
        rows, width = data[layout.marker], ndim+len(layout.columns)
        if rows.shape[1] != width:
            raise ValueError(f'{layout.marker} needs {width} columns: '+', '.join(
                [f'COORD-{a}' for a in 'XYZ'[:ndim]]+[c.name for c in layout.columns])+f'. The file has {rows.shape[1]}.')
        _check(layout, ndim, rows)
        ids, points = nodes_of(zone, layout.marker)
        distance, nearest = cKDTree(rows[:, :ndim]).query(points)
        bad = np.flatnonzero(~(distance < tolerance))
        if len(bad):
            i = int(bad[0])
            raise ValueError(f'{layout.marker} / {len(bad)} of {len(ids)} mesh nodes have no row within {tolerance:g}. '
                             f'Node {ids[i]} at ({", ".join(f"{v:.9g}" for v in points[i])}) is {distance[i]:.3g} from the nearest row.')
        used = rows[nearest]
        result.append(dict(marker=layout.marker, rows=len(rows), nodes=len(ids), largest_distance=float(distance.max()),
                           ranges={c.name: [float(used[:, k].min()), float(used[:, k].max())]
                                   for k, c in enumerate(layout.columns, ndim)}))
    return result


def table(layout, rows, ndim):
    """Measured or computed values: one entry per column and row, the coordinates first."""
    names = [f'COORD-{a}' for a in 'XYZ'[:ndim]]+[c.name for c in layout.columns]
    if not isinstance(rows, list) or not 0 < len(rows) <= ROWS:
        raise ValueError(f'{layout.marker} needs at least one row.')
    for i, row in enumerate(rows, 1):
        if not isinstance(row, dict) or set(row) != set(names):
            raise ValueError(f'{layout.marker} / row {i} needs one value for each of these columns: '+', '.join(names)+'.')
        if not all(type(v) in (int, float) for v in row.values()):
            raise ValueError(f'{layout.marker} / row {i} needs plain numbers.')
    return np.array([[float(row[n]) for n in names] for row in rows])


def sample(items, values, ndim, zone):
    """Evaluate one number or formula per column at the mesh nodes of every inlet, or take the rows of a table."""
    names = {r.marker for r in items}
    if not isinstance(values, dict) or set(values) != names:
        raise ValueError('Supply columns for each of these inlets: '+', '.join(sorted(names))+'.')
    result = {}
    for layout in items:
        given, wanted = values[layout.marker], [c.name for c in layout.columns]
        if isinstance(given, dict) and set(given) == {'rows'}:
            result[layout.marker] = table(layout, given['rows'], ndim)
            _check(layout, ndim, result[layout.marker])
            continue
        if not isinstance(given, dict) or set(given) != set(wanted):
            raise ValueError(f'{layout.marker} needs one value for each of these columns: '+', '.join(wanted)+'.')
        _, points = nodes_of(zone, layout.marker)
        columns = []
        for name in wanted:
            item = given[name]
            try:
                if type(item) in (int, float):
                    columns.append(np.full(len(points), float(item)))
                    continue
                fn = expression(item)
                if 't' in fn.variables or (ndim == 2 and 'z' in fn.variables):
                    raise ValueError('Use the coordinates x and y'+(' only.' if ndim == 2 else ' and z only.'))
                columns.append(np.array([fn(p[0], p[1], p[2] if ndim == 3 else 0., 0.) for p in points.tolist()]))
            except (ValueError, OverflowError) as exc:
                raise ValueError(f'{layout.marker} / {name} / {exc}') from exc
        result[layout.marker] = np.column_stack([points, *columns])
        _check(layout, ndim, result[layout.marker])
    return result


def text_of(items, data, ndim):
    """The SU2 file. Each marker has its title line, because SU2 expects all or none."""
    lines = [f'NMARK= {len(items)}']
    for layout in items:
        rows = data[layout.marker]
        titles = [f'COORD-{a}' for a in 'XYZ'[:ndim]]+[c.name.replace(' ', '_') for c in layout.columns]
        lines += [f'MARKER_TAG= {layout.marker}', f'NROW= {len(rows)}', f'NCOL= {rows.shape[1]}', '# '+'  '.join(titles)]
        lines += ['  '.join(f'{v:.17g}' for v in row) for row in rows]
    return '\n'.join(lines)+'\n'
