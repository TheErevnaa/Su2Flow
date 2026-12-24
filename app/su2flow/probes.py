"""Offline point samples from mesh-aligned SU2 solutions."""
import math
import numpy as np
from core.result_data import spectrum
from .dg_results import PREFIX

DG_PRESSURE = PREFIX + 'Pressure'
PRESSURE_FIELDS = ('Pressure', DG_PRESSURE)


def _element_value(grid, point, field, element, previous):
    """Keep the same incident element on every frame of a DG trace."""
    from .dg_results import cell_corners
    array = grid.GetFieldData().GetArray(field)
    if not field.startswith(PREFIX) or array is None:
        raise ValueError(f'No {field} corner data. Select a saved DG element field.')
    cells = grid.GetCells()
    if (array.GetNumberOfComponents() != 1
            or array.GetNumberOfTuples() != cells.GetNumberOfConnectivityIds()):
        raise ValueError(f'Expected one scalar {field} sample per element corner.')
    if element >= grid.GetNumberOfCells():
        raise ValueError('Element ID is outside the current mesh.')
    ids = cell_corners(cells, element)
    identity = grid.GetCellType(element), tuple(sorted(ids))
    if previous is not None and identity != previous:
        raise ValueError('DG element connectivity changed between frames.')
    if ids.count(point) != 1:
        raise ValueError(f'Element {element} must contain mesh point {point} exactly once.')
    return array.GetTuple1(cells.GetOffset(element) + ids.index(point)), identity


def sample(frames,point,field,moving=False,element=None):
    if type(point) is not int or point<0:
        raise ValueError('Use a zero-based integer mesh point ID.')
    if not isinstance(field,str) or not field:
        raise ValueError('Choose a scalar field.')
    if element is not None and (type(element) is not int or element<0):
        raise ValueError('Use a zero-based integer element ID.')
    if element is not None and field == 'Pressure':
        field = DG_PRESSURE
    if field == DG_PRESSURE and element is None:
        raise ValueError('Choose an incident element for the DG pressure probe.')
    identity = None
    seconds=[]
    values=[]
    xyz=None
    trajectory=[]
    for t,grid in frames:
        if point>=grid.GetNumberOfPoints():
            raise ValueError('Point ID is outside the current mesh.')
        coords=grid.GetPoint(point)
        if not all(math.isfinite(x) for x in coords):
            raise ValueError(f'Non-finite probe coordinates at {t} s.')
        if moving:
            trajectory.append(list(coords))
        if not moving and xyz is not None and coords!=xyz:
            raise ValueError('Point coordinates changed between frames.')
        xyz=coords
        if element is not None:
            value,identity = _element_value(grid,point,field,element,identity)
        else:
            array=grid.GetPointData().GetArray(field)
            if array is None or array.GetNumberOfComponents()!=1:
                from .dg_results import names
                if field in names(grid):
                    raise ValueError('Choose an incident element for the DG probe.')
                raise ValueError(f'No scalar {field} at {t} s.')
            if array.GetNumberOfTuples()!=grid.GetNumberOfPoints():
                raise ValueError(f'Expected one scalar {field} per mesh point at {t} s.')
            value=array.GetTuple1(point)
        if not math.isfinite(value):
            raise ValueError(f'Non-finite sample at {t} s.')
        seconds.append(float(t))
        values.append(value)
    if not seconds:
        raise ValueError('Load an SU2 time series first.')
    result=dict(point=point,coordinates=list(xyz),field=field,seconds=seconds,values=values)
    if element is not None:
        result['element']=element
    if moving:
        result['trajectory']=trajectory
    return result

def positive(value):
    if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or value<=0:
        raise ValueError('Pressure conversion and reference must be finite and positive.')
    return float(value)

def pressure(trace,pa_per_unit,reference_pa=None):
    field = trace.get('field')
    if field not in PRESSURE_FIELDS:
        raise ValueError('Select Pressure or DG element Pressure for a pressure spectrum.')
    element = trace.get('element')
    if field == DG_PRESSURE and (type(element) is not int or element < 0):
        raise ValueError('DG pressure requires a zero-based incident element ID.')
    if field == 'Pressure' and element is not None:
        raise ValueError('Use DG element Pressure for element-specific spectra.')
    scale=positive(pa_per_unit)
    reference=None if reference_pa is None else positive(reference_pa)
    seconds = np.asarray(trace['seconds'], dtype=float)
    values = np.asarray(trace['values'], dtype=float)
    if seconds.ndim != 1 or values.ndim != 1:
        raise ValueError('Select one scalar pressure sample per time.')
    with np.errstate(over='ignore',invalid='ignore',divide='ignore'):
        hz,rms=spectrum(seconds,values*scale)
        rate = float(1.0 / (seconds[1] - seconds[0]))
    if not math.isfinite(rate) or rate<=0 or not np.isfinite(hz).all() or not np.isfinite(rms).all():
        raise ValueError('Pressure spectrum is outside the numeric range.')
    from .pressure_blocks import pressure_blocks
    result=dict(point=trace['point'],coordinates=trace['coordinates'],pa_per_unit=scale,
                pressure_blocks={field: pressure_blocks(values, scale)},
                reference_pa=reference,frequency_hz=hz.tolist(),rms_pa=rms.tolist(),
                total_rms_pa=math.hypot(*rms))
    if not math.isfinite(result['total_rms_pa']):
        raise ValueError('Pressure RMS is outside the numeric range.')
    result.update(field=field, samples=len(seconds), sample_rate_hz=rate)
    if element is not None:
        result['element']=element
    if 'zone' in trace:
        result['zone']=trace['zone']
    if 'trajectory' in trace:
        trajectory=np.asarray(trace['trajectory'],dtype=float)
        if trajectory.shape!=(len(seconds),3) or not np.isfinite(trajectory).all():
            raise ValueError('Expected one finite XYZ probe position per pressure sample.')
        result.update(trajectory=trajectory.tolist(),seconds=seconds.tolist())
    if reference is not None:
        result['db']=[20*(math.log10(v)-math.log10(reference)) if v>0 else None for v in rms]
    return result

def nearest(grid,coordinates):
    from vtkmodules.vtkCommonDataModel import vtkStaticPointLocator
    if not isinstance(coordinates,(list,tuple)) or len(coordinates)!=3 or not all(
            type(x) in (float,int) and math.isfinite(x) for x in coordinates):
        raise ValueError('Enter finite X, Y and Z in mesh coordinates.')
    locator=vtkStaticPointLocator()
    locator.SetDataSet(grid)
    locator.BuildLocator()
    index=locator.FindClosestPoint(coordinates)
    if index<0:
        raise ValueError('No mesh point found.')
    actual=grid.GetPoint(index)
    return dict(point=index,coordinates=list(actual),distance=math.dist(actual,coordinates))
