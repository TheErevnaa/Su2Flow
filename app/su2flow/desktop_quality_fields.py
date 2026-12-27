"""Serve static SU2 cell diagnostics to Results, the canvas and the local API."""
from pathlib import Path
import numpy as np
import qasync
from PySide6.QtWidgets import QMessageBox
from vtkmodules.util.numpy_support import numpy_to_vtk,vtk_to_numpy
from core.mesh_arrays import CellTable
from core.mesh_faces import job,table
from su2flow_ui.app import app
from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
from su2flow_ui.services.results import mesh_quality_fields as quality, result_files
from su2flow_ui.services.results.results_service import ResultsService
from .boundary_names import shown
from .quality_fields import prepared_fields,left_of
from .volume_service import beside,waiting
import su2_results


def zone_of(window):
    if not su2_results.active(window) or len(window.su2_geometry[1].zones)!=1:
        raise ValueError('Open a single-zone mesh to generate quality fields.')
    return window.su2_geometry[1].zones[0]


def names(window):
    cache=getattr(window,'su2_quality_cache',None)
    return list(cache[3]) if cache and cache[0] is zone_of(window) else []


def label(key):
    """The name of a cell field for the user. Projects, graphics and the API keep the key."""
    from su2flow_ui.base.field import MESH_QUALITY_FIELDS
    return next((field.text for field in MESH_QUALITY_FIELDS if field.fileName==key),key)


def offered(window,written):
    """Quality fields the contour editors list. None are written to a time folder by SU2Flow."""
    if not su2_results.active(window):
        return written()
    from su2flow_ui.case_io.solver_field import MESH_QUALITY_FIELDS
    if len(window.su2_geometry[1].zones)!=1:
        return []
    made=names(window)
    return [field for field in MESH_QUALITY_FIELDS if field.fileName in made]


def redraw(window,targets):
    """Drop display copies made before the new cell arrays existed."""
    from . import desktop_volume
    for blocks in targets:
        getattr(blocks,'derived',{}).clear()
    snapshot=getattr(window,'su2_snapshot',None)
    frames=getattr(snapshot,'frames',None)
    if isinstance(frames,su2_results.DisplayFrames):
        frames.built.clear()
    elif isinstance(frames,dict):
        snapshot.frames={0.:su2_results.display(window.su2_blocks)}
    desktop_volume.clear()
    su2_results.CaseReader()._needsSetup=True


def patch_indices(poly,marker,owners):
    # The SU2 loader compacts patch points in global ID order. Resolve faces
    # by connectivity because VTK may reorder mixed triangles and quads.
    cells=table(marker.cells)
    ids=np.unique(cells.connectivity)
    if len(ids)!=poly.GetNumberOfPoints() or len(marker.cells)!=poly.GetNumberOfCells():
        raise ValueError(f'Cannot map boundary {marker.name} to faces.')
    parts=[]
    for cells in (poly.GetVerts(),poly.GetLines(),poly.GetPolys(),poly.GetStrips()):    # the order of the cell IDs
        count=cells.GetNumberOfCells()
        if count:
            offsets=vtk_to_numpy(cells.GetOffsetsArray()).astype(np.int64)
            nodes=ids[vtk_to_numpy(cells.GetConnectivityArray())]
            parts.append(owners.cells(CellTable(np.zeros(count,dtype=np.int64),offsets,nodes)))
    return np.concatenate(parts) if parts else np.empty(0,dtype=np.int64)


def attach(blocks,cache):
    zone,arrays,indices,keys=cache
    region=blocks[DEFAULT_REGION_NAME]
    datasets=[(region['internalMesh'].dataSet,slice(None))]
    datasets.extend((region['boundary'][name].dataSet,index) for name,index in indices.items())
    for data,index in datasets:
        for name in keys:
            values=arrays[name][index]
            if data.GetNumberOfCells()!=len(values):
                raise ValueError('Mesh changed during quality field generation.')
            array=numpy_to_vtk(values,deep=True)
            array.SetName(name)
            data.GetCellData().AddArray(array)
        data.Modified()


def patches(window,zone,owners):
    """The mesh cell at each cell of the drawn boundary surfaces."""
    drawn=window.su2_blocks[DEFAULT_REGION_NAME]['boundary']
    return {m.name:patch_indices(drawn[m.name].dataSet,m,owners) for m in zone.markers}


def _reorient(window):
    return window.su2_document.session.case.get('REORIENT_ELEMENTS','master').value is not False


async def make(window,fields=None,progress=None,cancel=None):
    """``generate`` with the computation beside the window. Cancel and a changed mesh store nothing."""
    zone,prepared=zone_of(window),None
    if not names(window):
        if fields is not None:
            _chosen(fields)
        blocks,reorient=window.su2_blocks,_reorient(window)

        def compute():
            arrays,owners,flipped=prepared_fields(zone,reorient)
            job().checkpoint()
            return arrays,patches(window,zone,owners),flipped
        prepared=await beside(compute,progress=progress,cancel=cancel)
        if app.window is not window or not su2_results.active(window) or zone_of(window) is not zone:
            raise ValueError('Mesh changed while computing quality fields.')
        if window.su2_blocks is not blocks or _reorient(window)!=reorient:
            raise ValueError('The result or settings changed while computing quality fields. Repeat it.')
    return generate(window,fields,prepared)


