"""Adapt the existing Mesh Info and quality dialogs to native SU2 geometry."""
from shiboken6 import isValid
from PySide6.QtWidgets import QGroupBox,QFileDialog
from su2flow_ui.app import app
from su2flow_ui.commands.mesh import check_mesh as cmp
from su2flow_ui.view.main_window.menu.mesh.mesh_info_dialog import MeshInfoDialog
from su2flow_ui.view.main_window.menu.mesh.mesh_quality_dialog import MeshQualityDialog,openMeshQualityDialog
from core.su2_quality import measures
from .boundary_names import shown
from .face_quality import ANGLE_NOTE, diagnostics
from su2_results import active
from . import desktop_orientation as orientation
from .volume_service import beside,waiting

def geometry(window,region=''):
    if not active(window):
        raise ValueError('No active mesh.')
    zones=window.su2_geometry[1].zones
    if not region and len(zones)>1:
        raise ValueError('Select a mesh region.')
    for name,zone in zip(window.su2_blocks,zones):
        if not region or name==region:
            return name,zone
    raise ValueError('Unknown mesh region.')

def info(window):
    if not active(window):
        raise ValueError('Load a mesh first.')
    return size_report(window.su2_geometry[1].zones)

async def info_behind(window,**options):
    """The same report without holding the window. Refused when the mesh changed meanwhile."""
    if not active(window):
        raise ValueError('Load a mesh first.')
    mesh=window.su2_geometry
    report=await beside(size_report,list(mesh[1].zones),**options)
    if getattr(window,'su2_geometry',None) is not mesh:
        raise ValueError('The mesh changed. Open Mesh Info again.')
    return report

def size_report(zones):
    sizes=[]
    lower=[]
    upper=[]
    from core.mesh_faces import job
    for zone in zones:
        points,_,values=measures(zone)
        job().checkpoint()
        sizes.append(abs(values))
        lower.append(points.min(axis=0))
        upper.append(points.max(axis=0))
    import numpy as np
    return dict(dimension=zones[0].ndime if len({z.ndime for z in zones})==1 else None,
                cells=sum(len(v) for v in sizes),lower=np.min(lower,axis=0).tolist(),
                upper=np.max(upper,axis=0).tolist(),minimum=float(min(v.min() for v in sizes)),
                maximum=float(max(v.max() for v in sizes)),
                **({'native_fem':dict(zones[0].su2_fem)} if getattr(zones[0],'su2_fem',None) else {}))

