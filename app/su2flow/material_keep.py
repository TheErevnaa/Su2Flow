"""My Library: Save Case Material... stores the material of the case as a new entry."""
from PySide6.QtGui import QCursor
from PySide6.QtWidgets import QMenu, QPushButton

from .boundary_names import shown

LABEL = 'Save Case Material...'
EMPTY = f'Your library is empty. Enter the values on the Materials page, then choose {LABEL.rstrip(".")}. Import takes a file.'


def add(dialog, row):
    """The button in front of the others."""
    button = QPushButton(LABEL, objectName='userLibraryKeep')
    button.setToolTip('Store the material of the case under a name of your choice')
    button.setAutoDefault(False)
    button.clicked.connect(lambda: keep(dialog))
    row.addWidget(button)
    return button


def keep(dialog):
    from . import desktop_material_page as materials
    if not dialog._settle():
        return None
    zones = materials.scopes(materials.document().session)
    if len(zones) == 1:
        return save(dialog, zones[0][1])
    menu = QMenu(dialog)                        # one material for each zone
    for name, scope in zones:
        menu.addAction(name, lambda s=scope: save(dialog, s))
    menu.popup(QCursor.pos())
    return menu


def save(dialog, scope):
    from su2flow_ui.view.setup.materials.user_library_dialog import SaveToLibraryDialog
    from . import desktop_material_page as materials
    from . import user_materials_case
    doc = materials.document()
    try:
        if doc.pending:
            raise ValueError('Apply or revert the pending edits of the Materials page first.')
        specs = {phase: user_materials_case.spec(doc.session, scope, phase) for phase in materials.phases(doc.session, scope)}
        form = SaveToLibraryDialog(dialog, specs[None] if None in specs else specs, dialog._catalog)
    except (ValueError, KeyError) as exc:
        dialog._setError('Not saved. '+shown(exc))
        return None
    form.saved.connect(lambda entry: dialog._changed(entry.id, f'{entry.name} is in your library.'))
    form.open()
    return form
