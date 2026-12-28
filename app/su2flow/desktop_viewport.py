"""Expose the original canvas provider through the current SU2 document."""
from inspect import Parameter, Signature
import math
from su2flow_ui.commands import execute
from su2flow_ui.commands.viewport.ops import operations
from su2flow_ui.commands.shell import host
from su2flow_ui.commands.shell.ops import operations as shell_operations
from su2flow_ui.commands.docks.ops import operations as dock_operations
from . import covered_walls, moving_edges, view_detail
from .probes import nearest
from .desktop_surfaces import message_of

ROUTES = frozenset("""
state camera.set camera.look_along camera.standard_view camera.fit camera.snap_axis camera.roll
projection.set axes.set cube_axes.set ruler.set rotation_center.set background.colors.set
background.preset.set colormap.log.set legends.set mouse_mapping.set pick_mode.set pick clip.set
named_view.save named_view.restore named_view.list tool.trigger chrome.pin.set
mesh_context.set host.action
""".split())

GRAPHIC_ROUTES = frozenset({
    'results.graphic_view.cursor_readout_set',
    'results.graphic_view.shortcuts',
    'results.graphic_view.field_values',
    'results.graphic_view.field_values_copy',
})

SHELL_ROUTES = frozenset({
    'shell.state', 'shell.layout.preset.set', 'shell.region.shown.set', 'shell.region.pin.set',
})

DOCK_ROUTES = frozenset("""
residuals.state residuals.data residuals.log_axis.set residuals.window.set
residuals.field.set residuals.converge.set output.state output.minimise output.restore
output.pane.set output.arrange charts.list charts.data charts.card.set charts.activate
charts.pop_out viewer.state viewer.open viewer.close viewer.step viewer.jump viewer.select
viewer.compare.toggle viewer.compare.clear viewer.overlay.toggle viewer.pop_out
""".split())


def _dock_call(window, command, params):
    if command.startswith('docks.residuals.'):
        provider = host.attached('residuals')
        if provider is None or not provider.owns(window._chartDock._widget):
            raise ValueError('No residual chart attached to the active document.')
    else:
        provider = host.attached('output')
        if provider is None or provider._shell() is not window._shell:
            raise ValueError('No output area attached to the active document.')
    reply = execute(command, params)
    if not reply['ok']:
        raise ValueError(message_of(reply['error']))
    return reply['result']


def _shell_call(window, command, params):
    provider=host.attached('shell')
    if provider is None or provider._ctl._window is not window:
        raise ValueError('No shell attached to the active document.')
    viewport=host.attached('viewport')
    tools=viewport._tools if viewport and viewport._window is window else None
    edge=params.get('edge')
    target=None
    if command.startswith('shell.region.'):
        if not provider._ctl._free or tools is None:
            raise ValueError('Viewport bars require a free layout.')
        target=tools.displayList() if edge=='disp' else tools._chrome
        if target is None:
            raise ValueError('The selected viewport control is unavailable.')
    reply=execute(command,params)
    if not reply['ok']:
        raise ValueError(message_of(reply['error']))
    # The shell operations record a click after its widget has already changed.
    # HTTP has no preceding click, so apply the validated state to that widget.
    result=reply['result']
    layout=result['layout']
    if command=='shell.region.shown.set':
        target.setShown(edge,layout['shown'][edge])
    elif command=='shell.region.pin.set':
        if edge=='disp':
            target.setPinned(layout['pins'][edge])
        else:
            target.setPinned(edge,layout['pins'][edge])
    if tools and tools.displayList() is not None:
        layout['pins']={**layout['pins'],'disp':tools.displayList().isPinned()}
    return result


def _require_owned_graphic(graphics, window, graphic):
    # The classic resolver can also see hidden widgets in other windows.
    from su2flow_ui.commands.errors import NotFound, PreconditionFailed
    try:
        target = graphics.view(graphic)
    except (NotFound, PreconditionFailed) as exc:
        raise ValueError('No open view shows the requested graphic.') from exc
    if target is window.renderingView():
        return target
    # A secondary Results canvas may belong to the same document. Never
    # cross another top-level window when following its parent widgets.
    owner = target.parentWidget()
    while owner is not None:
        if owner is window:
            return target
        if owner.isWindow():
            break
        owner = owner.parentWidget()
    raise ValueError('The requested graphic belongs to a different viewport.')


def _probe_actor_key(props):
    """Track the displayed data independently of camera or actor style changes."""
    if not props:
        return None
    actor = props[0]
    mapper = actor.GetMapper() if hasattr(actor, 'GetMapper') else None
    data = mapper.GetInput() if mapper is not None else None
    return (id(actor), (data.GetAddressAsString(''), data.GetMTime()) if data is not None else None)


