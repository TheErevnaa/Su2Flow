"""The one scale between the .su2 mesh and the results of a case in US units.

With SYSTEM_MEASUREMENTS= US, SU2_CFD divides every mesh coordinate by 12 when it reads the
mesh (CPhysicalGeometry.cpp 98-114). The mesh file is in inches and everything SU2_CFD
writes is in feet. SU2_DEF, SU2_DOT and SU2_GEO do not divide, so their files stay in inches.
The length settings that CConfig.cpp 5354-5392 divides too are listed in transform_review.INCHES.
"""
import copy
import weakref

import numpy as np

INCHES = 12.
US_FILE = ('The coordinates in this file are those of the mesh divided by 12. The solver writes them like this with '
           'Unit System US. Choose US in the configuration, or load results of this case.')

_feet = {}      # address of a grid -> (reference to it, modification times, grid in feet). VTK objects have no hash.


def us(case, scope='master'):
    return case is not None and case.get('SYSTEM_MEASUREMENTS', scope).value == 'US'


def zone_scope(case, zone):
    """The configuration of a mesh zone. SU2 pairs both by their order."""
    scopes = case.zone_scopes()
    return scopes[zone.zone_id] if zone.zone_id < len(scopes) else 'master'


def zone_us(case, zone):
    return case is not None and us(case, zone_scope(case, zone))


def feet(grid):
    """The same cells on the coordinates SU2_CFD computes with, divided as it divides them."""
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    from vtkmodules.vtkCommonCore import vtkPoints
    stamp = grid.GetMTime(), grid.GetPoints().GetMTime()
    key = grid.GetAddressAsString('')
    held = _feet.get(key)
    if held is None or held[0]() is not grid or held[1] != stamp:
        points = vtkPoints()
        points.SetData(numpy_to_vtk(vtk_to_numpy(grid.GetPoints().GetData()).astype(float)/INCHES, deep=True))
        out = grid.NewInstance()
        out.ShallowCopy(grid)
        out.SetPoints(points)
        held = _feet[key] = weakref.ref(grid, lambda _: _feet.pop(key, None)), stamp, out
    return held[2]


def zone_feet(zone):
    if zone is None:
        return None
    from core.mesh_arrays import PointTable
    table = getattr(zone.points, 'array', None)
    out = copy.copy(zone)
    values = np.asarray(zone.points if table is None else table, dtype=float)/INCHES
    out.points = PointTable(values) if values.ndim == 2 and values.shape[1] == 3 else values
    return out


def computed(zone, case, scope=None):
    """``zone`` with the coordinates SU2_CFD computes with: feet for a US case, else as in the file."""
    if case is None:
        return zone
    return zone_feet(zone) if us(case, zone_scope(case, zone) if scope is None else scope) else zone


def _size(data):
    x0, x1, y0, y1, z0, z1 = data.GetBounds()
    return max(x1-x0, y1-y0, z1-z0)


def in_feet(mesh, data):
    """Whether ``data`` lies on the mesh in feet. Deformation and rotation never change the size that much."""
    return _size(data)*INCHES**.5 < _size(mesh)


def matching(mesh, data):
    """The mesh in the unit of ``data``."""
    return feet(mesh) if in_feet(mesh, data) else mesh


def read(grid, zone, reader, *, us=None, moving=False):
    """``reader(grid, zone)`` on the mesh in inches or in feet, whichever the file holds.

    us: True or False for the unit of the case, None when it does not matter. A file in feet
    beside a case in SI units is refused with the reason, as its values would get wrong units.
    """
    if moving:      # nothing compares the coordinates of a moving mesh, so their size decides
        data = reader(grid, zone)
        if not in_feet(grid, data):
            return data
        if us is False:
            raise ValueError(US_FILE)
        return reader(feet(grid), zone_feet(zone))
    first, second = (False, True) if not us else (True, False)

    def attempt(scaled):
        return reader(feet(grid), zone_feet(zone)) if scaled else reader(grid, zone)

    try:
        return attempt(first)
    except ValueError as exc:
        try:
            data = attempt(second)
        except (ValueError, RuntimeError):
            raise exc from None
    if us is False:
        raise ValueError(US_FILE)
    return data


def shown_in_feet(window, region=None):
    """Whether the result on the canvas is in feet. The mesh alone is in the unit of its file."""
    blocks = getattr(window, 'su2_blocks', None)
    geometry = getattr(window, 'su2_geometry', None)
    if not blocks or not geometry or getattr(window, 'su2_solution', None) is None:
        return False
    names = list(blocks)
    index = names.index(region) if region in names else 0
    size = _size(blocks[names[index]]['internalMesh'].dataSet)
    return size*INCHES**.5 < _zone_size(geometry[1].zones[index])


def _zone_size(zone):
    held = zone.__dict__.get('_su2_size')
    if held is None or held[0] is not zone.points:
        table = getattr(zone.points, 'array', None)
        size = float(np.ptp(np.asarray(zone.points, dtype=float) if table is None else table, axis=0).max())
        held = zone.__dict__['_su2_size'] = zone.points, size
    return held[1]


def unit(window, case, region=None):
    """in, ft or m: the unit of the coordinates on the canvas."""
    if shown_in_feet(window, region):
        return 'ft'
    return 'in' if us(case) else 'm'


def show_unit(window):
    """Renew the unit in the status row below the canvas."""
    from su2flow_ui.view.mesh_strip import MeshStrip
    for strip in window.findChildren(MeshStrip):
        strip.showUnits(window)
