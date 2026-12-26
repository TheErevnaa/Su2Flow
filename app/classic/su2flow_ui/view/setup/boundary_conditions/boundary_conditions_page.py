#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Setup > Boundary Conditions: every mesh marker with its SU2 condition.

su2flow.desktop_boundary holds the forms that the buttons open and writes the configuration.
"""
from PySide6.QtCore import QEvent, QObject, QPoint, QRect, QSize, Qt
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMessageBox, QStyle, QStyleOptionViewItem, QTreeWidgetItem, QWidget

from su2flow_ui.app import app
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.project import Project
from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow_ui.view.widgets.content_page import ContentPage
from su2flow_ui.view.widgets.tree_rows import expandAllRows
from .boundary_conditions_page_ui import Ui_BoundaryConditionsPage
from .boundary_widget import BoundaryWidget


class BoundaryItem(QTreeWidgetItem):
    """One boundary row.

    The row's card (BoundaryWidget) is built only when the row first
    comes into view. A case with thousands of patches used to build one widget
    per patch on the GUI thread when the page opened. The row keeps the
    boundary's name itself, so filtering, sorting and
    the page's own lookups never need the widget.
    """

    def __init__(self, parent, rname, bcid, bcname, rightClicked=None, rowHeight=0):
        super().__init__(bcid)

        self._rname = rname
        self._bcid = bcid
        self._bcname = bcname
        self._rightClicked = rightClicked
        self._rowWidget = None

        # Size and flags are set before the row joins the tree: in the tree each
        # would emit itemChanged while the eye is still unchecked.
        if rowHeight:
            # A row without its card yet keeps the card's height, so the list
            # does not move when the card is built.
            self.setSizeHint(1, QSize(0, rowHeight))
        self.setFlags(self.flags() | Qt.ItemFlag.ItemIsUserCheckable)
        parent.addChild(self)

        self.setCheckState(0, Qt.CheckState.Checked)
        self.setToolTip(0, 'Show or hide this boundary in the picture')

    def __lt__(self, other):
        return self.bcname().lower() < other.bcname().lower()

    @property
    def rname(self):
        return self._rname

    @property
    def bcid(self):
        return self._bcid

    def bcname(self):
        return self._bcname

    def hasWidget(self) -> bool:
        return self._rowWidget is not None

    def widget(self) -> BoundaryWidget:
        """The row's card, built and placed in the tree on first use."""
        if self._rowWidget is None:
            widget = BoundaryWidget(self._rname, self._bcid, self._bcname)
            if self._rightClicked is not None:
                widget.rightClicked.connect(self._rightClicked)
            self._rowWidget = widget
            self.treeWidget().setItemWidget(self, 1, widget)
        return self._rowWidget


class _ViewportWatcher(QObject):
    """Calls `callback` when the boundary list's viewport is shown or resized."""

    def __init__(self, viewport, callback):
        super().__init__(viewport)
        self._callback = callback
        viewport.installEventFilter(self)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self._callback()
        return False


