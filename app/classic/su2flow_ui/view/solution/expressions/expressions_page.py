# -*- coding: utf-8 -*-
"""Named expressions and user functions on the fields of the loaded SU2 solution.

The page shows the store of ``results().expressions``. Every change goes through the operations
``expressions.expression.*``, so the page accepts exactly what the API accepts. The names an
expression can use and the field it adds to Results come from su2flow/result_expressions*.py.
"""
from __future__ import annotations

import copy
import re

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)

from su2flow_ui.base.expression.expression import ExpressionConfiguration
from su2flow_ui.commands.expressions import page_rules as rules
from su2flow_ui.view.solution.panel_fit import setThemedColor
from su2flow_ui.view.theming import status_colors
from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
from su2flow_ui.view.widgets.content_page import ContentPage
from su2flow_ui.view.widgets.dimension_set_widget import DimensionSetWidget
from su2flow.task_page import TaskPage


def _dimensionExponentWidgets(widget) -> list:
    """The exponent grid and the legend note of a DimensionSetWidget."""
    found = []
    grid = getattr(widget, '_grid', None)
    if grid is not None and grid.parentWidget() is not None:
        found.append(grid.parentWidget())
    for label in widget.findChildren(QLabel):
        if label.text().startswith('<b>SI base dimension exponents'):
            found.append(label)
    return found


