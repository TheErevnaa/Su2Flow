"""Temporary surface rendering on the original viewport with reversible camera state."""
from .sensitivity import load,select_marker


def _reset_readout(tools):
    tools.cancelTool()
    probe=tools._pickController()
    if probe is not None:
        probe._clearReadout()
        if probe.valuesDialog() is not None:
            probe.valuesDialog().close()
    if tools._findDialog is not None:
        tools._findDialog.close()
        tools._findDialog=None


def _preview_layers(window,opening):
    """Keep temporary marks separate from the project's original VTK actors."""
    from su2flow_ui.view.results.graphics.viewport_interaction import toolsOf
    from su2flow_ui.view.results.graphics.viewport_layers import HighlightLayer, MeasurementLayer
    tools=toolsOf(window.renderingView())
    if tools is None:
        return
    saved=getattr(tools,'_su2_preview_layers',None)
    if not opening and saved is None:
        return
    _reset_readout(tools)
    dialog=tools._selectionDialog
    # A zone switch can keep the same blocks while replacing the selected solution.
    scope=(getattr(window,'su2_base',None),getattr(window,'su2_blocks',None),
           getattr(window,'su2_solution',None),tools.graphic())
    if opening:
        tools._su2_preview_layers=(scope,tools.measurements,tools.highlight,tools.selection,
                                   getattr(tools,'_su2_selection',None),
                                   dialog is not None and dialog.isVisible())
        tools.measurements=MeasurementLayer(tools.renderer())
        tools.highlight=HighlightLayer(tools.renderer())
        tools.selection=tools._su2_selection=None
        show=False
    else:
        tools.measurements.clear()
        tools.highlight.clear()
        old,tools.measurements,tools.highlight,tools.selection,tools._su2_selection,show=saved
        del tools._su2_preview_layers
        if any(a is not b for a,b in zip(old,scope)):
            tools.measurements.clear()
            tools.highlight.clear()
            tools.selection=tools._su2_selection=None
            show=False
    if dialog is not None:
        dialog.setSummary(*tools.selectionSummary())
        dialog.setVisible(show)
    tools.selectionChanged.emit(tools.selection)


def clear(window):
    state=window.__dict__.pop('su2_surface_view',None)
    if state is None:
        return False
    renderer,props,hidden,camera=state
    for prop in props:
        renderer.RemoveViewProp(prop)
    for prop in hidden:
        if renderer.HasViewProp(prop):
            prop.VisibilityOn()
    shown=renderer.GetActiveCamera()
    shown.DeepCopy(camera)
    shown._ffStraight=getattr(camera,'_ffStraight',None)
    _preview_layers(window,False)
    window.renderingView().refresh()
    return True


def show(window,root,name,field,percentile=100,marker=None,choose=None):
    import numpy as np
    if type(percentile) not in (int,float) or not 0<percentile<=100:
        raise ValueError('Use a percentile above zero and at most 100.')
    source=load(root,name,field)
    if choose is not None and len(source[0]['markers'])>1:
        marker,accepted=choose(source[0]['markers'])
        if not accepted:
            return None
    report,coords,faces,values,indices=select_marker(source,marker)
    return render(window,report,coords,faces,values,indices,percentile)


def ffd(window,root,name,percentile=100,field='GRADIENT'):
    import numpy as np
    from .ffd_results import load as gradient
    if type(percentile) not in (int,float) or not 0<percentile<=100:
        raise ValueError('Use a percentile above zero and at most 100.')
    result=gradient(root,name,field)
    coords=np.asarray([row['xyz'] for row in result['rows']])
    values=np.asarray([row['gradient'] for row in result['rows']])
    report=dict(result,markers=sorted({row['box'] for row in result['rows']}),
                dimension=result.get('dimension',3),points=len(values),
                minimum=float(values.min()),maximum=float(values.max()))
    indices=np.asarray([row.get('csv_row',i) for i,row in enumerate(result['rows'])],dtype=np.int64)
    return render(window,report,coords,result['edges'],values,indices,percentile)


