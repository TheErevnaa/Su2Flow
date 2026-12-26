# -*- coding: utf-8 -*-
"""Which route covers each real control of S6-5 parts b, c and d (sub-stream
S6Bb): the Quantities pages, the Images pages, the Animations page, the cell
selection editor and the remesh event timeline.

Joined into ``coverage.py`` of the family (``COVERS`` merged, ``NOT_COVERED``
updated). Ids are the ``id`` column of planning/app_api/control_coverage.json.
"""
from __future__ import annotations

FILES = (
    'su2flow_ui/view/results/workspace/remesh_timeline_panel.py',
    'su2flow_ui/view/results/workspace/cell_selection_editor.py',
    'su2flow_ui/view/results/workspace/cell_selection_install.py',
    'su2flow_ui/view/results/workspace/animations_page.py',
    'su2flow_ui/view/results/workspace/animations_render.py',
    'su2flow_ui/view/results/workspace/quantities_page.py',
    'su2flow_ui/view/results/workspace/quantities_page_p4.py',
    'su2flow_ui/view/results/workspace/quantity_forms.py',
    'su2flow_ui/view/results/workspace/quantity_forms_p4.py',
)

COVERS: dict = {}
NOT_COVERED: dict = {}


def _add(part: dict) -> dict:
    for op, ids in part.items():
        have = COVERS.setdefault(op, [])
        have.extend(i for i in ids if i not in have)
    return part


# --------------------------------------------------------------------------- d: remesh event timeline
# Routed by S6B part 2b-2 (coverage.py PART_2B2); named here again so this
# sub-stream's files are complete on their own.
_TL = 's:su2flow_ui/view/results/workspace/remesh_timeline_panel.py:RemeshTimelinePanel:'
PART_D_TIMELINE = _add({
})

# --------------------------------------------------------------------------- d: cell selection editor
_CSE = 's:su2flow_ui/view/results/workspace/cell_selection_editor.py:CellSelectionEditor:'
_ROW = 's:su2flow_ui/view/results/workspace/cell_selection_editor.py:ConditionRow:'
#: the form's inputs: the definition the editor stores (and previews)
_DEFINITION = [_CSE + 'widget:QComboBox:' + n for n in ('_region', '_restrict', '_zone', '_cellSet', '_combine',
                                                        '_pointPolicy')] + [
    _CSE + 'widget:QLineEdit:edit',                    # the box scope's corners
    _CSE + 'widget:QLineEdit:_quick', _CSE + 'widget:QPushButton:_quickButton',
    _CSE + 'widget:QPushButton:_addButton',
    _ROW + 'widget:QComboBox:quantity', _ROW + 'widget:QComboBox:component',
    _ROW + 'widget:QLineEdit:lower', _ROW + 'widget:QLineEdit:upper',
    _ROW + 'widget:QToolButton:button',                # a bound's inclusive / exclusive toggle
    _ROW + 'widget:QToolButton:remove',
]
_NAME, _SAVE = _CSE + 'widget:QLineEdit:_name', _CSE + 'widget:QPushButton:_saveButton'
_USE = _CSE + 'widget:QPushButton:button'               # Show / Report / Plot / Export cells / Export quantities
_TIME, _ALL = _CSE + 'widget:QComboBox:_time', _CSE + 'widget:QCheckBox:_exportAll'
_PICK = _CSE + 'file_picker:QFileDialog'
PART_D_CELLS = _add({
    'results.cell_selections.create': _DEFINITION + [_NAME, _SAVE],
    'results.cell_selections.set': _DEFINITION + [_SAVE],
    'results.cell_selections.rename': [_NAME, _SAVE],
    'results.cell_selections.validate': _DEFINITION + [_NAME, _SAVE],
    'results.cell_selections.evaluate': _DEFINITION + [_TIME, _CSE + 'widget:QPushButton:_evaluateButton'],
    'results.cell_selections.condition_sources': [_CSE + 'widget:QComboBox:_region', _TIME],
    # the table and the chart show the report's rows; the chart box picks a column of them
    'results.cell_selections.report': [_USE, _TIME, _ALL, _CSE + 'widget:QTableWidget:_table',
                                       _CSE + 'widget:QComboBox:_chartQuantity'],
    'results.cell_selections.export_cells': [_USE, _TIME, _ALL, _PICK],
    'results.cell_selections.export_quantities': [_USE, _PICK],
    'workspace.cell_selection.show_in_graphic': [_USE],
    'workspace.cell_selection.editor.cancel': [_CSE + 'widget:QPushButton:_cancelButton'],
    'workspace.cell_selection.editor.state': [_CSE + 'widget:QTableWidget:_table'],
})

