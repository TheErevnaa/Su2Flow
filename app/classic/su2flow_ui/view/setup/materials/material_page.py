#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Setup > Materials: the SU2 material of each configuration. "+" and the pencil open the Material window.

su2flow.desktop_material_page reads the settings, su2flow.desktop_material_window holds the library and the values.
"""
from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QPushButton, QVBoxLayout

from su2flow_ui.coredb.project import Project
from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow_ui.view.theming import status_colors
from su2flow_ui.view.widgets.content_page import ContentPage
from widgets.themed_icon import load_themed_icon
from .material_card import MaterialCard
from .material_page_ui import Ui_MaterialPage


class MaterialPage(ContentPage):
    def __init__(self, parent):
        super().__init__(parent)
        self._ui = Ui_MaterialPage()
        self._ui.setupUi(self)
        self._ui.add.setIcon(load_themed_icon(':/icons/add-circle-outline.svg'))
        self._ui.add.setText(self.tr('Add Material...'))
        self._cards = []
        self._dialog = None
        self._cardListLayout = QVBoxLayout(self._ui.cardList)
        self._cardListLayout.addStretch()
        self._cardListLayout.setContentsMargins(0, 0, 0, 0)

        self._library = QPushButton(self.tr('My Library...'))
        self._library.setObjectName('userLibraryButton')
        self._library.setToolTip(self.tr('Your saved materials: rename, export, import, delete'))
        self._library.clicked.connect(self.openUserLibraryManager)
        self._ui.horizontalLayout.insertWidget(self._ui.horizontalLayout.indexOf(self._ui.add), self._library)

        self._message = QLabel(wordWrap=True)
        self._message.setObjectName('materialMessage')
        self._message.setStyleSheet(f'color: {status_colors.warning()};')
        self._message.hide()
        self._ui.verticalLayout.insertWidget(self._ui.verticalLayout.indexOf(self._ui.scrollArea), self._message)

        self._ui.verticalLayout.addStretch()        # free space stays below the settings

        self.material_window = None
        self._ui.add.clicked.connect(self._add)
        self._ui.add.setToolTip(self.tr('Open the material library: search, compare and add'))
        Project.instance().solverStatusChanged.connect(self._updateEnabled)
        self._updateEnabled()

    @property
    def revert(self):
        """The document shows this button on every group while edits are pending."""
        return self.su2_parameters.revert

    def cards(self):
        return list(self._cards)

    def showEvent(self, ev):
        super().showEvent(ev)
        QTimer.singleShot(0, self, self._shown)

    def _shown(self):
        from su2flow import desktop_material_page as materials
        groups = materials.document().groups
        if self not in groups:
            groups.append(self)
        self.reload()

    def reload(self):
        """Show the material again. The SU2 document calls this after each change."""
        from su2flow import desktop_material_page as materials
        session = materials.document().session
        for card in self._cards:
            self._cardListLayout.removeWidget(card)
            card.hide()
            card.deleteLater()
        self._cards = []
        self._say('')
        if not Project.loaded():      # the project is closing
            return
        for name, scope in materials.scopes(session):
            card = MaterialCard(scope)
            card.load(name, *materials.rows(session, scope))
            card.editClicked.connect(self._edit)
            self._cardListLayout.insertWidget(self._cardListLayout.count() - 1, card)
            self._cards.append(card)
            card.show()        # a layout leaves out what is still hidden
        self._fit()
        QTimer.singleShot(0, self, self._fit)

    def _fit(self):
        """Give the cards their own height, so that the settings below them grow downwards."""
        for _ in range(4):
            QApplication.sendPostedEvents(None, QEvent.Type.LayoutRequest)
        cards = self._ui.cardList
        width = self._ui.scrollArea.viewport().width()
        height = cards.heightForWidth(width) if cards.hasHeightForWidth() else cards.sizeHint().height()
        self._ui.scrollArea.setFixedHeight(max(height, cards.minimumSizeHint().height()))

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        if ev.size().width() != ev.oldSize().width():
            QTimer.singleShot(0, self, self._fit)

    def _say(self, text):
        self._message.setText(text)
        self._message.setVisible(bool(text))

    def _add(self):
        """Open the Material window at the library."""
        self._window('library')

    def _edit(self, scope):
        """Open the Material window at the values of one configuration."""
        self._window('values', scope)

    def _window(self, part, scope=None):
        from su2flow import desktop_material_page as materials
        from su2flow import desktop_material_window as window
        if scope is None:
            scope = materials.scopes(materials.document().session)[0][1]
        self.material_window = window.open_window(self, scope, window.VALUES if part == 'values' else window.LIBRARY)

    def openUserLibraryManager(self):
        from .user_library_dialog import UserLibraryDialog
        self._dialog = UserLibraryDialog.openUserLibraryManager(self)

    def _updateEnabled(self):
        self._ui.add.setEnabled(not WorkflowAPIFacade.instance().is_solver_active())
