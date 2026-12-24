"""Read native SU2 collateral fields without creating OpenFOAM files.

SU2 8.6.0 CFlowOutput::LoadSurfaceData writes Heat_Flux, Y_Plus and skin
friction only at viscous walls. Interior zero padding is not a measurement.
"""
from dataclasses import dataclass
from functools import cached_property
import math

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy

from . import quantity_times
from .operating import energy

NAMES = {
    'machNumber': 'Mach',
    'Q': 'Q_Criterion',
    'totalPressure': 'Total_Pressure',
    'vorticity': 'Vorticity',
    'wallHeatFlux': 'Heat_Flux',
    'wallShearStress': 'Wall_Shear_Stress',
    'wallYPlus': 'Y_Plus',
}
UNAVAILABLE = {
    'age': 'No verified SU2 8.6.0 fluid age field. Elapsed solver time is not fluid age.',
    'heatTransferCoefficient': 'Use the Heat Transfer Coefficient function report. It needs a reference temperature, which this list cannot hold.',
}


@dataclass(frozen=True)
class Field:
    name: str
    ids: np.ndarray | None  # None means all mesh points in original order.
    values: np.ndarray
    source: str


def field_choices(dataset=None):
    from su2flow_ui.services.results_api import _quantity as qc
    return list(qc.COLLATERAL_KEYS)


def wall_markers(case):
    return {row.marker for k in ('MARKER_ISOTHERMAL','MARKER_HEATFLUX','MARKER_HEATTRANSFER')
            for row in case.get(k).value or ()}