# --------------------------------------------------------------------------- d: Animations page
_AW = 'w:results:AnimationsPage:'
_AS = 's:su2flow_ui/view/results/workspace/animations_page.py:AnimationsPage:'
#: the form's fields (workspace.animations.set; the spin boxes' own line edit is the same value)
_ANIM_FORM = [_AW + 'results.animations.' + n for n in (
    'type', 'turns', 'sweepSteps', 'camera', 'timeFrom', 'timeTo', 'step', 'fps', 'format', 'resolution',
    'quality', 'bitrate', 'loop', 'scale', 'frameStart', 'frameEnd', 'offscreen', 'background', 'legend',
    'stamp', 'folder', 'name')] + [_AW + 'qt_spinbox_lineedit']
PART_D_ANIM = _add({
    'workspace.animations.set': _ANIM_FORM,
    'workspace.animations.new': [_AW + 'results.animations.new'],
    'workspace.animations.select': [_AW + 'results.animations.list'],
    'workspace.animations.duplicate': [_AW + 'results.animations.duplicate', _AS + 'action:Duplicate'],
    'workspace.animations.delete': [_AS + 'action:Delete', _AS + 'shortcut:QKeySequence(Qt.Key.Key_Delete)'],
    'workspace.animations.rename': [_AS + 'action:Rename (File name)', _AW + 'results.animations.name'],
    'workspace.animations.preview': [_AW + 'results.animations.preview'],
    'workspace.animations.render': [_AW + 'results.animations.render'],
    'workspace.animations.cancel': [_AW + 'results.animations.render', _AW + 'results.animations.preview'],
    'workspace.animations.play': [_AW + 'results.animations.play', _AW + 'results.animations.list'],
    'workspace.animations.show_in_folder': [_AW + 'results.animations.showFolder',
                                            _AW + 'results.animations.folderOpen'],
    'workspace.animations.edit_camera_path': [_AW + 'results.animations.editCameraPath'],
    # the gallery and the render progress bar show what the state query returns
    'workspace.animations.state': [_AW + 'results.animations.list', _AW + 'results.animations.progress'],
})
NOT_COVERED.update({
    _AW + f'results.animations.section.{k}_toggle': "the section's open/close toggle holds no value"
    for k in ('what', 'time', 'frames', 'saved')})
NOT_COVERED[_AW + 'results.animations.section.output_toggle'] = (
    "the section's open/close toggle holds no value (whether Output starts open is a window preference "
    "of this computer, not of the case)")


