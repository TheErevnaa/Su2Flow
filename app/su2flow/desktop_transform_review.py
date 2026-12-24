"""Review table for settings that depend on mesh coordinates."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QDialog, QDialogButtonBox, QHeaderView, QLabel, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

HEAD = ('Change', 'Zone', 'Setting', 'Current', 'After the edit', 'Reason')


class Review(QDialog):
    def __init__(self, parent, message, rows):
        super().__init__(parent)
        self.setWindowTitle('SU2 mesh')
        self.rows = rows
        layout = QVBoxLayout(self)
        text = QLabel(message)
        text.setWordWrap(True)
        layout.addWidget(text)
        hint = QLabel('These settings depend on the mesh coordinates. Tick each new value you want. '
                      'Settings without a new value stay unchanged and need your review.')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.table = QTableWidget(len(rows), len(HEAD))
        self.table.setHorizontalHeaderLabels(HEAD)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().hide()
        self.table.setWordWrap(True)
        for i, row in enumerate(rows):
            new = row['proposed']
            current = row['current'] + (' (default)' if row.get('absent') and row['current'] else '')
            texts = ('', row['scope'], row['key'], current or 'not set', new if new is not None else 'Review by hand',
                     row['reason'])
            for j, value in enumerate(texts):
                item = QTableWidgetItem(value)
                item.setToolTip(value)
                if j == 0:
                    if new is None:
                        item.setFlags(Qt.ItemIsEnabled)
                    else:
                        item.setFlags(Qt.ItemIsEnabled | Qt.ItemIsUserCheckable | Qt.ItemIsSelectable)
                        item.setCheckState(Qt.Unchecked)
                self.table.setItem(i, j, item)
        head = self.table.horizontalHeader()
        for j in range(3):
            head.setSectionResizeMode(j, QHeaderView.ResizeToContents)
        for j in range(3, len(HEAD)):
            head.setSectionResizeMode(j, QHeaderView.Stretch)
        self.table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeToContents)
        layout.addWidget(self.table)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Yes | QDialogButtonBox.No)
        self.buttons.button(QDialogButtonBox.No).setDefault(True)
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        layout.addWidget(self.buttons)
        self.resize(900, 460)

    def accepted_rows(self):
        return [row for i, row in enumerate(self.rows) if row['proposed'] is not None
                and self.table.item(i, 0).checkState() == Qt.Checked]
