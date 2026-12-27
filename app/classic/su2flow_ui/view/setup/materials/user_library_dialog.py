#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The user's material library in the GUI (06_INTEGRATION_PLAN section 4).

* :class:`SaveToLibraryDialog` - "Save to my library": name, id, note, then
  ``UserLibrary.save_new`` of a prepared :class:`UserMaterialSpec`.
* :class:`UserLibraryDialog` - the "My library" manager: edit metadata, duplicate,
  delete, export and import (one JSON plus npz per entry).

Public entry point for other widgets (the library browser's "My library" node, the
materials page): ``UserLibraryDialog.openUserLibraryManager(parent)`` or the module
function :func:`openUserLibraryManager`. Both open the manager non-modally and return it.
The shipped library is never written: every write goes through ``catalog.user_library()``.
"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, Signal, Slot
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout,
    QLabel, QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QSplitter, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget)

from su2flow_ui.base.material.library import UserMaterialSpec, default_catalog, make_id
from su2flow_ui.commands import session
from su2flow_ui.commands.errors import CommandError
from su2flow_ui.commands.materials.specdata import spec_to_data
from su2flow_ui.base.material.library.entry import GROUPS, SHADOW_LABEL
from su2flow_ui.base.material.library.user_library import USER_CATEGORIES
from su2flow_ui.view.theming import status_colors

ID_ROLE = Qt.ItemDataRole.UserRole

#: The words the window shows for the category codes of the library files.
CATEGORY_NAMES = {
    'fluid/pure': 'Pure fluid', 'fluid/pseudo-pure': 'Pseudo-pure fluid', 'fluid/mixture': 'Mixture or blend',
    'fluid/incompressible': 'Incompressible fluid', 'fluid/solution': 'Solution (brine, glycol)',
    'fluid/humid-air': 'Humid air', 'fluid/generic': 'Generic handbook fluid', 'solid': 'Solid',
    'solid/layer': 'Building layer or assembly', 'species/gas': 'Gas species'}


def _errorStyle(label: QLabel):
    label.setStyleSheet(f'color: {status_colors.danger()};')
    label.setWordWrap(True)


def _specSummary(spec: UserMaterialSpec) -> list[str]:
    lines = []
    from su2flow.library_names import title
    for key in sorted(spec.models or {}):
        m = spec.models[key]
        err = m.get('max_rel_err') if isinstance(m, dict) else None
        lines.append(title(key) + (f'   (max error {100 * err:.3g} %)' if isinstance(err, (int, float)) else ''))
    for dp in spec.data_points or []:
        name = dp.name if hasattr(dp, 'name') else dp.get('name')
        prop = dp.property if hasattr(dp, 'property') else dp.get('property')
        n = len(dp.T) if hasattr(dp, 'T') else len(dp.get('T', ()))
        lines.append(f'data points: {name} ({prop}, {n} points)')
    for role, key in (spec.references or {}).items():
        lines.append(f'reference [{role}]: {key}')
    return lines


