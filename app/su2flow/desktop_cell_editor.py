"""Keep the original whole-cell editor bound to the imported SU2 case."""
from contextvars import ContextVar
from dataclasses import replace
from functools import wraps
import re

from . import cgns_sections


def _window():
    from su2flow_ui.app import app
    import su2_results
    return app.window if su2_results.active(app.window) else None


def _current_time(editor, window):
    from .desktop_series import times
    from PySide6.QtCore import QSignalBlocker

    selected = times(window)['selected']
    with QSignalBlocker(editor._time):
        if selected is not None and editor._time.findData(selected) < 0:
            editor._time.addItem(str(selected), selected)
        editor._time.setCurrentIndex(max(0, editor._time.findData(selected)) if selected is not None else 0)


def _hint(editor):
    for source in editor.sources():
        if source.kind == 'field' and re.fullmatch(r'[A-Za-z_][\w:]*', source.name):
            field = source.name
            if field.lower() in ('v', 'volume', 'cellvolume'):
                continue
            if source.valueKind == 'vector':
                field = f'mag({field})'
            return f'{field} > 0'
    return 'V > 0'


def _wrap_condition(row):
    """Flow the two original bound edits below the source at dock widths."""
    from PySide6.QtWidgets import QBoxLayout, QHBoxLayout, QLabel, QSizePolicy
    root = row.layout()
    for widget in (row.quantity, row.component, row.lowerOp, row.lower, row.upperOp,
                   row.upper, row.unit, row.remove):
        root.removeWidget(widget)
    source, bounds = QHBoxLayout(), QHBoxLayout()
    for combo, weight in ((row.quantity, 2), (row.component, 1)):
        combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        combo.setMinimumWidth(100)
        source.addWidget(combo, weight)
    source.addWidget(row.unit)
    source.addWidget(row.remove)
    for title, op, edit in (('Lower', row.lowerOp, row.lower), ('Upper', row.upperOp, row.upper)):
        label = QLabel(row.tr(title))
        label.setBuddy(edit)
        edit.setAccessibleName(row.tr(title + ' bound'))
        edit.setToolTip(edit.placeholderText())
        edit.setPlaceholderText(row.tr('None'))
        edit.setMinimumWidth(60)
        bounds.addWidget(label)
        bounds.addWidget(op)
        bounds.addWidget(edit, 1)
    root.setDirection(QBoxLayout.TopToBottom)
    root.addLayout(source)
    root.addLayout(bounds)
    for control in (row.quantity, row.component, row.lower, row.upper):
        control.setMinimumHeight(max(26, control.sizeHint().height()))
    row.setMinimumHeight(max(70, root.minimumSize().height() + 2 * row.frameWidth()))


def _contour_alias(dataset, name, alias):
    """Bind the original contour mapper without modifying shared grids."""
    if dataset is None or not dataset.GetNumberOfPoints():
        return dataset
    import numpy as np
    from vtkmodules.util.numpy_support import vtk_to_numpy
    from vtkmodules.vtkFiltersCore import vtkPointDataToCellData

    data = dataset.GetPointData()
    field = data.GetArray(name)
    components = 3 if name == 'Displacement' else 1
    if (field is None or field.GetNumberOfTuples() != dataset.GetNumberOfPoints()
            or field.GetNumberOfComponents() != components or not np.isfinite(vtk_to_numpy(field)).all()):
        raise ValueError(f'Load finite {name} point values for the selected time.')
    own = data.GetArray(alias)      # the prepared mesh can carry the same values under this name
    if (own is not None and dataset.GetCellData().HasArray(alias) and own.GetNumberOfComponents() == components
            and np.array_equal(vtk_to_numpy(own), vtk_to_numpy(field))):
        return dataset
    if data.HasArray(alias) or dataset.GetCellData().HasArray(alias):
        raise ValueError(f'The recorded {alias} field conflicts with the {name} display field.')
    result = dataset.NewInstance()
    result.ShallowCopy(dataset)
    mapped = field.NewInstance()
    mapped.ShallowCopy(field)
    mapped.SetName(alias)
    result.GetPointData().AddArray(mapped)
    cells = vtkPointDataToCellData()
    cells.SetInputData(result)
    cells.ProcessAllArraysOff()
    cells.AddPointDataArray(alias)
    cells.Update()
    result.GetCellData().AddArray(cells.GetOutput().GetCellData().GetArray(alias))
    return result


def _bind_contour(mesh, name, alias):
    for key, dataset in mesh.dataSets.items():
        mesh.dataSets[key] = _contour_alias(dataset, name, alias)