class _Frame:
    def __init__(self, window, region, stamp, blocks):
        self.window = window
        self.stamp = stamp
        if region not in blocks:
            raise ValueError(f'The SU2 zone {region} is unavailable.')
        self.grid = blocks[region]['internalMesh'].dataSet
        self.n = self.grid.GetNumberOfPoints()
        self.data = self.grid.GetPointData()

    def array(self, name, vector=False):
        a = self.data.GetArray(name)
        if a is None and vector:
            dim = self.grid.GetCell(0).GetCellDimension() if self.grid.GetNumberOfCells() else 0
            if dim in (2, 3):
                return np.column_stack([self.array(name+'_'+c) for c in 'xyz'[:dim]])
        if a is None or not self.n or a.GetNumberOfTuples() != self.n:
            group = 'VORTEX_IDENTIFICATION' if name.startswith(('Vorticity','Q_Criterion')) else 'PRIMITIVE'
            raise ValueError(f'Load a solution containing {name}. Request {group} in VOLUME_OUTPUT.')
        if a.GetNumberOfComponents() not in ((2, 3) if vector else (1,)):
            raise ValueError(f'Unexpected component count in {name}.')
        return vtk_to_numpy(a).astype(float, copy=False)

    @cached_property
    def wall_ids(self):
        doc = getattr(self.window, 'su2_document', None)
        if not getattr(doc, 'session', None) or getattr(doc, 'pending', None):
            raise ValueError('Load the matching SU2 configuration to identify viscous walls.')
        case = doc.session.case
        geometry = getattr(self.window, 'su2_geometry', None)
        if not geometry:
            raise ValueError('Load the matching SU2 mesh to identify wall vertices.')
        zones = geometry[1].zones
        if len(zones) != 1 or case.zone_scopes() or len(zones[0].points) != self.n:
            raise ValueError('Choose a matching single-zone mesh for wall fields.')
        if (case.get('SOLVER').value not in ('RANS','NAVIER_STOKES','INC_RANS','INC_NAVIER_STOKES')
                or case.get('MATH_PROBLEM').value != 'DIRECT' or case.get('MARKER_CHT_INTERFACE').value):
            raise ValueError('Choose a direct viscous fluid case with uncoupled walls.')
        names = wall_markers(case)
        patches = {m.name: m for m in zones[0].markers}
        if not names or not names <= patches.keys():
            raise ValueError('No matching viscous walls in this mesh and configuration.')
        nodes = set()
        for name in names:
            group = {i for face in patches[name].cells for i in face[1:]}
            if not group or nodes.intersection(group):
                raise ValueError('Empty or shared wall vertices prevent unambiguous wall sampling.')
            nodes.update(group)
        if min(nodes) < 0 or max(nodes) >= self.n:
            raise ValueError('Wall point IDs do not match the loaded volume.')
        return np.asarray(sorted(nodes), dtype=np.int64)

    @cached_property
    def reference(self):
        from .quantity_force import _run, _file
        # Never mix an unrelated active run's units, gas model or reference area
        # with the visible result. Only steady, matching serial volumes here.
        run = _run(self.window)
        solution = getattr(self.window, 'su2_solution', None)
        if self.stamp is not None or run.case.get('TIME_DOMAIN').value or not (
                isinstance(solution, tuple) and len(solution) == 2 and solution[0] in ('.vtu','.vtk')):
            raise ValueError('Use the matching steady SU2 run volume for derived fields.')
        path = _file(run.path, str(run.case.get('VOLUME_FILENAME').value) + solution[0])
        if path.read_bytes() != solution[1]:
            raise ValueError('The active solution differs from the verified SU2 run volume.')
        return run

    def field(self, key):
        if key not in NAMES:
            raise ValueError(UNAVAILABLE.get(key, f'Unknown collateral field {key}.'))
        name = NAMES[key]
        source = name
        ids = self.wall_ids if key.startswith('wall') else None
        if key == 'totalPressure':
            # CFlowOutput::SetAnalyzeSurface, compressible perfect-gas branch.
            case = self.reference.case
            if case.get('FLUID_MODEL').value not in ('STANDARD_AIR','IDEAL_GAS'):
                raise ValueError('Total pressure requires a verified ideal-gas model.')
            # CConfig.cpp sets Gamma to 1.4 for STANDARD_AIR.
            gamma = 1.4 if case.get('FLUID_MODEL').value == 'STANDARD_AIR' else float(case.get('GAMMA_VALUE').value)
            p, mach = self.array('Pressure'), self.array('Mach')
            if not math.isfinite(gamma) or gamma <= 1 or np.any(p <= 0) or np.any(mach < 0):
                raise ValueError('Check absolute pressure, Mach and the specific heat ratio.')
            values = p * (1 + .5*(gamma-1)*mach**2)**(gamma/(gamma-1))
            source = 'Pressure and Mach with the SU2 ideal-gas relation (Pa)'
        elif key == 'wallShearStress':
            # CFVMFlowSolverBase.inl: CSkinFriction = TauTangent * RefArea / AeroCoeffForceRef.
            from .quantity_force import _history
            run = self.reference
            area = float(run.case.get('REF_AREA').value)
            if not run.case.is_set('REF_AREA') or not math.isfinite(area) or area <= 0:
                raise ValueError('Use an explicit positive SU2 reference area for wall shear stress.')
            factor = _history(run)[0]['RefForce'][-1] / area
            values = self.array('Skin_Friction_Coefficient', vector=True)[ids] * factor
            source = 'Skin_Friction_Coefficient × RefForce / REF_AREA (Pa)'
        elif key == 'wallHeatFlux':
            case = self.window.su2_document.session.case
            if case.get('SOLVER').value.startswith('INC_') and not energy(case)[0]:
                raise ValueError('Use incompressible results with the energy equation enabled.')
            values = self.array(name)[ids]
            source = 'Heat_Flux with its original SU2 sign'
        elif key == 'vorticity':
            dim = self.grid.GetCell(0).GetCellDimension() if self.grid.GetNumberOfCells() else 0
            values = self.array(name, vector=(dim == 3))
            if dim == 3 and values.shape[1] != 3:
                raise ValueError('A 3D vorticity field requires all three components.')
        else:
            values = self.array(name)
            if ids is not None:
                values = values[ids]
            if key in ('machNumber','wallYPlus') and np.any(values < 0):
                raise ValueError(f'{name} contains negative values.')
        if not np.isfinite(values).all():
            raise ValueError(f'{name} contains non-finite samples.')
        values = values.view()
        values.setflags(write=False)
        if ids is not None:
            ids.setflags(write=False)
        return Field(name, ids, values, source)