def rows(d,non_orth,skew):
    result=cmp.CheckMeshResult(cells=d['cells'],faces=d['faces'],points=d['points'],
                               patches=d['patches'],regions=1,is2D=d['dimension']==2)
    for key,title in [('missing','Unmarked exterior faces'),('orphan','Invalid boundary faces'),
                      ('repeated','Duplicate boundaries'),('nonmanifold','Nonmanifold faces'),('duplicate_cells','Cells with duplicate connectivity'),
                      ('nonpositive','Nonpositive cell measures'),('reversed_winding','Inconsistent planar winding'),
                      ('degenerate','Undefined face intersections')]:
        result.rows.append(cmp.CheckRow('Topology and geometry',title,str(d[key]),'0',
            cmp.FAILED if d[key] else cmp.OK))
    kind='area' if result.is2D else 'signed volume'
    for key in ('minimum','maximum'):
        result.rows.append(cmp.CheckRow('Mesh coordinate units',key.title()+' '+kind,format(d[key],'.7g'),
                                        '> 0',cmp.OK if d[key]>0 else cmp.FAILED))
    for key,label,limit,count in [('max_nonorthogonal','Maximum angle (deg)',non_orth,'nonorthogonal'),
                                  ('max_skew','Maximum relative offset',skew,'skewed')]:
        value=d[key]
        result.rows.append(cmp.CheckRow('Internal faces',label,'N/A' if value is None else format(value,'.6g'),
            format(limit,'.6g'),cmp.WARN if d[count] or value is None else cmp.OK))
    faces=d["orientation"]["face_geometry"]
    same=faces["same_side"]
    result.rows.append(cmp.CheckRow('Internal faces','Same-side cells across planar faces',str(same),'0',
                                    cmp.FAILED if same else cmp.OK))
    if faces['quadrilaterals']:
        invalid=faces['invalid_quads']
        angle=faces['maximum_warpage_deg']
        result.rows.append(cmp.CheckRow('Quadrilateral faces','Folded or degenerate projections',
                                        str(invalid),'0',cmp.WARN if invalid else cmp.OK))
        result.rows.append(cmp.CheckRow('Quadrilateral faces','Maximum diagonal warpage (deg)',
                                        'N/A' if angle is None else format(angle,'.6g'),'Measured only',cmp.OK))
    shapes=d["orientation"]["cell_shapes"]
    if len(shapes['cells'])>1:
        if d['dimension']==3:
            broken=shapes['split_quads']
            result.rows.append(cmp.CheckRow('Mixed cells','Quadrilaterals facing two triangles',str(broken),'0',
                                            cmp.FAILED if broken else cmp.OK))
        for pair,row in shapes['ratios'].items():
            result.rows.append(cmp.CheckRow('Neighbour size ratio',pair,format(row['maximum'],'.6g'),'Measured only',cmp.OK))
        for kind,row in shapes['warpage'].items():
            result.rows.append(cmp.CheckRow('Maximum face warpage (deg)',kind,format(row['maximum_deg'],'.6g'),
                                            'Measured only',cmp.OK))
    elif shapes['maximum_ratio'] is not None:
        result.rows.append(cmp.CheckRow('Neighbour size ratio','All internal faces',format(shapes['maximum_ratio'],'.6g'),
                                        'Measured only',cmp.OK))
    corners=d["orientation"]["cells"]["corner_quality"]
    if corners['samples']:
        for key,label in [('mixed','Cells with mixed corner signs'),('singular','Cells with near-singular corners')]:
            count=len(corners[key])
            result.rows.append(cmp.CheckRow('3D cell corners',label,str(count),'0',cmp.FAILED if count else cmp.OK))
        result.rows.append(cmp.CheckRow('3D cell corners','Minimum normalized edge determinant',
                                        format(corners['minimum'],'.6g'),'Measured only',cmp.OK))
    inside=d["orientation"]["cells"]["inside"]
    if inside['checked']:
        for key,label in [('folded','Cells folded inside'),('undecided','Cells not decided')]:
            count=len(inside[key])
            result.rows.append(cmp.CheckRow('Inside of cells',label,str(count),'0',cmp.WARN if count else cmp.OK))
    orientation.add_rows(result,d["orientation"])
    for pair in d['periodic']:
        label=pair['owner']+' / '+pair['neighbour']
        value=pair['reason'] or f"{pair['points_per_side']} per side, max error {pair['max_distance']:.4g}"
        result.rows.append(cmp.CheckRow('Periodic pairs',label,value,'1e-6',cmp.OK if pair['matched'] else cmp.WARN))
    for row in d.get('sectors',()):
        text=f"{row['angle_deg']:.6g}°"
        if row['sectors']:
            text+=f" · {row['sectors']} sectors"
        if row['axis_nodes']:
            text+=f" · {row['axis_nodes']} axis nodes"
        result.rows.append(cmp.CheckRow('Rotating sectors',row['owner']+' / '+row['neighbour'],
            '. '.join([text,*row['advisories']]),'Advisory',cmp.WARN if row['advisories'] else cmp.OK))
    for text in d.get('pair_advisories',()):
        result.rows.append(cmp.CheckRow('Periodic pairs','Review',text,'Advisory',cmp.WARN))
    for row in d.get('disks',()):
        text=row.get('reason') or f"size {row['size']:.6g} · largest distance {row['largest_distance']:.4g}"
        result.rows.append(cmp.CheckRow('Actuator disks',row['owner']+' / '+row['neighbour'],
            '. '.join([text,*row['advisories']]),'Advisory',cmp.WARN if row.get('reason') or row['advisories'] else cmp.OK))
    for row in d.get('interfaces',()):
        text=row.get('reason')
        if not text:
            g=row['geometry']
            text=('matching points and faces' if g['conformal'] else 'different faces')+ \
                f" · covered {100*g['owner']['coverage']:.4g}% / {100*g['partner']['coverage']:.4g}%" \
                f" · largest gap {max(g['owner']['maximum_gap'],g['partner']['maximum_gap']):.4g}"
        result.rows.append(cmp.CheckRow('Zone interfaces',row['owner']+' / '+row['partner'],
            '. '.join([text,*row['advisories']]),'Advisory',cmp.WARN if row.get('reason') or row['advisories'] else cmp.OK))
    result.meshOkLine=not result.failedRows and not result.warnRows
    return result