def _probe_context(window, view):
    """Identify a displayed result without retaining the mesh or hashing arrays."""
    import su2_results
    solution = getattr(window, 'su2_solution', None)
    region = su2_results.region(window)
    preview = getattr(window, 'su2_surface_view', None)
    blocks = getattr(window, 'su2_blocks', None) or {}
    internal = blocks.get(region, {}).get('internalMesh')
    data = getattr(internal, 'dataSet', None)
    return (id(getattr(window, '_project', None)), id(getattr(window, 'su2_geometry', None)),
            getattr(getattr(view, '_graphic', None), 'uuid', None),
            id(solution), getattr(solution, 'time', None), region,
            id(preview), _probe_actor_key(preview[1] if preview else None),
            _probe_actor_key(getattr(window, 'su2_props', None)),
            (data.GetAddressAsString(''), data.GetMTime()) if data is not None else None)


def _native_probe_display(arrayName):
    # Array names alone cannot prove SI units or kinematic pressure in SU2. The run that wrote the file can.
    from su2flow_ui.base.units.field_units import Display
    from .desktop_volume import _active
    from .run_units import about
    from .scaled_results import shared
    window = _active() if arrayName else None
    if window is None:
        return Display()
    found = shared(window, arrayName)
    return Display(unit=found.unit, factor=found.factor, tooltip=' '.join(filter(None, (found.note, about(arrayName)))))


def _install_probe_context(controller_type):
    original = controller_type._showValues
    if getattr(original, '_su2_context', False):
        return

    def display(controller, result):
        from su2flow_ui.app import app
        original(controller, result)
        window = app.window
        if getattr(window, 'su2_document', None) is not None:
            controller._su2_probe_context = _probe_context(window, controller.parent())

    display._su2_context = True
    controller_type._showValues = display


def _field_values(window, view, *, copy):
    """Read the visible probe table for this canvas, preserving display precision."""
    from shiboken6 import isValid
    from su2flow_ui.view.results.graphics.viewport_dialogs import tableText

    controller = getattr(view, '_pickTools', None)
    dialog = controller.valuesDialog() if controller is not None else None
    if dialog is None or not isValid(dialog) or not dialog.isVisible():
        raise ValueError('No field values are shown in this view. Probe a point first.')
    if getattr(controller, '_su2_probe_context', None) != _probe_context(window, view):
        raise ValueError('The displayed data changed. Probe a point again before reading field values.')
    header = dialog.header.text()
    table = dialog.table
    text = tableText(table)
    if copy:
        from PySide6.QtWidgets import QApplication
        text = header + '\n' + text
        QApplication.clipboard().setText(text)
        return {'text': text}
    rows = [[item.text() if (item := table.item(r, c)) is not None else ''
             for c in range(table.columnCount())] for r in range(table.rowCount())]
    return {'header': header, 'rows': rows, 'text': text}


def route(window, command):
    def invoke(**params):
        if command.id.startswith('docks.'):
            return _dock_call(window,command.id,params)
        if command.id in SHELL_ROUTES:
            return _shell_call(window,command.id,params)
        provider=host.attached('viewport')
        if provider is None or provider._window is not window:
            raise ValueError('No viewport attached to the active document.')
        if command.id in GRAPHIC_ROUTES:
            graphics = host.attached('results_graphic')
            view = window.renderingView()
            if view is None or graphics is None or view not in graphics.views():
                raise ValueError('No graphic provider attached to the active document.')
            graphic = params.get('graphic')
            if graphic is not None and (not isinstance(graphic, str) or not graphic.strip()):
                raise ValueError('Supply an open graphic UUID or omit graphic for the active view.')
            if command.id.endswith(('.field_values', '.field_values_copy')):
                if graphic is not None:
                    view = _require_owned_graphic(graphics, window, graphic)
                return _field_values(window, view, copy=command.id.endswith('_copy'))
            if command.id.endswith('.cursor_readout_set'):
                from su2flow_ui.view.results.graphics import viewport_interaction
                if type(params.get('on')) is not bool:
                    raise ValueError('Cursor Coordinates requires a boolean on value.')
                if graphic is not None:
                    view = _require_owned_graphic(graphics, window, graphic)
                tools = viewport_interaction.toolsOf(view)
                if tools is None:
                    raise ValueError('No cursor tools attached to the active viewport.')
                tools.setCursorReadout(params['on'])
                return {'on': bool(tools.cursor.enabled())}
        reply=execute(command.id,params)
        if not reply['ok']:
            raise ValueError(message_of(reply['error']))
        if command.id == 'viewport.state':
            state = dict(reply['result'], rendering_mode=_active_mode(window))
            lut = _live_table(window)
            if lut is not None:
                state.update(colormap_log=bool(lut.GetScale()),
                             legends_visible=bool(window.su2_props[1].GetVisibility()))
            return state
        return reply['result']
    invoke._su2_provider_id = command.id
    invoke.__signature__=Signature([Parameter(p.name,Parameter.KEYWORD_ONLY,
        default=Parameter.empty if p.required else p.default) for p in command.params])
    return invoke


