"""Build per-frame sampled report geometry directly from an SU2 internal mesh."""
from uuid import UUID
from urllib.parse import quote

import numpy as np
from vtkmodules.util.numpy_support import vtk_to_numpy, numpy_to_vtk
from vtkmodules.vtkCommonDataModel import vtkPlane, vtkStaticCellLocator
from vtkmodules.vtkFiltersCore import vtkClipPolyData, vtkContourFilter, vtkCutter, vtkResampleWithDataSet, vtkTriangleFilter
from vtkmodules.vtkFiltersSources import vtkSphereSource

from .quantity_point import resolve_field
from . import run_units

_NON_VOLUME = ('Heat_Flux','Skin_Friction','Y_Plus','Surface_Sensitivity','PointID','vtk',
               '_su2flow_','Mean_Skin_Friction','Mean_Heat_Flux','Mean_Y_Plus')


def _types():
    from su2flow_ui.base.scaffold.iso_surface import IsoSurface
    from su2flow_ui.base.scaffold.plane_scaffold import PlaneScaffold
    from su2flow_ui.base.scaffold.sphere_scaffold import SphereScaffold
    return PlaneScaffold, IsoSurface, SphereScaffold


def _iso(record, grid):
    from su2flow_ui.base import field
    from su2flow_ui.base.constants import FieldType
    from .surface_fields import PointField
    names = {field.TEMPERATURE:'Temperature', field.PRESSURE:'Pressure', field.VELOCITY:'Velocity',
             field.DENSITY:'Density', field.MACH_NUMBER:'Mach', field.TURBULENT_KINETIC_ENERGY:'Turb_Kin_Energy'}
    if isinstance(record.field, PointField):
        name = record.field.name
        if not name or name.startswith(_NON_VOLUME):
            raise ValueError('Choose a volume point field with valid interior samples.')
        vector = record.field.type == FieldType.VECTOR
    elif record.field in names:
        name = names[record.field]
        vector = record.field == field.VELOCITY
    else:
        raise ValueError('This isosurface has no verified SU2 point field.')
    starts = [float(v) for v in record.isoValues.split()]
    repeat = int(record.surfacePerValue)
    spacing = float(record.spacing)
    if (not starts or repeat < 1 or repeat != record.surfacePerValue
            or not np.isfinite(starts).all() or not np.isfinite(spacing) or spacing <= 0):
        raise ValueError('Choose finite isovalues, a positive count and positive spacing.')
    # Avoid expanding corrupt saved records into an unbounded number of VTK cuts.
    if len(starts) * repeat > 1024:
        raise ValueError('A report supports up to 1024 expanded isovalues. Split the saved surface.')
    levels = sorted(v + i * spacing for v in starts for i in range(repeat))
    if not np.isfinite(levels).all():
        raise ValueError('Expanded isovalues must be finite.')
    for a, b in zip(levels, levels[1:]):
        if b - a <= 4 * np.finfo(float).eps * max(abs(a),abs(b)):
            raise ValueError(f'Repeated or indistinguishable isovalue {b}. Choose distinct levels.')
    component = record.fieldComponent.name if vector else ''
    array, part, _ = resolve_field(grid, f'SU2:{quote(name, safe="")}:{component}')
    return array, part, levels


def choices(grid):
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    plane, iso, sphere = _types()
    items = []
    for ident, obj in ScaffoldsDB().getScaffolds().items():
        if not isinstance(obj, (plane, iso, sphere)) or obj.uuid != ident:
            continue
        if isinstance(obj, sphere) and (not grid.GetNumberOfCells() or grid.GetCell(0).GetCellDimension() != 3):
            continue
        if isinstance(obj, iso):
            try:
                _iso(obj, grid)
            except (ValueError, AttributeError, TypeError, OverflowError):
                continue
        items.append(('scaffold:'+str(ident), obj.name))
    return items


def resolve(qc, token):
    ident = UUID(token.removeprefix('scaffold:'))
    record = qc._scaffold(str(ident))
    if not isinstance(record, _types()) or record.uuid != ident:
        raise ValueError('Select an existing saved plane, sphere or isosurface.')
    return record


def _xyz(record, name):
    xyz = np.array([float(getattr(record, name + axis)) for axis in 'XYZ'])
    if not np.isfinite(xyz).all():
        raise ValueError('Expected finite scaffold coordinates.')
    return xyz


