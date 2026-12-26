"""Present SU2 winding diagnostics using the original quality table and viewport."""
from PySide6.QtWidgets import QComboBox,QPushButton
from su2flow_ui.app import app
from su2flow_ui.commands.mesh import check_mesh as cmp
from .boundary_orientation import settings

CELL_LABELS={'flip':'Reversed cells','inconsistent':'Inconsistent cell orientation tests',
             'flat':'Flat cell orientation tests'}


def options(window,region=''):
    """The settings of the configuration that describes this zone. Without linked zones that is the master."""
    from .desktop_quality import geometry
    from .interface_checks import scope_of
    from .mesh_scale import us
    from .periodic import records
    case=window.su2_document.session.case
    scope='master'
    if case.zone_scopes():
        zones=window.su2_geometry[1].zones
        zone=geometry(window,region)[1]
        index=next(i for i,z in enumerate(zones) if z is zone)
        scope=scope_of(dict(scopes=case.zone_scopes()),index,len(zones)) or scope
    found=dict(settings(case,scope),periodic=records(case,scope))
    return dict(found,us=True) if us(case,scope) else found


def add_rows(result,report):
    def row(label,count,status,limit='0'):
        result.rows.append(cmp.CheckRow(group,label,str(count),limit,status if count else cmp.OK))
    mode='YES' if report['reorient'] else 'NO'
    cells=report['cells']
    group='Cell orientation'
    row('Reversed cells',len(cells['flip']),cmp.WARN)
    row('Expected cell corrections',cells['expected_flips'],cmp.OK,'Auto '+mode)
    row('Inconsistent cell orientation tests',len(cells['inconsistent']),cmp.FAILED)
    row('Flat cell orientation tests',len(cells['flat']),cmp.FAILED)
    group='Boundary orientation'
    row('Reversed faces',report['flips'],cmp.WARN)
    row('Expected solver corrections',report['expected_flips'],cmp.OK,'Auto '+mode)
    row('Ambiguous quadrilaterals',report['ambiguous'],cmp.WARN)
    row('Flat orientation tests',report['flat'],cmp.WARN)
    row('No unique owner',report['unmatched'],cmp.FAILED)
    for marker in report['markers']:
        if marker['skipped']:
            row(marker['name'],marker['faces'],cmp.OK,'Internal · skipped')
        else:
            row(marker['name']+' · reversed',len(marker['flip']),cmp.WARN)


def show(window,region,report,marker=None):
    from vtkmodules.vtkCommonDataModel import vtkPolyData,vtkCellArray
    from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
    from .desktop_quality import geometry,highlight
    name,zone=geometry(window,region)
    if marker is not None and marker not in {m.name for m in zone.markers}:
        raise ValueError('Unknown boundary.')
    connectivity=vtkCellArray()
    for item,source in zip(report['markers'],zone.markers,strict=True):
        if marker is not None and source.name!=marker:
            continue
        for index in item['affected']:
            ids=source.cells[index][1:]
            connectivity.InsertNextCell(len(ids),ids)
    highlight(window,name,[])
    count=connectivity.GetNumberOfCells()
    if count:
        surface=vtkPolyData()
        surface.SetPoints(window.su2_blocks[name]['internalMesh'].dataSet.GetPoints())
        if zone.ndime==2:
            surface.SetLines(connectivity)
        else:
            surface.SetPolys(connectivity)
        mapper=vtkPolyDataMapper()
        mapper.SetInputData(surface)
        actor=vtkActor()
        actor.SetMapper(mapper)
        actor.PickableOff()
        actor.GetProperty().SetColor(1,.28,.04)
        actor.GetProperty().SetRepresentationToWireframe()
        actor.GetProperty().SetLineWidth(4)
        actor.GetProperty().LightingOff()
        from widgets.rendering.tool_marks import mark
        window.su2_highlight=mark(actor)
        window.renderingView().addActor(actor)
        window.renderingView().refresh()
    return count


def controls(dialog,form):
    dialog.orientation_marker=QComboBox()
    dialog.orientation_view=QPushButton('Highlight boundary faces')
    dialog.orientation_view.setToolTip('Highlight affected boundary faces or cells after running checks.')
    form.addRow(dialog.orientation_view,dialog.orientation_marker)
    def button_text():
        return 'Highlight cells' if isinstance(dialog.orientation_marker.currentData(),dict) else 'Highlight boundary faces'
    def toggle():
        from .desktop_quality import highlight
        window=app.window
        state=dialog.orientation_result
        if (not state or getattr(window,'su2_geometry',None) is not dialog._su2_source
                or dialog.values()['region']!=state[0] or options(window,state[0])!=state[2]):
            dialog._summary.setText('Run the mesh checks again for the active mesh and settings.')
            return
        actor=getattr(dialog,'orientation_actor',None)
        if actor is not None and getattr(window,'su2_highlight',None) is actor:
            highlight(window,None,[])
            dialog.orientation_actor=None
            dialog.orientation_view.setText(button_text())
            return
        chosen=dialog.orientation_marker.currentData()
        if isinstance(chosen,dict):
            key=chosen['cells']
            ids=state[1]['cells'][key]
            highlight(window,state[0],ids)
            count=len(ids)
            target=CELL_LABELS[key]
            label='cells'
        else:
            count=show(window,state[0],state[1],chosen)
            target=chosen+' · reversed' if chosen else 'Reversed faces'
            label='boundary faces'
        dialog.orientation_actor=getattr(window,'su2_highlight',None)
        for i in range(dialog._table.rowCount()):
            item=dialog._table.item(i,0)
            if item and item.text()==target:
                dialog._table.scrollToItem(item)
                break
        clear='Clear cell highlight' if label=='cells' else 'Clear boundary highlight'
        dialog.orientation_view.setText(clear if count else button_text())
        dialog._summary.setText(f'{count} {label} highlighted · mesh unchanged')
    dialog.orientation_result=None
    dialog.orientation_view.clicked.connect(toggle)
    def release(*_):
        from .desktop_quality import highlight
        window=app.window
        actor=getattr(dialog,'orientation_actor',None)
        if actor is not None and getattr(window,'su2_highlight',None) is actor:
            highlight(window,None,[])
        dialog.orientation_actor=None
        dialog.orientation_view.setText(button_text())
    dialog.orientation_marker.currentIndexChanged.connect(release)
    dialog.finished.connect(release)


def update(dialog,region,report,params):
    dialog.orientation_result=(region,report,params)
    box=dialog.orientation_marker
    box.clear()
    box.addItem('All affected boundaries',None)
    for m in report['markers']:
        if m['affected']:
            box.addItem(f"{m['name']} ({len(m['affected'])})",m['name'])
    for key,label in CELL_LABELS.items():
        count=len(report['cells'][key])
        if count:
            box.addItem(f'{label} ({count})',{'cells':key})
