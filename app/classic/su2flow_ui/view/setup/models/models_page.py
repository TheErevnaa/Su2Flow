#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Setup > Models: one row for each physical model that SU2 8.6.0 solves."""

from PySide6.QtCore import Qt
from PySide6.QtGui import QPalette
from PySide6.QtWidgets import QLabel, QListWidgetItem, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from su2flow_ui.base.model.model import Models
from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
from su2flow_ui.coredb.project import Project
from su2flow_ui.view.widgets.content_page import ContentPage
from su2flow_ui.view.widgets.dialog_helper import (
    DialogManagerMixin, mayOpenEditor, showModelessEditor)
from .models_page_ui import Ui_ModelsPage

_ROLE_MODEL = Qt.ItemDataRole.UserRole + 41
_ROLE_SETTING = Qt.ItemDataRole.UserRole + 42
_ROLE_INACTIVE = Qt.ItemDataRole.UserRole + 43
_INACTIVE_WORDS = ('Off', 'None', 'Not Defined', 'Not Include')


class ModelItem(QListWidgetItem):
    """One model. The text stays "Model / setting"; the delegate draws it as two columns."""

    def __init__(self, parent, model: Models, title):
        super().__init__(parent)
        self._model: Models = model
        self._title = title + ' / '
        self._load = lambda: ''
        self._dialogClass = None

    def openDialog(self, parent):
        dialog = self._dialogClass(parent)
        dialog.accepted.connect(self.load)
        return showModelessEditor(
            parent, dialog, f'model.{self._model.value}', ('model', self._model.value))

    def load(self):
        setting = self._load()
        self.setText(self._title + setting)
        self.setToolTip(setting if ': ' in setting else '')        # the zones of a case can need more than the column
        self.setData(_ROLE_MODEL, self._title[:-3])
        self.setData(_ROLE_SETTING, setting)
        self.setData(_ROLE_INACTIVE, setting.strip() in _INACTIVE_WORDS)

    @property
    def model(self) -> Models:
        return self._model

    @property
    def dialogClass(self):
        return self._dialogClass

    @dialogClass.setter
    def dialogClass(self, dc):
        self._dialogClass = dc


class _ModelColumnsDelegate(QStyledItemDelegate):
    """Model name in the first column, its current setting aligned in the second."""

    def __init__(self, view):
        super().__init__(view)
        self._view = view

    def _modelColumn(self, metrics, width):
        names = [self._view.item(i).data(_ROLE_MODEL) or '' for i in range(self._view.count())]
        widest = max((metrics.horizontalAdvance(n) for n in names), default=0)
        return min(widest + 18, int(width * 0.55))

    def paint(self, painter, option, index):
        model = index.data(_ROLE_MODEL)
        if model is None:
            return super().paint(painter, option, index)
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        opt.text = ''
        widget = opt.widget
        style = widget.style() if widget is not None else None
        if style is not None:
            style.drawControl(QStyle.ControlElement.CE_ItemViewItem, opt, painter, widget)
        rect = opt.rect.adjusted(6, 0, -6, 0)
        metrics = opt.fontMetrics
        column = self._modelColumn(metrics, rect.width())
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        enabled = bool(opt.state & QStyle.StateFlag.State_Enabled)
        group = QPalette.ColorGroup.Normal if enabled else QPalette.ColorGroup.Disabled
        role = QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        painter.save()
        painter.setFont(opt.font)
        painter.setPen(opt.palette.color(group, role))
        align = Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft
        painter.drawText(rect.adjusted(0, 0, -(rect.width() - column), 0), align,
                         metrics.elidedText(model, Qt.TextElideMode.ElideRight, column - 6))
        if index.data(_ROLE_INACTIVE) and not selected:
            painter.setPen(opt.palette.color(QPalette.ColorGroup.Normal, QPalette.ColorRole.PlaceholderText))
        setting = index.data(_ROLE_SETTING) or ''
        painter.drawText(rect.adjusted(column, 0, 0, 0), align,
                         metrics.elidedText(setting, Qt.TextElideMode.ElideRight, rect.width() - column))
        painter.restore()

    def sizeHint(self, option, index):
        hint = super().sizeHint(option, index)
        hint.setHeight(max(hint.height(), option.fontMetrics.height() + 10))
        return hint


