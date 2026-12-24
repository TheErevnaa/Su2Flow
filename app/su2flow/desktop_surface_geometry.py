"""Bind the original Surface Editor's geometry helpers to the active SU2 zone."""
from functools import wraps

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtWidgets import QCompleter


def _patch_choices(combo, names):
    current = combo.currentData() or getattr(combo, '_missing_marker', None)
    with QSignalBlocker(combo):
        combo.clear()
        combo._missing_marker = None
        for name in names:
            combo.addItem(name, name)
        if current:
            index = combo.findData(current)
            if index < 0:
                combo._missing_marker = current
                combo.addItem(f'{current} (unavailable)', None)
                index = combo.count() - 1
            combo.setCurrentIndex(index)


def refresh_editor(editor):
    from .surface_fields import available

    if editor._kind == 'streamline':
        from .desktop_flow_grid import refresh
        refresh(editor)
    elif editor._kind == 'resample':
        from .desktop_flow_grid import planar, active_grid
        dims = editor.edit('dims').su2_components
        dims.planar = planar(active_grid())
        dims.check()
    elif editor._kind in ('wallOffset', 'wallLayer'):
        from .desktop_wall_surfaces import refresh
        refresh(editor)
    elif editor._kind in ('plane', 'point'):
        combo = editor.edit('ppatch' if editor._kind == 'plane' else 'fpatch')
        _patch_choices(combo, editor._sourceNames('patches'))
        if editor._kind == 'plane':
            editor._syncSlider()
        else:
            fields = editor.edit('ffield')
            selected = fields.currentData() or getattr(fields, '_missing_field', None)
            with QSignalBlocker(fields):
                fields.clear()
                fields._missing_field = None
                for candidate in available() or ():
                    fields.addItem(candidate.text, candidate)
                if selected:
                    index = next((i for i in range(fields.count())
                                  if fields.itemData(i).codeName == selected.codeName), -1)
                    if index < 0:
                        fields._missing_field = selected
                        fields.addItem(f'{selected.text} (unavailable)', None)
                        index = fields.count() - 1
                    fields.setCurrentIndex(index)
    elif editor._kind in ('curve', 'region'):
        key, source = ('patch','patches') if editor._kind == 'curve' else ('zone','zones')
        edit = editor.edit(key)
        names = editor._sourceNames(source)
        if edit.completer() is None:
            completer = QCompleter(names, edit)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setFilterMode(Qt.MatchContains)
            edit.setCompleter(completer)
        else:
            edit.completer().model().setStringList(names)


NO_SET = ('SU2 meshes hold no cell sets. Choose a box, '
          'a field expression or a verified CGNS section.')


def _section(window, name):
    from . import cgns_sections
    import su2_results
    matches = [key for key, label, _ in cgns_sections.items(window)
               if name in (label, key)]
    if len(matches) != 1:
        raise ValueError('Select a verified CGNS volume section. Boundary and zone names are not volume sections.')
    return cgns_sections.resolve(window, su2_results.region(window), matches[0])


def _section_surface(record, mesh, reference, moving, section):
    from .quantity_volume import _check_frame
    import numpy as np
    _check_frame(mesh, reference, moving, section.name, 'selected')
    mask = np.zeros(mesh.GetNumberOfCells(), dtype=bool)
    mask[section.start:section.stop] = True
    return record._surfaceOfCells(mesh, mask)


def _install_regions():
    from su2flow_ui.app import app
    from su2flow_ui.base.scaffold.region_scaffold import RegionScaffold
    from su2flow_ui.base.scaffold.curve_scaffold import CurveScaffold
    from su2flow_core.vtk_threads import vtk_run_in_thread
    from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet
    import su2_results

    from .desktop_volume import volume_block

    region_data = RegionScaffold.getDataSet
    curve_data = CurveScaffold.getDataSet

    @wraps(region_data)
    async def region_sample(record, mBlock):
        if not su2_results.active(app.window) or record.method not in ('czone', 'set'):
            return await region_data(record, mBlock)
        if record.method == 'set':
            raise ValueError(NO_SET)
        from core.mesh_tools import grid
        window = app.window
        section = _section(window, record.zoneName.strip())
        volume = volume_block(app.window, mBlock).GetBlock(0)
        if volume is None or not volume.IsA('vtkUnstructuredGrid'):
            raise ValueError('Select one SU2 internal mesh for the CGNS section.')
        moving = bool(getattr(getattr(window, 'su2_solution', None), 'moving', False))
        return await vtk_run_in_thread(_section_surface, record, volume,
                                       grid(window.su2_geometry[1]), moving, section)

    @wraps(curve_data)
    async def curve_sample(record, mBlock):
        if record.method != 'edge' or not su2_results.active(app.window):
            return await curve_data(record, mBlock)
        errors = record.validationErrors()
        if errors:
            raise ValueError(' '.join(errors))
        mBlock = volume_block(app.window, mBlock)
        # Match the complete marker name. A suffix match could select another patch.
        it = mBlock.NewIterator()
        it.InitTraversal()
        matches = []
        while not it.IsDoneWithTraversal():
            if (it.HasCurrentMetaData() and
                    it.GetCurrentMetaData().Get(vtkCompositeDataSet.NAME()) == record.patch.strip()):
                matches.append(it.GetCurrentDataObject())
            it.GoToNextItem()
        if len(matches) != 1 or not matches[0].IsA('vtkPolyData'):
            raise ValueError('Choose one exact boundary in the current zone.')
        patch = matches[0]
        if patch.GetNumberOfLines() and patch.GetNumberOfLines() == patch.GetNumberOfCells():
            # Planar boundary elements already are edges, with exact nodal fields.
            result = patch.NewInstance()
            result.ShallowCopy(patch)
            return result
        if mBlock.GetBlock(0).IsA('vtkUnstructuredGrid'):
            mBlock = su2_results.group([('internalMesh', mBlock.GetBlock(0)),
                                          ('boundary', su2_results.group([(record.patch.strip(), patch)]))])
        return await curve_data(record, mBlock)

    RegionScaffold.getDataSet = region_sample
    CurveScaffold.getDataSet = curve_sample


