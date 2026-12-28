#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Graphics "+ New" menu and the custom ("More graphics") kinds (WP-C).

``NEW_GRAPHIC_MENU`` is the mockup's ``RNEW.Graphics`` table
(``su2flow-layout.html`` M:1044-1046) in its order and labels; each entry
dispatches to a backend that exists today:

=========================  ===============================================
entry                      backend
=========================  ===============================================
Contour / Vectors /        ``ResultsWorkspacePage._queueNewGraphic(preset)``
Pathlines / Mesh
Vortex cores (Q, λ2)       ``scene_tools.createVortexIsoSurface`` + the
                           iso value through ``update_scaffold``
Oil-flow (wall)            ``OilFlowDialog._apply`` (buildOilFlow)
Zone surfaces              ``ZonesPanel._apply`` (applyZoneOptions)
Mesh-quality fields        ``results_graphics.client.quality_fields_write``
=========================  ===============================================

A custom kind opens the graphics editor on a NEW graphic (RG-94) with the
kind's Definition tab (``Definition``); Save draws it and adds it.
"""
from __future__ import annotations

import asyncio
import logging

from PySide6.QtWidgets import QCheckBox, QLineEdit, QMessageBox, QPushButton

from su2flow import surface_units
from su2flow_ui.view.results.graphics.colormap_range_modes import fieldChanged

from .graphic_editor_forms import EditorForm, combo

logger = logging.getLogger(__name__)

# (group, [(label, key)]) -- key: a workspace preset, or 'custom:<ck>'.
NEW_GRAPHIC_MENU = (
    ('On surfaces', (('Contour', 'contour'), ('Vectors', 'vectors'), ('Contour on mid-plane', 'midContour'), ('Vectors on mid-plane', 'midVectors'))),  # midX: register 591
    ('Lines', (('Streamlines', 'pathlines'),)),
    ('More graphics', (('Vortex cores (Q, λ2)', 'custom:vortex'),
                       ('Oil-flow lines on a wall', 'custom:oil'),
                       ('Zone surfaces', 'custom:zone'),
                       ('Mesh-quality fields', 'custom:mqf'),
                       ('Mesh display', 'mesh'))),
)
# Object name -> field name (``mesh_quality_fields.FIELDS``). The visible text comes from ``base.field``.
MESH_QUALITY_FIELDS = (('nonOrthoAngle', 'nonOrthoAngle'), ('skewness', 'skewness'),
                       ('cellAspectRatio', 'aspectRatio'), ('cellVolume', 'cellVolume'),
                       ('cellDeterminant', 'cellDeterminant'), ('faceWeight', 'faceWeight'))


def populateNewGraphicMenu(menu, workspace) -> list:
    """Fill ``menu`` with the grouped entries; returns the actions in order."""
    actions = []
    for group, entries in NEW_GRAPHIC_MENU:
        from .scaffold_actions import addTitledSection; addTitledSection(menu, menu.tr(group))  # noqa: E702
        for label, key in entries:
            action = menu.addAction(menu.tr(label))
            action.setObjectName('results.new.graphic.' + key.split(':', 1)[-1])  # W4-GFX: <ck>
            action.setData(key)
            action.triggered.connect(lambda _c=False, k=key: runNewGraphic(workspace, k))
            actions.append(action)
    _gateMenuOnce(menu)     # FA-A47-2; RG-92: the entries are read from the menu when it opens
    syncNewGraphicEntries(actions)
    return actions


def populateMoreGraphicsMenu(menu, workspace) -> list:
    """The More graphics entries of New > Graphics, for the + of that group."""
    actions = []
    for label, key in dict(NEW_GRAPHIC_MENU)['More graphics']:
        action = menu.addAction(menu.tr(label))
        action.setData(key)
        action.triggered.connect(lambda _c=False, k=key: runNewGraphic(workspace, k))
        actions.append(action)
    syncNewGraphicEntries(actions)
    return actions


def entryHasData(key: str) -> bool:
    """False only when the open case is known to hold nothing the entry could draw."""
    if key not in DATA_GATED_KEYS:
        return True
    from su2flow_ui.base.render.zones_core import meshZones
    return bool(meshZones())


def syncNewGraphicEntries(actions) -> None:
    """Hide the entries whose data the open case does not have."""
    for action in actions:
        key = action.data()
        if key in DATA_GATED_KEYS:
            action.setVisible(entryHasData(key))


def runNewGraphic(workspace, key: str):
    """Dispatch one menu entry (see the module docstring)."""
    if not key.startswith('custom:'):
        (workspace._quickOnMidPlane(key[3:].lower()) if key.startswith('mid') else workspace._queueNewGraphic(key))
        return None
    ck = key.split(':', 1)[1]
    graphic, times = newCustomGraphic(workspace, ck)
    if graphic is None:
        from su2flow import no_results_yet
        no_results_yet.tell(workspace, workspace.tr('New graphic'), workspace.tr('No results to display yet.'))
        return None
    from .graphic_editor import CUSTOM_KINDS, GraphicEditor
    editor = GraphicEditor(workspace)
    from .page_layout import assembling
    with assembling(workspace, editor):
        editor.loadNew(graphic, times, kind='custom', customKind=ck)
    if hasattr(workspace, '_commitGraphicCreated'):
        editor.saved.connect(lambda g: workspace._startTask(workspace._commitGraphicCreated(g, 'custom', itemsReady=True)))
    if hasattr(workspace, '_showEditor'):
        dialog = workspace._showEditor(editor, workspace.tr(CUSTOM_KINDS[ck]))
        if dialog is not None and hasattr(dialog, 'finished'):
            dialog.finished.connect(lambda *_a: _dropUnsaved(workspace, editor))
    return editor


def _embedded(dialog):
    from PySide6.QtCore import Qt
    dialog.setWindowFlags(Qt.WindowType.Widget)
    dialog.setModal(False)
    dialog.setVisible(False)
    return dialog


def _shownGraphic(workspace):
    viewport = getattr(workspace, '_viewport', None)
    try:
        view = viewport.currentView() if viewport is not None else None
    except Exception:
        view = None
    return getattr(view, '_graphic', None)


async def runNow(editor, ck: str, **options):
    """Run one custom backend now (the Quality tab's Generate button)."""
    definition = Definition(editor, ck)
    if ck == 'mqf' and 'fields' in options:
        definition._chosenFields = list(options['fields'])
    problems = definition.inputProblems()
    if problems:
        editor._message.setText('; '.join(problems))
        return False
    return bool(await getattr(definition, '_apply_' + ck)())


class Definition:
    """The Definition tab of one custom kind: builds its rows, then applies."""

    def __init__(self, editor, ck: str):
        self._editor = editor
        self._ck = ck
        self._graphic = editor.graphic()
        self._panel = None
        self._chosenFields = None
        self.widgets: dict = {}
        self.ran: list = []          # what apply() did (for the caller / tests)

    # -- build ---------------------------------------------------------------
    def build(self, f: EditorForm) -> None:
        getattr(self, '_build_' + self._ck)(f)

    def _build_vortex(self, f):
        method = combo('vortexMethod', (('Q', 'Q-criterion'), ('lambda2', 'λ2')),
                       self._graphic.renderOptions.get('custom.vortex.method', 'Q'), self._editor)
        value = QLineEdit(surface_units.vortex(self._graphic.renderOptions.get('custom.vortex.method', 'Q'),
                                               self._graphic.renderOptions.get('custom.vortex.value', '')),
                          self._editor)
        value.setObjectName('results.graphicEditor.vortexValue')
        value.setPlaceholderText('10% of max')      # FA-RR3-4: Q scales like lambda2
        method.currentIndexChanged.connect(
            lambda *_: value.setPlaceholderText('10% of max'))
        smooth = QCheckBox(self._editor.tr('Smooth the surface'), self._editor)
        smooth.setObjectName('results.graphicEditor.vortexSmooth')
        smooth.setChecked(self._graphic.renderOptions.get('custom.vortex.smooth') == 'true')
        f.row('Method', method)
        f.row('Iso-value', value)
        f.row('Smooth', smooth)
        f.info('Field', lambda: 'Q-criterion of the velocity' if method.currentData() == 'Q'
               else '-λ2 of the velocity gradient (vortex cores are > 0)')
        self.widgets.update(method=method, value=value, smooth=smooth)

    def _build_oil(self, f):
        from su2flow_ui.view.results.graphics.oil_flow_dialog import OilFlowDialog
        self._panel = _embedded(OilFlowDialog(self._editor, self._graphic,
                                              self._editor._sceneManager()))
        f.row('Walls', self._panel._patch)
        f.row('Seeds', self._panel._seeds)
        f.row('Max steps', self._panel._maxSteps)
        f.info('Follows', 'Skin_Friction_Coefficient, along the wall')

    def _build_zone(self, f):
        from su2flow_ui.view.results.graphics.zones_panel import ZonesPanel
        self._panel = _embedded(ZonesPanel(self._editor, self._graphic,
                                           self._editor._sceneManager()))
        if self._panel._list.count():
            f.row('Zones', self._panel._list)
        else:
            f.info('Zones', 'Needs a multizone mesh')
        f.info('Draws', 'The outer faces of each zone')

    def _build_mqf(self, f):
        boxes = []
        stored = (self._graphic.renderOptions.get('custom.mqf.fields')
                  or 'nonOrthoAngle,skewness').split(',')
        from su2flow_ui.base import field
        names = {f.fileName: f.text for f in field.MESH_QUALITY_FIELDS}
        for label, keyword in MESH_QUALITY_FIELDS:
            box = QCheckBox(names[keyword], self._editor)
            box.setObjectName(f'results.graphicEditor.mqf.{label}')
            box.setProperty('keyword', keyword)
            box.setChecked(keyword in stored)
            box.toggled.connect(lambda _on: self._editor._saveButton.setEnabled(True))
            boxes.append(box)
        f.row('Fields', boxes[:3])
        f.row('', boxes[3:])
        write = QPushButton(self._editor.tr('Write the fields now'), self._editor)
        write.setObjectName('results.graphicEditor.mqfWrite')
        write.clicked.connect(lambda: self._editor._startCustom(
            'mqf', fields=self.chosenFields()))
        dialog = QPushButton(self._editor.tr('Mesh Quality…'), self._editor)
        dialog.setObjectName('results.graphicEditor.mqfDialog')
        dialog.clicked.connect(self._editor._openMeshQualityDialog)
        f.row('Generate', [write, dialog])
        self.widgets['fields'] = boxes

    def chosenFields(self) -> list[str]:
        if self._chosenFields is not None:
            return list(self._chosenFields)
        return [b.property('keyword') for b in self.widgets.get('fields', []) if b.isChecked()]

    # -- validate / apply ------------------------------------------------------
    def inputProblems(self) -> list[str]:
        tr = self._editor.tr
        if self._ck == 'vortex':
            text = self.widgets['value'].text().strip()
            if text:
                try:
                    number = float(text)
                except ValueError:
                    return [tr('Iso-value: "{}" is not a number').format(text)]
                if not _math.isfinite(number):
                    return [tr('Iso-value: "{}" is not a finite number').format(text)]
        if self._ck == 'mqf' and not self.chosenFields():
            return [tr('Fields: tick at least one field')]
        return []

    def _storedValue(self) -> str:
        """The typed Iso-value is in the units of the legend; the graphic keeps the stored number."""
        kept = self._graphic.renderOptions.get('custom.vortex.value', '')
        return surface_units.vortex(self.widgets['method'].currentData(), self.widgets['value'].text(),
                                    stored=True, kept=kept)

    def writeOptions(self) -> None:
        """The typed values into the options, from which ``build`` fills the tab. Nothing is drawn."""
        options, w = self._graphic.renderOptions, self.widgets
        if self._ck == 'vortex':
            options['custom.vortex.method'] = w['method'].currentData()
            options['custom.vortex.value'] = self._storedValue()
            options['custom.vortex.smooth'] = 'true' if w['smooth'].isChecked() else 'false'
        elif self._ck == 'oil' and self._panel is not None:
            options['oilflow.patch'] = str(self._panel._patch.currentData() or '')
            options['oilflow.seeds'] = str(self._panel._seeds.value())
            options['oilflow.maxSteps'] = str(self._panel._maxSteps.value())
        elif self._ck == 'zone' and self._panel is not None:
            options['zones.visible'] = ','.join(self._panel.checkedZones())
        elif self._ck == 'mqf':
            options['custom.mqf.fields'] = ','.join(self.chosenFields())

    async def apply(self) -> bool:
        problems = self.inputProblems()
        if problems:
            self._editor._message.setText('; '.join(problems))
            return False
        self._graphic.renderOptions['custom.kind'] = self._ck
        return bool(await getattr(self, '_apply_' + self._ck)())

    async def _apply_vortex(self):
        # S6A S6-3: the iso-value is stored through results.graphic_edit.surface_iso_set
        from su2flow_ui.view.results.graphics import scene_tools
        method = self.widgets['method'].currentData()
        text = self._storedValue()
        options = self._graphic.renderOptions
        options['custom.vortex.method'] = method
        options['custom.vortex.value'] = text
        from su2flow_ui.services.results.vortex_fields import Lambda2Error
        former = _ownVortexItem(self._graphic, method)
        try:
            scaffold = await _movedVortexSurface(self._graphic, method, text)
            if scaffold is None:
                scaffold = await scene_tools.createVortexIsoSurface(
                    self._editor, self._graphic, method, **({'value': text} if text or method != 'Q' else {}))
        except Lambda2Error as exc:   # W4-GFX-D9: a typed refusal, not an empty surface
            self._editor._message.setText(self._editor.tr('{}: {}').format('Q' if method == 'Q' else 'λ2', exc))
            return False
        if scaffold is None:
            return False
        if text and text != scaffold.isoValues:
            # S6A S6-3: update_scaffold(scaffold, replace(scaffold, isoValues=text))
            await _gfx.surface_iso_set(scaffold, text)   # S6A S6-3
        await _drawScaffold(self._graphic, scaffold, former)
        self._applySmooth(scaffold.uuid)
        self.ran.append(('vortex', method, text or scaffold.isoValues))
        return True

    def _applySmooth(self, scaffoldUuid):
        """Vortex "Smooth": ``surface.smooth`` on the iso-surface's display
        item, which DisplayControl._smoothSurface reads (vtkWindowedSincPolyDataFilter)."""
        from .graphic_editor import _keep
        on = 'true' if self.widgets['smooth'].isChecked() else 'false'
        _keep(self._graphic.renderOptions, 'custom.vortex.smooth', on, 'false')
        item = (getattr(self._graphic, 'displayItems', None) or {}).get(scaffoldUuid)
        if item is not None:
            item.properties[VORTEX_ITEM] = 'true'
            _keep(item.properties, 'surface.smooth', on, 'false')
        return item

    async def _apply_oil(self):
        if self._panel._scene is None:
            self._panel._scene = self._editor._sceneManager()
        if self._panel._scene is None:
            self._editor._message.setText(self._editor.tr(
                'Show the graphic in the view to draw the oil-flow lines.'))
            return False
        result = self._panel._apply()
        if hasattr(result, '__await__'):
            await result
        from su2flow_ui.view.results.graphics.oil_flow_dialog import hasOilFlow
        if not hasOilFlow(self._panel._scene):      # the panel has shown the reason
            self._editor._message.setText(self._editor.tr('No oil-flow lines were drawn.'))
            return False
        self.ran.append(('oil', self._panel._patch.currentData()))
        return True

    async def _apply_zone(self):
        if self._panel._scene is None:
            self._panel._scene = self._editor._sceneManager()
        if self._panel._scene is None:
            self._editor._message.setText(self._editor.tr(
                'Show the graphic in the view to draw its zones.'))
            return False
        self._panel._apply()
        self.ran.append(('zone', self._graphic.renderOptions.get('zones.visible', '')))
        return True

    async def _apply_mqf(self):
        fields = self.chosenFields()
        self._graphic.renderOptions['custom.mqf.fields'] = ','.join(fields)
        try:
            await _gfx.quality_fields_write(self._graphic.time, fields)
            await self._graphic.updatePolyMesh()
        except Exception as exc:
            logger.exception('mesh-quality fields failed')
            self._editor._message.setText(self._editor.tr(
                'Mesh-quality field generation failed: {}').format(exc))
            self._editor._noField = True      # Save stays off until a tick changes
            return False
        self.ran.append(('mqf', self._graphic.time))
        return True

# --------------------------------------------------------------------------- #
# W4-GFX-L1 (Phase E): apply a custom kind headless, from renderOptions only.
#
# ``Definition`` (above) reads its Qt widgets; an API edit of a custom option
# (results().graphics.set(..., {'custom': {...}})) changes only renderOptions.
# ``applyCustomKind`` rebuilds the kind's scene items from renderOptions alone,
# so the Results page can re-apply after an API update (the page-side call is an
# integration item; see register_proposals W4-GFX-L1) and tests run without the
# page.  It never saves the graphic and never shows a dialog; a refusal raises
# ``CustomKindError`` (or the backend's typed error: Lambda2Error,
# OilFlowError, MeshQualityError).
#
#   vortex  the graphic's own vortex iso-surface (an IsoSurface on Q / lambda2
#           among its display items) moves to custom.vortex.value; without one
#           a new surface is created and drawn (as Definition does); lambda2
#           values are checked against the field (Lambda2Error); smooth goes to
#           the display item's surface.smooth
#   oil     oilflow.on 'false' clears the lines; otherwise traces from oilflow.*
#   zone    applyZoneOptions(graphic, scene) from zones.visible
#   mqf     the custom.mqf.fields at graphic.time
# --------------------------------------------------------------------------- #
import hashlib as _hashlib  # noqa: E402
import math as _math  # noqa: E402
from contextlib import contextmanager as _contextmanager  # noqa: E402

CUSTOM_OPTION_PREFIXES = ('custom.', 'oilflow.', 'zones.')


class CustomKindError(RuntimeError):
    """A custom kind cannot be applied from its stored options; says why."""


def customOptionsDigest(graphic) -> str:
    """Digest of the options applyCustomKind reads (the page re-applies only when
    it changed; a time switch alone does not change it)."""
    opts = graphic.renderOptions
    rows = sorted((k, str(v)) for k, v in opts.items() if k.startswith(CUSTOM_OPTION_PREFIXES))
    return _hashlib.sha1(repr(rows).encode('utf-8')).hexdigest()


async def applyCustomKind(graphic, sceneManager, parent=None, *, lookupTable=None) -> bool:
    """(Re)build the scene items of ``graphic``'s custom kind from renderOptions.
    False when the graphic has no custom kind."""
    ck = graphic.renderOptions.get('custom.kind', '')
    if not ck:
        return False
    fn = _HEADLESS.get(ck)
    if fn is None:
        raise CustomKindError(f'unknown custom kind {ck!r}')
    if sceneManager is None and ck in ('oil', 'zone'):
        raise CustomKindError(f'{ck}: the graphic is not shown in a view')
    return bool(await fn(graphic, sceneManager, parent, lookupTable))


_VORTEX_FIELDS = {'Q': 'Q', 'lambda2': 'lambda2'}


VORTEX_ITEM = 'vortex.surface'     # 'true' on the display item of the surface that the graphic itself made


def _ownVortexItem(graphic, method: str):
    """The display item of the vortex surface that ``graphic`` made, of whatever method, or None. Any other
    surface in the graphic is the user's. A project saved without the mark is read by the surface names."""
    from su2flow_ui.base.scaffold.iso_surface import IsoSurface
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    marked, named, wanted = None, None, None
    for uuid, item in (getattr(graphic, 'displayItems', None) or {}).items():
        scaffold = ScaffoldsDB().findScaffold(uuid)
        code = str(getattr(getattr(scaffold, 'field', None), 'codeName', ''))
        if not isinstance(scaffold, IsoSurface) or code not in _VORTEX_FIELDS.values():
            continue
        if item.properties.get(VORTEX_ITEM) == 'true':
            marked = item
        if str(scaffold.name).startswith(f'{code}-iso'):
            named = item
            wanted = item if code == _VORTEX_FIELDS.get(method) else wanted
    return marked or wanted or named


def vortexScaffoldOf(graphic, method: str):
    """The vortex iso-surface ``graphic`` draws for ``method``, or None."""
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    item = _ownVortexItem(graphic, method)
    scaffold = None if item is None else ScaffoldsDB().findScaffold(item.scaffoldUuid)
    if scaffold is None or str(scaffold.field.codeName) != _VORTEX_FIELDS.get(method):
        return None
    return scaffold


async def _movedVortexSurface(graphic, method: str, text: str):
    """The vortex surface ``graphic`` already draws for ``method``, at its new iso-value, or None. A second
    save of the editor then adds no second surface. One that another graphic draws too is moved by none."""
    from su2flow_ui.view.results.graphics import scene_tools
    scaffold = vortexScaffoldOf(graphic, method)
    if scaffold is None:
        return None
    iso = await (scene_tools._qIsoValue(graphic, scaffold.field, text) if method == 'Q'
                 else scene_tools._lambda2IsoValue(graphic, text))
    if iso != scaffold.isoValues:
        if _shared(graphic, scaffold):
            return None
        await _gfx.surface_iso_set(scaffold, iso)
    return scaffold


def _shared(graphic, scaffold) -> bool:
    """True when another graphic draws ``scaffold`` too."""
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    return any(g.uuid != graphic.uuid and scaffold.uuid in g.displayItems
               for g in GraphicsDB().getVisualReports().values())


async def _headless_vortex(graphic, scene, parent, lookupTable):
    # S6A S6-3: the iso-value is stored through results.graphic_edit.surface_iso_set
    from su2flow_ui.view.results.graphics import scene_tools
    from .graphic_editor import _keep
    opts = graphic.renderOptions
    method = opts.get('custom.vortex.method', 'Q')
    if method not in _VORTEX_FIELDS:
        raise CustomKindError(f'vortex: method {method!r} is not Q, lambda2 or swirl')
    text = str(opts.get('custom.vortex.value', '') or '').strip()
    if text:
        try:
            number = float(text)
        except ValueError:
            raise CustomKindError(f'vortex: iso-value {text!r} is not a number') from None
        if not _math.isfinite(number):
            raise CustomKindError(f'vortex: iso-value {text!r} is not a finite number')
    former = _ownVortexItem(graphic, method)
    scaffold = vortexScaffoldOf(graphic, method)
    if scaffold is not None:
        iso = (text or scaffold.isoValues) if method == 'Q' else await scene_tools._lambda2IsoValue(graphic, text or None)
        if iso != scaffold.isoValues:
            if _shared(graphic, scaffold):
                scaffold = None
            else:
                await _gfx.surface_iso_set(scaffold, iso)   # S6A S6-3
    if scaffold is None:
        scaffold = await scene_tools.createVortexIsoSurface(
            parent, graphic, method, **({'value': text} if text or method != 'Q' else {}))
        if scaffold is None:
            raise CustomKindError(f'vortex: the {method} field is not available')
        if text and text != scaffold.isoValues:
            await _gfx.call_async('results.graphic_edit.surface_iso_set',
                                  {'scaffold': scaffold, 'iso_values': text})
        await _drawScaffold(graphic, scaffold, former)
    item = (getattr(graphic, 'displayItems', None) or {}).get(scaffold.uuid)
    if item is not None:
        item.properties[VORTEX_ITEM] = 'true'
        _keep(item.properties, 'surface.smooth',
              'true' if opts.get('custom.vortex.smooth') == 'true' else 'false', 'false')
    return True


async def _drawScaffold(graphic, scaffold, former=None):
    """Draw the new vortex surface in place of ``former``, the item of the surface the graphic made before.
    The new one takes over its look. The former surface stays in the Surfaces list."""
    from su2flow_ui.base.graphic.display_item import DisplayItem
    from su2flow_ui.base.graphic.graphic import _PERSISTED_ITEM_FIELDS
    if graphic.hasScaffold(scaffold.uuid) or getattr(graphic, 'polyMesh', None) is None:
        return
    item = DisplayItem(scaffoldUuid=scaffold.uuid, dataSet=await scaffold.getDataSet(graphic.polyMesh))
    if former is not None:
        for name in _PERSISTED_ITEM_FIELDS:
            setattr(item, name, getattr(former, name))
        item.properties.update(former.properties)
        await _gfx.item_remove(graphic, former.scaffoldUuid)
    item.properties[VORTEX_ITEM] = 'true'
    await _addAndScale(graphic, item)
    if former is not None:
        await _removeUnused(former)


async def _removeUnused(former) -> None:
    """Delete the surface this graphic made before, when nothing draws or reports it now."""
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    if former.properties.get(VORTEX_ITEM) != 'true':
        return
    scaffold = ScaffoldsDB().findScaffold(former.scaffoldUuid)
    if scaffold is not None and not ScaffoldsDB().scaffoldReferences(former.scaffoldUuid):
        await ScaffoldsDB().removeScaffold(scaffold)


async def _addAndScale(graphic, item):
    """Add the surface, and let the colours cover its values (RG-179: the scale stayed at 0 to 1)."""
    await _gfx.item_add(graphic, item)   # S6A S6-3
    if hasattr(graphic, 'getValueRange'):
        graphic.rangeMin, graphic.rangeMax = graphic.getValueRange(graphic.useNodeValues, graphic.relevantScaffoldsOnly)
        await _gfx.apply(graphic)


async def _headless_oil(graphic, scene, parent, lookupTable):
    from su2flow_ui.view.results.graphics import oil_flow_dialog as ofd
    if graphic.renderOptions.get(ofd.OILFLOW_ON) == 'false':
        ofd.clearOilFlow(scene)
        return True
    if not graphic.renderOptions.get('oilflow.patch'):
        raise CustomKindError('oil: no wall chosen (oilflow.patch)')
    await ofd.drawOilFlowFromOptions(graphic, scene)
    return True


async def _headless_zone(graphic, scene, parent, lookupTable):
    from su2flow_ui.view.results.graphics.zones_panel import applyZoneOptions
    applyZoneOptions(graphic, scene)
    return True


async def _headless_mqf(graphic, scene, parent, lookupTable):
    fields = [f for f in (graphic.renderOptions.get('custom.mqf.fields')
                          or 'nonOrthoAngle,skewness').split(',') if f]
    await _gfx.quality_fields_write(graphic.time, fields)
    await graphic.updatePolyMesh()
    return True


_HEADLESS = {'vortex': _headless_vortex, 'oil': _headless_oil, 'zone': _headless_zone,
             'mqf': _headless_mqf}


# --------------------------------------------------------------------------- #
# W4-GFX-L1 (Phase E): re-apply a custom kind after an API edit.
#
# ``CustomReapplier(viewportHost, parent, report)`` listens to
# GraphicsDB.reportUpdated (the results API's commit announces every edit
# there).  When the updated graphic is the one the viewport shows and the
# digest of its custom options (customOptionsDigest) differs from the last one
# applied, it schedules applyCustomKind on the shown view's scene; a refusal goes
# to ``report(text)`` and nothing is drawn in its place.  A time switch alone
# does not change the digest, so it never re-applies (refreshOilFlow covers oil).
# The editor's Definition.apply records its digest, so a GUI edit is not applied
# twice.  The Results page creates one reapplier for its viewport and calls
# ``attach()`` (``detach()`` on close): see register_proposals W4-GFX-L1.
# --------------------------------------------------------------------------- #
_appliedDigests: dict = {}           # str(graphic uuid) -> digest last applied / seen


def noteCustomApplied(graphic) -> None:
    _appliedDigests[str(graphic.uuid)] = customOptionsDigest(graphic)


_applying: set = set()               # str(graphic uuid) of the graphics being applied now


@_contextmanager
def applying(graphic):
    """While a save or a command builds the kind itself, CustomReapplier leaves the graphic alone. The options
    are new before the surface is there, and a stored field in between made it draw a second surface."""
    key = str(graphic.uuid)
    outer = key in _applying
    _applying.add(key)
    try:
        yield
    finally:
        if not outer:
            _applying.discard(key)


_definitionApplyUnrecorded = Definition.apply


async def _definitionApplyRecorded(self) -> bool:
    with applying(self._graphic):
        ok = await _definitionApplyUnrecorded(self)
        if ok:
            noteCustomApplied(self._graphic)
    return ok


Definition.apply = _definitionApplyRecorded


class CustomReapplier:
    def __init__(self, viewportHost, parent=None, report=None):
        self._viewport = viewportHost
        self._parent = parent
        self._report = report or (lambda text: logger.warning('custom graphic: %s', text))
        self._tasks: set = set()
        self._attached = False
        self._one = asyncio.Lock()    # two quick edits are applied one after the other
        self.ran: list = []           # (uid, ok) per re-apply (callers / tests)

    @staticmethod
    def _db():
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        return GraphicsDB()

    def attach(self) -> None:
        if self._attached:
            return
        db = self._db()
        for graphic in db.getVisualReports().values():
            if graphic.renderOptions.get('custom.kind'):
                _appliedDigests.setdefault(str(graphic.uuid), customOptionsDigest(graphic))
        db.reportUpdated.asyncConnect(self._updated)
        db.reportAdded.asyncConnect(self._added)
        self._attached = True

    def detach(self) -> None:
        if not self._attached:
            return
        db = self._db()
        for signal, fn in ((db.reportUpdated, self._updated), (db.reportAdded, self._added)):
            try:
                signal.disconnect(fn)
            except AssertionError:
                pass
        for task in list(self._tasks):
            task.cancel()
        self._attached = False

    def pending(self) -> list:
        return [t for t in self._tasks if not t.done()]

    async def _added(self, uid) -> None:
        graphic = self._db().getVisualReports().get(uid)
        if graphic is not None:
            noteCustomApplied(graphic)

    async def _updated(self, uid) -> None:
        graphic = self._db().getVisualReports().get(uid)
        if graphic is None or not graphic.renderOptions.get('custom.kind') or str(uid) in _applying:
            return
        key, digest = str(uid), customOptionsDigest(graphic)
        if _appliedDigests.get(key) == digest:
            return
        if getattr(self._viewport, 'currentGraphicUid', None) != uid:
            _appliedDigests[key] = digest       # not shown: the next view builds from the options
            return
        _appliedDigests[key] = digest
        task = asyncio.ensure_future(self._apply(graphic))
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    async def _apply(self, graphic) -> None:
        view = self._viewport.currentView() if hasattr(self._viewport, 'currentView') else None
        scene = getattr(view, '_sceneManager', None)
        try:
            async with self._one:
                await applyCustomKind(graphic, scene, self._parent,
                                      lookupTable=getattr(view, '_lookupTable', None))
            self.ran.append((graphic.uuid, True))
            refresh = getattr(getattr(view, '_view', None), 'refresh', None)
            if refresh is not None:
                refresh()
        except Exception as exc:  # noqa: BLE001 - reported, never drawn as an empty view
            self.ran.append((graphic.uuid, False))
            self._report(f'{graphic.name}: {exc}')


# P4 gfxb GFX-22: swirling strength (a third vortex method) and colour by
# helicity / normalised helicity -- see vortex_swirl.
from . import vortex_swirl as _vortex_swirl  # noqa: E402

import sys as _sys  # noqa: E402

_vortex_swirl.install(_sys.modules[__name__])


def gateDataEntries(menu) -> None:
    """OLD-P3-D3: give a Classic menu the FA-A47-2 data gate (entries keyed by
    ``action.data()``), synced now and each time the menu opens."""
    menu.aboutToShow.connect(lambda: syncNewGraphicEntries(menu.actions()))
    syncNewGraphicEntries(menu.actions())


def gateDataEntry(action, key: str):
    """OLD-P3-D3: key one menu entry and hide it when the case has no data for it."""
    action.setData(key)
    syncNewGraphicEntries([action])
    return action


# OLD-P3-D4: canvas slots (the Results action bar's 'view' entries) that need
# case data, keyed like the New graphic entries so syncNewGraphicEntries gates them.
VIEW_SLOT_DATA = {'_openZonesPanel': 'custom:zone'}
# The entry keys syncNewGraphicEntries gates (FA-A47-2, OLD-P3-D5 zones).
DATA_GATED_KEYS = ('custom:zone',)


# S6A (S6-3): the graphic's persists go through the command layer
# (results.graphic_edit.*).
from su2flow_ui.commands.results_graphics import client as _gfx  # noqa: E402


# --------------------------------------------------------------------------- #
# RG-92 / RG-94 (Results check 2026-12-21).  RG-92: one New menu is cleared and
# filled again for every Results page, so a list of its entries kept from the
# first fill holds deleted objects; the gate reads the menu's own entries each
# time it opens and is connected once per menu.  RG-94: a New entry of "More
# graphics" makes a graphic of its own.  The editor creates it (loadNew): Save
# reads its mesh, shows it (its lines, zones and files are items of the shown
# view) and runs the kind; a refused Save puts the earlier view back.
# --------------------------------------------------------------------------- #
#: name prefix of a new custom graphic
CUSTOM_NAME_PREFIX = {'vortex': 'vortex-cores', 'oil': 'oil-flow', 'zone': 'zones',
                      'mqf': 'mesh-quality'}


def _gateMenuOnce(menu) -> None:
    if menu.property('newGraphicGate'):
        return
    menu.setProperty('newGraphicGate', True)
    menu.aboutToShow.connect(lambda: syncNewGraphicEntries(menu.actions()))


def newCustomGraphic(workspace, ck: str):
    """``(graphic, times)``: a new graphic of custom kind ``ck``, not yet in the
    project, at the time of the shown graphic (else the latest); ``(None, [])``
    when the case has no results (zones need the mesh only). A steady solution has
    no time: the graphic then keeps the mark and the digest of that solution."""
    from uuid import uuid4

    from su2flow_ui.base.graphic.graphic import Graphic
    from su2flow_ui.base.graphic.graphic_kind import stampKind
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
    times = list(WorkflowAPIFacade.instance().get_times() or ())
    options = {}
    if not times:
        from su2flow.snapshot_graphics import untimed
        times, options = untimed()
        if not times:
            if ck != 'zone':
                return None, []
            times = ['0']
    graphic = Graphic(uuid=uuid4(), name=GraphicsDB().getNewGraphicName(CUSTOM_NAME_PREFIX[ck]))
    shown = str(getattr(_shownGraphic(workspace), 'time', '') or '')
    graphic.time = shown if shown in times else times[-1]
    graphic.renderOptions.update(options)
    if ck != 'zone':
        from .quick_graphic import _availableFields
        fields = _availableFields()
        if fields and graphic.field not in fields:      # the default is not in this result
            graphic.field = fields[0]
    graphic.fieldDisplayName = graphic.getDefaultFieldDisplayName()
    stampKind(graphic, 'custom', ck)
    return graphic, times


def _viewState(workspace) -> list:
    """The uids on screen, the shown graphic first."""
    viewport = getattr(workspace, '_viewport', None)
    first = getattr(viewport, 'currentGraphicUid', None)
    uids = list(viewport.activeGraphicUids()) if hasattr(viewport, 'activeGraphicUids') else []
    return ([first] if first is not None else []) + [u for u in uids if u != first]


def _restoreView(workspace, uids) -> None:
    from su2flow_ui.base.graphic.graphics_db import GraphicsDB
    viewport = workspace._viewport
    stored = GraphicsDB().getVisualReports()
    graphics = [stored[u] for u in uids if u in stored]
    if not graphics:
        viewport.clear()
        return
    viewport.showGraphic(graphics[0])
    for graphic in graphics[1:]:
        viewport.addGraphic(graphic)


def _dropUnsaved(workspace, editor) -> None:
    """The New window closed without a save: nothing of the graphic stays."""
    editor.discardDraft()
    graphic = editor.graphic()
    viewport = getattr(workspace, '_viewport', None)
    if (graphic is not None and not editor.createdSaved()
            and getattr(viewport, 'currentGraphicUid', None) == graphic.uuid):
        _restoreView(workspace, editor.viewBefore or [])


async def _surfaceForQuality(workspace, graphic) -> None:
    """Mesh-quality values need a surface: the chosen or shown one, else the
    mesh boundaries."""
    from su2flow_ui.base.graphic.display_item import DisplayItem
    if graphic.displayItems:
        return
    from .quick_graphic import preselectedSurface
    scaffold = preselectedSurface(workspace)
    if scaffold is None and hasattr(workspace, '_ensureMeshDisplayScaffold'):
        scaffold = await workspace._ensureMeshDisplayScaffold()
    if scaffold is not None:
        await _gfx.item_add(graphic, DisplayItem(scaffoldUuid=scaffold.uuid, itemType='contour'))


async def colourByQuality(graphic, fields) -> bool:
    """Colour ``graphic`` by the first of ``fields`` the case now has; one that
    already shows one of them keeps it."""
    from su2flow_ui.base.graphic.graphic_fields import graphicFields
    from su2flow_ui.case_io.solver_field import getSolverFieldName
    byName = {}
    try:
        offered = list(graphicFields(includeCoordinate=False))
    except Exception:           # noqa: BLE001 - no case database open: nothing to recolour
        logger.debug('mesh quality: the case fields cannot be read', exc_info=True)
        return False
    for field in offered:
        try:
            byName.setdefault(getSolverFieldName(field), field)
        except Exception:       # noqa: BLE001 - a field without a file name colours nothing here
            continue
    shown = [n for n in fields if byName.get(n) is not None and byName[n] == graphic.field]
    if shown:
        return True
    field = next((byName[n] for n in fields if n in byName), None)
    if field is None:
        return False
    graphic.field = field
    fieldChanged(graphic)
    graphic.fieldDisplayName = graphic.getDefaultFieldDisplayName()
    return True


_definitionApplyExisting = Definition.apply


async def _definitionApplyOrCreate(self) -> bool:
    editor = self._editor
    if not getattr(editor, 'creating', lambda: False)():
        ok = await _definitionApplyExisting(self)
        if ok and self._ck == 'mqf' and await colourByQuality(self._graphic, self.chosenFields()):
            await self._graphic.updatePolyMesh()
        return ok
    problems = self.inputProblems()
    if problems:
        editor._message.setText('; '.join(problems))
        return False
    from su2flow_ui.view.results.graphics import graphic_build
    workspace, graphic = editor.workspace(), self._graphic
    if editor.viewBefore is None:       # a second Save keeps the first view
        editor.viewBefore = _viewState(workspace)
    ok = False
    try:
        if self._ck == 'mqf':
            await _surfaceForQuality(workspace, graphic)
        await graphic_build.run(graphic.updatePolyMesh(), owner=workspace,
                                label=editor.tr('Creating {}').format(graphic.name))
        if not workspace._viewport.showGraphic(graphic):
            editor._message.setText(editor.tr('The new graphic could not be shown.'))
            return False
        if self._panel is not None:     # the zones / oil-flow panel draws in the view just bound
            self._panel._scene = editor._sceneManager()
        ok = await _definitionApplyExisting(self)
        if ok and self._ck == 'mqf' and await colourByQuality(graphic, self.chosenFields()):
            await graphic.updatePolyMesh()
        return ok
    except graphic_build.GraphicBuildCancelled:
        editor._message.setText(editor.tr('Canceled. Nothing was created.'))
        return False
    finally:
        if not ok:
            _restoreView(workspace, editor.viewBefore)


Definition.apply = _definitionApplyOrCreate
