"""The checks and the configuration preview on the last tab of a model dialog."""
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QGroupBox, QListWidget, QListWidgetItem, QSplitter, QTextEdit, QVBoxLayout, QWidget
from su2flow_ui.view.theming import status_colors
from su2flow_ui.view.theming.live import onThemeChanged
from .boundary_names import shown


class ModelChecks(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        splitter = QSplitter(Qt.Vertical)
        layout.addWidget(splitter)
        self.validation_list = QListWidget()
        self.validation_list.setObjectName('validation_list')
        self.preview_text = QTextEdit()
        self.preview_text.setObjectName('configuration_preview')
        self.preview_text.setReadOnly(True)
        self.preview_text.setFontFamily('Courier New')
        for title, widget in (('Checks', self.validation_list), ('Configuration preview', self.preview_text)):
            group = QGroupBox(title)
            box = QVBoxLayout(group)
            box.setContentsMargins(6, 8, 6, 6)
            box.addWidget(widget)
            splitter.addWidget(group)
        splitter.setSizes([150, 350])
        onThemeChanged(self, self._colour)

    def _add(self, text, tone):
        item = QListWidgetItem(shown(text))
        item.setData(Qt.UserRole, tone)
        item.setForeground(QColor(getattr(status_colors, tone)()))
        self.validation_list.addItem(item)

    def _colour(self):
        for row in range(self.validation_list.count()):
            item = self.validation_list.item(row)
            item.setForeground(QColor(getattr(status_colors, item.data(Qt.UserRole))()))

    def addValidationError(self, text):
        self._add(text, 'danger')

    def addValidationWarning(self, text):
        self._add(text, 'warning')

    def addValidationSuccess(self, text):
        self._add(text, 'success')

    def clearValidation(self):
        self.validation_list.clear()

    def setPreviewText(self, text):
        self.preview_text.setPlainText(shown(text))
