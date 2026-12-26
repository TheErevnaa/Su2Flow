"""A button or menu entry that can do nothing is off and says why: state(button, reason). '' switches it on."""
from PySide6.QtCore import QEvent, QObject
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QInputDialog, QLineEdit

EMPTY_NAME = 'Type a name.'


class _Click(QObject):
    """A press on a switched-off button puts its reason in the status bar."""
    def eventFilter(self, button, event):
        if event.type() == QEvent.Type.MouseButtonPress and not button.isEnabled():
            say(button.property('su2Why'))
        return False


def say(text):
    from su2flow_ui.app import app
    bar = getattr(app.window, 'statusBar', None)
    if text and bar:
        bar().showMessage(str(text), 8000)


def state(button, reason):
    if button.property('su2Tip') is None:
        button.setProperty('su2Tip', button.toolTip())
        button.su2_click = _Click(button)
        button.installEventFilter(button.su2_click)
    button.setProperty('su2Why', reason or '')
    button.setEnabled(not reason)
    button.setToolTip(reason or button.property('su2Tip'))


def action_state(action, reason):
    """The same for a menu entry. Its menu shows tooltips."""
    if action.property('su2Tip') is None:
        action.setProperty('su2Tip', action.toolTip())
    action.setEnabled(not reason)
    action.setToolTip(reason or action.property('su2Tip'))
    for menu in action.associatedObjects():
        if hasattr(menu, 'setToolTipsVisible'):
            menu.setToolTipsVisible(True)


class NameDialog(QInputDialog):
    """A name box that stays open on an empty name and marks the box."""
    def done(self, result):
        if result == QDialog.DialogCode.Accepted and not self.textValue().strip():
            box = self.findChild(QLineEdit)
            box.setPlaceholderText(EMPTY_NAME)
            box.setStyleSheet('border: 1px solid #d9534f')
            box.setToolTip(EMPTY_NAME)
            box.setFocus()
            return
        super().done(result)


def ask_name(parent, title, label, text=''):
    """(name, accepted), as QInputDialog.getText."""
    dialog = NameDialog(parent)
    dialog.setWindowTitle(title)
    dialog.setLabelText(label)
    dialog.setTextValue(text)
    accepted = dialog.exec() == QDialog.DialogCode.Accepted
    name = dialog.textValue()
    dialog.deleteLater()
    return name, accepted