def _frame_new_selection(page, graphic):
    """Leave a fitting camera alone. Only the newly opened view may be adjusted."""
    from itertools import product
    from vtkmodules.vtkCommonDataModel import vtkBoundingBox
    view = page._viewport.currentView()
    if not graphic or getattr(view, '_graphic', None) is not graphic:
        return
    box = vtkBoundingBox()
    for item in graphic.displayItems.values():
        if item.dataSet is not None and item.dataSet.GetNumberOfPoints():
            box.AddBounds(item.dataSet.GetBounds())
    if not box.IsValid() or not box.GetDiagonalLength():
        return
    renderer = view._view.renderer()
    if min(renderer.GetSize()) <= 0:
        return
    bounds = [0.] * 6
    box.GetBounds(bounds)
    camera = renderer.GetActiveCamera()
    transform = camera.GetCompositeProjectionTransformMatrix(renderer.GetTiledAspectRatio(), 0., 1.)
    for corner in product(*zip(bounds[::2], bounds[1::2])):
        x, y, _, w = transform.MultiplyPoint((*corner, 1.))
        if w <= 0 or max(abs(x), abs(y)) > .94 * w:
            # The classic viewport offsets its projection for the tools panel.
            # A tight bounding sphere can still clip the end of a long beam.
            box.Inflate(.06 * box.GetDiagonalLength())
            box.GetBounds(bounds)
            renderer.ResetCamera(bounds)
            renderer.ResetCameraClippingRange()
            renderer.GetRenderWindow().Render()
            break


