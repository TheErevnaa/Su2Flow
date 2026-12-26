"""The list of Validate and of a refused start: errors and notes, each with the page that holds the setting."""
import asyncio

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QDialogButtonBox, QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout

from . import setup_check, solver_build

WORDS = dict(error='Error', note='Note')


def refused(window):
    """Show the list instead of a start that would fail. Missing files are asked for by the start itself."""
    session = window.su2_document.current()
    if not any(row['severity'] == 'error' and row['code'] != 'input_file' for row in setup_check.blockers(session, window)):
        return False
    show(window, session)
    return True


def first_error(window):
    """One sentence why a run cannot start, or an empty text."""
    document = getattr(window, 'su2_document', None)
    if document is None:
        return ''
    return next((row['message'] for row in setup_check.blockers(document.session, window) if row['severity'] == 'error'), '')


class CheckList(QDialog):
    def __init__(self, window, session):
        super().__init__(window)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle('Validate Case')
        self.setObjectName('su2CheckList')
        self.resize(640, 420)
        self.window_, self.session = window, session
        self.head = QLabel(self)
        self.head.setWordWrap(True)
        self.list = QListWidget(self)
        self.list.setWordWrap(True)
        self.list.setAlternatingRowColors(True)
        self.list.itemActivated.connect(self.open_page)
        self.list.currentItemChanged.connect(lambda *_: self._enable())
        self.foot = QLabel('\n'.join(setup_check.remarks(session)), self)
        self.foot.setWordWrap(True)
        self.go = QPushButton('Go to Page', self)
        self.go.setAutoDefault(False)
        self.go.clicked.connect(lambda: self.open_page(self.list.currentItem()))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close, self)
        buttons.addButton(self.go, QDialogButtonBox.ButtonRole.ActionRole)
        buttons.rejected.connect(self.reject)
        layout = QVBoxLayout(self)
        for widget in (self.head, self.list, self.foot, buttons):
            layout.addWidget(widget)
        self.refresh()

    def refresh(self):
        self.rows = setup_check.blockers(self.session, self.window_)
        self.list.clear()
        for row in self.rows:
            where = f" · {row['place']}" if row['place'] else ''
            item = QListWidgetItem(f"{WORDS[row['severity']]}{where}\n{row['message']}", self.list)
            item.setData(Qt.ItemDataRole.UserRole, row)
        errors = sum(row['severity'] == 'error' for row in self.rows)
        self.head.setText('A run cannot start until the errors are corrected. Notes do not stop a run.' if errors else
                          'No errors. Notes do not stop a run.' if self.rows else 'No problems found in the settings.')
        self.list.setCurrentRow(0)
        self._enable()

    def _enable(self):
        item = self.list.currentItem()
        self.go.setEnabled(bool(item and item.data(Qt.ItemDataRole.UserRole)['page']))

    def open_page(self, item):
        row = item.data(Qt.ItemDataRole.UserRole) if item else None
        if not row or not row['page']:
            return
        from .optimization_pages import open_key, place
        found = place(self.session.nav, row['key']) if row['key'] else None
        if found and found[0] == row['page']:
            open_key(self.window_, row['key'], row['scope'] or 'master')
        else:
            self.window_.navigateToMenu(row['page'])


def show(window, session):
    old = getattr(window, 'su2_check_list', None)
    if old is not None:
        try:
            old.close()
        except RuntimeError:
            pass                    # deleted when it was closed
    dialog = window.su2_check_list = CheckList(window, session)
    dialog.show()
    if solver_build.needed(session.case):
        async def look():
            await solver_build.look()
            try:
                dialog.refresh()
            except RuntimeError:
                pass
        dialog.task = asyncio.ensure_future(look())
    return dialog


def commands(window):
    from .setup_ops import contract, result
    text = dict(type=['string', 'null'])

    def blockers():
        rows = setup_check.blockers(window.su2_document.session, window)
        reason = next((row['message'] for row in rows if row['severity'] == 'error'), None)
        return dict(allowed=reason is None, reason=reason, items=[{k: row[k] for k in KEYS} for row in rows])
    return {'run.blockers': contract(blockers, result(
        'Whether a run of the open case may start, the first reason why not, and the whole list.',
        allowed=dict(type='boolean'), reason=text, items=dict(type='array', items=result(
            'severity is error or note. Only errors stop a run. page is the menu entry of the window, place its name in words.',
            severity=dict(type='string'), code=dict(type='string'), message=dict(type='string'),
            key=text, scope=text, page=text, place=text, box=text))))}


KEYS = ('severity', 'code', 'message', 'key', 'scope', 'page', 'place', 'box')