def _active_mode(window):
    from su2flow_ui.view.widgets.rendering_view import _modeName
    view = window.renderingView()
    return _modeName(view._ui.renderingMode.currentIndex()) if view is not None else None


def _style_command(window):
    from su2flow_ui.commands.results_graphics.window import RENDERING_MODES
    from su2flow_ui.view.widgets.rendering_view import _modeName

    def set_mode(mode, graphic=None):
        if not isinstance(mode, str) or mode not in RENDERING_MODES:
            raise ValueError('Choose a rendering mode from ' + ', '.join(RENDERING_MODES))
        provider = host.attached('viewport')
        if provider is None or provider._window is not window or window.renderingView() is None:
            raise ValueError('No viewport attached to the active document.')
        if graphic is not None:
            if not isinstance(graphic, str) or not graphic.strip():
                raise ValueError('Supply an open graphic UUID or omit graphic for the active view.')
            graphics = host.attached('results_graphic')
            if graphics is None or window.renderingView() not in graphics.views():
                raise ValueError('No graphic provider attached to the active document.')
            _require_owned_graphic(graphics, window, graphic)
            reply = execute('results.graphic_view.rendering_mode_set', dict(mode=mode, graphic=graphic))
            if not reply['ok']:
                raise ValueError(message_of(reply['error']))
            return reply['result']
        combo = window.renderingView()._ui.renderingMode
        index = next((i for i in range(combo.count()) if _modeName(i) == mode), None)
        if index is None or not combo.isEnabled():
            raise ValueError('Rendering mode unavailable in the current view.')
        combo.setCurrentIndex(index)
        if _active_mode(window) != mode:
            raise ValueError('The active view refused the selected rendering mode.')
        return {'rendering_mode': mode}

    set_mode._su2_provider_id = 'results.graphic_view.rendering_mode_set'
    return set_mode


def commands(window):
    routes={c.id:route(window,c) for c in operations()
            if c.id.removeprefix('viewport.') in ROUTES and not any(p.is_path for p in c.params)}
    routes.update({c.id:route(window,c) for c in shell_operations() if c.id in SHELL_ROUTES})
    routes.update({c.id:route(window,c) for c in dock_operations()
                   if c.id.removeprefix('docks.') in DOCK_ROUTES and not any(p.is_path for p in c.params)})
    from su2flow_ui.commands.results_graphics.window import operations as graphic_operations
    routes.update({c.id: route(window, c) for c in graphic_operations() if c.id in GRAPHIC_ROUTES})
    setter = _style_command(window)
    routes[setter._su2_provider_id] = setter
    return routes


def grid(window):
    import su2_results
    if su2_results.active(window):
        if len(window.su2_geometry[1].zones)==1:
            from .mesh_scale import feet,shown_in_feet
            return feet(window.su2_base) if shown_in_feet(window) else window.su2_base
        region=su2_results.region(window)
        if region in window.su2_blocks:
            return window.su2_blocks[region]['internalMesh'].dataSet
    raise ValueError('Load a mesh and select a result zone for multizone data.')


def measure(window,points):
    if window is not None and tools(window).graphic() is not None:
        from . import saved_views
        return saved_views.measure(window,points)
    base=grid(window)
    if getattr(getattr(window,'su2_solution',None),'moving',False) and len(window.su2_geometry[1].zones)>1:
        import su2_results
        region=su2_results.region(window)
        zone=next(z for z in window.su2_geometry[1].zones if f'zone{z.zone_id}'==region)
        from .mesh_scale import shown_in_feet,zone_feet
        if shown_in_feet(window,region):
            zone=zone_feet(zone)
        return _coordinates(len(zone.points),zone.points.__getitem__,points)
    return _measure(base,points)


def _measure(mesh,points):
    return _coordinates(mesh.GetNumberOfPoints(),mesh.GetPoint,points)


def _coordinates(count,get_point,points):
    if (not isinstance(points,list) or len(points)<2 or
            any(type(i) is not int or not 0<=i<count for i in points)):
        raise ValueError('Choose at least two valid zero-based mesh point IDs.')
    xyz=[list(get_point(i)) for i in points]
    lengths=[math.dist(a,b) for a,b in zip(xyz,xyz[1:])]
    return dict(points=points,coordinates=xyz,segments=lengths,length=math.fsum(lengths),
                displacement=[b-a for a,b in zip(xyz[0],xyz[-1])],units='mesh coordinates')


def _preview_picker(preview):
    from vtkmodules.vtkRenderingCore import vtkCellPicker
    picker=vtkCellPicker()
    picker.PickFromListOn()
    picker.AddPickList(preview[1][0])
    picker.SetTolerance(.005)
    return picker


