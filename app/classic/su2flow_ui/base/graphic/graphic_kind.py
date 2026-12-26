#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Graphic kinds and the persisted kind key (Wave 4 GFX, API_CONTRACTS G9 / GFX-01).

Before Wave 4 a graphic's kind was never stored: ``GraphicEditor._kindOf``
re-inferred it from the display items every time the graphic was opened, so
an edit that changed the evidence (vectors switched on in the Advanced dialog,
streamlines switched off on the only item) silently turned a contour into a
vectors graphic or a pathlines graphic into a contour.

The kind is now persisted in the existing ``Graphic.renderOptions`` dict
(no schema change): ``renderOptions['kind']`` plus, for a custom graphic,
``renderOptions['custom.kind']`` (already read by the editor).  A graphic saved
before Wave 4 has no ``kind`` key; it is inferred ONCE (``inferKind``) and the
key is written at its next save (``stampKind``).

Qt-free and view-free: the tables below moved here from
``view/results/workspace/graphic_editor.py`` (0 register-cited lines, S-MOVE),
which re-exports them.
"""
from __future__ import annotations

KIND_KEY = 'kind'
CUSTOM_KIND_KEY = 'custom.kind'

# The mockup's tab list per kind (``GT``).
GRAPHIC_TABS: dict[str, tuple[str, ...]] = {
    'contour': ('Data', 'Levels', 'Colour', 'Display', 'Filters'),
    'vectors': ('Data', 'Glyphs', 'Sampling', 'Colour', 'Display', 'Filters'),
    # GW.6 results_ws/16 (2026-12-07): no Pulse tab; its rows sit on Style and Integration
    'pathlines': ('Seeds', 'Integration', 'Style', 'Colour', 'Display', 'Filters'),
    'mesh': ('Display', 'Quality', 'Filters'),
    'custom': ('Definition', 'Colour', 'Display', 'Filters'),
}
# The mockup's KIND / CK labels (selection bar).
KIND_LABELS = {'contour': 'Contour', 'vectors': 'Vectors', 'pathlines': 'Streamlines',
               'mesh': 'Mesh display', 'custom': 'Custom graphic'}
CUSTOM_KINDS = {'vortex': 'Vortex cores (Q, λ2)', 'oil': 'Oil-flow lines on a wall',
                'zone': 'Zone surfaces', 'mqf': 'Mesh-quality fields'}
# Workspace / tree kind names that mean a mockup kind.
KIND_ALIASES = {'contours': 'contour', 'more': 'custom'}


def normaliseKind(kind) -> str:
    """The mockup kind for a workspace/tree alias; '' for an unknown kind."""
    kind = KIND_ALIASES.get(kind or '', kind or '')
    return kind if kind in GRAPHIC_TABS else ''


def inferKind(graphic) -> str:
    """The legacy inference (was ``GraphicEditor._kindOf``'s body): what the
    display items and options suggest.  Used only for a graphic with no
    persisted kind."""
    if graphic is None:
        return 'contour'
    items = list(getattr(graphic, 'displayItems', {}).values())
    types = {getattr(i, 'itemType', '') for i in items}
    options = getattr(graphic, 'renderOptions', {}) or {}
    if 'mesh' in types or options.get('mesh.display') == 'true':
        return 'mesh'
    if 'pathlines' in types or any(getattr(i, 'streamlinesOn', False) for i in items):
        return 'pathlines'
    if getattr(graphic, 'includeVectors', False):
        return 'vectors'
    if options.get(CUSTOM_KIND_KEY) in CUSTOM_KINDS:
        return 'custom'
    return 'contour'


def persistedKind(graphic) -> str:
    """The stored ``renderOptions['kind']`` when it names a kind, else ''."""
    options = getattr(graphic, 'renderOptions', None) or {}
    return normaliseKind(options.get(KIND_KEY, ''))


def kindOf(graphic, refKind: str = '') -> str:
    """The kind to open ``graphic`` as.

    Order: the persisted key (the graphic's own identity), then the caller's
    hint (tree classification of a graphic saved before Wave 4), then the
    legacy inference."""
    stored = persistedKind(graphic) if graphic is not None else ''
    if stored:
        return stored
    hinted = normaliseKind(refKind)
    if hinted:
        return hinted
    return inferKind(graphic)


def customKindOf(graphic) -> str:
    options = getattr(graphic, 'renderOptions', None) or {}
    ck = options.get(CUSTOM_KIND_KEY, '')
    return ck if ck in CUSTOM_KINDS else ''


def stampKind(graphic, kind: str = '', customKind: str = '') -> str:
    """Write the persisted kind key (and ``custom.kind`` for a custom kind).

    ``kind`` '' keeps a stored kind, else infers it.  Returns the kind written.
    Raises ``ValueError`` for an unknown kind or custom kind."""
    if kind:
        normal = normaliseKind(kind)
        if not normal:
            raise ValueError(f'unknown graphic kind {kind!r}')
    elif notSupported(graphic):
        return graphic.renderOptions.get(KIND_KEY, '')
    else:
        normal = persistedKind(graphic) or inferKind(graphic)
    options = graphic.renderOptions
    options[KIND_KEY] = normal
    if normal == 'custom' and customKind:
        if customKind not in CUSTOM_KINDS:
            raise ValueError(f'unknown custom graphic kind {customKind!r}')
        options[CUSTOM_KIND_KEY] = customKind
    return normal


# ---------------------------------------------------------------------- #
# Workspace naming (S-COPY of results_workspace_page.py, which no Wave 4
# package may edit; tests/test_w4gfx_api_graphics.py pins the parity)
# ---------------------------------------------------------------------- #
#: ``_GRAPHICS_KIND_TO_GROUP`` (results_workspace_page.py:65)
WORKSPACE_KIND_TO_GROUP = {
    'mesh': 'mesh', 'scaffold': 'contours', 'contour': 'contours', 'vectors': 'vectors',
    'pathlines': 'pathlines',
    'clip': 'more', 'threshold': 'more', 'isoVolume': 'more',
}
#: FA-RR4-4: item types nothing draws; no longer offered for creation, an old
#: project's item keeps its type and its tree row says it is not drawable
UNDRAWN_ITEM_TYPES = ('clip', 'threshold', 'isoVolume')
#: what older projects may hold and SU2 has no data for: item types, kinds and custom kinds.
#: Such a graphic stays in the project as it is. It is listed, and not drawn, edited or given a new kind.
_OLD_ITEM_TYPES = {'particles', 'particleTracks', 'setsVtk'}
_OLD_KINDS = {(KIND_KEY, 'dpm'), (CUSTOM_KIND_KEY, 'loadfo')}


def notSupported(graphic) -> bool:
    """True for a graphic of an older project that SU2 results cannot fill."""
    options = getattr(graphic, 'renderOptions', None) or {}
    return (any(options.get(key) == value for key, value in _OLD_KINDS)
            or any(getattr(item, 'itemType', '') in _OLD_ITEM_TYPES
                   for item in (getattr(graphic, 'displayItems', None) or {}).values()))


#: ``_duplicateGraphic``'s name prefix per workspace kind
DUPLICATE_PREFIX = {'mesh': 'mesh-display', 'pathlines': 'streamlines'}
#: ``_newGraphic``'s name prefix per preset (anything else: 'graphic')
NEW_GRAPHIC_PREFIX = {'contour': 'contour', 'vectors': 'vectors', 'pathlines': 'streamlines',
                      'custom': 'graphic'}
MESH_DISPLAY_SCAFFOLD_NAME = 'Mesh_boundaries'
#: the name in projects saved before 2026-12-22; ScaffoldsDB.load reads it as the name above
OLD_MESH_DISPLAY_SCAFFOLD_NAME = '__foamflow_mesh_display_boundaries__'
MESH_DISPLAY_GRAPHIC_NAME = 'mesh-display'


def workspaceKind(graphic) -> str:
    """The first element of ``ResultsWorkspacePage._classifyGraphic``."""
    items = list(getattr(graphic, 'displayItems', {}).values())
    itemTypes = [getattr(item, 'itemType', 'scaffold') for item in items]
    if (getattr(graphic, 'renderOptions', {}).get('mesh.display') == 'true'
            or any(t == 'mesh' for t in itemTypes)):
        return 'mesh'
    if any(t == 'pathlines' for t in itemTypes) \
            or any(getattr(item, 'streamlinesOn', False) for item in items):
        return 'pathlines'
    if getattr(graphic, 'includeVectors', False) \
            or any(t == 'vectors' for t in itemTypes) \
            or any(getattr(item, 'vectorsOn', False) for item in items):
        return 'vectors'
    primary = itemTypes[0] if itemTypes else 'contour'
    if WORKSPACE_KIND_TO_GROUP.get(primary, 'more') == 'contours':
        return 'contour'
    return primary


def duplicatePrefix(graphic) -> str:
    kind = workspaceKind(graphic)
    return DUPLICATE_PREFIX.get(kind, kind)


def nextGraphicName(base: str, names) -> str:
    """``ResultsWorkspacePage._nextGraphicName``: the first ``base-N`` whose
    casefold is not among ``names``."""
    folded = {str(n).casefold() for n in names}
    index = 1
    while f'{base}-{index}'.casefold() in folded:
        index += 1
    return f'{base}-{index}'


#: mockup kind -> the workspace preset ``_applyGraphicPreset`` takes
KIND_PRESET = {'contour': 'contour', 'vectors': 'vectors', 'pathlines': 'pathlines',
               'custom': 'custom', 'mesh': 'mesh'}


def applyGraphicPreset(graphic, preset='custom') -> None:
    """``ResultsWorkspacePage._applyGraphicPreset`` (S-COPY)."""
    if preset == 'vectors':
        graphic.includeVectors = True
    for item in getattr(graphic, 'displayItems', {}).values():
        if preset == 'contour':
            item.itemType = 'contour'
        elif preset == 'vectors':
            item.itemType = 'vectors'; item.visibility = False    # RG-56: arrows only  # noqa: E702
            item.vectorsOn = True
        elif preset == 'pathlines':
            item.itemType = 'pathlines'; item.properties.setdefault('stream.style', 'tube')    # RG-57  # noqa: E702
            item.visibility = False
            item.streamlinesOn = True


# ---- GW.7 nsh (EOF seam; no cited line moves): ONE Mesh Display graphic builder.
# The page's Mesh Display (results_workspace_page._newMeshGraphic) and results_api
# GraphicsAPI.create('mesh') build the graphic with these two functions, so both
# store the same graphic (tests/test_gw7_nsh_mesh_display_parity.py).
#: the Mesh Display item's solid colour
MESH_DISPLAY_COLOUR = '#d8dde3'


def addMeshDisplayItem(graphic, scaffoldUuid):
    """Add the Mesh Display item (the boundary mesh, faces and edges in one
    solid colour) on surface ``scaffoldUuid`` to ``graphic``; returns the item."""
    from su2flow_ui.base.graphic.display_item import DisplayItem
    from su2flow_ui.base.graphic.graphic import colorFromHex
    item = DisplayItem(scaffoldUuid=scaffoldUuid, itemType='mesh', solidColor=True,
                       color=colorFromHex(MESH_DISPLAY_COLOUR), edges=True, faces=True,
                       properties={'mesh.display': 'true'})
    graphic.displayItems[scaffoldUuid] = item
    item.instanceUpdated.asyncConnect(graphic._displayItemUpdated)
    return item


def markMeshDisplay(graphic) -> None:
    """The graphic-level Mesh Display marks: field label 'Mesh', ``mesh.display``."""
    graphic.fieldDisplayName = 'Mesh'
    graphic.renderOptions['mesh.display'] = 'true'


def findMeshDisplayGraphic(graphics):
    """GW.7 nsh: the existing Mesh Display graphic among ``graphics`` (or None): the
    page's Mesh Display shows it and results_api create('mesh') returns it instead
    of making mesh-display-2.  A graphic marked ``mesh.display``, or one with a mesh
    item."""
    for graphic in graphics:
        if getattr(graphic, 'renderOptions', {}).get('mesh.display') == 'true':
            return graphic
        for item in getattr(graphic, 'displayItems', {}).values():
            if (getattr(item, 'itemType', '') == 'mesh'
                    or getattr(item, 'properties', {}).get('mesh.display') == 'true'):
                return graphic
    return None