class SaveToLibraryDialog(QDialog):
    """Name / id / note, then save ``spec`` as a new user entry. ``savedEntry`` holds the result.

    ``spec`` may be ``{phase: spec}`` where nothing says the phase: then the user chooses it here.
    """

    saved = Signal(object)          # MaterialEntry

    def __init__(self, parent, spec: UserMaterialSpec | dict, catalog=None):
        super().__init__(parent)
        self.setObjectName('saveToLibraryDialog')
        self.setWindowTitle(self.tr('Save to My Library'))
        self.setMinimumWidth(480)
        self._specs = spec if isinstance(spec, dict) else {}
        self._spec = spec = next(iter(self._specs.values())) if self._specs else spec
        self._catalog = catalog or default_catalog()
        self._lib = self._catalog.user_library()
        self._idEdited = False
        self.savedEntry = None

        layout = QVBoxLayout(self)
        entryBox = QGroupBox(self.tr('Library entry'))
        form = QFormLayout(entryBox)
        self._nameEdit = QLineEdit(spec.name)
        self._nameEdit.setObjectName('libraryNameEdit')
        self._idEdit = QLineEdit(self._lib.unique_id(make_id(spec.name)))
        self._idEdit.setObjectName('libraryIdEdit')
        self._idEdit.setToolTip(self.tr('File name of the entry in your library (letters, digits, _ . + -).'))
        self._noteEdit = QPlainTextEdit(spec.note or '')
        self._noteEdit.setObjectName('libraryNoteEdit')
        self._noteEdit.setPlaceholderText(self.tr('Where the values come from, what they are valid for …'))
        self._noteEdit.setMaximumHeight(90)
        self._overwrite = QCheckBox(self.tr('Replace the existing entry with this id'))
        self._overwrite.setObjectName('libraryOverwrite')
        form.addRow(self.tr('Name'), self._nameEdit)
        form.addRow(self.tr('Id'), self._idEdit)
        self._phaseCombo = QComboBox()
        self._phaseCombo.setObjectName('libraryPhase')
        self._phaseCombo.addItems(list(self._specs))
        self._phaseCombo.setPlaceholderText(self.tr('Choose {0}').format(self.tr(' or ').join(self._specs)))
        self._phaseCombo.setCurrentIndex(-1)
        self._phaseCombo.setToolTip(self.tr('The solver does not store the phase of a fluid with constant density.'))
        form.addRow(self.tr('Phase'), self._phaseCombo)
        form.setRowVisible(self._phaseCombo, bool(self._specs))
        form.addRow(self.tr('Note'), self._noteEdit)
        form.addRow('', self._overwrite)
        layout.addWidget(entryBox)

        contentBox = QGroupBox(self.tr('Content'))
        cl = QVBoxLayout(contentBox)
        self._content = QListWidget()
        self._content.setObjectName('libraryContentList')
        self._showContent()
        cl.addWidget(self._content)
        layout.addWidget(contentBox)

        self._status = QLabel()
        self._status.setObjectName('libraryStatus')
        self._status.setWordWrap(True)
        layout.addWidget(self._status)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._nameEdit.textEdited.connect(self._nameChanged)
        self._idEdit.textEdited.connect(self._idChanged)
        self._phaseCombo.currentTextChanged.connect(self._phaseChanged)
        self._updateStatus()

    def _phaseMissing(self) -> bool:
        return bool(self._specs) and self._phaseCombo.currentIndex() < 0

    def _phaseChanged(self, phase):
        self._spec = self._specs[phase]
        self._showContent()
        self._updateStatus()

    def _showContent(self):
        self._content.clear()
        self._content.addItems([self.tr('Choose the phase to see the content.')] if self._phaseMissing()
                               else _specSummary(self._spec) or [self.tr('(constants only)')])

    def _nameChanged(self, text):
        if not self._idEdited:
            self._idEdit.setText(self._lib.unique_id(make_id(text)))
        self._updateStatus()

    def _idChanged(self, _text):
        self._idEdited = True
        self._updateStatus()

    def _updateStatus(self):
        entry_id = self._idEdit.text().strip()
        exists = bool(entry_id) and self._lib.exists(entry_id)
        self._overwrite.setVisible(exists)
        notes = []
        if exists:
            notes.append(self.tr('Your library already has an entry "{0}".').format(entry_id))
        item = self._catalog.get(entry_id, source='shipped') if entry_id else None
        if item is not None:
            notes.append(self.tr('The supplied library has this id: your entry will be shown instead '
                                 'of it ({0}).').format(SHADOW_LABEL))
        notes.extend(str(c) for c in (self._spec.cautions or []))   # FA-A64-8: what the entry does not carry
        self._status.setStyleSheet(f'color: {status_colors.warning()};' if notes else '')
        self._status.setText('\n'.join(notes))

    @Slot()
    def save(self) -> bool:
        if self._phaseMissing():
            _errorStyle(self._status)
            self._status.setText(self.tr('Not saved. Choose the phase of this material.'))
            return False
        spec = self._spec
        spec.name = self._nameEdit.text().strip()
        spec.note = self._noteEdit.toPlainText().strip() or None
        entry_id = self._idEdit.text().strip()
        try:   # S3-1: materials.user_library.save_spec (the spec in its plain-data form)
            saved = session().call('materials.user_library.save_spec', {
                'spec': spec_to_data(spec), 'entry_id': entry_id or None, 'overwrite': self._overwrite.isChecked()})
            entry = self._lib.load(saved['id'])
        except CommandError as ex:
            _errorStyle(self._status)
            self._status.setText(self.tr('An entry "{0}" exists. Choose another id or tick "Replace".')
                                 .format(entry_id) if ex.code == 'conflict' else ex.message)
            return False
        self.savedEntry = entry
        self.saved.emit(entry)
        self.accept()
        return True


