#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Centralized scaffold create / edit dispatch (Fluent rework, increment 7).

Single source of truth for "which scaffold class + which dialog" per kind, so
the Results workspace can manage scaffolds (Surfaces) and the standalone
ScaffoldsPage can eventually be retired without duplicating the mapping. Mirrors
``ScaffoldsPage``'s per-type construction (dialog argument quirks included).
"""
from __future__ import annotations

# Add-menu entries: (label, kind). Mirrors the ScaffoldsPage add menu.
SCAFFOLD_MENU = (
    ('Boundary', 'boundary'),
    ('Disk', 'disk'),
    ('Iso Surface', 'isoSurface'),
    ('Line', 'line'),
    ('Rake', 'rake'),
    ('Parallelogram', 'parallelogram'),
    ('Plane', 'plane'),
    ('Sphere', 'sphere'),
    ('Point', 'point'),
    ('Iso-Clip', 'isoClip'),
)

# N-24 kinds (WP-40). Fully supported by newScaffold()/dialogFor(); kept out of
# SCAFFOLD_MENU until WP-20 offers them in the grouped + New menu and the tree
# (WP-21) has groups for them; then WP-20 appends this tuple to SCAFFOLD_MENU.
NEW_SURFACE_KINDS = (
    ('Region', 'region'),
    ('Curve', 'curve'),
)


def newScaffold(kind: str):
    """A fresh scaffold of ``kind`` with a unique uuid and generated name (W4 S-MOVE:
    the factory table lives in ``services/results_api/scaffold_kinds``)."""
    from su2flow_ui.services.results_api.scaffold_kinds import newScaffold as _new
    scaffold = _new(kind)
    if kind == 'plane':
        _facingAFlatCase(scaffold)
    return scaffold


def _facingAFlatCase(scaffold) -> None:
    """A27: in a flat case a new plane lies in the mesh, its normal along the thinnest direction."""
    from .guided_surface import isFlat
    from .quick_graphic import midPlane
    try:
        from .surface_geometry import meshBounds
        bounds = meshBounds()
    except Exception:  # noqa: BLE001 - no mesh yet: the usual start values
        return
    plane = midPlane(bounds)
    if plane is not None and isFlat(bounds):
        for part, vector in zip(('origin', 'normal'), plane):
            for axis, value in zip('XYZ', vector):
                setattr(scaffold, part + axis, repr(float(value)))


def dialogFor(parent, scaffold, isNew: bool = False):
    """The dialog of ``_dialogFor``. Every number box shows a refused entry, such as a pasted list."""
    from PySide6.QtGui import QDoubleValidator
    from PySide6.QtWidgets import QLineEdit
    from su2flow_ui.view.widgets.inline_number_check import installNumberCheck
    dialog = _dialogFor(parent, scaffold, isNew)
    for edit in dialog.findChildren(QLineEdit) if dialog is not None else ():
        if isinstance(edit.validator(), QDoubleValidator):
            installNumberCheck(edit, dialog.tr('Enter one finite number.'))
    return dialog


def _dialogFor(parent, scaffold, isNew: bool = False):
    """The edit/create dialog for ``scaffold`` (constructs it). Handles per-type
    constructor quirks (IsoSurface needs the time list; Boundary takes no isNew).
    Returns None for an unknown scaffold type."""
    from su2flow_ui.base.scaffold.boundary_scaffold import BoundaryScaffold
    from su2flow_ui.base.scaffold.disk_scaffold import DiskScaffold
    from su2flow_ui.base.scaffold.iso_clip import IsoClipScaffold
    from su2flow_ui.base.scaffold.iso_surface import IsoSurface
    from su2flow_ui.base.scaffold.line_scaffold import LineScaffold
    from su2flow_ui.base.scaffold.parallelogram import Parallelogram
    from su2flow_ui.base.scaffold.plane_scaffold import PlaneScaffold
    from su2flow_ui.base.scaffold.point_scaffold import PointScaffold
    from su2flow_ui.base.scaffold.rake_scaffold import RakeScaffold
    from su2flow_ui.base.scaffold.curve_scaffold import CurveScaffold
    from su2flow_ui.base.scaffold.region_scaffold import RegionScaffold
    from su2flow_ui.base.scaffold.sphere_scaffold import SphereScaffold

    from su2flow_ui.view.results.scaffolds.boundary_scaffold_dialog import BoundaryScaffoldDialog
    from su2flow_ui.view.results.scaffolds.disk_scaffold_dialog import DiskScaffoldDialog
    from su2flow_ui.view.results.scaffolds.iso_clip_dialog import IsoClipDialog
    from su2flow_ui.view.results.scaffolds.iso_surface_dialog import IsoSurfaceDialog
    from su2flow_ui.view.results.scaffolds.line_scaffold_dialog import LineScaffoldDialog
    from su2flow_ui.view.results.scaffolds.parallelogram_dialog import ParallelogramDialog
    from su2flow_ui.view.results.scaffolds.plane_scaffold_dialog import PlaneScaffoldDialog
    from su2flow_ui.view.results.scaffolds.point_scaffold_dialog import PointScaffoldDialog
    from su2flow_ui.view.results.scaffolds.rake_scaffold_dialog import RakeScaffoldDialog
    from su2flow_ui.view.results.scaffolds.curve_scaffold_dialog import CurveScaffoldDialog
    from su2flow_ui.view.results.scaffolds.region_scaffold_dialog import RegionScaffoldDialog
    from su2flow_ui.view.results.scaffolds.sphere_scaffold_dialog import SphereScaffoldDialog

    # Order matters: RakeScaffold subclasses LineScaffold, so test it first.
    if isinstance(scaffold, IsoSurface):
        from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
        return IsoSurfaceDialog(parent, scaffold, WorkflowAPIFacade.instance().get_times(), isNew=isNew)
    if isinstance(scaffold, RakeScaffold):
        return RakeScaffoldDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, LineScaffold):
        return LineScaffoldDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, Parallelogram):
        return ParallelogramDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, PlaneScaffold):
        return PlaneScaffoldDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, DiskScaffold):
        return DiskScaffoldDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, SphereScaffold):
        return SphereScaffoldDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, PointScaffold):
        return PointScaffoldDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, BoundaryScaffold):
        return BoundaryScaffoldDialog(parent, scaffold)
    if isinstance(scaffold, IsoClipScaffold):
        return IsoClipDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, RegionScaffold):
        return RegionScaffoldDialog(parent, scaffold, isNew=isNew)
    if isinstance(scaffold, CurveScaffold):
        return CurveScaffoldDialog(parent, scaffold, isNew=isNew)
    return None


# WP-B (Results overhaul): the grouped "+ New" surface menu, mockup ``RNEW.Surfaces``
# (M:1031-1035), labels exactly as there minus the "new" markers.  (section, ((label, kind), ...)).
# SCAFFOLD_MENU above stays the flat Classic list (R3); this is the one grouped source.
SURFACE_NEW_MENU = (
    ('Cuts', (('Plane', 'plane'), ('Disk', 'disk'), ('Parallelogram', 'parallelogram'),
              ('Sphere', 'sphere'))),
    ('Boundaries', (('Boundary group', 'boundary'),)),      # RG-112: cuts, boundaries, values, lines
    ('From values', (('Iso-surface', 'isoSurface'), ('Iso-clip', 'isoClip'),
                     ('Region (expression, section, box)', 'region'))),
    ('Lines and points', (('Line', 'line'), ('Rake', 'rake'),
                          ('Curve (spline, polyline, arc)', 'curve'), ('Point', 'point'))),
)


def newSurfaceKinds() -> tuple[str, ...]:
    """Every kind the grouped menu offers, in menu order."""
    return tuple(kind for _section, entries in SURFACE_NEW_MENU for _label, kind in entries)


def populateNewSurfaceMenu(menu, onKind, translate=None):
    """Fill QMenu ``menu`` with SURFACE_NEW_MENU: one section header per group, then its
    entries.  Each entry calls ``onKind(kind)``; objectName ``results.newSurface.<kind>``.
    Returns {kind: QAction}."""
    tr = translate or (lambda text: text)
    actions = {}
    for section, entries in SURFACE_NEW_MENU:
        header = addTitledSection(menu, tr(section))
        header.setObjectName(f'results.newSurface.section.{section}')
        for label, kind in entries:
            action = menu.addAction(tr(label))
            action.setObjectName(f'results.newSurface.{kind}')
            action.triggered.connect(lambda _checked=False, k=kind: onKind(k))
            actions[kind] = action
    return actions


def orderedSections(*tables) -> tuple:
    """The sections of ``tables`` in the order every New menu has: the derived kinds before the lines (RG-112)."""
    sections = [entry for table in tables for entry in table]
    return tuple([s for s in sections if s[0] != 'Lines and points'] + [s for s in sections if s[0] == 'Lines and points'])


def addTitledSection(menu, title: str):
    """``QMenu.addSection`` whose title is seen: the theme draws a menu separator as a bare line, so the kinds stood
    in one list with no headings.  Returns the section action."""
    from PySide6.QtWidgets import QLabel, QWidgetAction
    section = menu.addSection(title)
    label = QLabel(title, menu)
    label.setObjectName('menuSectionTitle')
    label.setContentsMargins(12, 4, 12, 2)
    font = label.font()
    font.setBold(True)
    label.setFont(font)
    label.setEnabled(False)
    action = QWidgetAction(menu)
    action.setObjectName('menuSectionTitle')
    action.setDefaultWidget(label)
    action.setEnabled(False)
    menu.addAction(action)
    return section
