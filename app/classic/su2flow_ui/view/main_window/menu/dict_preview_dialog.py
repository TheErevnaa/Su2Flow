# -*- coding: utf-8 -*-
"""Case Tools > Preview Generated Files: the SU2 configuration files of the open project."""

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QSyntaxHighlighter, QTextCharFormat
from PySide6.QtWidgets import (QDialog, QHBoxLayout, QLabel, QPushButton, QSplitter, QTabWidget, QTextEdit,
                               QTreeWidget, QTreeWidgetItem, QVBoxLayout)

from su2flow_ui.view.theming import status_colors, themeManager
from su2flow_ui.view.setup.models.themed_style import themedStyle

NOTICE = 'SU2 8.6.0 · Review imported settings and applied fields.'


class ConfigHighlighter(QSyntaxHighlighter):
    """SU2 configuration text: % comments and the option names (colours follow the theme)."""

    def __init__(self, document):
        super().__init__(document)
        themeManager.themeChanged.connect(self.rehighlight)

    def highlightBlock(self, text):
        comment = text.find('%')
        end = len(text) if comment < 0 else comment
        equals = text.find('=', 0, end)
        if equals > 0:
            name = QTextCharFormat()
            name.setForeground(QColor(status_colors.warning()))
            name.setFontWeight(QFont.Weight.Bold)
            self.setFormat(0, equals, name)
        if comment >= 0:
            muted = QTextCharFormat()
            muted.setForeground(QColor(status_colors.muted()))
            self.setFormat(comment, len(text) - comment, muted)


class DictPreviewDialog(QDialog):
    """The configuration of each zone as SU2Flow would write it now."""

    def __init__(self, parent, session):
        super().__init__(parent)
        self.session = session
        self.setWindowTitle('Preview generated files')
        self.resize(900, 600)

        layout = QVBoxLayout(self)
        info = QLabel(NOTICE)
        info.setWordWrap(True)
        themedStyle(info, lambda: f'color: {status_colors.muted()}; padding: 4px;')
        layout.addWidget(info)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        self._tree = QTreeWidget()
        self._tree.setHeaderLabel('Case Files')
        self._tree.setMinimumWidth(250)
        self._tree.currentItemChanged.connect(self._onFileSelected)
        splitter.addWidget(self._tree)

        self._tabs = QTabWidget()
        self._tabs.setObjectName('tabs')
        self._onDiskEditor = QTextEdit()
        self._onDiskEditor.setReadOnly(True)
        self._onDiskEditor.setFont(QFont('Consolas', 10))
        self._highlighter = ConfigHighlighter(self._onDiskEditor.document())
        self._tabs.addTab(self._onDiskEditor, 'Case settings')
        splitter.addWidget(self._tabs)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 3)
        layout.addWidget(splitter, 1)

        btnLayout = QHBoxLayout()
        btnLayout.addStretch()
        closeBtn = QPushButton('Close')
        closeBtn.setObjectName('initCloseBtn')
        closeBtn.clicked.connect(self.close)
        btnLayout.addWidget(closeBtn)
        layout.addLayout(btnLayout)
        self._buildTree()

    def _buildTree(self):
        case = self.session.case
        for scope in case.scopes():
            name = (case.path or 'draft.cfg') if scope == 'master' else case.zone_filename(scope)
            item = QTreeWidgetItem([Path(name).name])
            item.setToolTip(0, str(name))
            item.setData(0, Qt.ItemDataRole.UserRole, scope)
            self._tree.addTopLevelItem(item)
        self._tree.setCurrentItem(self._tree.topLevelItem(0))

    def _onFileSelected(self, current, previous):
        if current is not None:
            self._onDiskEditor.setPlainText(self.session.preview(current.data(0, Qt.ItemDataRole.UserRole)))
