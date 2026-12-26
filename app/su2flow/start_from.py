"""The first rows of the Initialization page: typed values, the values of a boundary, or an earlier result."""
from pathlib import Path
import re

from PySide6.QtWidgets import QComboBox, QFileDialog, QHBoxLayout, QLabel, QPushButton, QWidget
from shiboken6 import isValid

from . import input_folder, setup_ops
from .boundary_names import shown
from .setup_page import action, finish, say

TYPED, BOUNDARY, RESULT = 'typed', 'boundary', 'result'
NAMES = {TYPED: 'Typed values', BOUNDARY: 'A boundary', RESULT: 'An earlier result'}
NO_INLET = 'This configuration has no inlet. Set an inlet on Boundary Conditions first.'
INLETS = ('inlet', 'supersonic_inlet')
OF_RESULT = ('SOLUTION_FILENAME', 'READ_BINARY_RESTART', 'RESTART_ITER')


def _picked(panel):
    """zone -> the boundary that the user chose, or '' before the choice. For the open configuration only."""
    session, held = panel.document.session, getattr(panel, 'su2_start', None)
    if held is None or held[0] is not session:
        held = panel.su2_start = (session, {})
    return held[1]


def _restarts(panel, scope):
    waiting = panel.document.pending.get((scope, 'RESTART_SOL'))
    return waiting == 'YES' if waiting is not None else bool(panel.document.session.case.get('RESTART_SOL', scope).value)


def choice(panel, scope):
    return RESULT if _restarts(panel, scope) else BOUNDARY if scope in _picked(panel) else TYPED


def hidden(panel, scope):
    """The settings of an earlier result that have no row now, because the run starts from something else."""
    case = panel.document.session.case
    if case.get('RESTART_SOL', scope).read_only or choice(panel, scope) == RESULT:
        return ()
    return () if str(case.get('MATH_PROBLEM', scope).value or 'DIRECT') != 'DIRECT' else OF_RESULT      # an adjoint always reads one


def inlets(panel, scope):
    session = panel.document.session
    return [m for m in setup_ops.markers(panel.document.window, scope)
            if (setup_ops.form.condition(session, scope, m)[1] or {}).get('kind') in INLETS]


def rows(panel, form, keys, scope):
    """Fill the form of the group. ``keys``: the keys of the group that this case shows, and if they act."""
    now, case, active = choice(panel, scope), panel.document.session.case, dict(keys)
    if case.get('RESTART_SOL', scope).read_only:
        for key, acts in keys:
            panel.field(form, key, scope, acts)
        return
    box = QComboBox(objectName='su2_RESTART_SOL')
    box.setToolTip('Where the values at the start of the run come from')
    for ident, name in NAMES.items():
        box.addItem(name, ident)
    box.setCurrentIndex(box.findData(now))
    box.setAccessibleName('Start From')
    box.activated.connect(lambda _: change(panel, scope, box.currentData()))
    form.addRow('Start From', box)
    if now == BOUNDARY:
        _boundary(panel, form, scope)
    absent = hidden(panel, scope)
    for key in OF_RESULT:
        if key not in active or key in absent:
            continue
        panel.field(form, key, scope, active[key])
        if key == 'SOLUTION_FILENAME':
            button = QPushButton('Browse…', objectName='su2_start_browse')
            button.setToolTip('Choose the file of the earlier result. SU2Flow writes its name without the ending.')
            button.clicked.connect(lambda: browse(panel))
            holder = QWidget()
            line = QHBoxLayout(holder)
            line.setContentsMargins(0, 0, 0, 0)
            line.addWidget(button)
            line.addStretch()
            form.addRow(' ', holder)
    if now == RESULT:
        _note(form, 'The run starts from this file. The initial values still set the reference state.')


def _note(form, text):
    form.addRow(QLabel(text, objectName='su2_start_note', wordWrap=True))