def install():
    from su2flow_ui.view.results.workspace import cell_selection_editor as ce
    from .desktop_series import times
    import su2_results

    from su2flow_ui.view.results.workspace import cell_selection_install, quick_graphic
    cls = ce.CellSelectionEditor
    if getattr(cls, '_su2_sources', False):
        return
    show_event = cls.showEvent
    event = cls.event
    show_graphic = cell_selection_install._showInGraphic
    make_graphic = quick_graphic.newQuickGraphic
    create_graphic = quick_graphic.createOnSurfaces
    from su2flow_ui.base.graphic import graphic as graphics
    from su2flow_ui.base.field import VELOCITY, PRESSURE, DENSITY, TEMPERATURE, DISPLACEMENT
    read_mesh = graphics.readGraphicMesh
    scalars = {DENSITY: ('Density', 'rho'), TEMPERATURE: ('Temperature', 'T')}
    selected_frame = ContextVar('cell_selection_frame', default=None)
    select_quantity = ce.ConditionRow._select
    add = cls.addCondition
    remove = cls.removeCondition
    init, lists, sources = cls.__init__, cls._caseLists, cls.loadSources
    new, load, quick = cls.newSelection, cls.load, cls.quickEntry
    changed, scope = cls._definitionChanged, cls._scopeChanged
    definition, populate = cls.definition, cls.setDefinition

    from PySide6.QtCore import QEvent

    def layout_event(editor, ev):
        accepted = event(editor, ev)
        if ev.type() in (QEvent.LayoutRequest, QEvent.Resize) and hasattr(editor, '_su2_sections') and _window() is not None:
            layout = editor.layout()
            height = max(layout.minimumSize().height(), layout.totalHeightForWidth(editor.width()))
            if height > 0 and editor.minimumHeight() != height:
                editor.setMinimumHeight(height)
        return accepted

    def shown(editor, event):
        show_event(editor, event)
        # The inline host may activate the form before the dock becomes visible.
        if _window() is not None and editor.api() is not None and not editor._loading:
            editor._scopeTimer.start()

    @wraps(show_graphic)
    def graphic(host, selectionId):
        frame = host._cellSelectionEditor.previewTime()
        if _window() is None:
            return show_graphic(host, selectionId)
        # queueOnSurface schedules the original creation task in this context.
        record = host._cellSelectionEditor.record()
        region = ce.asDefinition(ce._get(record, 'definition')).region
        token = selected_frame.set((frame, region))
        try:
            return show_graphic(host, selectionId)
        finally:
            selected_frame.reset(token)

    @wraps(create_graphic)
    async def create(page, preset, scaffoldUuids):
        result = await create_graphic(page, preset, scaffoldUuids)
        if result is not None and selected_frame.get() is not None and preset == 'contour':
            _frame_new_selection(page, result)
        return result

    @wraps(make_graphic)
    def make(preset, times, fields):
        selected = selected_frame.get()
        if selected is None or preset != 'contour':
            return make_graphic(preset, times, fields)
        from .desktop_cells import frames
        from . import desktop_snapshot_context as snapshot
        from .graphic_vectors import _run_case, has_velocity, pressure_problem
        window = _window()
        frame, region = selected
        if not times and not snapshot.standalone(window):
            return make_graphic(preset, times, fields)
        stamp, blocks = frames(window, frame)[0]
        if region not in blocks:
            raise ValueError('Choose a saved selection in an available zone.')
        arrays = blocks[region]['internalMesh'].dataSet.GetPointData()
        options = []
        displacement = arrays.GetArray('Displacement')
        if (stamp is not None and displacement is not None and displacement.GetNumberOfComponents() == 3
                and not arrays.HasArray('Pressure') and not arrays.HasArray('Density')):
            options.append(DISPLACEMENT)
        elif has_velocity({arrays.GetArrayName(i) for i in range(arrays.GetNumberOfArrays())}):
            options.append(VELOCITY)
        if arrays.HasArray('Pressure') and not pressure_problem(_run_case(window, region)):
            options.append(PRESSURE)
        options.extend(field for field, (name, _) in scalars.items() if arrays.HasArray(name))
        if not options:
            raise ValueError('Load a solution with Velocity, supported Pressure, Density or Temperature.')
        contour = make_graphic(preset, [snapshot.MARKER if stamp is None else stamp], options)
        if stamp is None:
            contour.renderOptions[snapshot.SOURCE] = snapshot.identity(window)
        if len(blocks) > 1:
            contour.renderOptions[graphics.GRAPHIC_REGION_OPTION] = region
        if contour.field in scalars:
            contour.useNodeValues = True
            contour.renderOptions['su2.cell.scalar'] = scalars[contour.field][0]
        elif contour.field == DISPLACEMENT:
            contour.useNodeValues = True
            contour.renderOptions['su2.cell.vector'] = 'Displacement'
        return contour

    @wraps(read_mesh)
    async def read(graphic, time=None, scaffolds=None):
        mesh = await read_mesh(graphic, time, scaffolds)
        field = getattr(graphic, 'field', None)     # a request for the bare case mesh has none
        spec = scalars.get(field)
        if field == DISPLACEMENT and graphic.renderOptions.get('su2.cell.vector') == 'Displacement':
            spec = ('Displacement', 'D')
        elif spec and graphic.renderOptions.get('su2.cell.scalar') != spec[0]:
            spec = None
        if spec and _window() is not None:
            from su2flow_core.vtk_threads import vtk_run_in_thread
            await vtk_run_in_thread(_bind_contour, mesh, *spec)
        return mesh

    def fit_rows(editor):
        rows = editor.conditionRows()
        gap = max(0, editor._rowsLayout.spacing())
        needed = sum(max(row.minimumHeight(), row.minimumSizeHint().height()) for row in rows)
        editor._rowsHost.setMinimumHeight(needed + gap * max(0, len(rows) - 1))
        editor._rowsHost.updateGeometry()

    @wraps(remove)
    def remove_condition(editor, row):
        remove(editor, row)
        if _window() is not None:
            fit_rows(editor)

    @wraps(select_quantity)
    def select(row, key):
        select_quantity(row, key)
        if _window() is not None and key[0] == 'field' and row.source() is None:
            row.quantity.setItemText(row.quantity.currentIndex(), row.tr('{0} (unavailable)').format(key[1]))

    @wraps(add)
    def add_condition(editor, condition=None):
        row = add(editor, condition)
        if _window() is not None and editor.width() < 670:
            _wrap_condition(row)
            fit_rows(editor)
        return row

    @wraps(lists)
    def case_lists(editor, region):
        window = _window()
        if window is None:
            return lists(editor, region)
        return dict(regions=list(window.su2_blocks), times=times(window)['seconds'],
                    zones=list(editor._su2_sections))

    @wraps(sources)
    def load_sources(editor, region=''):
        window = _window()
        if window is None:
            return sources(editor, region)
        region = region or su2_results.region(window)
        editor._su2_sections = {name: token for token, name, _ in cgns_sections.items(window)}
        # The inherited row rebuild resets exact stored bounds. Keep them if
        # the same quantity and conversion remain available at the new time.
        bounds = [(r, r.source(), r._loaded) for r in editor.conditionRows()]
        sources(editor, region)
        for row, old, values in bounds:
            if row.source() == old:
                row._loaded = values
        editor._quick.setPlaceholderText(editor.tr('e.g. ') + _hint(editor))
        editor._zone.lineEdit().setPlaceholderText(editor.tr(
            'Choose a CGNS volume section' if editor._su2_sections else 'No verified CGNS volume sections'))

    @wraps(new)
    def new_selection(editor, region=None, name=None):
        window = _window()
        if window is not None:
            region = region or su2_results.region(window)
            _current_time(editor, window)
        return new(editor, region, name)

    @wraps(load)
    def open_selection(editor, ref):
        window = _window()
        if window is not None:
            _current_time(editor, window)
        return load(editor, ref)

    @wraps(definition)
    def draft(editor):
        record = definition(editor)
        if record.scope.kind == 'cellZone' and _window() is not None:
            token = editor._su2_sections.get(editor._zone.currentText())
            if token is not None:
                return replace(record, scope=replace(record.scope, zone=token))
        return record

    @wraps(populate)
    def fill(editor, defn):
        populate(editor, defn)
        if _window() is not None and defn.scope.kind == 'cellZone':
            for name, token in editor._su2_sections.items():
                if defn.scope.zone == token:
                    editor._zone.setEditText(name)
                    break

    @wraps(changed)
    def invalidate(editor, *args):
        if not editor._loading and _window() is not None:
            editor._shownCount += 1
            editor._lastEvaluation = None
            editor._readout.setText(editor.tr('Press Evaluate to count the selected cells.'))
            editor._notes.clear()
        changed(editor, *args)
        if not editor._loading and _window() is not None:
            description = editor._describe.text()
            for name, token in editor._su2_sections.items():
                if token in description:
                    editor._describe.setText(description.replace(token, name))
                    break

    @wraps(scope)
    def recount(editor, *args):
        if not editor._loading and _window() is not None:
            editor._scopeCount += 1
        return scope(editor, *args)

    @wraps(quick)
    def quick_entry(editor, text):
        if _window() is not None:
            try:
                entry = ce.parseQuickEntry(text)
            except ValueError as exc:
                message = str(exc)
                if 'mag(Velocity)' in message:
                    message = editor.tr('Enter one condition such as ') + _hint(editor)
                editor._setError(message)
                return None
            if entry.kind == 'field':
                source = editor.sourceFor('field', entry.name)
                if source is None:
                    editor._setError(editor.tr('Choose an imported field for this zone and time.'))
                    return None
                if entry.component and source.valueKind != 'vector':
                    editor._setError(editor.tr('Choose a vector field for a component or magnitude.'))
                    return None
        return quick(editor, text)

    @wraps(init)
    def setup(editor, *args, **kwargs):
        init(editor, *args, **kwargs)
        editor._su2_sections = {}

        def time_changed(*_):
            if not editor._loading and _window() is not None:
                editor.loadSources(editor._region.currentData() or '')
                editor._scopeChanged()

        editor._time.currentIndexChanged.connect(time_changed)
        if _window() is not None:
            editor._scopeLine.setWordWrap(True)
            editor._noConditions.setWordWrap(True)


    reset_outputs,fill_table,chart_series = cls._resetOutputs,cls._fillTable,cls.chartSeries

    @wraps(reset_outputs)
    def reset(editor):
        editor._su2_plot_report = None
        return reset_outputs(editor)

    @wraps(fill_table)
    def table(editor, rows):
        fill_table(editor, rows)
        if _window() is not None and getattr(editor, '_lastReportScope', None) == 'all':
            editor._su2_plot_report = editor._lastReport
            if editor._chartRow.isVisibleTo(editor):
                editor._drawChart()

    @wraps(chart_series)
    def series(editor):
        report = getattr(editor, '_su2_plot_report', None)
        if report is None or _window() is None:
            return chart_series(editor)
        data = editor._chartQuantity.currentData() or ('selectedVolume', None)
        return ce.seriesOf(ce.reportRows(report), *data)

    cls._resetOutputs, cls._fillTable, cls.chartSeries = reset, table, series
    cls.event = layout_event
    cls.showEvent = shown
    cell_selection_install._showInGraphic = graphic
    quick_graphic.newQuickGraphic = make
    quick_graphic.createOnSurfaces = create
    ce.ConditionRow._select = select
    cls.addCondition = add_condition
    cls.removeCondition = remove_condition
    cls._caseLists, cls.loadSources = case_lists, load_sources
    cls.newSelection, cls.load, cls.quickEntry = new_selection, open_selection, quick_entry
    cls.definition, cls.setDefinition = draft, fill
    cls._definitionChanged, cls._scopeChanged = invalidate, recount
    cls.__init__ = setup
    graphics.readGraphicMesh = read
    cls._su2_sources = True
