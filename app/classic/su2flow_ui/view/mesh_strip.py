#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""Mesh strip in the bottom bar outside Results: elements, markers, 2D or 3D, the last quality check, units.

Read-only. The counts come from the SU2 mesh of the project.
"""

from PySide6.QtCore import Signal
from PySide6.QtGui import QFontMetrics
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QToolButton

from su2flow_ui.view.theming import status_colors as sc, themeManager
from su2flow_ui.view.main_window.menu.mesh import check_mesh_parser as cmp

from su2flow_ui.view.main_window.menu.mesh.mesh_quality_dialog import counted

STRIP_H = 24


class MeshStrip(QFrame):
    qualityRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName('shell.meshStrip')
        h = QHBoxLayout(self)
        h.setContentsMargins(8, 0, 8, 0)
        self.setFixedHeight(STRIP_H)      # a status-bar row, not a bar of its own

        self._cells = self._label('shell.meshStrip.cells')
        self._patches = self._label('shell.meshStrip.patches')
        self._dim = self._label('shell.meshStrip.dimension')
        self._chip = QToolButton()
        self._chip.setObjectName('shell.meshStrip.quality')
        self._chip.setAutoRaise(True)
        self._chip.clicked.connect(self.qualityRequested)
        self._units = self._label('shell.meshStrip.units')
        self._selection = self._label('shell.meshStrip.selection')
        self._selection.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

        for w in (self._cells, self._patches, self._dim, self._chip, self._units):
            h.addWidget(w)
        h.addWidget(self._selection, 1)   # last to give way, and the tail of the bar
        # V-02: what a narrow bar drops, most important first (the quality chip always stays)
        self._optional = ((self._cells,), (self._patches,), (self._dim,), (self._units,))

        self._counts = {}
        self._texts = ('', '')            # the text of the quality chip, and the one of a narrow bar
        self._zones, self._mesh = {}, None    # the check result of each zone of the checked mesh
        self.setUnits('m')
        self.setSelection(''); self._selection.hide()  # noqa: E702 FA-A15-10
        self.setCounts(None, None, None)
        self.setResult(cmp.lastResult())
        cmp.subscribe(self.setResult)
        themeManager.themeChanged.connect(self._recolour)

    def _recolour(self, *_):
        """The chip's sheet holds a colour of the theme."""
        self._showChip(self._chip.text())

    # ---- V-02: a narrow bar shortens the strip instead of widening the window ----------
    def _itemWidth(self, widgets):
        spacing = max(0, self.layout().spacing())
        return sum(w.sizeHint().width() + spacing for w in widgets)

    def _baseWidth(self, short=False):
        """Of the strip with the quality chip only, whichever of its two texts it shows now."""
        m = self.layout().contentsMargins()
        spacing = max(0, self.layout().spacing())
        chip = self._chip.sizeHint().width() + self._textWidth(self._texts[short]) - self._textWidth(self._chip.text())
        return m.left() + m.right() + chip + spacing

    def _textWidth(self, text):
        font = self._chip.font()
        font.setBold(self._chip.property('strong') is True)
        return QFontMetrics(font).horizontalAdvance(text)

    def _showChip(self, text):
        """UI-B-020: its own sheet, as the chrome's 14 px min-width beats setMinimumWidth."""
        self._chip.setText(text)
        self._cells.ensurePolished()        # the chip has the text size of the items beside it
        self._chip.setStyleSheet('QToolButton { color: %s; font-size: %dpx; padding: 0 7px; border: none; min-height: 0px; max-height: %dpx;%s min-width: %dpx; }' % (
            self._tone(), self._cells.fontInfo().pixelSize(), STRIP_H,
            ' font-weight: bold;' if self._chip.property('strong') else '', self._textWidth(text) + 16))

    def sizeHint(self):
        """The whole strip, whatever is hidden now (so the status bar's fit is stable)."""
        hint = super().sizeHint()
        hint.setWidth(self._baseWidth() + sum(self._itemWidth(g) for g in self._optional))
        return hint

    def minimumSizeHint(self):
        """Only the quality chip: the rest gives way (see `_compact`)."""
        hint = super().minimumSizeHint()
        hint.setWidth(self._baseWidth(short=True))
        return hint

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._compact(event.size().width())

    def showEvent(self, event):
        super().showEvent(event)
        self._compact(self.width())

    def _compact(self, width):
        """Show the optional items, most important first, while they fit in `width`."""
        short = self._baseWidth() > width
        if self._chip.text() != self._texts[short]:
            self._showChip(self._texts[short])
        used = self._baseWidth(short)
        fits = True
        for group in self._optional:
            need = self._itemWidth(group)
            fits = fits and used + need <= width
            if fits:
                used += need
            for w in group:
                w.setVisible(fits)
        # the elastic tail: shown only while there is room for more than its caption
        room = width - used - max(0, self.layout().spacing())
        self._selection.setVisible(False and   # FA-A15-10: no picker feeds the selection
            room >= self._selection.fontMetrics().horizontalAdvance(self.tr('Selection: none')))

    def hiddenItems(self):
        """Object names of the optional items the strip has dropped for lack of room."""
        return [w.objectName() for g in self._optional for w in g if w.isHidden()]

    def _label(self, name):
        lab = QLabel()
        lab.setObjectName(name)
        return lab

    # ---- data in ------------------------------------------------------------------------
    def setCounts(self, cells, patches, is2D):
        self._counts = dict(cells=cells, patches=patches, is2D=is2D)
        none = cells is None and patches is None                   # no mesh: the chip says so, the counts are empty
        self._cells.setText(counted(cells, 'cell') if cells is not None else '' if none else self.tr('- cells'))
        self._patches.setText(counted(patches, 'boundary') if patches is not None else
                              '' if none else self.tr('- boundaries'))
        self._dim.setText('' if is2D is None else (self.tr('2D') if is2D else self.tr('3D')))
        self._chipTexts()

    def counts(self):
        return dict(self._counts)

    def setResult(self, res):
        """Show the quality result (None clears the chip to 'Mesh not checked')."""
        import su2_results
        from su2flow_ui.app import app
        res, note = self._worstZone(res)
        q = res.quality if res is not None else 'unknown'
        text = res.summaryText() if res is not None else ''
        checked = text not in ('', 'not checked')
        if su2_results.active(getattr(app, 'window', None)):
            self.refreshFromCase()      # a check may cover one zone only: the totals are those of the mesh
        elif res is not None and res.cells:
            self.setCounts(res.cells, res.patches or self._counts.get('patches'),
                           res.is2D if res.is2D is not None else self._counts.get('is2D'))
        self._chip.setProperty('quality', q)
        self._chip.setProperty('strong', q in ('ok', 'warn', 'failed'))
        self._tone = {'ok': sc.success, 'warn': sc.warning, 'failed': sc.danger}.get(q, sc.primary)
        self._checked = text if checked else ''
        self._chipTexts()
        self._chip.setToolTip(self.tr('Result of the last mesh check. Click for the table.') if checked else
                              self.tr('The quality of the mesh was not checked. Click to check it. '
                                      'Validate checks the settings only.'))
        if note:
            self._chip.setToolTip(note + '\n' + self._chip.toolTip())
        if self.isVisible():              # measured earlier, the chip would miss the style of the window
            self._compact(self.width())

    def _chipTexts(self):
        """The result of the check, or what stands in its place: no check yet, or no mesh at all."""
        if not hasattr(self, '_checked'):
            return
        none = self._counts.get('cells') is None and self._counts.get('patches') is None
        self._texts = ((self._checked, self._checked) if self._checked else
                       (self.tr('No mesh loaded'), self.tr('No mesh')) if none else
                       (self.tr('Mesh not checked'), self.tr('Not checked')))
        if self._chip.text() != self._texts[0]:
            self._showChip(self._texts[0])
            if self.isVisible():
                self._compact(self.width())

    def _worstZone(self, res):
        """A mesh with several zones is checked zone by zone: the worst of the checked ones, and which it is."""
        zone = getattr(res, 'zone', None)
        if zone is None:
            self._zones, self._mesh = {}, None
            return res, ''
        mesh, index, count = zone
        if mesh is not self._mesh:
            self._zones, self._mesh = {}, mesh
        self._zones[index] = res
        if count < 2:
            return res, ''
        rank = {'failed': 3, 'warn': 2, 'ok': 0}
        index, worst = max(sorted(self._zones.items()), key=lambda found: rank.get(found[1].quality, 1))
        return worst, self.tr('Worst of {0} checked zones out of {1}: zone {2}.').format(len(self._zones), count, index + 1)

    def quality(self):
        return self._chip.property('quality')

    def chipText(self):
        return self._texts[0]             # a narrow bar may show the short one

    def refreshFromCase(self):
        """Counts of the SU2 mesh in the open project."""
        import su2_results
        from su2flow_ui.app import app
        window = getattr(app, 'window', None)
        info = {}
        if su2_results.active(window):
            zones = window.su2_geometry[1].zones
            info = dict(cells=sum(len(z.elements) for z in zones), patches=sum(len(z.markers) for z in zones),
                        is2D=all(z.ndime == 2 for z in zones))
        self.setCounts(info.get('cells'), info.get('patches'), info.get('is2D'))
        self.showUnits(window)
        return info

    def showUnits(self, window):
        """Inches for the mesh of a case in US units, feet for its results, else metres."""
        from su2flow import mesh_scale
        session = getattr(getattr(window, 'su2_document', None), 'session', None)
        self.setUnits(mesh_scale.unit(window, getattr(session, 'case', None)))

    def connectFacade(self, facade=None):
        """Refresh the counts when the mesh or the case changes (WorkflowAPIFacade signals)."""
        if facade is None:
            from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
            facade = WorkflowAPIFacade.instance()
        facade.mesh_state_changed.connect(lambda _s: self.refreshFromCase())
        # T3-29: a check belongs to the mesh it ran on; another case starts unchecked
        facade.case_loaded.connect(lambda _n: (cmp.publishResult(None), self.refreshFromCase()))
        facade.case_cleared.connect(lambda: (cmp.publishResult(None), self.refreshFromCase()))

    def setUnits(self, text):
        self._units.setText(self.tr('Units: %s') % text)

    def setSelection(self, text):
        self._selection.setText(self.tr('Selection: %s') % (text or self.tr('none')))
        self._selection.setToolTip(self._selection.text())   # the label may be clipped

    def closeEvent(self, event):
        cmp.unsubscribe(self.setResult)
        super().closeEvent(event)

    def setSolverRunning(self, running):
        """FA-A14-9: Quality follows the solver like the Mesh menu."""
        self._chip.setEnabled(not running)