def _fitListToRows(page):
    lst = page._ui.list
    rows = lst.count()
    row_h = lst.sizeHintForRow(0) if rows else 0
    lst.setMinimumHeight(0)
    lst.setFixedHeight(row_h * rows + 2 * lst.frameWidth() + 2)
    lst.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)


class ModelsPage(ContentPage, DialogManagerMixin):
    def __init__(self, parent):
        super().__init__(parent)
        self._ui = Ui_ModelsPage()
        self._ui.setupUi(self)

        self._dialog = None
        self._modelessDialogs = set()
        self._items = {}

        for model, title in ((Models.ENERGY, self.tr('Energy')),
                             (Models.TURBULENCE, self.tr('Viscous Model')),
                             (Models.RADIATION, self.tr('Radiation')),
                             (Models.SPECIES_COMBUSTION, self.tr('Species & Combustion')),
                             (Models.STRUCTURAL, self.tr('Structural Mechanics')),
                             (Models.SCALARS, self.tr('User-defined Scalars'))):
            self._items[model] = ModelItem(self._ui.list, model, title)

        from su2flow import (desktop_energy, desktop_flame_scalars, desktop_radiation, desktop_species,
                             desktop_structural, desktop_turbulence)
        for part in (desktop_energy, desktop_radiation, desktop_turbulence, desktop_structural,
                     desktop_species, desktop_flame_scalars):
            part.bind(self)

        lst = self._ui.list
        lst.setUniformItemSizes(True)
        self._modelColumnsDelegate = _ModelColumnsDelegate(lst)
        lst.setItemDelegate(self._modelColumnsDelegate)
        _fitListToRows(self)
        hint = QLabel(self.tr('Double-click a row or click Edit to configure the model.'), self)
        hint.setObjectName('modelsListHint')
        hint.setWordWrap(True)
        layout = self._ui.verticalLayout
        layout.insertWidget(layout.indexOf(lst) + 1, hint)
        self._modelsListHint = hint

        self._connectSignalsSlots()
        self._updateEnabled()

    def _connectSignalsSlots(self):
        Project.instance().solverStatusChanged.connect(self._updateEnabled)

        self._ui.list.itemSelectionChanged.connect(self._selectionChanged)
        self._ui.list.itemActivated.connect(self._edit)     # Enter or a double click

        self._ui.edit.clicked.connect(self._edit)

    def _updateEnabled(self):
        if WorkflowAPIFacade.instance().is_solver_active():
            self._ui.list.setEnabled(False)
            self._ui.edit.setEnabled(False)
        else:
            self._ui.list.setEnabled(True)
            self._selectionChanged()

    def _selectionChanged(self):
        chosen = bool(self._ui.list.selectedItems())
        self._ui.edit.setEnabled(chosen)
        self._ui.edit.setToolTip('' if chosen else self.tr('Select a model first.'))

    def _edit(self):
        if WorkflowAPIFacade.instance().is_solver_active():
            return

        item = self._ui.list.currentItem()
        model = getattr(item, '_model', None)
        if not mayOpenEditor(self, ('model', getattr(model, 'value', model)), self._dialog):
            return
        self._dialog = item.openDialog(self)
        if self._dialog is not None:
            dialog = self._dialog
            self._modelessDialogs.add(dialog)
            dialog.destroyed.connect(
                lambda *_args, d=dialog: self._modelessDialogs.discard(d))
            self._dialog.accepted.connect(self._reloadAll)

    def closeEvent(self, event):
        for dialog in tuple(self._modelessDialogs):
            dialog.close()
        self._modelessDialogs.clear()
        super().closeEvent(event)

    def _reloadAll(self):
        """Reload all model items to reflect cross-item changes."""
        for i in range(self._ui.list.count()):
            self._ui.list.item(i).load()