def _intersection(window,x,y):
    from vtkmodules.vtkRenderingCore import vtkCellPicker
    from widgets.rendering.surface_point import pointUnder
    preview=getattr(window,'su2_surface_view',None)
    renderer=window.renderingView().view().renderer()
    w,h=renderer.GetRenderWindow().GetSize()
    if not (type(x) is type(y) is int and 0<=x<w and 0<=y<h):
        raise ValueError('Use a pixel inside the viewport, measured from the bottom left.')
    if preview:
        picker=_preview_picker(preview)
    elif len(window.su2_geometry[1].zones)>1:
        if not getattr(window,'su2_props',None):
            raise ValueError('Display a scalar on the selected zone before picking.')
        picker=vtkCellPicker()
        picker.PickFromListOn()
        picker.AddPickList(window.su2_props[0])
        picker.SetTolerance(1.e-6)
    else:
        # The base picks object faces and looks through ghosted surfaces.
        point=pointUnder(x,y,renderer)
        if point is None:
            raise ValueError('No visible surface at this pixel.')
        return point
    if not picker.Pick(x,y,0,renderer):
        raise ValueError('No visible surface at this pixel.')
    return picker.GetPickPosition()


def _pick_dataset(window):
    """Point IDs belong to the active sensitivity/FFD preview until it closes."""
    preview=getattr(window,'su2_surface_view',None)
    if preview:
        return preview[1][0].GetMapper().GetInput()
    if getattr(getattr(window,'su2_solution',None),'moving',False):
        import su2_results
        if su2_results.active(window):
            return window.su2_blocks[su2_results.region(window)]['internalMesh'].dataSet
    return grid(window)


def surface_point(window,x,y):
    preview=getattr(window,'su2_surface_view',None)
    mesh=_pick_dataset(window)
    world=list(_intersection(window,x,y))
    result=dict(surface=world,**nearest(mesh,world))
    if preview:
        field=mesh.GetPointData().GetScalars()
        row=mesh.GetPointData().GetArray('CSV_Row')
        result.update(field=field.GetName(),value=field.GetTuple1(result['point']),
                      csv_row=int(row.GetTuple1(result['point'])),source='design surface')
        if mesh.GetPointData().HasArray('IJK'):
            point=result['point']
            attrs=mesh.GetPointData()
            result.update(source='FFD control point',variable=int(attrs.GetArray('VARIABLE').GetTuple1(point)),
                          ijk=list(map(int,attrs.GetArray('IJK').GetTuple(point))),
                          direction=list(attrs.GetArray('DIRECTION').GetTuple(point)))
    return result


def tools(window):
    from su2flow_ui.view.results.graphics.viewport_interaction import toolsOf
    controller=toolsOf(window.renderingView())
    if controller is None:
        raise ValueError('The active viewport does not provide selection tools.')
    return controller


def _install_coordinate_picker():
    from su2flow_ui.app import app
    from widgets.rendering.coordinate_picker import _ClickPickHandler
    import su2_results

    original = _ClickPickHandler._leftButtonClicked
    if getattr(original, 'su2_intersection', False):
        return

    def clicked(handler, x, y):
        window = app.window
        if not su2_results.active(window) or handler._renderer is not window.renderingView().view().renderer():
            return original(handler, x, y)
        try:
            point = _intersection(window, x, y)
        except ValueError as exc:
            from su2flow_ui.services.results.active_pick_service import ActivePickService
            ActivePickService().setHint(str(exc))
            return False
        handler.picked.emit(point)
        return False

    clicked.su2_intersection = True
    _ClickPickHandler._leftButtonClicked = clicked


def _preview_fields(window,dataset,cell_id,rows):
    """Expose discrete point references without inventing intermediate row or FFD IDs."""
    preview=getattr(window,'su2_surface_view',None)
    if not rows or not preview or dataset is not _pick_dataset(window):
        return rows
    cell=dataset.GetCell(cell_id)
    if cell.GetNumberOfPoints()<=1:
        return rows
    ids=[cell.GetPointId(i) for i in range(cell.GetNumberOfPoints())]
    attrs=dataset.GetPointData()
    references={'CSV_Row'}
    if attrs.HasArray('IJK'):
        references.update(('VARIABLE','IJK'))
    result=[]
    for row in rows:
        if row.where=='point' and row.name in references:
            array=attrs.GetArray(row.name)
            for pid in ids:
                result.append(type(row)(f'{row.name} [point {pid}]','point',tuple(array.GetTuple(pid))))
        else:
            result.append(row)
    return result


def _apply_field_style(actor, mode):
    # Feature edges are separate classic mesh actors. Keep their scalar base shaded.
    prop = actor.GetProperty()
    prop.SetEdgeVisibility(mode == 'surface_edge')
    if mode == 'points':
        prop.SetPointSize(3)
        prop.SetRepresentationToPoints()
    elif mode == 'wireframe':
        prop.SetRepresentationToWireframe()
    else:
        prop.SetRepresentationToSurface()
        if mode == 'surface_edge':
            prop.SetEdgeColor(.5, .5, .5)