def _frames(window, options):
    region = quantity_times.region(window, options)
    series = bool(quantity_times.seconds(window))
    for stamp, blocks in quantity_times.frames(window, options, overTime=series and options.get('timeMode') != 'latest'):
        yield _Frame(window, region, stamp, blocks)


def availability(window):
    """Preserve all inherited checks. Explain unavailable choices in their tooltips."""
    reasons = dict(UNAVAILABLE)
    try:
        with np.errstate(over='raise', invalid='raise', divide='raise'):
            for frame in _frames(window, {}):
                for key in NAMES:
                    if key not in reasons:
                        try:
                            frame.field(key)
                        except (ValueError, ArithmeticError, OSError) as exc:
                            reasons[key] = str(exc)
    except (ValueError, AttributeError, KeyError, TypeError) as exc:
        for key in NAMES:
            reasons.setdefault(key, str(exc))
    return reasons


def _keys(options):
    from su2flow_ui.services.results_api import _quantity as qc
    keys = qc.words(options.get('fields'))
    if not keys or len(keys) != len(set(keys)):
        raise ValueError('Select one or more distinct collateral fields.')
    return keys


def fields(window, options):
    """Return current-frame values by report token. A consumer must honor wall point IDs."""
    region = quantity_times.region(window, options)
    stamp, blocks = quantity_times.frames(window, {})[0]
    frame = _Frame(window, region, stamp, blocks)
    with np.errstate(over='raise', invalid='raise', divide='raise'):
        return {key: frame.field(key) for key in _keys(options)}


def compute(window, options, *, overTime=False):
    from su2flow_ui.services.results_api import _quantity as qc
    try:
        if overTime or qc.flag(options.get('overTime')) or options.get('displayUnit'):
            raise ValueError('Collateral fields use native values across the loaded frames without a time table.')
        keys = _keys(options)
        summary = {}
        stamps = []
        with np.errstate(over='raise', invalid='raise', divide='raise'):
            for frame in _frames(window, options):
                stamps.append(frame.stamp)
                for key in keys:
                    field = frame.field(key)
                    values = field.values
                    vector = values.ndim == 2
                    if vector:
                        values = np.linalg.norm(values, axis=1)
                    label = field.name + (' magnitude' if vector else '')
                    low, high = float(values.min()), float(values.max())
                    if key in summary:
                        previous, count, a, b, _ = summary[key]
                        if previous != label or count != len(values):
                            raise ValueError(f'Inconsistent field layout for {label}.')
                        low, high = min(a,low), max(b,high)
                    summary[key] = label, len(values), low, high, field.source
        labels = dict(qc.COLLATERAL_KEYS)
        rows, notes = [], []
        for key, (label, count, low, high, source) in summary.items():
            rows.append([labels[key], f'{label} · {count} points · min {low:.9g} · max {high:.9g}'])
            if source != NAMES[key]:
                notes.append(f'{labels[key]} · {source}')
        fields_label = 'field' if len(rows) == 1 else 'fields'
        frames_label = 'frame' if len(stamps) == 1 else 'frames'
        title = f'{len(rows)} {fields_label} · {len(stamps)} {frames_label}'
        notes.append('Read-only SU2 field ranges. Point counts are per frame. Wall values exclude interior padding.')
        return qc.QuantityResult('collateral', ['Field','Result'], ['', ''], rows,
                                 summary=title, lastValue=title, notes=notes,
                                 time=float(stamps[0]) if len(stamps) == 1 and stamps[0] is not None else None)
    except (ValueError, KeyError, ArithmeticError, OSError, TypeError, AttributeError) as exc:
        raise qc.QuantityRefusal(str(exc)) from exc