def _plane(record, source, dim):
    normal = _xyz(record, 'normal')
    length = np.linalg.norm(normal)
    if not length or (dim == 2 and normal[2] != 0):
        raise ValueError('Use a nonzero cutting normal in the plane of the mesh for a 2D case.')
    normal /= length
    plane = vtkPlane()
    plane.SetOrigin(*_xyz(record, 'origin'))
    plane.SetNormal(*normal)
    cutter = vtkCutter()
    cutter.SetCutFunction(plane)
    cutter.SetInputData(source)
    cutter.Update()
    poly = cutter.GetOutput()
    if record.bounded:
        lo, hi = _xyz(record, 'boundsMin'), _xyz(record, 'boundsMax')
        if np.any(hi < lo):
            raise ValueError('Check the saved plane bounds.')
        for dim_index, axis in enumerate(np.eye(3)):
            for limit, sign in ((lo[dim_index],1),(hi[dim_index],-1)):
                if not poly.GetNumberOfPoints():
                    raise ValueError('No intersection with the bounded plane.')
                coords = vtk_to_numpy(poly.GetPoints().GetData())[:,dim_index]
                if np.all((coords - limit)*sign >= 0):
                    continue
                half = vtkPlane()
                half.SetOrigin(*(axis*limit))
                half.SetNormal(*(axis*sign))
                clip = vtkClipPolyData()
                clip.SetClipFunction(half)
                clip.SetInputData(poly)
                clip.Update()
                poly = clip.GetOutput()
        # VTK 9.7 can preserve clipped quads. Split them before integrating
        # nodal samples, retaining the interpolated fields and line segments.
        triangles = vtkTriangleFilter()
        triangles.SetInputData(poly)
        triangles.Update()
        poly = triangles.GetOutput()
    return poly, normal


def _sphere(record, source):
    radius = float(record.radius)
    theta, phi = int(record.longitudeSamples), int(record.latitudeSamples)
    if not np.isfinite(radius) or radius <= 0 or min(theta,phi) < 3 or theta*phi > 2_000_000:
        raise ValueError('Check sphere radius and resolution (3 or more per axis, up to two million samples).')
    sphere = vtkSphereSource()
    sphere.SetCenter(*_xyz(record, 'center'))
    sphere.SetRadius(radius)
    sphere.SetThetaResolution(theta)
    sphere.SetPhiResolution(phi)
    from vtkmodules.vtkCommonExecutionModel import vtkAlgorithm
    sphere.SetOutputPointsPrecision(vtkAlgorithm.DOUBLE_PRECISION)
    probe = vtkResampleWithDataSet()
    from .vtk_compat import set_locator
    set_locator(probe, vtkStaticCellLocator())
    probe.SetSourceData(source)
    probe.SetInputConnection(sphere.GetOutputPort())
    probe.ComputeToleranceOff()
    probe.SetTolerance(source.GetLength()*1e-10)
    probe.Update()
    poly = probe.GetOutput()
    mask = poly.GetPointData().GetArray('vtkValidPointMask')
    if mask is None or not np.all(vtk_to_numpy(mask)):
        raise ValueError('Sphere samples outside the selected volume cannot be interpolated.')
    return poly


def _contour_source(record, source, grid, oriented):
    array, part, levels = _iso(record, grid)
    values = vtk_to_numpy(array).astype(float)
    if part == 'MAGNITUDE':
        values = np.linalg.norm(values, axis=1)
    elif part is not None:
        values = values[:, part]
    if not np.isfinite(values).all() or np.ptp(values) == 0:
        raise ValueError('Choose a finite, varying isosurface field.')
    scalar = numpy_to_vtk(np.ascontiguousarray(values), deep=True)
    scalar.SetName('_su2flow_contour')
    source.GetPointData().SetScalars(scalar)
    if oriented:
        parents = numpy_to_vtk(np.arange(grid.GetNumberOfCells(),dtype=np.int64),deep=True)
        parents.SetName('_su2flow_parent')
        source.GetCellData().AddArray(parents)
    contour = vtkContourFilter()
    contour.SetInputData(source)
    contour.ComputeNormalsOff()
    contour.GenerateTrianglesOn()
    component = '' if part is None else ' magnitude' if part == 'MAGNITUDE' else ' ' + 'XYZ'[part]
    return contour, levels, values, array.GetName()+component


def _contour(record, source, grid, orientation, *, details=None, prepared=None, level=None):
    contour, levels, values, label = prepared or _contour_source(record, source, grid, orientation is not None)
    if level is None:
        level, = levels
    if orientation is not None:
        orientation['delta'] = values-level
    contour.SetValue(0, level)
    contour.Update()
    cut = contour.GetOutput()
    if details is not None:
        from vtkmodules.vtkCommonCore import vtkVersion
        details.append(f'{label} = {level} in native SU2 units. '
                       f'VTK {vtkVersion.GetVTKVersion()} generated')
        if cut.GetNumberOfPolys():
            details.append(f'{cut.GetNumberOfPolys()} triangles. Different VTK triangulations can change integrals.')
        else:
            details.append(f'{cut.GetNumberOfLines()} line segments.')
    return cut