def _live_table(window):
    props = getattr(window, 'su2_props', None)
    if props and len(props) >= 2:
        return props[0].GetMapper().GetLookupTable()
    return None


def _log_supported(table):
    lo, hi = table.GetTableRange()
    return 0 < lo < hi and math.isfinite(hi)


def _install_log_scale():
    from su2flow_ui.view.shell.viewport_tools import ViewportTools, ViewportCommandHost, _refused
    from PySide6.QtCore import QSignalBlocker
    original = ViewportCommandHost.setLogColormap
    sync = ViewportTools._syncViewSettings

    def update_action(tools, table):
        action = getattr(tools, '_viewSettingActions', {}).get('colormap.log')
        if action is not None:
            with QSignalBlocker(action):
                action.setEnabled(True)
                action.setChecked(bool(table.GetScale()))

    def settings(tools):
        sync(tools)
        table = _live_table(tools._window)
        if table is not None:
            update_action(tools, table)

    def set_scale(provider, on):
        window = provider._window
        table = _live_table(window)
        if table is None:
            return original(provider, on)
        if on and not _log_supported(table):
            update_action(provider._tools, table)
            message = 'Log scale requires a finite, positive field range with distinct limits.'
            window.statusBar().showMessage(message, 6000)
            raise _refused('invalid_log_range', message)
        if on:
            table.SetScaleToLog10()
        else:
            table.SetScaleToLinear()
        update_action(provider._tools, table)
        window.renderingView().refresh()
        return {'on': bool(table.GetScale())}

    ViewportTools._syncViewSettings = settings
    ViewportCommandHost.setLogColormap = set_scale


def _install_field_style():
    import su2_results
    from functools import wraps
    original = su2_results.show_field
    if getattr(original, '_su2_live_style', False):
        return

    _install_log_scale()

    @wraps(original)
    def show(window, key=None, cell=False):
        previous = _live_table(window)
        keep_log = previous is not None and bool(previous.GetScale())
        result = original(window, key, cell)
        view = window.renderingView()
        if not getattr(window, 'su2_props', None):
            view_detail.clear(view)
            covered_walls.clear(view)
            moving_edges.clear(view)
            return result
        if not getattr(view, '_su2_live_style', False):
            def refresh(*_):
                props = getattr(window, 'su2_props', None)
                if props and window.renderingView() is view:
                    _apply_field_style(props[0], _active_mode(window))
                    view.refresh()

            def legends(visible):
                if _live_table(window) is not None and window.renderingView() is view:
                    window.su2_props[1].SetVisibility(visible)
                    view.refresh()

            if hasattr(view, '_legendButton'):
                view._legendButton.toggled.connect(legends)
            view.renderingModeChanged.connect(refresh)
            view._su2_live_style = True
        if hasattr(view, '_legendButton'):
            window.su2_props[1].SetVisibility(view._legendButton.isChecked())
        if keep_log:
            table = _live_table(window)
            if _log_supported(table):
                table.SetScaleToLog10()
            else:
                window.statusBar().showMessage('Using linear scale because the new range is not strictly positive and variable.', 6000)
        _apply_field_style(window.su2_props[0], _active_mode(window))
        view_detail.follow(view, window.su2_props[0], key, cell)
        covered_walls.follow(window, view, window.su2_props[0])
        moving_edges.follow(view, window.su2_props[0])
        view.refresh()
        return result

    show._su2_live_style = True
    su2_results.show_field = show