def coupled(d,zones,index,spec):
    """Add periodic, actuator-disk and zone-interface geometry to the report of one zone."""
    from .interface_checks import check_disks,check_interfaces,computed,scope_of
    from .periodic import advisories
    scope=scope_of(spec,index,len(zones))
    zones=computed(zones,spec)
    d['pair_advisories']=advisories(zones[index],spec['periodic'].get(scope,()))
    d['disks']=check_disks(zones[index],spec['disks'].get(scope,()))
    names={m.name for m in zones[index].markers}
    mine=dict(spec,interfaces=[row for row in spec['interfaces'] if names.intersection(row[0])])
    d['interfaces']=check_interfaces(zones,mine)
    return d

def highlight(window,name,ids):
    from vtkmodules.vtkCommonCore import vtkIdList
    from vtkmodules.vtkFiltersCore import vtkExtractCells
    from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter
    from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper
    view=window.renderingView()
    if getattr(window,'su2_highlight',None) is not None:
        view.removeActor(window.su2_highlight)
        window.su2_highlight=None
    if not ids:
        view.refresh()
        return None
    selected=vtkIdList()
    for i in ids:
        selected.InsertNextId(i)
    extract=vtkExtractCells()
    extract.SetInputData(window.su2_blocks[name]['internalMesh'].dataSet)
    extract.SetCellList(selected)
    surface=vtkGeometryFilter()
    surface.SetInputConnection(extract.GetOutputPort())
    surface.Update()
    mapper=vtkPolyDataMapper()
    mapper.SetInputData(surface.GetOutput())
    mapper.ScalarVisibilityOff()
    actor=vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().SetColor(1,.13,.04)
    actor.GetProperty().SetRepresentationToWireframe()
    actor.GetProperty().SetLineWidth(2)
    from widgets.rendering.tool_marks import mark
    window.su2_highlight=mark(actor)
    view.addActor(actor)
    view.refresh()
    return surface.GetOutput()