class UserLibraryDialog(QDialog):
    """The "My library" manager."""

    libraryChanged = Signal()

    _instances: list = []           # keeps non-modal managers alive

    def __init__(self, parent=None, catalog=None):
        super().__init__(parent)
        self.setObjectName('userLibraryDialog')
        self.setWindowTitle(self.tr('My Library'))
        self.resize(820, 520)
        self._catalog = catalog or default_catalog()
        self._lib = self._catalog.user_library()
        self._entry = None
        self._loading = False       # True while the list is rebuilt: no question about edits then

        layout = QVBoxLayout(self)
        root = self._lib.root
        pathLabel = QLabel(self.tr('Folder: {0}').format(root))
        pathLabel.setObjectName('userLibraryPath')
        pathLabel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        pathLabel.setStyleSheet(f'color: {status_colors.muted()};')
        layout.addWidget(pathLabel)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        self._tree = QTreeWidget()
        self._tree.setObjectName('userLibraryTree')
        self._tree.setHeaderLabels([self.tr('Material'), self.tr('Id')])
        self._tree.setRootIsDecorated(True)
        ll.addWidget(self._tree)
        from su2flow import material_keep
        keepRow = QHBoxLayout()
        self._keepButton = material_keep.add(self, keepRow)
        ll.addLayout(keepRow)
        listButtons = QHBoxLayout()
        self._importButton = QPushButton(self.tr('Import…'))
        self._importButton.setObjectName('userLibraryImport')
        self._exportButton = QPushButton(self.tr('Export…'))
        self._exportButton.setObjectName('userLibraryExport')
        self._duplicateButton = QPushButton(self.tr('Duplicate'))
        self._duplicateButton.setObjectName('userLibraryDuplicate')
        self._deleteButton = QPushButton(self.tr('Delete'))
        self._deleteButton.setObjectName('userLibraryDelete')
        for b in (self._importButton, self._exportButton, self._duplicateButton, self._deleteButton):
            listButtons.addWidget(b)
        ll.addLayout(listButtons)
        splitter.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        metaBox = QGroupBox(self.tr('Metadata'))
        form = QFormLayout(metaBox)
        self._idLabel = QLabel()
        self._idLabel.setObjectName('userLibraryId')
        self._nameEdit = QLineEdit()
        self._nameEdit.setObjectName('userLibraryName')
        self._categoryCombo = QComboBox()
        self._categoryCombo.setObjectName('userLibraryCategory')
        for code in USER_CATEGORIES:
            self._categoryCombo.addItem(CATEGORY_NAMES.get(code, code), code)
        self._aliasesEdit = QPlainTextEdit()
        self._aliasesEdit.setMaximumHeight(60)
        self._aliasesEdit.setObjectName('userLibraryAliases')
        self._aliasesEdit.setPlaceholderText(self.tr('one name per line'))
        self._formulaEdit = QLineEdit()
        self._formulaEdit.setObjectName('userLibraryFormula')
        self._casEdit = QLineEdit()
        self._casEdit.setObjectName('userLibraryCas')
        self._noteEdit = QPlainTextEdit()
        self._noteEdit.setObjectName('userLibraryNote')
        self._noteEdit.setMaximumHeight(100)
        form.addRow(self.tr('Id'), self._idLabel)
        form.addRow(self.tr('Name'), self._nameEdit)
        form.addRow(self.tr('Category'), self._categoryCombo)
        form.addRow(self.tr('Aliases'), self._aliasesEdit)
        form.addRow(self.tr('Formula'), self._formulaEdit)
        form.addRow(self.tr('CAS'), self._casEdit)
        form.addRow(self.tr('Note'), self._noteEdit)
        self._saveButton = QPushButton(self.tr('Save Changes'))
        self._saveButton.setObjectName('userLibrarySave')
        form.addRow('', self._saveButton)
        rl.addWidget(metaBox)

        infoBox = QGroupBox(self.tr('Content'))
        il = QVBoxLayout(infoBox)
        self._infoLabel = QLabel()
        self._infoLabel.setObjectName('userLibraryInfo')
        self._infoLabel.setWordWrap(True)
        self._infoLabel.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self._modelList = QListWidget()
        self._modelList.setObjectName('userLibraryModels')
        il.addWidget(self._infoLabel)
        il.addWidget(self._modelList)
        rl.addWidget(infoBox, 1)
        splitter.addWidget(right)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 2)
        layout.addWidget(splitter, 1)

        self._status = QLabel()
        self._status.setObjectName('userLibraryStatus')
        self._status.setWordWrap(True)
        layout.addWidget(self._status)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)

        self._tree.currentItemChanged.connect(self._selectionChanged)
        self._saveButton.clicked.connect(lambda: self.saveMetadata())
        self._duplicateButton.clicked.connect(lambda: self.duplicateSelected())
        self._deleteButton.clicked.connect(lambda: self.deleteSelected())
        self._exportButton.clicked.connect(lambda: self.exportSelected())
        self._importButton.clicked.connect(lambda: self.importFile())
        # Enter in a box saves the changes; no button is pressed by it
        for button in self.findChildren(QPushButton):
            button.setAutoDefault(False)
            button.setDefault(False)
        for box in (self._nameEdit, self._formulaEdit, self._casEdit):
            box.returnPressed.connect(self.saveMetadata)

        self.reload()

    # ------------------------------------------------------------------ public entry point
    @classmethod
    def openUserLibraryManager(cls, parent=None, catalog=None, select: str | None = None) -> 'UserLibraryDialog':
        """Open the manager non-modally (the browser's "My library" node, the materials page)."""
        dialog = cls(parent, catalog)
        cls._instances.append(dialog)
        dialog.finished.connect(lambda _r, d=dialog: cls._instances.remove(d) if d in cls._instances else None)
        if select:
            dialog.select(select)
        dialog.open()
        return dialog

    # ------------------------------------------------------------------ state
    def ids(self) -> list[str]:
        out = []
        for i in range(self._tree.topLevelItemCount()):
            group = self._tree.topLevelItem(i)
            out.extend(group.child(j).data(0, ID_ROLE) for j in range(group.childCount()))
        return out

    def currentId(self) -> str | None:
        item = self._tree.currentItem()
        return item.data(0, ID_ROLE) if item is not None else None

    def select(self, entry_id: str) -> bool:
        for i in range(self._tree.topLevelItemCount()):
            group = self._tree.topLevelItem(i)
            for j in range(group.childCount()):
                if group.child(j).data(0, ID_ROLE) == entry_id:
                    self._tree.setCurrentItem(group.child(j))
                    return True
        return False

    def reload(self, select: str | None = None):
        from su2flow import material_keep
        select = select or self.currentId()
        self._loading = True
        try:
            self._fill(select)
        finally:
            self._loading = False

    def _fill(self, select):
        from su2flow import material_keep
        self._catalog.refresh()
        self._tree.clear()
        groups: dict[str, list] = {}
        for item in self._catalog.filter(source='user'):
            groups.setdefault(item.group, []).append(item)
        order = {g: i for i, g in enumerate(GROUPS)}
        for group in sorted(groups, key=lambda g: order.get(g, len(order))):
            top = QTreeWidgetItem([f'{group} ({len(groups[group])})'])
            top.setFlags(top.flags() & ~Qt.ItemFlag.ItemIsSelectable)
            self._tree.addTopLevelItem(top)
            for item in sorted(groups[group], key=lambda it: it.name.lower()):
                child = QTreeWidgetItem([item.name + ('  *' if item.shadows else ''), item.id])
                child.setData(0, ID_ROLE, item.id)
                if item.shadows:
                    child.setToolTip(0, SHADOW_LABEL)
                top.addChild(child)
            top.setExpanded(True)
        self._tree.resizeColumnToContents(0)
        if not (select and self.select(select)):
            self._showEntry(None)
        if not self._lib.root.is_dir() or not self._lib.ids():
            self._status.setText(self.tr(material_keep.EMPTY))
        elif self._catalog.skipped:
            self._setError('\n'.join(self._catalog.skipped))

    def _unsaved(self) -> bool:
        return self._entry is not None and self._fields() != self._shown

    def _askUnsaved(self) -> str:
        """'save', 'discard' or 'cancel'."""
        answer = QMessageBox.question(
            self, self.tr('Unsaved changes'), self.tr('Save the changes to "{0}"?').format(self._entry.name),
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save)
        return {QMessageBox.StandardButton.Save: 'save',
                QMessageBox.StandardButton.Discard: 'discard'}.get(answer, 'cancel')

    def _settle(self) -> bool:
        """Deal with typed changes before they would be lost. False: stay where they are."""
        if not self._unsaved():
            return True
        answer = self._askUnsaved()
        if answer == 'save':
            return self.saveMetadata()
        if answer == 'discard':
            self._showEntry(self._entry)
            return True
        return False

    def reject(self):
        if self._settle():
            super().reject()

    def _selectionChanged(self, current, previous):
        if not self._loading and self._unsaved():
            wanted = current.data(0, ID_ROLE) if current is not None else None
            here = self._entry.id
            if wanted != here:
                self._tree.blockSignals(True)
                self.select(here)
                self._tree.blockSignals(False)
                if self._settle() and wanted:
                    self.select(wanted)
                return
        entry_id = current.data(0, ID_ROLE) if current is not None else None
        entry = None
        if entry_id:
            try:
                entry = self._catalog.load_entry(entry_id, source='user')
            except Exception as ex:     # a broken file must not break the manager
                self._setError(str(ex))
        self._showEntry(entry)

    def _showEntry(self, entry):
        self._entry = entry
        enabled = entry is not None
        for w in (self._nameEdit, self._categoryCombo, self._aliasesEdit, self._formulaEdit, self._casEdit,
                  self._noteEdit, self._saveButton, self._duplicateButton, self._deleteButton,
                  self._exportButton):
            w.setEnabled(enabled)
        self._modelList.clear()
        if entry is None:
            for w in (self._nameEdit, self._aliasesEdit, self._formulaEdit, self._casEdit):
                w.clear()
            self._noteEdit.clear()
            self._idLabel.clear()
            self._infoLabel.clear()
            return
        self._idLabel.setText(entry.id)
        self._nameEdit.setText(entry.name)
        idx = self._categoryCombo.findData(entry.category)
        self._categoryCombo.setCurrentIndex(max(idx, 0))
        self._aliasesEdit.setPlainText('\n'.join(entry.aliases))
        self._formulaEdit.setText(entry.formula or '')
        self._casEdit.setText(entry.cas or '')
        self._noteEdit.setPlainText(entry.note or '')
        self._shown = self._fields()
        self._file = {'name': entry.name, 'category': entry.category, 'aliases': list(entry.aliases),
                      'formula': entry.formula or '', 'cas': entry.cas or '', 'note': entry.note or ''}
        src = entry.source_info
        lines = [self.tr('Grade: {0}').format(entry.grade)]
        if src.get('created'):
            lines.append(self.tr('Created {0}, modified {1}').format(src.get('created'), src.get('modified', '')))
        origin = src.get('origin') or {}
        if origin:
            lines.append(self.tr('Origin: {0}').format(', '.join(f'{k}={v}' for k, v in origin.items()
                                                                if v not in (None, ''))))
        if entry.shadows:
            lines.append(SHADOW_LABEL)
        self._infoLabel.setText('\n'.join(lines))
        from su2flow.library_names import title
        for key, m in sorted(entry.all_models().items()):
            err = f'   max error {100 * m.max_rel_err:.3g} %' if m.max_rel_err is not None else ''
            bad = f'   INVALID: {m.invalid}' if m.invalid else ''
            self._modelList.addItem(f'{title(key)}{err}{bad}')
        for name, dp in entry.data_points.items():
            self._modelList.addItem(self.tr('data points: {0} ({1}, {2} points)').format(name, dp.property, len(dp.T)))
        for ref in entry.references:
            self._modelList.addItem(self.tr('reference [{0}]: {1}').format(ref.role, ref.citation or ref.key))

    def _setError(self, text):
        _errorStyle(self._status)
        self._status.setText(text)

    def _setInfo(self, text):
        self._status.setStyleSheet(f'color: {status_colors.success()};')
        self._status.setText(text)

    def _changed(self, select=None, message=None):
        self.reload(select=select)
        if message:
            self._setInfo('\n'.join([message, *self._catalog.skipped]))
        self.libraryChanged.emit()

    def _confirm(self, title: str, text: str) -> bool:
        return QMessageBox.question(self, title, text, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes

    # ------------------------------------------------------------------ actions
    def _fields(self) -> dict:
        """The boxes as ``materials.user_library.update`` takes them."""
        return {'name': self._nameEdit.text().strip(), 'note': self._noteEdit.toPlainText().strip(),
                'category': self._categoryCombo.currentData() or '',
                'aliases': [a.strip() for a in self._aliasesEdit.toPlainText().splitlines() if a.strip()],
                'formula': self._formulaEdit.text().strip(), 'cas': self._casEdit.text().strip()}

    def saveMetadata(self) -> bool:
        entry = self._entry
        if entry is None:
            return False
        fields = self._fields()
        if not fields['name']:
            self._setError(self.tr('A material needs a name.'))
            return False
        # only what the user changed, so that a value saved in another window stays ('' clears a field)
        settings = {k: v for k, v in fields.items() if v != self._shown[k]}
        if not settings:
            self._setInfo(self.tr('Nothing to save. No field was changed.'))
            return True
        try:
            now = session().call('materials.user_library.get', {'entry_id': entry.id})
            other = [k for k in settings if now[k] not in (self._file[k], settings[k])]
            if other:
                self._file = now
                self._setError(self.tr('Not saved. Another window changed: {0}. Save again to replace it.').format(
                    '; '.join(f'{k} = {", ".join(now[k]) if k == "aliases" else CATEGORY_NAMES.get(now[k], now[k]) if k == "category" else now[k] or "(empty)"}' for k in other)))
                return False
            saved = session().call('materials.user_library.update', {'entry_id': entry.id, 'settings': settings})
        except CommandError as ex:
            self._setError(ex.message)
            return False
        self._changed(select=entry.id, message=saved['message'])
        return True

    def duplicateSelected(self, new_id: str | None = None) -> str | None:
        entry_id = self.currentId()
        if not entry_id or not self._settle():
            return None
        try:
            new = session().call('materials.user_library.duplicate', {'entry_id': entry_id, 'new_id': new_id})['id']
        except CommandError as ex:
            self._setError(ex.message)
            return None
        self._changed(select=new, message=self.tr('Duplicated as "{0}".').format(new))
        return new

    def deleteSelected(self, confirm: bool = True) -> bool:
        entry_id = self.currentId()
        if not entry_id:
            return False
        try:
            plan = session().call('materials.user_library.delete_plan', {'entry_id': entry_id})
            if confirm and not self._confirm(self.tr('Delete material'), plan['question']):
                return False
            done = session().call('materials.user_library.delete', {'entry_id': entry_id, 'confirm': True})
        except CommandError as ex:
            self._setError(ex.message)
            return False
        self._changed(message=done['message'])
        return True

    def exportSelected(self, dest_dir: str | Path | None = None) -> list[Path]:
        entry_id = self.currentId()
        if not entry_id or not self._settle():
            return []
        if dest_dir is None:
            dest_dir = QFileDialog.getExistingDirectory(self, self.tr('Export to folder'))
            if not dest_dir:
                return []
        try:
            paths = [Path(p) for p in session().call('materials.user_library.export', {
                'entry_id': entry_id, 'directory': str(dest_dir)})['paths']]
        except CommandError as ex:
            self._setError(ex.message)
            return []
        self._setInfo(self.tr('Exported {0}').format(', '.join(str(p) for p in paths)))
        return paths

    def importFile(self, json_path: str | Path | None = None, new_id: str | None = None,
                   overwrite: bool = False) -> str | None:
        if not self._settle():
            return None
        if json_path is None:
            json_path, _ = QFileDialog.getOpenFileName(self, self.tr('Import material'), '',
                                                       self.tr('Material entry (*.json)'))
            if not json_path:
                return None
        # S3-2: materials.user_library.import_entry (a taken id gets a unique one unless overwrite)
        try:
            new = session().call('materials.user_library.import_entry', {
                'path': str(Path(json_path)), 'new_id': new_id, 'overwrite': overwrite})['id']
        except CommandError as ex:
            self._setError(ex.message)          # 'Import refused: ...'
            return None
        self._changed(select=new, message=self.tr('Imported "{0}".').format(new))
        return new


def openUserLibraryManager(parent=None, catalog=None, select: str | None = None) -> UserLibraryDialog:
    """Module-level form of :meth:`UserLibraryDialog.openUserLibraryManager`."""
    return UserLibraryDialog.openUserLibraryManager(parent, catalog, select)
