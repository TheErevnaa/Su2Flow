"""Sample SU2 volumes at the original disk, parallelogram and sphere points."""
from functools import wraps

from vtkmodules.vtkCommonDataModel import vtkStaticCellLocator
from vtkmodules.vtkCommonExecutionModel import vtkAlgorithm
from vtkmodules.vtkFiltersCore import vtkPointDataToCellData, vtkResampleWithDataSet
from vtkmodules.vtkFiltersSources import vtkDiskSource, vtkPlaneSource, vtkSphereSource

from .desktop_volume import volume_block
from .vtk_compat import set_locator


def _xyz(record, prefix):
    return tuple(float(getattr(record, prefix + axis)) for axis in 'XYZ')


def _disk(record):
    shape = vtkDiskSource()
    shape.SetCenter(*_xyz(record, 'center'))
    shape.SetNormal(*_xyz(record, 'normal'))
    shape.SetOuterRadius(float(record.outerRadius))
    shape.SetInnerRadius(float(record.innerRadius))
    shape.SetRadialResolution(record.radialSamples)
    shape.SetCircumferentialResolution(record.circumferentialSamples)
    return shape


def _parallelogram(record):
    shape = vtkPlaneSource()
    shape.SetOrigin(*_xyz(record, 'origin'))
    shape.SetPoint1(*_xyz(record, 'point1'))
    shape.SetPoint2(*_xyz(record, 'point2'))
    shape.SetXResolution(record.point1Samples)
    shape.SetYResolution(record.point2Samples)
    return shape


def _sphere(record):
    shape = vtkSphereSource()
    shape.SetCenter(*_xyz(record, 'center'))
    shape.SetRadius(float(record.radius))
    shape.SetThetaResolution(record.longitudeSamples)
    shape.SetPhiResolution(record.latitudeSamples)
    return shape


def _pipeline(mesh, shape):
    # Match SU2 sphere reports. A fixed unit tolerance can extrapolate from
    # neighbouring cells, and float coordinates can push wall points outside.
    shape.SetOutputPointsPrecision(vtkAlgorithm.DOUBLE_PRECISION)
    probe = vtkResampleWithDataSet()
    set_locator(probe, vtkStaticCellLocator())
    probe.ComputeToleranceOff()
    probe.SetTolerance(mesh.GetLength() * 1e-10)
    probe.PassPartialArraysOn()
    probe.SetSourceData(mesh)
    probe.SetInputConnection(shape.GetOutputPort())
    cells = vtkPointDataToCellData()
    cells.PassPointDataOn()
    cells.ProcessAllArraysOn()
    cells.SetInputConnection(probe.GetOutputPort())
    return cells


def _install(cls, make_shape):
    from su2flow_ui.app import app
    from su2flow_core.mesh_blocks import collectInternalMesh
    from su2flow_core.vtk_threads import vtk_run_in_thread
    import su2_results

    original = cls.getDataSet
    if getattr(original, 'su2_sampling', False):
        return

    @wraps(original)
    async def sample(self, mBlock):
        if not su2_results.active(app.window):
            return await original(self, mBlock)
        mesh = await collectInternalMesh(volume_block(app.window, mBlock))
        cells = _pipeline(mesh, make_shape(self))
        await vtk_run_in_thread(cells.Update)
        return cells.GetPolyDataOutput()

    sample.su2_sampling = True
    cls.getDataSet = sample


def install():
    from su2flow_ui.base.scaffold.disk_scaffold import DiskScaffold
    from su2flow_ui.base.scaffold.parallelogram import Parallelogram
    from su2flow_ui.base.scaffold.sphere_scaffold import SphereScaffold

    _install(DiskScaffold, _disk)
    _install(Parallelogram, _parallelogram)
    _install(SphereScaffold, _sphere)