def _boundary(panel, form, scope):
    try:
        names = inlets(panel, scope)
    except ValueError as exc:
        return _note(form, shown(str(exc)))
    if not names:
        return _note(form, NO_INLET)
    box = QComboBox(objectName='su2_start_boundary')
    box.setAccessibleName('Boundary')
    box.setToolTip('The values of this inlet are written into the boxes below')
    box.addItems(names)
    box.setPlaceholderText('Choose a boundary')
    chosen = _picked(panel)[scope]
    box.setCurrentIndex(box.findText(chosen) if chosen else -1)
    box.activated.connect(lambda _: take(panel, box))
    form.addRow('Boundary', box)
    if box.currentIndex() < 0 or panel.document.pending:
        return
    try:
        if _command(panel)(chosen, scope)['changes']:
            _note(form, f'The initial values differ from {chosen} now. Choose it again to take its values.')
    except ValueError as exc:                           # this inlet gives no value: the reason stays in sight
        _note(form, shown(str(exc)))


def _command(panel):
    return setup_ops.commands(panel.document.window)['initialization.compute_from_boundary']


def change(panel, scope, wanted):
    """Another source. Only the restart is a setting of SU2, the rest is a way to fill the boxes."""
    before, picked = _restarts(panel, scope), _picked(panel)
    if wanted == BOUNDARY:
        picked.setdefault(scope, '')
    else:
        picked.pop(scope, None)
    if before != (wanted == RESULT):
        held = panel.document.session.case.get('RESTART_SOL', scope)
        panel.stage(scope, 'RESTART_SOL', 'YES' if wanted == RESULT else 'NO', held.raw if held.is_set else '', True)
    panel.reload()


def take(panel, box):
    """Write the values of an inlet into the initial values."""
    marker = box.currentText()

    @action
    def run(panel, window, session, scope):
        _picked(panel)[scope] = marker
        try:
            plan = _command(panel)(marker, scope, True)
        except ValueError:
            panel.reload()                              # the page tells the reason below the list
            return
        notes = ' '.join(plan['notes'])
        if not plan['changes']:
            panel.reload()
            say(panel, f'The initial values already match {marker}. {notes}'.strip())
            return
        here = {key for _, keys in panel.groups() for key in keys}
        others = ', '.join(session.nav.item(r['key']).label or r['key'] for r in plan['changes'] if r['key'] not in here)
        parts = [f'Initial values set from {marker}.', f'Also set: {others}.' if others else '', 'Ctrl+Z takes them back.', notes]
        finish(panel, ' '.join(filter(None, parts)))
    run(panel)
    kept = _picked(panel).get(panel.scope.currentData() or 'master')
    if isValid(box) and kept != marker:                 # refused while an edit waits: nothing was taken
        box.setCurrentIndex(box.findText(kept) if kept else -1)


def named(case, scope, folder, path):
    """The settings for a chosen file: key -> text. SU2 adds the time step and the ending to the name itself."""
    from .desktop_disk import relative
    from .output_names import restart_stem
    ending = Path(path).suffix.lower()
    if ending not in ('.dat', '.csv'):
        raise ValueError('Choose a solution file with the ending .dat or .csv.')
    stem = restart_stem(relative(folder, path))
    found = dict(READ_BINARY_RESTART='YES' if ending == '.dat' else 'NO')
    if case.get('TIME_DOMAIN', scope).value and not case.zone_scopes():
        step = re.fullmatch(r'(.+)_(\d{5})', stem)
        if step:
            stem = step[1]
            if case.get('RESTART_SOL', scope).value:    # CSolver.cpp 2845: the run goes on after the step of this file
                found['RESTART_ITER'] = str(int(step[2])+1)
    return dict(SOLUTION_FILENAME=stem, **found)


@action
def browse(panel, window, session, scope):
    folder = input_folder.folder(window)
    path, _ = QFileDialog.getOpenFileName(panel, 'Earlier result', str(folder or ''), 'Solution files (*.dat *.csv);;All files (*)')
    if not path:
        return
    values = named(session.case, scope, folder, path)
    if folder is None:
        input_folder.remember(session.case, Path(path).parent)
    session.apply_fields([dict(key=k, value=v, raw=True, scope=scope) for k, v in values.items()])
    after = f", time step {values['RESTART_ITER']}" if 'RESTART_ITER' in values else ''
    finish(panel, f'The run starts from {Path(path).name}{after}.')