def _chosen(fields):
    if not isinstance(fields,(list,tuple)) or not fields or any(k not in quality.FIELDS for k in fields):
        raise ValueError('Select one or more quality fields.')


def generate(window,fields=None,prepared=None,notify=True,restored_count=0):
    zone=zone_of(window)
    if fields is None:
        fields=list(quality.FIELDS)
    _chosen(fields)
    keys=tuple(dict.fromkeys([*names(window),*fields]))
    if names(window):
        _,arrays,indices,_=window.su2_quality_cache
        flipped=window.su2_quality_reoriented
    else:
        arrays,owners,flipped=(prepared if prepared is not None else
                              prepared_fields(zone,_reorient(window) or restored_count>0))
        if restored_count and flipped!=restored_count:
            raise ValueError('Saved mesh quality orientation count no longer matches the mesh.')
        indices=owners if isinstance(owners,dict) else patches(window,zone,owners)
    if flipped and not _reorient(window) and not restored_count:
        raise ValueError('Reversed cells with REORIENT_ELEMENTS disabled. Run Mesh Check.')
    cache=(zone,arrays,indices,keys)
    frames=getattr(window,'su2_frames',None)
    if not frames:
        targets=[window.su2_blocks]
    elif hasattr(frames,'resident'):    # other frames get these fields when they load
        targets=list(frames.resident().values())
    else:
        targets=list(frames.values())
    for blocks in targets:
        attach(blocks,cache)
    redraw(window,targets)
    window.su2_quality_cache=cache
    window.su2_quality_reoriented=flipped
    if hasattr(frames,'changed'):
        frames.changed()
    if flipped:
        window.appendConsole(f'Mesh quality · reoriented {flipped} cells for static diagnostics only. Original mesh unchanged.\n')
    left,note=left_of(zone,arrays)
    if left and notify:
        window.appendConsole(f'Mesh quality · {note}: flat, inverted or singular cells have no value. See Mesh Check.\n')
    menu=window.su2_cell_menu
    menu.clear()
    menu.addAction('Clear field',lambda:su2_results.show_field(window))
    for name in keys:
        menu.addAction(label(name),lambda checked=False,key=name:su2_results.show_field(window,key,cell=True))
    if notify:
        ResultsService.instance().invalidate('Mesh quality fields')
        window.appendConsole('Mesh quality · '+', '.join(map(label,keys))+' · static geometry, uncoupled boundaries'+
            (' · cell volume uses unit depth' if zone.ndime==2 else '')+'\n')
    return dict(fields=list(keys),reoriented_cells=flipped,cells=len(zone.elements),dimension=zone.ndime,
                left_out=left,note=note,
                ranges={k:[float(np.nanmin(arrays[k])),float(np.nanmax(arrays[k]))] for k in keys})


def install(cls):
    from su2flow_ui.view.results.graphics.graphic_view import VisualReportView
    from su2flow_ui.commands.results_graphics import client
    from su2flow_ui.case_io import solver_field
    original=quality.generate
    async def generate_for_graphic(case_root,time,names_,run_utility=None):
        window=app.window
        if not su2_results.active(window):
            return await original(case_root,time,names_,run_utility=run_utility)
        if Path(case_root).resolve()!=Path(result_files.case_root()).resolve():
            raise ValueError('Results requested a different project.')
        with waiting(window,'Mesh Quality','Computing cell geometry…') as (cancel,progress):
            made=await make(window,list(names_),progress,cancel)
        return dict(args=['SU2Flow','mesh.quality_fields'],nCells=made['cells'])
    quality.generate=generate_for_graphic
    written=solver_field.writtenQualityFields
    solver_field.writtenQualityFields=lambda:offered(app.window,written)
    old=VisualReportView._generateMeshQualityFields
    @qasync.asyncSlot()
    async def action(view):
        if not su2_results.active(app.window):
            return await old(view)
        graphic=view._graphic
        try:
            await client.quality_fields_write(graphic.time if graphic else '0',quality.FIELDS[:3])
            if graphic is not None and view._graphic is graphic:
                await graphic.updatePolyMesh()
            view._view.refresh()
        except Exception as exc:
            QMessageBox.warning(view,'Mesh quality',shown(exc))
    VisualReportView._generateMeshQualityFields=action
    init=cls.__init__
    def setup(window):
        init(window)
        window.su2_cell_menu=window._ui.menuView.addMenu('Cell field')
        window._ui.menuCaseTools.addAction('Generate mesh-quality fields',lambda:run(window))
    cls.__init__=setup

    @qasync.asyncSlot()
    async def run(window):
        try:
            zone_of(window)
            await generate_for_graphic(result_files.case_root(),'0',quality.FIELDS)
        except Exception as exc:
            QMessageBox.warning(window,'Mesh quality',shown(exc))