def _legend_places():
    """Colour legend and title inside the part of the view the panels leave free."""
    from su2flow_ui.view.results.graphics.view_corners import freeArea
    left,bottom,right,top=freeArea()
    width,height=right-left,top-bottom
    return ((left+.84*width,bottom+.29*height),(.14*width,.42*height),(left+.035*width,bottom+.88*height))


def render(window,report,coords,faces,values,indices,percentile):
    import numpy as np
    from vtkmodules.vtkCommonCore import vtkPoints,vtkLookupTable
    from vtkmodules.vtkCommonDataModel import vtkCellArray,vtkPolyData
    from vtkmodules.vtkRenderingCore import vtkActor,vtkPolyDataMapper,vtkCamera,vtkTextActor
    from vtkmodules.vtkRenderingAnnotation import vtkScalarBarActor
    from vtkmodules.util.numpy_support import numpy_to_vtk
    field=report['field']
    name=report['table']
    lattice='edges' in report
    points=vtkPoints()
    points.SetData(numpy_to_vtk(coords,deep=True))
    surface=vtkPolyData()
    surface.SetPoints(points)
    cells=vtkCellArray()
    for ids in faces:
        cells.InsertNextCell(len(ids),ids)
    planar=report['dimension']==2
    if lattice:
        verts=vtkCellArray()
        for i in range(len(values)):
            verts.InsertNextCell(1,(i,))
        surface.SetVerts(verts)
        surface.SetLines(cells)
        for label,key in (('VARIABLE','variable'),('IJK','ijk'),('DIRECTION','direction')):
            extra=numpy_to_vtk(np.array([row[key] for row in report['rows']]),deep=True)
            extra.SetName(label)
            surface.GetPointData().AddArray(extra)
    elif planar:
        surface.SetLines(cells)
    else:
        surface.SetPolys(cells)
    array=numpy_to_vtk(values,deep=True)
    array.SetName(field)
    surface.GetPointData().SetScalars(array)
    rows=numpy_to_vtk(indices,deep=True)
    rows.SetName('CSV_Row')
    surface.GetPointData().AddArray(rows)
    extent=float(np.percentile(np.abs(values),percentile)) or float(np.abs(values).max()) or 1.
    report.update(limit=extent,percentile=percentile,saturated=int(np.count_nonzero(np.abs(values)>extent)))
    lut=vtkLookupTable()
    lut.SetNumberOfTableValues(257)
    unsigned=not lattice and report['minimum']>=0 and not field.startswith(('Surface_Sensitivity','Sensitivity_','Adjoint_'))
    lower=report['minimum'] if unsigned and report['minimum']<extent else (-extent if not unsigned else 0.)
    report['color_range']=[lower,extent]
    lut.SetTableRange(lower,extent)
    lut.Build()
    if unsigned:
        lut.SetHueRange(.667,0)
        lut.Build()
    for i in range(0 if unsigned else 257):
        t=(i-128)/128
        # Signed blue, neutral and red with a fixed zero midpoint.
        end=(.06,.38,1.) if t<0 else (1.,.14,.05)
        lut.SetTableValue(i,*(.94+(c-.94)*abs(t) for c in end),1.)
    mapper=vtkPolyDataMapper()
    mapper.SetInputData(surface)
    mapper.SetLookupTable(lut)
    mapper.UseLookupTableScalarRangeOn()
    mapper.InterpolateScalarsBeforeMappingOn()
    actor=vtkActor()
    actor.SetMapper(mapper)
    actor.GetProperty().LightingOff()
    actor.GetProperty().SetLineWidth(1 if lattice else 7)
    bounds=surface.GetBounds()
    if lattice:
        actor.GetProperty().SetPointSize(1)
        actor.GetProperty().SetRepresentationToWireframe()
        actor.GetProperty().SetColor(.58,.66,.75)
        actor.GetProperty().SetOpacity(.52)
        mapper.ScalarVisibilityOff()
        from vtkmodules.vtkFiltersSources import vtkSphereSource
        from vtkmodules.vtkRenderingCore import vtkGlyph3DMapper
        sphere=vtkSphereSource()
        radius=surface.GetLength()*(.02 if planar and len(values)==2 else .008)
        if len(values)==1 and report.get('lattice_extent',0)>0:
            # A single selected control has zero span. Size it from the
            # original box and frame the glyph without adding dummy points.
            radius=report['lattice_extent']*.008
            bounds=tuple(c+offset for c in coords[0] for offset in (-6*radius,6*radius))
        sphere.SetRadius(radius)
        sphere.SetPhiResolution(14)
        sphere.SetThetaResolution(18)
        glyphs=vtkGlyph3DMapper()
        glyphs.SetSourceConnection(sphere.GetOutputPort())
        glyphs.SetInputData(surface)
        glyphs.ScalingOff()
        glyphs.SetLookupTable(lut)
        glyphs.UseLookupTableScalarRangeOn()
        dots=vtkActor()
        dots.SetMapper(glyphs)
        dots.GetProperty().SetAmbient(.55)
        dots.GetProperty().SetDiffuse(.45)
        if planar:
            # Preserve the signed lookup colour even near zero, where a lit
            # sphere's centre can saturate to white on the flat XY view.
            dots.GetProperty().LightingOff()
        # Native object picks must hit the rendered sphere, even off the thin
        # lattice line. Probe and ruler picks stay scoped to the data actor.
        dots.PickableOn()
    corner,size,heading=_legend_places()
    legend=vtkScalarBarActor()
    legend.SetLookupTable(lut)
    legend.SetNumberOfLabels(5)
    legend.SetPosition(*corner)
    legend.SetWidth(size[0])
    legend.SetHeight(size[1])
    legend.UnconstrainedFontSizeOn()
    title=vtkTextActor()
    detail=f"Range {report['minimum']:.5g} to {report['maximum']:.5g}"
    if lattice and len(values)==1 and 'csv_row' in report['rows'][0]:
        labels='ij' if planar else 'ijk'
        position='    '.join(f'{key} = {n}' for key,n in zip(labels,report['rows'][0]['ijk'],strict=True))
        detail=f"Gradient {values[0]:+.7g}    |    {position}"
    if percentile<100:
        detail+=f"    |    P{percentile:g} of absolute values    |    {report['saturated']} saturated"
    title.SetInput(field+'   ·   '+', '.join(report['markers'])+'\n'+detail+'\n'+name)
    title.GetPositionCoordinate().SetCoordinateSystemToNormalizedViewport()
    title.SetPosition(*heading)
    for text in (title.GetTextProperty(),legend.GetLabelTextProperty()):
        text.SetFontSize(15)
        text.ItalicOff()
        text.BoldOff()
        text.ShadowOff()
        text.SetBackgroundColor(.04,.06,.09)
        text.SetBackgroundOpacity(.85)
    view=window.renderingView()
    renderer=view.view().renderer()
    clear(window)
    camera=renderer.GetActiveCamera()
    saved=vtkCamera()
    saved.DeepCopy(camera)
    saved._ffStraight=getattr(camera,'_ffStraight',None)
    camera._ffStraight=None
    hidden=[prop for prop in renderer.GetViewProps() if prop.GetVisibility()]
    props=(actor,legend,title,dots) if lattice else (actor,legend,title)
    window.su2_surface_view=(renderer,props,hidden,saved)
    try:
        _preview_layers(window,True)
        for prop in hidden:
            prop.VisibilityOff()
        for prop in props:
            renderer.AddViewProp(prop)
        camera.SetFocalPoint(0,0,0)
        camera.SetPosition(*((0,0,1) if planar else (1,-1,1)))
        camera.SetViewUp(*((0,1,0) if planar else (0,0,1)))
        camera.ParallelProjectionOn()
        renderer.ResetCamera(bounds)
        # Leave space beside the outermost planar point for the colour legend.
        camera.Zoom(.57 if lattice and planar and len(values)>1 else .67)
        renderer.ResetCameraClippingRange()
        view.refresh()
    except Exception:
        clear(window)
        raise
    return report

