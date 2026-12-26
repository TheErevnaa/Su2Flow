"""What Results says when a graphic needs a result and none is loaded. A result that a run has written is offered."""
from PySide6.QtWidgets import QMessageBox

from .boundary_names import shown

SELECT = 'Click an object in the list. Its buttons, for example Edit, appear here.'


def waiting():
    """(text, action) of the result of a run that is not loaded, or None."""
    from su2flow_ui.app import app
    from .run_result_card import offer
    window = getattr(app, 'window', None)
    try:
        return offer(window) if window is not None else None
    except (OSError, RuntimeError, ValueError):
        return None


def tell(page, title, text):
    """The box of a refused graphic. Its button loads the result, then the person creates the graphic."""
    found = waiting()
    if not found:
        QMessageBox.warning(page, title, text)
        return
    from su2flow_ui.app import app
    from .run_result_card import LABEL, _load
    box = QMessageBox(QMessageBox.Icon.Information, title, shown(f'No result is loaded yet. {found[0]}'), parent=page)
    button = box.addButton(LABEL, QMessageBox.ButtonRole.AcceptRole)
    box.addButton(QMessageBox.StandardButton.Cancel)
    box.exec()
    if box.clickedButton() is button:
        page._startTask(_load(app.window, found[1]))