class ExpressionDialog(QDialog):
    def __init__(self, parent, data: ExpressionConfiguration | None = None):
        super().__init__(parent)
        self._data = data or rules.new_configuration()
        self.setWindowTitle(self.tr('Expression'))
        self.name = QLineEdit(self._data.name, self)
        self.name.setObjectName('name')
        self.expression = QLineEdit(self._data.expressionText, self)
        self.expression.setObjectName('expression')
        self.dimensions = DimensionSetWidget(self)
        self.dimensions.setDimensionString(self._data.dimensions)
        self.fieldName = QLineEdit(self._data.fieldName, self)
        self.fieldName.setObjectName('fieldName')
        self.region = QLineEdit(self._data.region, self)
        self.region.setObjectName('region')
        self.region.setPlaceholderText(self.tr('Empty: all zones'))
        # Says whether the expression will work before it is saved.
        self._status = QLabel(self)
        self._status.setWordWrap(True)

        definition = QGroupBox(self.tr('Definition'), self)
        definition.setObjectName('definitionGroup')
        form = QFormLayout(definition)
        form.addRow(self.tr('Name'), self.name)
        form.addRow(self.tr('Expression'), self.expression)
        form.addRow('', self._status)

        output = QGroupBox(self.tr('Output field'), self)
        output.setObjectName('outputFieldGroup')
        form = QFormLayout(output)
        form.addRow(self.tr('Field name'), self.fieldName)
        form.addRow(self.tr('Zone'), self.region)
        form.addRow(self.tr('Dimensions'), self.dimensions)

        self._previewGroup = QGroupBox(self)
        self._previewGroup.setFlat(True)
        form = QFormLayout(self._previewGroup)
        self._previewResultType = QLabel(self)
        self._previewFieldName = QLabel(self)
        self._previewReferenced = QLabel(self)
        self._previewReferenced.setWordWrap(True)
        for text, label in ((self.tr('Result type:'), self._previewResultType),
                            (self.tr('Field in Results:'), self._previewFieldName),
                            (self.tr('Referenced fields:'), self._previewReferenced)):
            setThemedColor(label, status_colors.muted)
            form.addRow(text, label)
        self._previewSection = CollapsibleGroup(self.tr('Evaluated field (preview)'),
                                                'generatedOutputPreview', self)
        self._previewSection.setBodyWidget(self._previewGroup)

        self._buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel, self)
        self._buttons.accepted.connect(self.accept)
        self._buttons.rejected.connect(self.reject)

        layout = QVBoxLayout(self)
        layout.addWidget(definition)
        layout.addWidget(output)
        layout.addWidget(self._previewSection)
        layout.addStretch(1)
        layout.addWidget(self._buttons)

        for box in (self.name, self.expression, self.fieldName, self.region):
            box.textChanged.connect(self._revalidate)
        self.dimensions.dimensionChanged.connect(self._revalidate)
        self._revalidate()

        self._dimensionExponents = _dimensionExponentWidgets(self.dimensions)
        self.dimensions.dimensionChanged.connect(self._showExponentsForCustom)
        presets = self.dimensions.findChild(QComboBox, 'presetCombo')
        if presets is not None:
            presets.currentIndexChanged.connect(self._showExponentsForCustom)
        # A dimension set from code keeps the preset's signals blocked, so follow it here.
        for name in ('setDimensionString', 'setDimensions'):
            def follow(value, _original=getattr(self.dimensions, name)):
                _original(value)
                self._showExponentsForCustom()
            setattr(self.dimensions, name, follow)
        self._showExponentsForCustom()
        self.setMinimumWidth(self.minimumSizeHint().width())    # no clipped exponent boxes

    def _showExponentsForCustom(self, *args):
        """The seven exponent boxes show only while the preset is Custom. dimensionString() reads them either way."""
        presets = self.dimensions.findChild(QComboBox, 'presetCombo')
        custom = presets is None or presets.currentData() is None
        for widget in self._dimensionExponents:
            widget.setVisible(custom)

    def _currentConfig(self) -> ExpressionConfiguration:
        """A throwaway config reflecting the current widget values."""
        return rules.configured(self._data, self.values())

    def values(self) -> dict:
        """The dialog's values as the expressions.expression.* commands take them."""
        return {'name': self.name.text(), 'expression': self.expression.text(),
                'dimensions': self.dimensions.dimensionString(), 'field_name': self.fieldName.text(),
                'region': self.region.text()}

    def validationResult(self):
        """Run parser/type/dimension validation for the current widget state."""
        cfg = self._currentConfig()
        return rules.validation(cfg), cfg

    def _revalidate(self):
        result = rules.check(self._currentConfig())    # the expressions.expression.check rule
        state = result['state']
        valid = state not in ('no_name', 'empty', 'invalid', 'collision')
        untouched = not valid and state != 'collision' and self.expression.text().strip() in ('', '0') and not any(
            box.isModified() for box in (self.name, self.expression, self.fieldName, self.region))     # '0' is the text of a new one
        if untouched:       # nothing typed yet: a hint, not an error
            text, colour = self.tr('Enter a name and an expression.'), lambda: status_colors.token('text.secondary')
        elif state == 'no_name':
            text, colour = self.tr('⚠ Name is required.'), status_colors.danger
        elif state == 'empty':
            text = self.tr('Enter an expression to validate.')
            colour = lambda: status_colors.token('text.secondary')  # noqa: E731
        elif not valid:
            text, colour = '✗ ' + (result['message'] or self.tr('Invalid expression.')), status_colors.danger
        else:
            text, colour = self.tr('✓ Valid {0} expression.').format(result['type_name']), status_colors.success
            if result['warning']:
                text += '  ' + result['warning']
        self._status.setText(text)
        setThemedColor(self._status, colour)
        self._buttons.button(QDialogButtonBox.Ok).setEnabled(valid)
        preview = result['preview'] if valid else {}
        self._previewResultType.setText(preview.get('result_type') or '—')
        self._previewFieldName.setText(preview.get('field_name') or '—')
        self._previewReferenced.setText(', '.join(preview.get('referenced_fields') or ()) or '—')

    def data(self):
        self._data.name = self.name.text().strip()
        self._data.expressionText = self.expression.text().strip()
        self._data.dimensions = self.dimensions.dimensionString()
        self._data.fieldName = self.fieldName.text().strip()
        self._data.region = self.region.text().strip()
        return self._data


# ---- status lines in plain words -------------------------------------------------------------------
_CODE = re.compile(r'^\[([^\]]*)\]\s*')
_PATH = re.compile(r'^[\w.\[\]/-]+:\s+')
_EXCEPTION = re.compile(r'^[A-Za-z_]\w*(?:Error|Exception|Failed|Refused):\s*')