# --------------------------------------------------------------------------- b: Quantities page and its forms
_QW = 'w:results:QuantitiesPage:'
_QP4 = 's:su2flow_ui/view/results/workspace/quantities_page_p4.py:<module>:widget:'
#: every control of the inline forms (definition and export form of each type); each ends in
#: ``QuantityForm.set``, i.e. workspace.quantities.set
_QFORM_KEYS = {
    'collateral': (
        'fields.Q', 'fields.age', 'fields.heatTransferCoefficient', 'fields.machNumber', 'fields.totalPressure',
        'fields.vorticity', 'fields.wallHeatFlux', 'fields.wallShearStress', 'fields.wallYPlus',
    ),
    'export': (
        'autoSave', 'autoSaveMode.append', 'autoSaveMode.overwrite', 'autoSavePath', 'exportFormat.csv',
        'exportFormat.md', 'exportFormat.txt', 'exportHeader', 'exportPrecision', 'exportUnits', 'overTime',
    ),
    'flux': (
        'field', 'filter', 'includeNet', 'patches.1', 'patches.10', 'patches.11', 'patches.12', 'patches.13',
        'patches.14', 'patches.2', 'patches.3', 'patches.4', 'patches.5', 'patches.6', 'patches.7', 'patches.8',
        'patches.9', 'timeFrom', 'timeMode.latest', 'timeMode.range', 'timeMode.time', 'timeTo', 'timeValue',
    ),
    'force': (
        'AoA', 'AoS', 'boundaries.1', 'boundaries.10', 'boundaries.11', 'boundaries.12', 'boundaries.13',
        'boundaries.14', 'boundaries.2', 'boundaries.3', 'boundaries.4', 'boundaries.5', 'boundaries.6',
        'boundaries.7', 'boundaries.8', 'boundaries.9', 'centerX', 'centerY', 'centerZ', 'dragX', 'dragY', 'dragZ',
        'liftX', 'liftY', 'liftZ', 'pitchX', 'pitchY', 'pitchZ', 'rotatingZone', 'rotationSpeed',
        'specificationMethod.AoA_AoS', 'specificationMethod.direct', 'timeFrom', 'timeMode.latest',
        'timeMode.range', 'timeMode.time', 'timeTo', 'timeValue', 'torqueAxisX', 'torqueAxisY', 'torqueAxisZ',
    ),
    'functionObject': (
        'dirX', 'dirY', 'dirZ', 'fields.air', 'fields.CH4', 'fields.CO2', 'fields.G', 'fields.H2O', 'fields.Ma',
        'fields.N2', 'fields.O2', 'fields.Q', 'fields.T', 'fields.TCelsius', 'fields.U', 'fields.age',
        'fields.D', 'fields.epsilon', 'fields.k',
        'fields.omega', 'fields.p', 'fields.qem', 'fields.qin', 'fields.qr', 'fields.rho',
        'fields.totalPressure', 'fields.vorticity', 'fields.wallHeatFlux', 'fields.wallHeatTransferCoeff',
        'fields.wallShearStress', 'fields.yPlus', 'key', 'layerCount', 'patches.1', 'patches.10', 'patches.11',
        'patches.12', 'patches.13', 'patches.14', 'patches.2', 'patches.3', 'patches.4', 'patches.5', 'patches.6',
        'patches.7', 'patches.8', 'patches.9', 'preview', 'previewText', 'region',
    ),
    'point': (
        'fields.basic:Velocity:MAGNITUDE', 'fields.basic:Velocity:X', 'fields.basic:Velocity:Y',
        'fields.basic:Velocity:Z', 'fields.basic:density:', 'fields.basic:emittedRadiativeFlux:',
        'fields.basic:displacement:MAGNITUDE', 'fields.basic:displacement:X', 'fields.basic:displacement:Y',
        'fields.basic:displacement:Z', 'fields.phase:3:',  # GW.7 re-harvest carriers (solid D, third phase)
        'fields.basic:incidentRadiation:', 'fields.basic:incidentRadiativeFlux:', 'fields.basic:pressure:',
        'fields.basic:radiativeHeatFlux:', 'fields.basic:specificDissipationRate:', 'fields.basic:staticPressure:',
        'fields.basic:temperature:', 'fields.basic:turbulentDissipationRate:',
        'fields.basic:turbulentKineticEnergy:', 'fields.basic:turbulentThermalDiffusivity:',
        'fields.basic:turbulentViscosity:', 'fields.collateral:Q:', 'fields.collateral:age:',
        'fields.collateral:celsiusTemperature:', 'fields.collateral:heatTransferCoeff:',
        'fields.collateral:machNumber:', 'fields.collateral:totalPressure:',
        'fields.collateral:vorticity:MAGNITUDE', 'fields.collateral:vorticity:X', 'fields.collateral:vorticity:Y',
        'fields.collateral:vorticity:Z', 'fields.collateral:wallHeatFlux:',
        'fields.collateral:wallShearStress:MAGNITUDE', 'fields.collateral:wallShearStress:X',
        'fields.collateral:wallShearStress:Y', 'fields.collateral:wallShearStress:Z',
        'fields.collateral:wallYPlus:', 'fields.phase:1:', 'fields.phase:2:', 'fields.specie:3:',
        'fields.specie:4:', 'fields.specie:5:', 'fields.specie:6:', 'fields.specie:7:', 'snap', 'snapBoundary',
        'timeFrom', 'timeMode.latest', 'timeMode.range', 'timeMode.time', 'timeTo', 'timeValue', 'x', 'y', 'z',
    ),
    'surface': (
        'combine.difference', 'combine.total', 'field', 'perSurface', 'region', 'reportType',
        'surfaces.boundary:1', 'surfaces.boundary:10', 'surfaces.boundary:11', 'surfaces.boundary:12',
        'surfaces.boundary:13', 'surfaces.boundary:14', 'surfaces.boundary:2', 'surfaces.boundary:3',
        'surfaces.boundary:4', 'surfaces.boundary:5', 'surfaces.boundary:6', 'surfaces.boundary:7',
        'surfaces.boundary:8', 'surfaces.boundary:9', 'timeFrom', 'timeMode.latest', 'timeMode.range',
        'timeMode.time', 'timeTo', 'timeValue',
    ),
    'volume': (
        'field', 'over.all', 'over.selection', 'over.zone', 'reportType', 'timeFrom', 'timeMode.latest',
        'timeMode.range', 'timeMode.time', 'timeTo', 'timeValue', 'volumeId',
    ),
}
_QFORMS = sorted([f'w:results:QuantityForm[{k}]:results.quantities.{k}.{s}' for k, keys in _QFORM_KEYS.items()
                  for s in keys] + [
    's:su2flow_ui/view/results/workspace/quantity_forms_p4.py:<module>:widget:QComboBox:c',
    's:su2flow_ui/view/results/workspace/quantity_forms_p4.py:<module>:widget:QComboBox:combo',
    'w:results:QuantityForm[export]:qt_spinbox_lineedit',
    'w:results:QuantityForm[functionObject]:qt_spinbox_lineedit',
])
PART_B_QUANTITIES = _add({
    'workspace.quantities.set': _QFORMS,
    'workspace.quantities.definition.save': _QFORMS + [_QW + 'results.quantities.export.includeInCaseReport',
                                                       _QW + 'results.quantities.displayUnit',
                                                       _QP4 + 'QComboBox:_unitCombo'],
    'workspace.quantities.definition.add': [_QW + 'results.quantities.newMenu'],
    'workspace.quantities.new': [_QW + 'results.quantities.newMenu'],
    'workspace.quantities.tab.set': [_QW + 'results.reports.tab.case', _QW + 'results.reports.tab.qty'],
    'workspace.quantities.select': [_QW + 'results.quantities.definitions'],
    'workspace.quantities.open_dialog': [_QW + 'results.quantities.definitions'],
    'workspace.quantities.include.set': [_QW + 'results.quantities.export.includeInCaseReport'],
    'workspace.quantities.compute': [_QW + 'results.quantities.compute'],
    'workspace.quantities.copy': [_QW + 'results.quantities.export.copy'],
    'workspace.quantities.export': [_QW + 'results.quantities.export.file',
                                    's:su2flow_ui/view/results/workspace/quantities_page.py:QuantitiesPage:'
                                    'file_picker:Export this table'],
    'workspace.quantities.rename': [_QW + 'results.quantities.rename'],
    'results.reports.rename': [_QW + 'results.quantities.rename'],
    'workspace.quantities.unit.set': [_QW + 'results.quantities.displayUnit', _QP4 + 'QComboBox:_unitCombo'],
    'workspace.quantities.show_in_scene': [_QW + 'results.quantities.showInScene', _QP4 + 'QPushButton:_showInScene'],
    # the definitions and result tables, and the error details behind the Details toggle, show the state
    'workspace.quantities.state': [_QW + 'results.quantities.definitions', _QW + 'results.quantities.results',
                                   _QW + 'results.quantities.errorDetails',
                                   _QW + 'results.quantities.errorDetailsButton'],
})

