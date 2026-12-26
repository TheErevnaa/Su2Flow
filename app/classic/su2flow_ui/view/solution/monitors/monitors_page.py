#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Solution > Monitors: the SU2 outputs that a run writes to its history file.

su2flow.desktop_monitors holds the forms and reads and writes CUSTOM_OUTPUTS and HISTORY_OUTPUT.
"""
import qasync
from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import QLabel, QListWidgetItem, QMenu, QVBoxLayout

from widgets.async_message_box import AsyncMessageBox

from su2flow_ui.coredb.project import Project
from su2flow_ui.view.setup.themed_style import mutedStyle
from su2flow_ui.view.widgets.content_page import ContentPage
from su2flow.boundary_names import shown
from .monitor_widget import MonitorWidget
from .monitors_page_ui import Ui_MonitorsPage


class MonitorsPage(ContentPage):
    def __init__(self, parent):
        super().__init__(parent)
        self._ui = Ui_MonitorsPage()
        self._ui.setupUi(self)
        self._dialog = None
        self._locked = ''
        self._empty = QLabel(self.tr('Monitors that you add appear here.'), self._ui.list, wordWrap=True)
        self._empty.setObjectName('monitorsEmpty')
        self._empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        mutedStyle(self._empty)
        QVBoxLayout(self._ui.list).addWidget(self._empty)
        self._said = QLabel(wordWrap=True)
        self._said.setObjectName('monitorsSaid')
        self._said.hide()
        self.layout().insertWidget(self.layout().indexOf(self._ui.widget) + 1, self._said)

        self._menu = QMenu(self)
        self._menu.setToolTipsVisible(True)
        self._buildAddMenu()
        self._ui.add.setMenu(self._menu)

        self._connectSignalsSlots()

    def _buildAddMenu(self):
        from su2flow import desktop_monitors as monitors
        from su2flow_ui.view.results.workspace.scaffold_actions import addTitledSection
        self._addActions = {}
        for kind, title, tip in monitors.MENU:
            if kind in monitors.SECTIONS:
                addTitledSection(self._menu, self.tr(monitors.SECTIONS[kind]))
            action = self._menu.addAction(title, lambda k=kind: self._open(k))
            action.setToolTip(tip)
            self._addActions[kind] = action
            if kind == 'point':
                self.su2_pressure = self._menu.addAction('Pressure probe…', lambda: monitors.open_pressure(self))
                self.su2_pressure.setToolTip('Pressure history of a transient run for acoustics, with a viewport pick')
        self._menu.aboutToShow.connect(self._offer)

    def _connectSignalsSlots(self):
        self._ui.list.currentItemChanged.connect(self._itemSelected)
        self._ui.list.itemDoubleClicked.connect(self._edit)
        self._ui.edit.clicked.connect(self._edit)
        self._ui.delete_.clicked.connect(self._delete)
        if Project.loaded():
            Project.instance().solverStatusChanged.connect(self._statusSoon)     # ends with the page

    @property
    def revert(self):
        """The document shows this button on every group while edits are pending."""
        return self.su2_parameters.revert

    def tell(self, text):
        """What the last change could not do as asked, such as a boundary that stays in a list."""
        self._said.setText(text)
        self._said.setVisible(bool(text))

    def reload(self):
        """Read the monitors again. The SU2 document calls this after each change."""
        from su2flow import desktop_monitors as monitors
        held = self._current()
        self._locked = monitors.running()
        self._ui.add.setEnabled(not self._locked)
        self._ui.add.setToolTip(self._locked or self.tr('Add a monitor'))
        self._ui.list.clear()
        for monitor in monitors.rows():
            widget = MonitorWidget(monitor, monitors.describe(monitor), monitors.title(monitor), monitors.outputs(monitor))
            widget.switched.connect(lambda on, row=monitor: self._switch(row, on))
            if self._locked:
                widget.lock(self._locked)
            item = QListWidgetItem()
            item.setSizeHint(QSize(0, max(48, widget.sizeHint().height())))
            self._ui.list.addItem(item)
            self._ui.list.setItemWidget(item, widget)
            if held and (held['id'], held['scope']) == (monitor['id'], monitor['scope']):
                self._ui.list.setCurrentItem(item)
        self._empty.setVisible(not self._ui.list.count())
        self._itemSelected()
        monitors.follow_plots()

    def _statusSoon(self, *_):
        QTimer.singleShot(0, self, self._statusChanged)

    def _statusChanged(self):
        from su2flow import desktop_monitors as monitors
        if self.isVisible() and monitors.running() != self._locked:
            self.reload()

    def _switch(self, monitor, on):
        from su2flow import desktop_monitors as monitors
        self.tell('')
        try:
            monitors.switch(monitor, on)
        except ValueError as exc:
            self.reload()                   # the box shows the stored state again
            self.tell(shown(exc))

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self, self._shown)

    def _shown(self):
        from su2flow import desktop_monitors as monitors
        monitors.follow(self)
        self.reload()

    def _offer(self):
        """Offer only what this solver can write."""
        from su2flow import desktop_monitors as monitors
        for kind, action in self._addActions.items():
            reason = monitors.refusal(kind)
            action.setEnabled(not reason)
            action.setToolTip(reason or next(tip for k, _, tip in monitors.MENU if k == kind))

    def _itemSelected(self, *_):
        on = self._current() is not None
        for button, tip in ((self._ui.edit, self.tr('Change the selected monitor')),
                            (self._ui.delete_, self.tr('Remove the selected monitor'))):
            button.setEnabled(on)
            button.setToolTip(tip if on else self.tr('Select a monitor first.'))
        if on and self._locked:
            self._ui.edit.setToolTip(self.tr('Show the settings of the selected monitor'))
            self._ui.delete_.setEnabled(False)
            self._ui.delete_.setToolTip(self._locked)

    def _current(self):
        widget = self._ui.list.itemWidget(self._ui.list.currentItem()) if self._ui.list.currentItem() else None
        return widget.monitor if widget else None

    def _open(self, kind, monitor=None):
        from su2flow import desktop_monitors as monitors
        self.tell('')
        monitors.open_monitor(self, kind, monitor)

    def _edit(self, *_):
        monitor = self._current()
        if monitor:
            self._open(monitor['type'], monitor)

    @qasync.asyncSlot()
    async def _delete(self):
        from su2flow import desktop_monitors as monitors
        monitor = self._current()
        title = self.tr('Remove monitor')
        if monitor and await AsyncMessageBox().confirm(
                self, title, self.tr('Remove monitor "{}"? You can undo it.').format(monitors.title(monitor))):
            try:
                self.tell(monitors.remove(monitor))
            except ValueError as exc:
                await AsyncMessageBox().information(self, title, shown(exc))