def install():
    from su2flow_ui.mesh.mesh_model import MeshModel
    original_check=MeshModel._checkMesh
    async def check_model(model):
        if not active(app.window) or app.meshModel() is not model:
            return await original_check(model)
        report=await info_behind(app.window)
        model._numCells=report['cells']
        if report['dimension']==3:
            model._smallestCellVolume=report['minimum']
            model._largestCellVolume=report['maximum']
        else:
            model._checkMeshFailure='Use Mesh Info for planar areas or mixed dimensions.'
    MeshModel._checkMesh=check_model
    update=MeshInfoDialog._updateValues
    async def native_info(dialog):
        if not active(app.window):
            return await update(dialog)
        ui=dialog._ui
        try:
            with waiting(dialog,'Mesh Info','Measuring the cells…') as (cancel,progress):
                report=await info_behind(app.window,cancel=cancel,progress=progress)
            from .mesh_scale import us
            document=getattr(app.window,'su2_document',None)
            unit='in' if us(document and document.session.case) else 'm'
            for label,text in ((ui.label_3,'Min'),(ui.label_4,'Max'),(ui.label_39,'Length')):
                label.setText(f'{text} ({unit})')
            for i,axis in enumerate('xyz'):
                lo,hi=report['lower'][i],report['upper'][i]
                for k,value in (('Min',lo),('Max',hi),('Len',hi-lo)):
                    getattr(ui,axis+k).setText(f'{value:.6g}')
            ui.numCells.setText(f"{report['cells']:,}")
            kind={2:'Area',3:'Volume'}.get(report['dimension'],'Mixed dimensions')
            for label,field,name,key in ((ui.label_5,ui.largestVolume,'Largest','maximum'),
                                         (ui.label_10,ui.smallestVolume,'Smallest','minimum')):
                power={2:'²',3:'³'}.get(report['dimension'],'')
                label.setText(f'{name} cell · {kind} ({unit}{power})' if power else f'{name} cell · {kind}')
                field.setText(f'{report[key]:.6g}' if report['dimension'] else 'N/A')
        except Exception as exc:
            if isValid(dialog):         # closed meanwhile
                dialog._showFailure(str(exc))
        finally:
            if isValid(dialog):
                ui.buttonOk.setEnabled(True)
    MeshInfoDialog._updateValues=native_info
    init=MeshQualityDialog.__init__
    def setup(dialog,*args,**kwargs):
        dialog._su2_source=app.window.su2_geometry if active(app.window) else None
        init(dialog,*args,**kwargs)
        if dialog._su2_source is None:
            return
        dialog.setWindowTitle('Mesh quality')
        box=dialog.findChild(QGroupBox,'shell.meshQuality.optionsGroup')
        box.setTitle('Geometry checks')
        form=box.layout().itemAt(0).layout()
        form.labelForField(dialog._nonOrth).setText('Internal face angle threshold')
        form.labelForField(dialog._skew).setText('Skewness threshold')
        dialog._nonOrth.setToolTip(ANGLE_NOTE)
        form.labelForField(dialog._nonOrth).setToolTip(ANGLE_NOTE)
        dialog._skew.setToolTip('Face centre offset from the line joining cell centres, divided by centre spacing.')
        dialog._highlight.setText('Highlight flagged cells and offer surface export')
        dialog._run.setText('Run mesh checks')
        from PySide6.QtWidgets import QPushButton,QMessageBox
        from .desktop_api import Commands
        def record():
            try:
                api=Commands(app.window)
                changes=api.execute('mesh.record_quality')['changes']
                if not changes:
                    QMessageBox.information(dialog,'Quality output','Quality fields are already requested.')
                    return
                lines=[f'{k} = {v}' for k,v in changes.items()]
                answer=QMessageBox.question(dialog,'Quality output',
                    'Include dual control-volume quality fields on the next run? '
                    'Full restart files can require more space.\n\n'+ANGLE_NOTE+'\n\n'+'\n'.join(lines))
                if answer==QMessageBox.Yes:
                    api.execute('mesh.record_quality',apply=True)
                    dialog._summary.setText('Next run will include mesh quality in restart output.')
            except Exception as exc:
                QMessageBox.warning(dialog,'Quality output',shown(exc))
        dialog._record_quality=QPushButton('Record quality on next run…')
        dialog._record_quality.setToolTip(ANGLE_NOTE)
        dialog._record_quality.clicked.connect(record)
        form.addRow(dialog._record_quality)
        orientation.controls(dialog,form)
        dialog._region.clear()
        for name in app.window.su2_blocks:
            dialog._region.addItem(name,name)
        form.setRowVisible(dialog._region,dialog._region.count()>1)
        from PySide6.QtWidgets import QHeaderView
        table=dialog._table
        header=table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(72)
        table.setColumnWidth(0,230)
        header.setSectionResizeMode(1,QHeaderView.Stretch)
        for index in (2,3):
            header.setSectionResizeMode(index,QHeaderView.ResizeToContents)
        table.setWordWrap(True)
        table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        dialog._updatePreview()
        from su2flow_ui.view.widgets.fit_height import fitHeight
        fitHeight(dialog)
    MeshQualityDialog.__init__=setup
    argv=MeshQualityDialog.argv
    def preview(dialog):
        if dialog._su2_source is None:
            return argv(dialog)
        return ['SU2Flow offline geometry',str(dialog._region.currentData() or ''),
                'angle',str(dialog._nonOrth.value()),'skew',str(dialog._skew.value())]
    MeshQualityDialog.argv=preview
    run=MeshQualityDialog.runNow
    async def check(dialog):
        if dialog._su2_source is None:
            return await run(dialog)
        if dialog._busy:
            return dialog.lastResult
        window=app.window
        dialog._busy=True
        dialog._run.setEnabled(False)
        try:
            if getattr(window,'su2_geometry',None) is not dialog._su2_source:
                raise ValueError('The mesh changed. Reopen the quality dialog.')
            opts=dialog.values()
            name,zone=geometry(window,opts['region'])
            params=orientation.options(window,name)
            from .interface_checks import snapshot
            zones=list(window.su2_geometry[1].zones)
            index=next(i for i,z in enumerate(zones) if z is zone)
            coupling=snapshot(window.su2_document.session.case)
            def examine():
                found=diagnostics(zone,opts['non_orth'],opts['skew'],**params)
                return coupled(found,zones,index,coupling)
            with waiting(dialog,'Mesh Quality','Checking the mesh…') as (cancel,progress):
                d=await beside(examine,cancel=cancel,progress=progress)
            if params!=orientation.options(window,name) or coupling!=snapshot(window.su2_document.session.case):
                raise ValueError('Boundary settings changed. Repeat the check.')
            if getattr(window,'su2_geometry',None) is not dialog._su2_source:
                raise ValueError('The mesh changed. Reopen the quality dialog.')
            report=d['orientation']
            orientation.update(dialog,name,report,params)
            result=rows(d,opts['non_orth'],opts['skew'])
            result.zone=(dialog._su2_source,index,len(zones))     # the status bar keeps the worst zone
            dialog._show(result)
            table=dialog._table
            for row in range(table.rowCount()):
                for col in range(table.columnCount()):
                    item=table.item(row,col)
                    if item is not None:
                        item.setToolTip(item.text())
            dialog._summary.setText(dialog._summary.text()+f" · {len(d['flagged_cells'])} flagged cells · {report['flips']} reversed boundary faces · offline only")
            dialog.lastLog=dialog._summary.text()
            window.appendConsole(''+name+' · '+dialog.lastLog+'\n')
            cmp.publishResult(result)
            dialog.checked.emit(result)
            surface=highlight(window,name,d['flagged_cells'] if opts['write_surfaces'] else [])
            if surface is not None:
                path,_=QFileDialog.getSaveFileName(dialog,'Save flagged cell surfaces','flagged.vtp','VTK (*.vtp)')
                if path:
                    from vtkmodules.vtkIOXML import vtkXMLPolyDataWriter
                    writer=vtkXMLPolyDataWriter()
                    writer.SetFileName(path)
                    writer.SetInputData(surface)
                    if not writer.Write() or writer.GetErrorCode():
                        raise OSError('Cannot save flagged surfaces.')
            return result
        except Exception as exc:
            if not isValid(dialog):         # closed meanwhile
                return None
            dialog._summary.setText(shown(exc))
            dialog._export.setEnabled(False)
        finally:
            if isValid(dialog):
                dialog._busy=False
                dialog._run.setEnabled(True)
    MeshQualityDialog.runNow=check