# --------------------------------------------------------------------------- c: the Images page, by pattern
# The harvest lists each object-named control of the export form twice: on the
# page (``w:results:ImagesPage:<name>``) and on the form built alone
# (``w:results:ImagesExportForm:<name>``). One rule per object name holds for both.
FILES = FILES + ('su2flow_ui/view/results/workspace/images_page.py',
                 'su2flow_ui/view/results/workspace/image_recipes.py',
                 'su2flow_ui/view/results/workspace/saved_thumbs.py')
_IW, _IF = 'w:results:ImagesPage:', 'w:results:ImagesExportForm:'
_IS = 's:su2flow_ui/view/results/workspace/images_page.py:'
_IRS = 's:su2flow_ui/view/results/workspace/image_recipes.py:'
_I = 'results.images.'
_I_SEG = {   # segmented rows: object name <key>.<value>
    'ftype': ('raster', 'vector'), 'colour': ('colour', 'gray', 'mono'), 'orient': ('landscape', 'portrait'),
    'vec3d': ('raster', 'vector'), 'smode': ('window', 'pixels', 'print'),
    'frame': ('fit', 'screen'), 'crop': ('none', 'tight', 'aspect', 'custom'), 'aspect': ('16:9', '4:3', '3:2', '1:1', 'A4'),
    'bg': ('screen', 'white', 'transparent', 'colour'), 'exists': ('number', 'overwrite', 'ask'),
    'after': ('open', 'clip'),
    'size': ('1280x720', '1920x1080', '2560x1440', '3840x2160', '1080x1080', '1600x1200'),   # Common sizes
    'width': ('85', '120', '175', '160'),                                                     # Common widths
}
#: every value control of the export form: each ends in ExportForm._set / _setMany (Browse... and
#: "Use the whole view" too; the number boxes' own line edit is the same value)
_I_FORM = ['qt_spinbox_lineedit'] + [_I + n for n in (
    'fmt', 'jq', 'pngc', 'tiffc', 'vecres', 'mult', 'pw', 'ph', 'mmw', 'dpi', 'aa', 'margin', 'cx0', 'cy0', 'cx1',
    'cy1', 'region.full', 'bgcHex', 'paper', 'rmw', 'rmtol', 'rmsoft', 'rmkeep', 'legend', 'axes', 'stamp', 'ann',
    'title', 'ttl', 'ruler', 'times', 'tFrom', 'tTo', 'tEvery', 'cam', 'folder', 'folder.browse', 'pattern',
    'pdf1', 'zip')] + [f'{_I}{k}.{v}' for k, vs in _I_SEG.items() for v in vs]