def _install_style_width(chrome_type):
    """Reserve legible display text within the existing docked toolbar."""
    from PySide6.QtWidgets import QStyle, QStyleOptionComboBox
    from su2flow_ui.view.shell.viewport_chrome import BAR_GAP
    if getattr(chrome_type, '_su2_style_width', False):
        return
    shrink = chrome_type._shrinkCombo

    def adopt_combo(chrome, combo):
        shrink(chrome, combo)
        # GraphicView initializes Surface With Edges with signals blocked.
        chrome._renderingView._modeIndex = combo.currentIndex()

    chrome_type._shrinkCombo = adopt_combo
    sync = chrome_type._syncMerged
    restore = chrome_type._unshrinkCombo

    def reset(chrome):
        saved = getattr(chrome, '_su2_display_width', None)
        if saved is not None:
            combo, minimum = saved
            chrome._su2_display_width = None
            combo.setMinimumWidth(minimum)

    def release(chrome):
        reset(chrome)
        return restore(chrome)

    def adapt(chrome, regions):
        room = regions.tbTop.w - 2 * BAR_GAP
        combo = chrome._origins.get('renderingMode', (None,))[0]
        if combo is None or not getattr(chrome, '_comboOrigin', None):
            reset(chrome)
        elif room > 0 and not combo.isHidden():
            if getattr(chrome, '_su2_display_width', None) is None:
                chrome._su2_display_width = combo, combo.minimumWidth()
            _, minimum = chrome._su2_display_width
            option = QStyleOptionComboBox()
            combo.initStyleOption(option)
            edit = combo.style().subControlRect(QStyle.CC_ComboBox, option,
                                                QStyle.SC_ComboBoxEditField, combo)
            widest = max((combo.fontMetrics().horizontalAdvance(combo.itemText(i))
                          for i in range(combo.count())), default=0)
            preferred = widest + combo.width() - edit.width() + 4
            # Measure the row without the combo or the optional right-hand rail.
            # The original merge pass below decides where to seat the rail.
            layout = chrome._bars['top']._layout
            layout.invalidate()
            used = layout.sizeHint().width() + 2
            if chrome._merged:
                used -= chrome._slotHost.sizeHint().width() + chrome._seps['slots'].width()
            base = max(combo.minimumWidth(), combo.sizeHint().width())
            available = room - used + base
            target = max(minimum, min(available, preferred))
            if target <= combo.sizeHint().width():
                target = minimum
            if combo.minimumWidth() != target:
                combo.setMinimumWidth(target)
                chrome._groups['Display'].layout().invalidate()
        return sync(chrome, regions)

    chrome_type._unshrinkCombo = release
    chrome_type._syncMerged = adapt
    chrome_type._su2_style_width = True


def _install_uncovered():
    """PySide6 6.9 hides QWidget.update() on item views and headers behind update(index),
    so the 1.1.7 repaint stopped at the first table header."""
    from PySide6.QtWidgets import QWidget
    from su2flow_ui.view.shell import viewport_chrome as chrome
    def draw(self):
        view=self._chrome._renderingView
        if getattr(self._chrome,'_dead',False) or view is None or not chrome._bothAlive(view,self._chrome._frame):
            return
        refresh=getattr(view,'refresh',None)
        if callable(refresh) and view.isVisible():
            refresh()
        for child in view.findChildren(QWidget):
            if child.isVisible() and child.height()<60:
                QWidget.update(child)
    chrome._CanvasUncovered.draw=draw


