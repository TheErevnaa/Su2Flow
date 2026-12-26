#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Swirling strength and helicity in the vortex graphic (P4 GFX-22).

The vortex graphic's Definition tab offers a third method, "Swirling strength
(λci)": an iso-surface of ``swirlingStrength`` (default 10 % of its maximum,
checked against its range), and a "Colour by" row: the graphic's own field, or
helicity / normalised helicity (the rotation sense of each core).  The fields
are computed from the SU2 velocity by ``su2flow.vortex``.  Helicity is zero in
a 2D flow, so the row then offers the graphic's own field only.

Stored: ``custom.vortex.method`` 'swirl', ``custom.vortex.colourBy`` ('' |
'helicity' | 'normalisedHelicity').  The headless re-apply (applyCustomKind)
reads both, so a reopened or API-edited graphic draws the same.

``install()`` (called once from graphic_custom) wraps scene_tools'
createVortexIsoSurface / _lambda2IsoValue, graphic_custom's vortex Definition
and its headless vortex path; Q and lambda2 are unchanged.
"""
from __future__ import annotations

from uuid import uuid4

METHOD = 'swirl'
COLOUR_KEY = 'custom.vortex.colourBy'
FIELD_BEFORE_KEY = 'custom.vortex.fieldBefore'   # the graphic field a measure colouring replaced
COLOUR_CHOICES = (('', 'The graphic field'), ('helicity', 'Helicity (velocity · vorticity)'),
                  ('normalisedHelicity', 'Normalised helicity (rotation sense)'))


def colourChoices(stored='', field=''):
    """The rows of Colour by. A stored choice stays listed, so it is never changed unseen."""
    from su2flow import desktop_volume
    window = desktop_volume._active()
    planar = window is not None and desktop_volume.dimension(window) == 2
    return tuple((key, label if key or not field else field) for key, label in COLOUR_CHOICES
                 if not planar or key in ('', stored))


def _fieldOf(codeName: str):
    from su2flow_ui.base.constants import FieldCategory
    from su2flow_ui.base.field import getFieldInstance
    return getFieldInstance(FieldCategory.COLLATERAL.value, codeName)


async def swirlIsoValue(graphic, value) -> str:
    """A drawable swirling strength at the graphic's time (raises ``Lambda2Error``)."""
    from su2flow.desktop_volume import vortex_iso
    return await vortex_iso(graphic, 'swirlingStrength', value)


async def createSwirlIsoSurface(graphic, value=None):
    from su2flow_ui.base.constants import VectorComponent
    from su2flow_ui.base.scaffold.iso_surface import IsoSurface
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from su2flow_ui.commands.results_graphics import client as _gclient
    isoValue = await swirlIsoValue(graphic, value)
    name = 'swirlingStrength-iso'
    if ScaffoldsDB().nameDuplicates(None, name):
        name = ScaffoldsDB()._getNewScaffoldName(name)
    scaffold = IsoSurface(uuid=uuid4(), name=name, field=_fieldOf('swirlingStrength'),
                          fieldComponent=VectorComponent.MAGNITUDE, isoValues=isoValue,
                          surfacePerValue=1, spacing='1')
    await _gclient.surface_add(scaffold)
    return scaffold


async def _colourReady(graphic) -> None:
    """Compute the measure that Colour by names. ``Lambda2Error`` says why there is none."""
    choice = str(graphic.renderOptions.get(COLOUR_KEY, '') or '')
    if choice in ('helicity', 'normalisedHelicity'):
        from su2flow.desktop_volume import ensure_field
        await ensure_field(graphic, choice)


async def applyColourBy(graphic) -> bool:
    """Colour the vortex graphic by helicity / normalised helicity when chosen.
    True when the graphic's field was set."""
    from su2flow_ui.view.results.graphics.colormap_range_modes import fieldChanged
    choice = str(graphic.renderOptions.get(COLOUR_KEY, '') or '')
    before = graphic.renderOptions.get(FIELD_BEFORE_KEY, '')
    if choice not in ('helicity', 'normalisedHelicity'):
        if before:                       # "The graphic field" again: the original field returns
            from su2flow_ui.base.field import getFieldInstance
            category, _slash, codeName = before.partition('/')
            original = getFieldInstance(category, codeName)
            graphic.renderOptions.pop(FIELD_BEFORE_KEY, None)
            if original is not None and graphic.field != original:
                graphic.field = original
                fieldChanged(graphic)
                graphic.fieldDisplayName = graphic.getDefaultFieldDisplayName()
                await graphic.updatePolyMesh()
        return False
    await _colourReady(graphic)
    field = _fieldOf(choice)
    if not before and graphic.field.codeName not in ('helicity', 'normalisedHelicity'):
        graphic.renderOptions[FIELD_BEFORE_KEY] = f'{graphic.field.category.value}/{graphic.field.codeName}'
    if graphic.field != field:
        graphic.field = field
        fieldChanged(graphic)
        graphic.fieldDisplayName = graphic.getDefaultFieldDisplayName()
        await graphic.updatePolyMesh()
    return True