def _plainReason(part: str) -> str:
    code = ''
    match = _CODE.match(part)
    if match:
        code = match.group(1)
        part = _PATH.sub('', part[match.end():], count=1)
    else:
        part = _EXCEPTION.sub('', part, count=1)
    if code == 'no_case' or 'no case was open' in part:
        return 'no case is open'
    if code == 'stale':
        return 'the open case changed; open the page again'
    return part.strip() or 'the operation was refused'


def plainStatus(text: str) -> str:
    """A status line without refusal codes, field paths and exception classes. Other lines pass unchanged."""
    failed = text.startswith('✗')
    body = text[1:].strip() if failed else text
    if not failed and not _CODE.match(body):
        return text
    reason = '; '.join(dict.fromkeys(_plainReason(part) for part in body.split('; ')))
    if not failed and reason == 'no case is open':
        return 'No case is open.'
    return f'✗ Failed: {reason}'


def _plainLabel(label):
    """Route every setText on ``label`` through plainStatus."""
    raw = label.setText
    label.setText = lambda text: raw(plainStatus(text))
    label.setText(label.text())


def _emptyHint(parent, listWidget, text, objectName):
    hint = QLabel(text, parent)
    hint.setObjectName(objectName)
    setThemedColor(hint, status_colors.muted)

    def refresh(*_):
        try:
            hint.setVisible(listWidget.count() == 0)
        except RuntimeError:   # the list is being destroyed with the page
            pass
    model = listWidget.model()
    for signal in (model.rowsInserted, model.rowsRemoved, model.modelReset):
        signal.connect(refresh)
    refresh()
    return hint


def _call(operation, **params):
    """Run one operation. Returns the reason in plain words when it is refused, else ''."""
    from su2flow_ui.commands import session
    from su2flow_ui.commands.errors import CommandError
    from su2flow_ui.services.results_api.errors import ResultsApiError
    from su2flow_ui.view.solution.expressions.function_editor import describe_refusal
    try:
        session().call(operation, params)
    except CommandError as exc:
        consumers = (getattr(exc, 'details', None) or {}).get('consumers')
        if consumers:
            return 'It is used by {}. Remove it from those first.'.format(
                ', '.join(f'{c["kind"]} "{c["name"]}"' for c in consumers))
        cause = getattr(exc, 'cause', None) or exc.__cause__
        return describe_refusal(cause) if isinstance(cause, ResultsApiError) else exc.message
    return ''


def _plainValues(cfg) -> dict:
    return {'name': cfg.name, 'expression': cfg.expressionText, 'dimensions': cfg.dimensions,
            'field_name': cfg.fieldName or '', 'region': cfg.region or ''}