class BoundaryConditionsPage(ContentPage):
    def __init__(self, parent):
        super().__init__(parent)
        self._ui = Ui_BoundaryConditionsPage()
        self._ui.setupUi(self)
        from su2flow_ui.view.widgets.flow_layout import FlowLayout
        row, flow = self._ui.horizontalLayout, FlowLayout()     # a button that does not fit starts a new line
        row.removeItem(self._ui.horizontalSpacer)
        row.addLayout(flow, 1)
        for button in (self._ui.copy, self._ui.changeType, self._ui.edit):
            row.removeWidget(button)
            flow.addWidget(button)

        self._boundaries: dict[str, BoundaryItem] = {}
        self._ui.boundaries.setSortingEnabled(True)
        self._ui.boundaries.sortByColumn(0, Qt.SortOrder.AscendingOrder)
        self._rowHeight = 0
        self._viewportWatcher = _ViewportWatcher(self._ui.boundaries.viewport(), self._buildVisibleRows)

        self._connectSignalsSlots()
        self._updateEditEnabled()
        self._load()

    def closeEvent(self, event):
        Project.instance().solverStatusChanged.disconnect(self._updateEditEnabled)
        super().closeEvent(event)

    def _connectSignalsSlots(self):
        tree = self._ui.boundaries
        self._ui.filter.textChanged.connect(self._filterChanged)
        tree.itemDoubleClicked.connect(self._doubleClicked)
        if isinstance(tree, QWidget):       # Enter on a row is Edit
            for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                QShortcut(QKeySequence(key), tree, context=Qt.ShortcutContext.WidgetShortcut).activated.connect(
                    lambda: self._ui.edit.isEnabled() and self._open())
        tree.itemChanged.connect(self._itemChanged)
        tree.currentItemChanged.connect(self._onSelectedBoundaryChanged)
        tree.verticalScrollBar().valueChanged.connect(self._buildVisibleRows)
        tree.verticalScrollBar().rangeChanged.connect(self._buildVisibleRows)
        tree.itemExpanded.connect(self._buildVisibleRows)
        self._ui.copy.clicked.connect(lambda: self._open(copying=True))
        self._ui.edit.clicked.connect(lambda: self._open())
        self._ui.changeType.clicked.connect(lambda: self._open(choose=True))
        Project.instance().solverStatusChanged.connect(self._updateEditEnabled)

    def _open(self, item=None, **how):
        from su2flow.desktop_boundary import open_form
        open_form(self, item, **how)

    def _rowMenu(self, bcid, point):
        self._open(self._boundaries.get(str(bcid)), choose=True, at=point)

    def _load(self):
        tree = self._ui.boundaries
        self._rowHeight = self._boundaryRowHeight()
        # With sorting on, every added row re-sorts the list. Sort once,
        # after the build.
        tree.setSortingEnabled(False)
        tree.setUpdatesEnabled(False)
        try:
            tree.clear()
            self._boundaries.clear()
            db = coredb.CoreDB()
            regions = db.getRegions()
            if len(regions) == 1:
                item = QTreeWidgetItem(tree, [self.tr('Boundaries')], 0)
                item.setFirstColumnSpanned(True)
                self._addBoundaryItems(item, regions[0])
            else:
                from su2flow.desktop_boundary import region_title
                for rname in regions:
                    item = QTreeWidgetItem(tree, [region_title(rname)], 0)
                    item.setToolTip(0, item.text(0))
                    item.setFirstColumnSpanned(True)
                    self._addBoundaryItems(item, rname)

            tree.setSortingEnabled(True)
            tree.sortByColumn(0, Qt.SortOrder.AscendingOrder)
            expandAllRows(tree)   # the rows are built below, never from inside the layout
            tree.resizeColumnToContents(0)
        finally:
            tree.setUpdatesEnabled(True)
        self._buildVisibleRows()

        if app.meshModel():
            self._selectPickedBoundary()
            self._meshUpdated()

    def _updateEditEnabled(self, *_):
        from su2flow.desktop_boundary import selected
        running = WorkflowAPIFacade.instance().is_solver_active()
        on = selected(self) is not None and not running
        why = self.tr('Stop the solver first.') if running else self.tr('Select a boundary first.')
        for button, text in ((self._ui.edit, self.tr('Edit the boundary condition of the selected boundary, one at a time')),
                             (self._ui.changeType, self.tr('Choose another boundary condition for the selected boundary. Copy sets several boundaries')),
                             (self._ui.copy, self.tr('Copy this condition to other boundaries of the same zone'))):
            button.setEnabled(on)
            button.setToolTip(text if on else why)

    def _meshUpdated(self):
        app.meshModel().currentActorChanged.connect(self._selectPickedBoundary)

    def _filterChanged(self):
        filterText = self._ui.filter.text().lower()

        rnum = self._ui.boundaries.topLevelItemCount()
        for i in range(0, rnum):
            item = self._ui.boundaries.topLevelItem(i)
            bnum = item.childCount()
            for j in range(0, bnum):
                childItem = item.child(j)
                childItem.setHidden(filterText not in childItem.bcname().lower())

        self._buildVisibleRows()

    def _addBoundaryItems(self, parent, rname):
        for bcid, bcname, _ in coredb.CoreDB().getBoundaryConditions(rname):
            self._boundaries[str(bcid)] = BoundaryItem(parent, rname, bcid, bcname, self._rowMenu, self._rowHeight)

    def _boundaryRowHeight(self) -> int:
        """Height of one row: a card, measured on a throwaway card, and the row's own padding."""
        tree = self._ui.boundaries
        tree.ensurePolished()
        option = QStyleOptionViewItem()
        option.initFrom(tree)
        option.rect = QRect(0, 0, 200, 100)
        inside = tree.style().subElementRect(QStyle.SubElement.SE_ItemViewItemText, option, tree)
        probe = BoundaryWidget('', 0, '')
        probe._ui.type.setText('1\n2')      # the values may need a second line
        try:
            return probe.sizeHint().height() + 100 - inside.height()
        finally:
            probe.deleteLater()

    def _buildVisibleRows(self, *_):
        """Build the cards of the rows now in view."""
        tree = self._ui.boundaries
        bottom = tree.viewport().height()
        item = tree.itemAt(QPoint(0, 0))
        while item is not None:
            if tree.visualItemRect(item).top() > bottom:
                break
            if isinstance(item, BoundaryItem) and not item.hasWidget():
                item.widget()
            item = tree.itemBelow(item)

    def _itemChanged(self, item, column):
        bcid = item.type()
        if bcid and self._meshModelForEye(item, column):
            if item.checkState(column) == Qt.CheckState.Checked:
                app.meshModel().showActor(bcid)
            else:
                app.meshModel().hideActor(bcid)

    def _doubleClicked(self, item, column):
        if column:
            self._open()

    def _onSelectedBoundaryChanged(self, current):
        self._updateEditEnabled()
        if current is None:
            return
        if app.meshModelLoaded():
            app.meshModel().setCurrentId(current.type())
        elif current.type():
            # No display mesh (its load was cancelled or failed): nothing to highlight,
            # but the condition stays editable. Say so, once a visit.
            self._tellNoMesh()

    def _selectPickedBoundary(self):
        if app.meshModel().currentId():
            # A picked id the tree does not list selects nothing
            self._ui.boundaries.setCurrentItem(self._boundaries.get(str(app.meshModel().currentId())))
        else:
            self._ui.boundaries.setCurrentItem(None)

    def hideEvent(self, ev):
        self._noMeshTold = False
        if app.meshModelLoaded():       # the mark in the view belongs to this page
            app.meshModel().setCurrentId(None)
        return super().hideEvent(ev)

    def showEvent(self, ev):
        current = self._ui.boundaries.currentItem()
        if current is not None and current.type() and app.meshModelLoaded():
            app.meshModel().setCurrentId(current.type())
        return super().showEvent(ev)

    def _meshModelForEye(self, item, column):
        """True when the boundary eye can act on the display mesh.

        With no mesh model loaded there is no actor to show or hide. The page's own
        load checks every boundary (BoundaryItem), which is silent; a user's uncheck
        is turned back on (so the eye never claims a hidden boundary) and told.
        """
        if app.meshModelLoaded():
            return True
        if item.checkState(column) != Qt.CheckState.Checked:
            blocked = self._ui.boundaries.blockSignals(True)
            try:
                item.setCheckState(column, Qt.CheckState.Checked)
            finally:
                self._ui.boundaries.blockSignals(blocked)
            self._noMeshTold = False
            self._tellNoMesh()
        return False

    def _tellNoMesh(self):
        if not getattr(self, '_noMeshTold', False):
            self._noMeshTold = True
            QMessageBox.information(self, self.tr('Boundary Conditions'),
                                    self.tr('No mesh loaded. Open or load a mesh first.'))