def _iso_geometry(record, source, grid, orientation, dim, axis, details):
    """Keep each contour's parent cells and signed normals local to that level."""
    from vtkmodules.vtkFiltersCore import vtkAppendPolyData

    prepared = _contour_source(record, source, grid, orientation is not None)
    levels = prepared[1]
    multiple = len(levels) > 1
    if multiple:
        append = vtkAppendPolyData()
        details.append(f'{len(levels)} levels combined before reduction.')
    ids, weights, normals = [], [], []
    offset = 0
    closed = True
    for level in levels:
        try:
            cut = _contour(record, source, grid, orientation, details=details,
                           prepared=prepared, level=level)
            result = _weights(cut, dim, axis, orientation)
        except ValueError as exc:
            raise ValueError(f'Isovalue {level} · {exc}') from exc
        if orientation is not None:
            normals.append(result[2])
            closed = closed and result[3]
        if not multiple:
            return cut, result[0], result[1], normals[0] if normals else None, closed
        # vtkContourFilter reuses its output object on the next Update.
        piece = cut.NewInstance()
        piece.ShallowCopy(cut)
        append.AddInputData(piece)
        ids.append(result[0]+offset)
        weights.append(result[1])
        offset += piece.GetNumberOfPoints()
    append.Update()
    combined = append.GetOutput()
    if combined.GetNumberOfPoints() != offset:
        raise ValueError('Unable to preserve separate contour vertices.')
    return (combined, np.concatenate(ids), np.concatenate(weights),
            np.concatenate(normals) if normals else None, closed)


def _weights(poly, dim, axis, orientation=None):
    cells = poly.GetLines() if dim == 2 else poly.GetPolys()
    if not cells.GetNumberOfCells() or cells.GetNumberOfCells() != poly.GetNumberOfCells():
        raise ValueError('No unambiguous sampled intersection in the selected zone.')
    width = 2 if dim == 2 else 3
    if not np.all(np.diff(vtk_to_numpy(cells.GetOffsetsArray())) == width):
        raise ValueError('Expected sampled line segments or triangles.')
    ids = vtk_to_numpy(cells.GetConnectivityArray()).reshape(-1,width)
    xyz = vtk_to_numpy(poly.GetPoints().GetData()).astype(float)
    p = xyz[ids]
    if dim == 2:
        length = np.linalg.norm(p[:,1] - p[:,0], axis=1)
        if axis:
            radius = p[:,:,1]
            if np.any(radius < 0):
                raise ValueError('A revolved sample needs nonnegative radius.')
            weights = np.pi * length[:,None] * (2*radius + radius[:,::-1]) / 3
        else:
            weights = np.repeat((length/2)[:,None], 2, axis=1)
    else:
        area = np.linalg.norm(np.cross(p[:,1]-p[:,0], p[:,2]-p[:,0]), axis=1)/2
        weights = np.repeat((area/3)[:,None], 3, axis=1)
    if not np.isfinite(weights).all() or not weights.sum() > 0:
        raise ValueError('The sampled cut has no positive measure.')
    if orientation is not None:
        from .quantity_normals import orient
        normals, closed = orient(poly,ids,p,**orientation)
        return ids.ravel(), weights.ravel(), normals, closed
    summed = np.bincount(ids.ravel(), weights.ravel(), minlength=len(xyz))
    vertices = np.flatnonzero(summed > 0)
    return vertices, summed[vertices]


def flow_arrays(grid, mass):
    """Choose one explicit physical basis shared by the form and computation."""
    attrs = grid.GetPointData()
    dim = grid.GetCell(0).GetCellDimension() if grid.GetNumberOfCells() else 3
    primary, fallback = ('Momentum', 'Velocity') if mass else ('Velocity', 'Momentum')
    names = (primary,) if attrs.HasArray(primary) else (fallback, 'Density')
    for name in names:
        array = attrs.GetArray(name)
        components = (1,) if name == 'Density' else (dim, 3)
        if (array is None or array.GetNumberOfComponents() not in components
                or array.GetNumberOfTuples() != grid.GetNumberOfPoints()):
            raise ValueError(f'Sampled {"mass" if mass else "volume"} flow requires a complete {primary} '
                             f'point vector or {fallback} and positive Density.')
    return names


