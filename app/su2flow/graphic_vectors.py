"""Bind original Results velocity glyphs, steady and time-dependent traces to SU2 point data."""

from functools import wraps

MISSING = (
    "No velocity in the loaded result. It needs a velocity field, or momentum and density. "
    "In the volume output fields, add the primitive fields (velocity) or the solution fields "
    "(momentum and density), and run again."
)
MADE_LABEL = "Velocity (from momentum and density)"


def _packed(point, name):
    """The array ``name``, or its X, Y and Z columns side by side. None without it."""
    from vtkmodules.util.numpy_support import vtk_to_numpy
    import numpy as np

    array = point.GetArray(name)
    if array is not None:
        return vtk_to_numpy(array) if array.GetNumberOfComponents() > 1 else None
    columns = [point.GetArray(f"{name}_{axis}") for axis in "xyz"]
    if columns[0] is None or columns[1] is None:
        return None
    return np.column_stack([vtk_to_numpy(c) for c in columns if c is not None])


def has_velocity(names):
    """Whether these array names hold a velocity, or what it is made from."""
    return "Velocity" in names or "Velocity_x" in names or (
        "Density" in names and ("Momentum" in names or "Momentum_x" in names))


def velocity_of(data):
    """Velocity at every point: the file's own, else momentum / density.

    A point without a density above zero has no value (NaN). None when the file has neither."""
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy

    point = data.GetPointData()
    found = _packed(point, "Velocity")
    if found is not None:
        return found
    momentum, density = _packed(point, "Momentum"), point.GetArray("Density")
    if (point.HasArray("Velocity_x") or momentum is None or density is None
            or density.GetNumberOfComponents() != 1 or len(momentum) != density.GetNumberOfTuples()):
        return None
    density = vtk_to_numpy(density).astype(float)
    values = np.full(momentum.shape, np.nan)
    np.divide(momentum, density[:, None], out=values, where=(density > 0)[:, None])
    return values


def prepared(data, dimension):
    """Keep original arrays, source blocks and time cache untouched."""
    from vtkmodules.util.numpy_support import numpy_to_vtk
    from .quantity_streamline import _velocity

    if data is None or not data.GetNumberOfPoints():
        return data
    point = data.GetPointData()
    names = {point.GetArrayName(i) for i in range(point.GetNumberOfArrays())}
    if not ("U" in names or has_velocity(names) or data.GetCellData().HasArray("U")):
        return data
    output = data.NewInstance()
    output.ShallowCopy(data)
    # An unrelated U column must not pose as a velocity field.
    output.GetPointData().RemoveArray("U")
    output.GetCellData().RemoveArray("U")
    try:
        values = _velocity(data, dimension)
    except ValueError:
        values = _finite_velocity(data, dimension)
        if values is None:
            return output
    alias = numpy_to_vtk(values, deep=True)
    alias.SetName("U")
    output.GetPointData().AddArray(alias)
    return output


def _finite_velocity(data, dimension):
    """The velocity of a result with points that hold no finite value: 0 there, so that a line or an arrow ends.

    The view tells how many there are. None when the velocity cannot be drawn for another reason."""
    import numpy as np
    from vtkmodules.util.numpy_support import numpy_to_vtk
    from .quantity_streamline import _velocity

    found = velocity_of(data)
    if found is None or len(found) != data.GetNumberOfPoints():
        return None
    sound = np.isfinite(found).all(axis=1)
    if sound.all() or not sound.any():
        return None
    array = numpy_to_vtk(np.where(sound[:, None], found, 0.0), deep=True)
    array.SetName("Velocity")
    trial = data.NewInstance()
    trial.ShallowCopy(data)
    trial.GetPointData().AddArray(array)
    try:
        return _velocity(trial, dimension)
    except ValueError:
        return None


def pressure_problem(case):
    get = lambda key: case.get(key).value
    solver = get("SOLVER")
    if solver not in ("EULER", "NAVIER_STOKES", "RANS", "INC_EULER", "INC_NAVIER_STOKES", "INC_RANS") or get("MATH_PROBLEM") != "DIRECT":
        return "Select a direct flow case for a pressure contour."
    key = "INC_NONDIM" if solver.startswith("INC_") else "REF_DIMENSIONALIZATION"
    if get("SYSTEM_MEASUREMENTS") != "SI" or get(key) != "DIMENSIONAL":
        return f"Pressure contours require SI and {key}=DIMENSIONAL."
    return ""