def install():
    _install_uncovered()
    from . import desktop_output_split
    desktop_output_split.install()
    from . import planar_view
    planar_view.install()
    from . import planar_features
    planar_features.install()
    _install_coordinate_picker()
    from su2flow_ui.view.shell.viewport_chrome import ViewportChrome
    _install_style_width(ViewportChrome)
    _install_field_style()
    from su2flow_ui.app import app
    from su2flow_ui.view.results.graphics.viewport_interaction import ViewportTools
    from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
    import su2_results
    from su2flow_ui.view.results.graphics import viewport_geometry
    fields_by_id=viewport_geometry.fieldsById
    fields_at_position=viewport_geometry.fieldsAtPosition
    def by_id(dataset,kind,ident):
        rows=fields_by_id(dataset,kind,ident)
        return _preview_fields(app.window,dataset,int(ident),rows) if kind=='cell' and rows else rows
    def at_position(dataset,cellId,position):
        rows=fields_at_position(dataset,cellId,position)
        return _preview_fields(app.window,dataset,cellId,rows)
    viewport_geometry.fieldsById=by_id
    viewport_geometry.fieldsAtPosition=at_position
    format_text=viewport_geometry.measurementText
    def label(kind,points):
        text=format_text(kind,points)
        document=getattr(app.window,'su2_document',None)
        if kind=='distance':       # the unit of the coordinates on the canvas, as the clip panel and the axes use it
            from . import mesh_scale
            return text.replace(' m',' '+mesh_scale.unit(app.window,getattr(getattr(document,'session',None),'case',None)))
        return text
    viewport_geometry.measurementText=label
    from su2flow_ui.view.results.graphics import viewport_layers
    from su2flow_ui.view.results.graphics import interactor_styles
    interactor_styles._probeDisplay = _native_probe_display
    _install_probe_context(interactor_styles.PickToolController)
    probe_at=interactor_styles.probeAt
    def probe(renderer,x,y,picker=None):
        preview=getattr(app.window,'su2_surface_view',None)
        if preview and renderer is preview[0]:
            picker=_preview_picker(preview)
        return probe_at(renderer,x,y,picker)
    interactor_styles.probeAt=probe
    pick_world=ViewportTools.pickWorld
    def world(controller,x,y):
        preview=getattr(app.window,'su2_surface_view',None)
        if preview and controller.renderer() is preview[0]:
            picker=_preview_picker(preview)
            if picker.Pick(int(x),int(y),0,preview[0]):
                return tuple(picker.GetPickPosition())
            return None
        return pick_world(controller,x,y)
    ViewportTools.pickWorld=world
    set_option=ViewportTools._setOption
    def option(controller,key,value):
        if key==viewport_layers.MEASURE_KEY and hasattr(controller,'_su2_preview_layers'):
            return
        return set_option(controller,key,value)
    ViewportTools._setOption=option
    original_label=viewport_layers._label
    def overlay(text,position,color):
        original=original_label(text,position,color)
        if not su2_results.active(app.window):
            return original
        from vtkmodules.vtkRenderingCore import vtkTextActor
        actor=vtkTextActor()
        actor.SetInput(text)
        actor.SetTextProperty(original.GetTextProperty())
        actor.GetPositionCoordinate().SetCoordinateSystemToWorld()
        actor.GetPositionCoordinate().SetValue(*position)
        actor.PickableOff()
        return actor
    viewport_layers._label=overlay
    def preview_data(controller):
        window=app.window
        state=getattr(window,'su2_surface_view',None)
        if state and controller._owner is window.renderingView():
            return state[1][0].GetMapper().GetInput()
        return None
    original_sources=ViewportTools.sources
    def sources(controller):
        data=preview_data(controller)
        if data is not None:
            return [(data.GetPointData().GetScalars().GetName(),data)]
        rows=original_sources(controller)
        if su2_results.active(app.window):
            from su2flow_ui.volume_ops import VolumeRef
            single=len(app.window.su2_geometry[1].zones)==1
            text=('Internal mesh (element IDs)' if single else 'Internal mesh (merged zone numbering)')
            rows=[(text,value) if isinstance(value,VolumeRef) else (name,value) for name,value in rows]
        return rows
    ViewportTools.sources=sources
    from . import desktop_selection
    original=ViewportTools.selectionTargets
    def targets(controller,visibleOnly):
        data=preview_data(controller)
        if data is not None:
            return [data]
        window=app.window
        if visibleOnly and su2_results.active(window):
            overlay=desktop_selection.active_overlay(window,controller)
            if overlay is not None:
                moving = getattr(getattr(window,'su2_solution',None),'moving',False)
                return [desktop_selection.visible_target(controller,overlay,moving)]
        if (not visibleOnly and controller.graphic() is None and su2_results.active(window)
                and controller._owner is window.renderingView()
                and su2_results.region(window) in window.su2_blocks):
            return [window.su2_blocks[su2_results.region(window)]['internalMesh'].dataSet]
        return original(controller,visibleOnly)
    ViewportTools.selectionTargets=targets
    original_polygon=ViewportTools.selectPolygon
    def select(controller,polygon,visibleOnly=None,*,add=None):
        window=app.window
        visible=controller.selectVisibleOnly if visibleOnly is None else visibleOnly
        if (su2_results.active(window) and controller.graphic() is None and
                controller._owner is window.renderingView()):
            datasets=controller.selectionTargets(visible)
            if len(datasets)==1:
                preview=getattr(window,'su2_surface_view',None)
                overlay=preview[1][0] if preview else desktop_selection.active_overlay(window,controller)
                if add is None:
                    add=bool(controller._rw.interactor().GetShiftKey())
                    try:
                        return desktop_selection.selected(controller,polygon,datasets[0],visible,add,overlay,window)
                    except ValueError as exc:
                        controller._tell(str(exc))
                        return controller.selection
                return desktop_selection.selected(controller,polygon,datasets[0],visible,add,overlay,window)
        if add:
            from . import saved_views
            return saved_views.select(window,controller,polygon,visible,True)[0]
        controller._su2_selection=None
        return original_polygon(controller,polygon,visibleOnly)
    ViewportTools.selectPolygon=select
    original_polygon_async=ViewportTools.selectPolygonAsync
    async def select_async(controller,polygon,visibleOnly=None):
        visible=controller.selectVisibleOnly if visibleOnly is None else visibleOnly
        if not visible and controller._volumeRef() is not None:
            controller._su2_selection=None
        return await original_polygon_async(controller,polygon,visibleOnly)
    ViewportTools.selectPolygonAsync=select_async
    from .selection_worker import install as install_selection
    install_selection(ViewportTools)


def polygon(window,vertices,visible_only=False,add=False):
    if (type(visible_only) is not bool or type(add) is not bool or not isinstance(vertices,list) or len(vertices)<3
            or any(not isinstance(p,list) or len(p)!=2 or
                   any(type(c) not in (float,int) or not math.isfinite(c) for c in p)
                   for p in vertices)):
        raise ValueError('Use three or more finite [x, y] pixel positions.')
    controller=tools(window)
    if not visible_only and controller._volumeRef() is not None:
        # A graphic's volume can be in the data server. Its answer arrives later.
        if add:
            raise ValueError('Add to a selection on a single dataset.')
        async def wait():
            return _selection_size(await controller.selectPolygonAsync(vertices,False))
        return wait()
    return _selection_size(controller.selectPolygon(vertices,visible_only,add=add))