def sample(window, grid, record, token, op, region=None):
    from .quantity_flux import MarkerGeometry
    from .quantity_surface import FLOW, WEIGHTED
    plane, iso, sphere = _types()
    if not grid.GetNumberOfCells():
        raise ValueError('Load an internal mesh with point results.')
    for attrs in (grid.GetPointData(), grid.GetCellData()):
        ghost = attrs.GetArray('vtkGhostType')
        if ghost is not None and vtk_to_numpy(ghost).any():
            raise ValueError('Merge hidden or duplicate ghost elements before sampling an SU2 cut.')
    dim = grid.GetCell(0).GetCellDimension()
    if dim not in (2,3) or (dim != 3 and isinstance(record, sphere)):
        raise ValueError('Use a 2D or 3D mesh, or a 3D mesh for a sphere.')
    axis = run_units.axisymmetric(window, region)
    if axis and dim != 2:
        raise ValueError('Expected 2D axisymmetric coordinates.')
    flux = op in FLOW or op in WEIGHTED
    oriented = (op == 'areaNormalAverage' or flux) and not isinstance(record, plane)
    orientation = dict(grid=grid) if oriented else None
    names = flow_arrays(grid, op != 'volumeFlowRate') if flux else ()
    if op in FLOW:
        source_token = f'SU2:{names[0]}:MAGNITUDE'
    elif op == 'areaNormalAverage' and isinstance(token,str):
        source_token = token+'MAGNITUDE' if token.startswith('SU2:') else f'SU2:{quote(token,safe="")}:MAGNITUDE'
    else:
        source_token = token
    array, _, _ = resolve_field(grid, source_token)
    name = array.GetName()
    if name.startswith(_NON_VOLUME):
        raise ValueError('Choose a volume point field with valid interior samples.')
    source = grid.NewInstance()
    source.CopyStructure(grid)
    for key in dict.fromkeys((name, *names)):
        values = numpy_to_vtk(vtk_to_numpy(grid.GetPointData().GetArray(key)).astype(float), deep=True)
        values.SetName(key)
        source.GetPointData().AddArray(values)
    normal = None
    if isinstance(record, plane):
        cut, normal = _plane(record, source, dim)
    elif isinstance(record, sphere):
        cut = _sphere(record, source)
        if oriented:
            orientation['center'] = _xyz(record, 'center')
    else:
        details = []
        cut, ids, weights, normals, closed = _iso_geometry(
            record, source, grid, orientation, dim, axis, details)
    if not isinstance(record, iso):
        if oriented:
            ids, weights, normals, closed = _weights(cut, dim, axis, orientation)
        else:
            ids, weights = _weights(cut, dim, axis)
            normals = None if normal is None else np.tile(normal,(len(ids),1))
    volume = mass = None
    units = 'axisymmetric area' if axis else 'length per unit depth' if dim == 2 else 'area'
    count = cut.GetNumberOfPoints() if oriented else len(ids)
    note = f'{record.name} · {count} interpolated vertices, {units} {weights.sum():.9g} in mesh units.'
    if oriented:
        if isinstance(record, sphere):
            note += ' Positive projection points outward on the closed sphere facets.'
        else:
            note += (' Closed contour.' if closed else ' Open contour.') + ' Positive projection points toward increasing contour values.'
    if normal is not None:
        note += ' Positive projection follows the saved plane normal.'
    if flux:
        attrs = cut.GetPointData()
        vector = vtk_to_numpy(attrs.GetArray(names[0]))[ids]
        signed = np.einsum('ij,ij->i', vector[:, :dim], normals[:, :dim]) * weights
        basis = names[0]
        if len(names) == 2:
            density = vtk_to_numpy(attrs.GetArray('Density'))[ids]
            if not np.isfinite(density).all() or np.any(density <= 0):
                raise ValueError('Sampled flow conversion requires finite positive Density.')
            if op == 'volumeFlowRate':
                signed /= density
                basis += ' / Density'
            else:
                signed *= density
                basis += ' × Density'
        if op == 'volumeFlowRate':
            volume = signed
        else:
            mass = signed
        note += f' Sampled flux uses {basis} at cut vertices with line or triangle weights.'
        if op in ('weightedAreaAverage', 'weightedAreaIntegrate'):
            note += ' The area operation applies an additional vertex measure to the mass-flow weight.'
    if isinstance(record, iso):
        note += ' ' + ' '.join(details)
    if isinstance(record, sphere):
        note += ' Uses the saved sphere tessellation.'
    return cut, MarkerGeometry(ids, weights, normals, mass, volume, note)
