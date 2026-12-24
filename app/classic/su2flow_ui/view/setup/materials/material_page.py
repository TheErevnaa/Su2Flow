#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Setup > Materials: the SU2 material of each configuration, with imports from the material library.

su2flow.desktop_material_page reads the settings and says which imports and fits fit the current models.
"""
from PySide6.QtCore import QEvent, QTimer
from PySide6.QtWidgets import QApplication, QLabel, QMenu, QPushButton, QVBoxLayout

from su2flow_ui.base.material.case_library import PROPERTY_LABELS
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

        self._menu = QMenu(self)
        self._menu.setToolTipsVisible(True)
        self._menu.aboutToShow.connect(self._offer)
        self._ui.add.setMenu(self._menu)
        self._ui.add.setToolTip(self.tr('Import from the material library, fit data or save this material'))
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

    def _edit(self, scope):
        """Open the settings of one configuration below the cards."""
        group = self.su2_parameters
        group.setCollapsed(False)
        index = group.scope.findData(scope)
        if index >= 0 and index != group.scope.currentIndex():
            group.scope.setCurrentIndex(index)
            group.reload()
        group.setFocus()
        from su2flow import desktop_material_page as materials
        materials.open_first(group)

    def _offer(self):
        """Offer the imports and fits that the current SU2 models can take."""
        from su2flow import desktop_material_page as materials
        session = materials.document().session
        for part in self._menu.findChildren(QMenu):
            part.deleteLater()
        self._menu.clear()
        scopes = materials.scopes(session)
        for name, scope in scopes:
            menu = self._menu.addMenu(name) if len(scopes) > 1 else self._menu
            found = materials.offers(session, scope)
            menu.addSection(self.tr('Import from the library'))
            for title, ident, run in found:
                action = menu.addAction(title, lambda s=scope, r=run: self._import(s, r))
                action.setObjectName('su2_material_' + ident)
            if not found:
                none = menu.addAction(self.tr('No library values for these models'))
                none.setEnabled(False)
                none.setToolTip(self.tr('The current SU2 solver and fluid model take no library values.'))
            fits = materials.fits(session, scope)
            if fits:
                menu.addSection(self.tr('Fit measured data'))
                for prop in fits:
                    action = menu.addAction(PROPERTY_LABELS[prop][0] + '…', lambda s=scope, p=prop: self._open(materials.fit, s, p))
                    action.setObjectName('su2_fit_' + prop)
            menu.addSection(self.tr('Save'))
            for phase in materials.phases(session, scope):
                action = menu.addAction(self.tr('Save to My Library…') if phase is None else
                                        self.tr('Save to My Library as {0}…').format(phase),
                                        lambda s=scope, p=phase: self._open(materials.save, s, p))
                action.setObjectName('su2_save_material' + ('_' + phase if phase else ''))

    def _import(self, scope, run):
        self._edit(scope)
        run(self.su2_parameters)

    def _open(self, make, scope, choice):
        try:
            self._dialog = make(self, scope, choice)
            self._say('')
        except ValueError as exc:
            self._say(str(exc))

    def openUserLibraryManager(self):
        from .user_library_dialog import UserLibraryDialog
        self._dialog = UserLibraryDialog.openUserLibraryManager(self)

    def _updateEnabled(self):
        self._ui.add.setEnabled(not WorkflowAPIFacade.instance().is_solver_active())