def _selection_size(data):
    if data is None:
        return dict(cells=0,points=0,bounds=None)
    return dict(cells=data.GetNumberOfCells(),points=data.GetNumberOfPoints(),
                bounds=list(data.GetBounds()))


def annotate(window,points,kind='distance'):
    if kind not in ('distance','angle') or not isinstance(points,list) or len(points)!=(2 if kind=='distance' else 3):
        raise ValueError('Choose two points for distance or three for angle, vertex second.')
    if tools(window).graphic() is not None:
        from . import saved_views
        return saved_views.annotate(window,points,kind)
    data=_measure(_pick_dataset(window),points)
    if min(data['segments'])==0:
        raise ValueError('Adjacent points must be distinct.')
    controller=tools(window)
    if controller._tool:
        raise ValueError('Finish the active viewport tool first.')
    controller.measurements.begin(kind)
    for point in data['coordinates']:
        text=controller.measurePoint(point)
    from .motion_rulers import remember
    remember(window,controller,points)
    return dict(**data,label=text)


def copy_target(window,copy_to,suffix):
    """Where a copy of a written file may go: a new file inside the saved project folder.

    Called before anything is written. A relative ``copy_to`` starts at the project folder."""
    from pathlib import Path
    project=getattr(window,'_project',None)
    if project is None or getattr(project,'isTempProject',False) or not project.path:
        raise ValueError('copy_to needs a saved project. Save the project first.')
    if not isinstance(copy_to,str) or not copy_to.strip() or not copy_to.isprintable():
        raise ValueError('copy_to is a file path inside the project folder.')
    root=Path(project.path).resolve(strict=True)
    target=(root/copy_to).resolve()            # follows links and ".."
    if not target.is_relative_to(root) or target==root:
        raise ValueError('copy_to must lie inside the project folder.')
    if target.relative_to(root).parts[0].casefold()=='su2runs':
        raise ValueError('copy_to: run folders are not changed. Choose another folder.')
    if target.suffix.lower()!=suffix:
        raise ValueError(f'copy_to must be a {suffix} file.')
    if target.exists():
        raise ValueError(f'copy_to: {target.name} exists. Choose another name.')
    return target


def keep_copy(source,target):
    """Copy ``source`` to the ``copy_target`` path. An existing file is never replaced."""
    target.parent.mkdir(parents=True,exist_ok=True)
    try:
        with open(target,'xb') as out:
            out.write(source.read_bytes())
    except FileExistsError:
        raise ValueError(f'copy_to: {target.name} exists. Choose another name.') from None
    return str(target)


def snapshot(window,options,copy_to=None):
    from pathlib import Path
    from uuid import uuid4
    from su2flow_ui.services.results.media_service import MediaService
    from su2flow_ui.services.results import result_files
    media=MediaService()
    root=Path(result_files.case_root()).resolve()
    folder=media.mediaRoot()
    if (folder is None or folder.resolve()!=root/'results'/'media'
            or not root.is_relative_to(Path(window._project.path).resolve(strict=True))):
        raise ValueError('Select a project with a local Results media directory.')
    target=None if copy_to is None else copy_target(window,copy_to,'.png')
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/('SU2Flow_'+uuid4().hex+'.png')
    command=next(c for c in operations() if c.id=='viewport.snapshot')
    with view_detail.full_detail(window.renderingView()):
        route(window,command)(path=str(path),**options)
    entry=next((e for e in media.entries() if e.path==path),None)
    if not entry or not entry.valid:
        raise ValueError('The viewport export did not create a valid media entry.')
    from .desktop_snapshot import remember
    copied={} if target is None else dict(copy=keep_copy(path,target))
    return dict(name=entry.name,path=str(path),dimensions=entry.dimensions,bytes=entry.size,id=str(entry.uid),
                **remember(window,entry,root/'results'/'media'),**copied)


def inspect_id(window,kind,index,highlight=False,centre=False):
    from su2flow_ui.view.results.graphics import viewport_geometry as geo
    from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
    preview=getattr(window,'su2_surface_view',None)
    if preview:
        data=preview[1][0].GetMapper().GetInput()
    else:
        grid(window)
        import su2_results
        data=window.su2_blocks[su2_results.region(window)]['internalMesh'].dataSet
    if kind not in ('point','cell') or type(index) is not int:
        raise ValueError('Specify a point or cell and its integer index.')
    if type(highlight) is not bool or type(centre) is not bool or (centre and not highlight):
        raise ValueError('Enable highlighting to centre the camera.')
    location=geo.idLocation(data,kind,index)
    if location is None:
        raise ValueError('Index outside the current mesh.')
    if highlight:
        _,rows=tools(window).showById(data,kind,index,centre=centre)
    else:
        rows=geo.fieldsById(data,kind,index)
    return dict(kind=kind,index=index,coordinates=list(location),
                fields=[dict(name=r.name,association=r.where,
                    components=[float(v) if math.isfinite(v) else None for v in r.components])
                    for r in rows])