# --------------------------------------------------------------------------- #
# wrappers
# --------------------------------------------------------------------------- #
def _wrapSceneTools(scene_tools):
    create, isoValue = scene_tools.createVortexIsoSurface, scene_tools._lambda2IsoValue
    if getattr(create, '_gfx22', False):
        return

    async def createVortexIsoSurface(parent, graphic, kind: str = 'Q', value=None):
        if kind == METHOD:
            return await createSwirlIsoSurface(graphic, value)
        return await create(parent, graphic, kind, value)

    async def _lambda2IsoValue(graphic, value) -> str:
        if (getattr(graphic, 'renderOptions', None) or {}).get('custom.vortex.method') == METHOD:
            return await swirlIsoValue(graphic, value)
        return await isoValue(graphic, value)

    createVortexIsoSurface.__doc__ = create.__doc__
    createVortexIsoSurface._gfx22 = True
    scene_tools.createVortexIsoSurface = createVortexIsoSurface
    scene_tools._lambda2IsoValue = _lambda2IsoValue


def _wrapDefinition(gc):
    Definition = gc.Definition
    build, apply = Definition._build_vortex, Definition._apply_vortex

    def _build_vortex(self, f):
        build(self, f)
        from .graphic_editor_forms import combo
        method = self.widgets['method']
        method.addItem(self._editor.tr('Swirling strength (λci)'), METHOD)
        stored = self._graphic.renderOptions.get('custom.vortex.method', 'Q')
        if stored == METHOD:
            method.setCurrentIndex(method.findData(METHOD))
            self.widgets['value'].setPlaceholderText('10% of max')
        chosen = self._graphic.renderOptions.get(COLOUR_KEY, '')
        before = self._graphic.renderOptions.get(FIELD_BEFORE_KEY, '')
        own = None
        if before:
            from su2flow_ui.base.field import getFieldInstance
            own = getFieldInstance(*before.split('/', 1))
        field = getattr(own, 'text', '') or getattr(self._graphic, 'fieldDisplayName', '')
        colour = combo('vortexColourBy', colourChoices(chosen, field), chosen, self._editor)
        colour.setToolTip(self._editor.tr(
            'Colour the vortex surfaces by helicity (velocity · vorticity), or by its normalised form '
            '(+1 / -1: the core turns with / against the flow).'))
        f.row('Colour by', colour)
        self.widgets['colourBy'] = colour
        from .graphic_editor import _keep
        options = self._graphic.renderOptions
        apply_ = getattr(self._editor, '_apply', None)
        if apply_ is not None:      # the editor's own save stage writes the choice
            apply_.append(lambda: _keep(options, COLOUR_KEY, colour.currentData() or '', ''))
        label = f._labels.get('Field')
        texts = getattr(f, '_texts', [])
        for i, (widget, fn) in enumerate(texts):
            if widget is label:
                texts[i] = (widget, lambda fn=fn: (
                    'λci, the swirl frequency (imaginary part of the complex eigenvalues '
                    'of the velocity gradient)' if method.currentData() == METHOD
                    else fn()))

    async def _apply_vortex(self):
        from .graphic_editor import _keep
        colour = self.widgets.get('colourBy')
        if colour is not None:
            _keep(self._graphic.renderOptions, COLOUR_KEY, colour.currentData() or '', '')
        message = self._editor._message
        try:        # a refusal comes before the surface is changed
            await _colourReady(self._graphic)
        except gc_errors() as exc:
            message.setText(self._editor.tr('Helicity: {}').format(exc))
            return False
        ok = await apply(self)
        if self.widgets['method'].currentData() == METHOD and message.text().startswith('λ2: '):
            message.setText(self._editor.tr('Swirling strength: {}').format(message.text()[4:]))
        if not ok:
            return False
        try:
            await applyColourBy(self._graphic)
        except gc_errors() as exc:
            message.setText(self._editor.tr('Helicity: {}').format(exc))
            return False
        return True

    Definition._build_vortex = _build_vortex
    Definition._apply_vortex = _apply_vortex


def gc_errors():
    from su2flow_ui.services.results.vortex_fields import Lambda2Error
    return (Lambda2Error,)


def _wrapHeadless(gc):
    base = gc._HEADLESS['vortex']

    async def _headless_vortex(graphic, scene, parent, lookupTable):
        await _colourReady(graphic)     # a refusal comes before the surface is changed
        ok = await base(graphic, scene, parent, lookupTable)
        await applyColourBy(graphic)
        return ok
    gc._HEADLESS['vortex'] = _headless_vortex
    gc._VORTEX_FIELDS[METHOD] = 'swirlingStrength'


_installed = False


def install(gc) -> None:
    global _installed
    if _installed:
        return
    _installed = True
    from su2flow_ui.view.results.graphics import scene_tools
    _wrapSceneTools(scene_tools)
    _wrapDefinition(gc)
    _wrapHeadless(gc)