class ExpressionsPage(TaskPage):
    TITLE = 'Expressions'

    def build(self, layout):
        from su2flow_ui.view.solution.expressions.function_editor import FunctionsGroup
        group = QGroupBox(self.tr('Expressions'), self)
        group.setObjectName('gw6ExpressionsGroup')
        box = QVBoxLayout(group)
        self._list = QListWidget(group)
        self._list.setObjectName('list')
        box.addWidget(self._list, 1)
        box.addWidget(_emptyHint(group, self._list, self.tr('No expressions defined'), 'gw6ExpressionsEmpty'))
        # Which reports, monitors and expressions read the selected expression.
        self._usage = QLabel(group)
        self._usage.setWordWrap(True)
        setThemedColor(self._usage, status_colors.muted)
        box.addWidget(self._usage)
        buttons = QHBoxLayout()
        self._add = QPushButton(self.tr('Add'), group)
        self._add.setObjectName('add')
        self._edit = QPushButton(self.tr('Edit'), group)
        self._edit.setObjectName('edit')
        self._delete = QPushButton(self.tr('Delete'), group)
        self._delete.setObjectName('delete')
        for button in (self._add, self._edit, self._delete):
            buttons.addWidget(button)
        buttons.addStretch(1)
        box.addLayout(buttons)
        layout.addWidget(group, 1)

        shown = QGroupBox(self.tr('Show the selected expression in Results'), self)
        shown.setObjectName('gw6MaterializeGroup')
        box = QVBoxLayout(shown)
        self._materialize = QPushButton(self.tr('Add as a field'), shown)
        self._materialize.setObjectName('materialize')
        self._materializeStatus = QLabel(shown)
        self._materializeStatus.setObjectName('materializeStatus')
        self._materializeStatus.setWordWrap(True)
        row = QHBoxLayout()
        row.addWidget(self._materialize)
        row.addStretch(1)
        box.addLayout(row)
        box.addWidget(self._materializeStatus)
        layout.addWidget(shown)

        self.functions = FunctionsGroup(self)
        self.functions.layout().insertWidget(1, _emptyHint(
            self.functions, self.functions.list, self.tr('No user functions defined'), 'gw6FunctionsEmpty'))
        _plainLabel(self.functions.status)
        layout.addWidget(self.functions, 1)

        self._add.clicked.connect(lambda: self._addExpression())
        self._edit.clicked.connect(lambda: self._editExpression())
        self._delete.clicked.connect(lambda: self._deleteExpression())
        self._materialize.clicked.connect(lambda: self.materializeSelected())
        self._list.currentItemChanged.connect(lambda *_: self._updateUsage())
        self._load()

    def selected(self):
        item = self._list.currentItem()
        return item.data(256) if item is not None else None

    def _updateUsage(self):
        expression = self.selected()
        for button in (self._edit, self._delete):
            button.setEnabled(expression is not None)
        if expression is None:
            self._usage.setText('')
            return
        users = rules.consumers(expression.uuid)
        self._usage.setText(self.tr('Used by: {0}').format(', '.join(f'{kind} "{name}"' for kind, _, name, _ in users))
                            if users else self.tr('Not used by any report, monitor or expression.'))

    def _load(self):
        self._list.clear()
        for expression in rules.expression_records():
            item = QListWidgetItem(rules.list_text(expression))
            item.setData(256, expression)
            self._list.addItem(item)
        self._updateUsage()

    def showEvent(self, event):
        """Expressions can change elsewhere, so read them again and keep the selection."""
        expression = self.selected()
        self._load()
        for row in range(self._list.count()):
            if expression is not None and self._list.item(row).data(256).uuid == expression.uuid:
                self._list.setCurrentRow(row)
                break
        ContentPage.showEvent(self, event)

    def showStatus(self, text, colour):
        self._materializeStatus.setText(plainStatus(text))
        self._materializeStatus.setStyleSheet(f'color: {colour};')

    def materializeSelected(self):
        """Add the selected expression as a field of the loaded solution."""
        from su2flow.result_expressions_page import materialize
        return materialize(self)

    def _addExpression(self):
        dialog = ExpressionDialog(self)
        if dialog.exec() != QDialog.Accepted:
            return
        cfg = dialog.data()
        reason = _call('expressions.expression.add', **_plainValues(cfg), id=str(cfg.uuid))
        if reason:
            QMessageBox.warning(self, self.tr('Add Expression'),
                                self.tr('Expression "{0}" was not added: {1}').format(cfg.name, reason))
        self._load()

    def _editExpression(self):
        """A rename follows into the formulas, reports and monitors that read the expression."""
        before = self.selected()
        if before is None:
            return
        dialog = ExpressionDialog(self, copy.deepcopy(before))
        if dialog.exec() != QDialog.Accepted:
            return
        reason = _call('expressions.expression.edit', **_plainValues(dialog.data()), id=str(before.uuid))
        if reason:
            QMessageBox.warning(self, self.tr('Edit Expression'),
                                self.tr('Expression "{0}" was not changed: {1}').format(before.name, reason))
        self._load()

    def _deleteExpression(self):
        """An expression that something reads is not deleted. The message names what reads it."""
        expression = self.selected()
        if expression is None:
            return
        reason = _call('expressions.expression.remove', id=str(expression.uuid), confirm=True)
        if reason:
            QMessageBox.warning(self, self.tr('Delete Expression'),
                                self.tr('Expression "{0}" was not deleted. {1}').format(expression.name, reason))
        self._load()