def pressure_alias(data):
    from vtkmodules.util.numpy_support import vtk_to_numpy
    import numpy as np

    if data is None or not data.GetNumberOfPoints():
        return data
    points = data.GetPointData()
    source = points.GetArray("Pressure")
    if source is None:
        return data
    if source.GetNumberOfComponents() != 1 or source.GetNumberOfTuples() != data.GetNumberOfPoints():
        raise ValueError("Expected one pressure per point.")
    values = vtk_to_numpy(source)
    if not np.isfinite(values).any():
        raise ValueError("The Pressure array contains no finite value.")
    if points.HasArray("p"):
        if not np.array_equal(values, vtk_to_numpy(points.GetArray("p")), equal_nan=True):
            raise ValueError("Conflicting Pressure and p arrays.")
        return data
    if data.GetCellData().HasArray("p"):
        raise ValueError("Ambiguous cell p and point Pressure arrays.")
    output = data.NewInstance()
    output.ShallowCopy(data)
    alias = source.NewInstance()
    alias.DeepCopy(source)
    alias.SetName("p")
    output.GetPointData().AddArray(alias)
    return output


def cell_means(dataset, names):
    """Make only the named point-derived display fields available in cell mode."""
    if dataset is None or not dataset.GetNumberOfCells():
        return dataset
    from vtkmodules.vtkFiltersCore import vtkPointDataToCellData

    fields = [n for n in names if dataset.GetPointData().HasArray(n)
              and not dataset.GetCellData().HasArray(n)]
    if not fields:
        return dataset
    convert = vtkPointDataToCellData()
    convert.SetInputData(dataset)
    convert.ProcessAllArraysOff()
    for name in fields:
        convert.AddPointDataArray(name)
    convert.Update()
    output = dataset.NewInstance()
    output.ShallowCopy(dataset)
    for name in fields:
        array = convert.GetOutput().GetCellData().GetArray(name)
        if array is None or array.GetNumberOfTuples() != dataset.GetNumberOfCells():
            raise ValueError(f"Cannot derive cell values for {name}.")
        output.GetCellData().AddArray(array)
    return output


def point_arrays(source):
    """Point array names of a grid, or of the volume a 1.1.7 graphic only refers to.

    A VolumeRef refuses VTK calls, even through hasattr. Its names came with it,
    whether this process or the data server holds the cells."""
    from su2flow_ui.volume_ops.ref import VolumeRef
    if source is None:
        return set()
    if isinstance(source, VolumeRef):
        return set(source.meta.pointFields)
    data = source.GetPointData()
    return {data.GetArrayName(i) for i in range(data.GetNumberOfArrays())}


def pressure_missing(source):
    """Why the prepared volume has no ``p``. "" when it has one or SU2 wrote no pressure."""
    names = point_arrays(source)
    if "p" in names or "Pressure" not in names:
        return ""
    return "Pressure needs one value per point, not all of them infinite or invalid, and must agree with any p array in the same file."


def unsteady_problem(case):
    """Time integration consumes mesh lengths per second, not arbitrary scaled vectors."""
    from .motion_inputs import moves
    get = lambda key: case.get(key).value
    solver = get("SOLVER")
    if solver not in ("EULER", "NAVIER_STOKES", "RANS", "INC_EULER", "INC_NAVIER_STOKES", "INC_RANS"):
        return "Choose a direct flow case for time integration."
    key = "INC_NONDIM" if solver.startswith("INC_") else "REF_DIMENSIONALIZATION"
    if get("SYSTEM_MEASUREMENTS") != "SI" or get(key) != "DIMENSIONAL":
        return f"Time integration requires an SI mesh in metres and velocity in m/s ({key}=DIMENSIONAL)."
    if get("GRID_MOVEMENT") != "NONE" or get("DEFORM_MESH") or moves(case) or get("MATH_PROBLEM") != "DIRECT":
        return "Time integration requires a direct flow solution on a fixed mesh."
    return ""


def _run_case(window, region=None):
    """Settings of the run that wrote the result. Imported results use the open case."""
    from .run_units import Unknown, run_of
    try:
        return run_of(window, region).case
    except Unknown:
        return window.su2_document.session.case


def flight_legend(window, timed):
    """(factor, title) of the time-of-flight legend."""
    from .desktop_volume import dimension
    from .run_units import Unknown, flight_time, run_of
    title = "Time of flight"
    if timed:
        # The time steps are seconds in every SU2 mode. unsteady_problem refuses a scaled velocity.
        try:
            return 1.0, title + ("" if unsteady_problem(run_of(window).case) else " [s]")
        except Unknown:
            return 1.0, title
    factor, unit, _ = flight_time(window, dimension(window))
    return factor, f"{title} [{unit}]" if unit else title