_I_PRESETS = [_I + 'preset.' + k for k in ('report', 'slide', 'journal', 'web', 'cutout', 'vector')]


def _both(names) -> list:
    return [p + n for n in names for p in (_IW, _IF)]


PART_C1_FORM = _add({
    'workspace.images.settings.set': _both(_I_FORM) + [_IS + 'ImagesPage:file_picker:Export folder'],
    'workspace.images.preset.apply': _both(_I_PRESETS),
    'workspace.images.preset.save': _both([_I + 'preset.save']),
    'workspace.images.settings.save': [_IW + _I + 'saveSettings'],
    'workspace.images.region.draw': _both([_I + 'region.draw']),
    'workspace.images.region.set': [_IRS + 'RegionDrawOverlay:mouse:RegionDrawOverlay.' + m
                                    for m in ('mousePressEvent', 'mouseMoveEvent', 'mouseReleaseEvent')],
})

# c2: selection bar, gallery, preview, export buttons. The gallery's mouse
# handlers end in a click, a group box, the rubber band, the edit / copy
# buttons; the page's QActions (``act``: Select, Export as, the right-click
# menu) in the operation of their entry.
_IGM = _IS + 'GalleryView:mouse:GalleryView.'
_IPP = _IS + 'PreviewPanel:widget:'
_IACT = _IS + 'ImagesPage:action:act'
_PRESS = [_IGM + 'mousePressEvent', _IGM + 'mouseReleaseEvent']
PART_C2 = _add({
    'workspace.images.filter.set': [_IW + _I + 'chip.' + k for k in ('all',)],   # a group chip shows only when its group has an item (the harvest carrier has no saved plot since RG-119)
    'workspace.images.select.click': _PRESS + [_IW + _I + 'gallery', _IACT],
    'workspace.images.select.group': _PRESS,
    'workspace.images.select.set': _PRESS + [_IGM + 'mouseMoveEvent', _IW + _I + 'gallery'],
    'workspace.images.select.by': [_IW + _I + n for n in ('allShown', 'clear', 'selectMenu')] + [_IACT],
    'workspace.images.preview.step': [_IPP + 'QToolButton:prevButton', _IPP + 'QToolButton:nextButton',
                                      _IW + _I + 'preview.prev', _IW + _I + 'preview.next'],
    'workspace.images.preview.show': [_IACT],
    'workspace.images.export': [_IW + _I + n for n in ('export2', 'exportAs', 'preview.exportOne')]
                               + [_IPP + 'QPushButton:exportOneButton',
                                  _IS + 'ImagesPage:action:With the settings below', _IACT],
    'workspace.images.copy': [_IPP + 'QPushButton:copyButton', _IW + _I + 'preview.copy', _IACT],
    'workspace.images.show_in_folder': [_IW + _I + 'showFolder'],
    'workspace.images.draw': [_IW + _I + 'draw'],
    'workspace.images.item.edit': _PRESS + [_IGM + 'mouseDoubleClickEvent', _IACT],
    'workspace.images.item.duplicate': _PRESS,
})
# c3: the recipe box. Its fields are read when a button is pressed: they are
# the ``values`` of Show on model, Re-create and Save as new image.
_IRE = _IRS + 'RecipeEditor:widget:'
_I_RECIPE_FIELDS = ([_IRE + 'QComboBox:c', _IRE + 'QDoubleSpinBox:offBox', _IRE + 'QDoubleSpinBox:timeBox']
                    + [_IW + _I + 'recipe.' + n for n in ('graphic', 'field', 'plane', 'off', 't', 'cmap', 'view',
                                                          'res')])
PART_C3 = _add({
    'workspace.images.recipe.show': [_IRE + 'QPushButton:showButton', _IW + _I + 'recipe.show'] + _I_RECIPE_FIELDS,
    'workspace.images.recipe.recreate': [_IRE + 'QPushButton:recreateButton', _IW + _I + 'recipe.recreate']
                                        + _I_RECIPE_FIELDS,
    'workspace.images.recipe.save_new': [_IRE + 'QPushButton:saveNewButton', _IW + _I + 'recipe.saveNew']
                                        + _I_RECIPE_FIELDS,
    'workspace.images.recipe.close': [_IRE + 'QToolButton:closeButton', _IW + _I + 'recipe.close'],
})
NOT_COVERED[_IW + _I + 'preview.canvas'] = (
    'a picture of the output only (crop box, background, trimmed part): no mouse or key input; what it '
    'shows is in workspace.images.state (preview, settings)')


def join(covers: dict, not_covered: dict) -> None:
    """Merge this module's claims into the family's ``COVERS`` / ``NOT_COVERED``."""
    for op, ids in COVERS.items():
        have = covers.setdefault(op, [])
        have.extend(i for i in ids if i not in have)
    not_covered.update(NOT_COVERED)