def _release_on_close(editor_cls):
    from su2flow_ui.view.main_window.main_window import MainWindow
    from PySide6.QtWidgets import QApplication

    def wrap(original):
        @wraps(original)
        def disconnect(window, *args, **kwargs):
            # Qt can hide floating editors after the VTK interactor has gone.
            # Only run after the user has accepted all save/close prompts.
            for widget in QApplication.allWidgets():
                if isinstance(widget, editor_cls) and widget._preview is not None:
                    widget._closePreview()
            return original(window, *args, **kwargs)
        return disconnect

    MainWindow._disconnectSignalsSlots = wrap(MainWindow._disconnectSignalsSlots)
    MainWindow._resetForReload = wrap(MainWindow._resetForReload)


def install():
    import su2_results
    from su2flow_ui.app import app
    from su2flow_ui.services.mesh_dataset_provider import MeshDatasetSnapshot
    from su2flow_ui.view.results.workspace import surface_editor as se, surface_geometry as geo
    from . import cgns_sections
    from .desktop_surfaces import snap

    _install_regions()
    cls = se.SurfaceEditor
    _release_on_close(cls)
    snapshot = geo.meshSnapshot
    draft = cls._draft
    location = cls._pointLocation
    sources = cls._sourceNames

    @wraps(snapshot)
    def selected_snapshot():
        w = app.window
        if not su2_results.active(w):
            return snapshot()
        region = su2_results.region(w)
        if region not in w.su2_blocks:
            # No active volume yet in a mesh-only multizone project.
            return MeshDatasetSnapshot(0, {}, {})
        data = w.su2_blocks[region]
        boundaries = {(region, k): a.dataSet for k, a in data['boundary'].items()}
        return MeshDatasetSnapshot(0, {region:data['internalMesh'].dataSet}, boundaries)

    @wraps(sources)
    def choices(editor, source):
        if su2_results.active(app.window):
            if source == 'patches' and editor._kind == 'curve':
                blocks = app.window.su2_blocks
                current = blocks.get(su2_results.region(app.window))
                zones = [current] if current is not None else blocks.values()
                return sorted({k for b in zones for k in b['boundary']})
            if source == 'zones':
                return [name for _, name, _ in cgns_sections.items(app.window)]
            if source == 'sets':
                return []
        return sources(editor, source)

    @wraps(location)
    def point_location(editor):
        if not su2_results.active(app.window):
            return location(editor)
        point = editor._vec('pt', 'Point')
        options = {}
        if editor.method() == 'face':
            patch = editor.edit('fpatch').currentData()
            if not patch:
                raise se.FormError('Choose a boundary in the displayed SU2 zone.')
            which = editor.edit('which').currentData()
            options.update(target='patch_face', patch=patch, which=which)
            if which != 'nearest':
                field = editor.edit('ffield').currentData()
                if field is None:
                    raise se.FormError('Select a field in the displayed SU2 zone.')
                options['field'] = field.name
        else:
            target = editor.edit('snap').currentData()
            if target == 'none':
                return point
            options['target'] = 'cell_centre' if target == 'cell' else 'patch_face'
        try:
            return tuple(snap(app.window, point, time='current', **options)['point'])
        except ValueError as exc:
            raise se.FormError(str(exc)) from exc

    @wraps(draft)
    def region_draft(editor):
        if editor._kind == 'boundary' and su2_results.active(app.window):
            from .replacement_surfaces import UNAVAILABLE
            if None in editor._checkedPatches():
                raise se.FormError(UNAVAILABLE)
        record = draft(editor)
        if (editor._kind == 'curve' and record.method == 'edge' and su2_results.active(app.window)
                and record.patch.strip() not in editor._sourceNames('patches')):
            raise se.FormError('Choose an exact boundary in the current zone.')
        if editor._kind in ('wallOffset', 'wallLayer') and su2_results.active(app.window):
            from .desktop_wall_surfaces import check_inputs
            blocks = app.window.su2_blocks
            current = blocks.get(su2_results.region(app.window))
            zones = [current] if current is not None else blocks.values()
            try:
                check_inputs(editor._kind, record.paramDict(), [b['boundary'] for b in zones])
            except (ValueError, OverflowError) as exc:
                raise se.FormError(str(exc)) from exc
        if editor._kind in ('merge','surfaceSlice','surfaceThreshold','streamline') and su2_results.active(app.window):
            from .desktop_wall_surfaces import check_links
            from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
            from dataclasses import replace
            selected = record.sourceUuids()
            if editor._kind == 'merge':
                old = editor._scaffold.sourceUuids()
                selected = [key for key in old if key in selected] + [
                    key for key in selected if key not in old]
                record = replace(record, sources=' '.join(selected))
            try:
                if editor._kind == 'surfaceThreshold':
                    from .desktop_threshold import selection
                    import json
                    _, component = selection(editor)
                    record = replace(record, params=json.dumps(dict(record.paramDict(), component=component)))
                if editor._kind == 'streamline' and editor.edit('vfield').currentData() is None:
                    raise ValueError('Choose an available SU2 vector field.')
                check_links(editor._kind, record.uuid, selected, record.paramDict(),
                            ScaffoldsDB().findScaffold)
            except (ValueError, OverflowError) as exc:
                raise se.FormError(str(exc)) from exc
        if editor._kind == 'resample' and su2_results.active(app.window):
            from .desktop_flow_grid import active_grid, check_grid
            from dataclasses import replace
            import json
            try:
                params = record.paramDict()
                if not params['bounded']:
                    for key in ('bmin','bmax'):
                        params[key] = list(editor._vec(key,key))
                    record = replace(record,params=json.dumps(params))
                check_grid(params,active_grid())
            except (ValueError,OverflowError) as exc:
                raise se.FormError(str(exc)) from exc
        if editor._kind in ('slices','implicit') and su2_results.active(app.window):
            from .desktop_wall_surfaces import check_cut
            try:
                check_cut(editor._kind, record.paramDict())
            except (ValueError, OverflowError) as exc:
                raise se.FormError(str(exc)) from exc
        if editor._kind == 'region' and su2_results.active(app.window):
            if record.method == 'czone':
                try:
                    _section(app.window, record.zoneName.strip())
                except ValueError as exc:
                    raise se.FormError(str(exc)) from exc
        return record

    fill = cls._fill

    @wraps(fill)
    def fill_record(editor, record):
        result = fill(editor, record)
        if editor._kind == 'streamline' and su2_results.active(app.window):
            from .desktop_flow_grid import refresh
            refresh(editor,record)
            editor.edit('maxlen').setText(str(record.param('maxLength')))
            editor.edit('maxlen').setCursorPosition(0)
        if editor._kind == 'resample' and su2_results.active(app.window):
            from .desktop_flow_grid import planar, active_grid
            flat = planar(active_grid())
            editor.edit('dims').su2_components.planar = flat
            if flat and editor._isNew and record.param('dims') == [20,20,20]:
                editor.edit('dims').setText('20 20 1')
            for key in ('bmin','bmax'):
                coords = list(record.param(key))
                if flat and editor._isNew and not record.param('bounded'):
                    coords[2] = active_grid().GetBounds()[4]
                editor.edit(key).setText(', '.join(map(str,coords)))
            editor.edit('dims').su2_components.check()
        if editor._kind == 'surfaceThreshold' and su2_results.active(app.window):
            from .desktop_threshold import fill as fill_threshold
            fill_threshold(editor, record)
        if editor._kind in ('wallOffset', 'wallLayer') and su2_results.active(app.window):
            from .desktop_wall_surfaces import refresh
            refresh(editor)
        return result

    restore = cls._restorePrefs

    @wraps(restore)
    def restore_inputs(editor, record):
        result = restore(editor, record)
        if editor._kind == 'streamline' and su2_results.active(app.window):
            editor.edit('maxlen').setCursorPosition(0)
        if editor._kind == 'surfaceThreshold' and su2_results.active(app.window):
            for key in ('lo', 'hi'):
                editor.edit(key).setCursorPosition(0)
        return result

    cls._restorePrefs = restore_inputs
    cls._fill = fill_record
    cls._draft = region_draft
    geo.meshSnapshot = selected_snapshot
    cls._sourceNames = choices
    cls._pointLocation = point_location