def _install_flight_legend(control_class, active, legend_units):
    draw = control_class._applyStreamLegend

    @wraps(draw)
    def legend(control, mode):
        draw(control, mode)
        window, bar = active(), getattr(control, "_streamLegend", None)
        if mode != "tof" or bar is None or window is None:
            return
        from su2flow_ui.view.results.graphics import unsteady_stream
        timed = unsteady_stream.U.settings(control._displayItem.properties).unsteady
        factor, title = flight_legend(window, timed)
        if factor != 1.0:
            # The lines keep the values SU2 lengths and velocities give. Only the bar shows seconds.
            table = bar.GetLookupTable().NewInstance()
            legend_units.copyScaled(control._streamOwnLut, table, factor)
            bar.SetLookupTable(table)
        bar.SetTitle(title + "\n")

    control_class._applyStreamLegend = legend


def install():
    import su2_results
    from su2flow_ui.app import app
    from su2flow_ui.base.graphic import props_xml, stream_scale, vector_options
    from su2flow_ui.base.render import glyph_arrays
    from su2flow_ui.view.results.graphics import legend_units, results_notice, unsteady_stream
    from su2flow_ui.volume_ops.ref import VolumeRef
    from su2flow_ui.view.results.graphics.display_control import DisplayControl, getSolverFieldName
    from vtkmodules.vtkCommonDataModel import vtkPolyData

    vectors = DisplayControl._setUpVectors
    clamp = DisplayControl._applyVectorClamp
    stream = DisplayControl._setUpStreamlines
    if getattr(vectors, "su2_velocity", False):
        return

    def requires_velocity(control):
        return su2_results.active(app.window) and getSolverFieldName(control._graphic.vectorField) == "U"

    @wraps(vectors)
    async def guarded(control):
        control._su2_zero_floor = False
        if requires_velocity(control):
            item = control._displayItem
            props = item.properties
            orient, scale = glyph_arrays.settings(props)
            if orient and (scale or control._graphic.vectorFixedLength or control._scaleByNothing()):
                return await vectors(control)
            control._su2_zero_floor = not (
                orient
                or scale
                or props_xml.getFloat(props, "vector.clampMin", 0)
                or props_xml.getFloat(props, "vector.clampMax", 0)
            )
            source = (
                control._graphic.internalMesh
                if vector_options.isVolumeGrid(item.properties)
                else control._vectorInputData()
            )
            if "U" not in point_arrays(source):
                if control._vectorActor is None:
                    control._prepareVectorFilterPipeline()

                def clear(_):
                    control._vectorMapper.SetInputData(vtkPolyData())
                    item.lastVectorSample = (0, item.maxNumberOfSamplePoints)

                control._vectorJob.runSync(lambda: None, clear)
                # An empty cut has no arrays at all. The view says that the plane cuts nothing.
                if isinstance(source, VolumeRef) or source is None or source.GetNumberOfPoints():
                    results_notice.tell(MISSING)
                return
        return await vectors(control)

    @wraps(clamp)
    def stationary(control, field):
        # Runs in the original VTK worker. Touch only the private glyph scale copy.
        clamp(control, field)
        if not getattr(control, "_su2_zero_floor", False) or not control._vectorClamp:
            return
        from vtkmodules.util.numpy_support import vtk_to_numpy

        data = control._vectorGlyph.GetInput()
        if data is None:
            return
        scale = data.GetPointData().GetArray(control._CLAMPED_SCALE_ARRAY)
        values = data.GetPointData().GetArray(field)
        if scale is not None and values is not None:
            sizes = vtk_to_numpy(scale)
            mask = (vtk_to_numpy(values) == 0).all(axis=1) & (sizes != 0)
            if mask.any():
                sizes[mask] = 0
                scale.Modified()

    @wraps(stream)
    async def guarded_stream(control):
        if requires_velocity(control):
            mesh = control._currentInternalMesh()
            problem = ""
            timed = unsteady_stream.U.settings(control._displayItem.properties).unsteady
            if timed:
                problem = unsteady_problem(_run_case(app.window))
            if "U" not in point_arrays(mesh):
                problem = MISSING
            if problem:
                job = unsteady_stream.unsteadyJob(control)
                job.supersede()
                job.key = job.result = control._unsteadyShown = None
                if control._streamActor is None:
                    control._prepareStreamFilterPipeline()
                control._showNoStreamlines(
                    stream_scale.TraceStatus(0, 0, {}, problem, True, "missingField")
                )
                return
            if getattr(control.streamStatus, "kind", "") == "missingField":
                control.streamStatus = None
            if timed:
                results_notice.tellOnce(
                    "Time integration uses imported seconds, mesh metres and Velocity in m/s. Check these units for external results."
                )
        return await stream(control)

    _install_flight_legend(DisplayControl, lambda: app.window if su2_results.active(app.window) else None,
                           legend_units)
    guarded.su2_velocity = True
    DisplayControl._setUpVectors = guarded
    DisplayControl._applyVectorClamp = stationary
    DisplayControl._setUpStreamlines = guarded_stream
