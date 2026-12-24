"""The checks and the configuration preview on the last tab of a model dialog."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QGroupBox, QListWidget, QListWidgetItem, QSplitter, QTextEdit, QVBoxLayout, QWidget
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

    def _add(self, text, colour):
        item = QListWidgetItem(shown(text))
        item.setForeground(colour)
        self.validation_list.addItem(item)

    def addValidationError(self, text):
        self._add(text, Qt.red)

    def addValidationWarning(self, text):
        self._add(text, Qt.darkYellow)

    def addValidationSuccess(self, text):
        self._add(text, Qt.darkGreen)

    def clearValidation(self):
        self.validation_list.clear()

    def setPreviewText(self, text):
        self.preview_text.setPlainText(shown(text))
