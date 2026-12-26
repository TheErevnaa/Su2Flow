"""General > Physics: flow, structure or heat. It writes SOLVER and takes out what the new solver does not read."""
from copy import copy

from .operating import flow_type

PHYSICS = (('flow', 'Flow'), ('flow_heat', 'Flow with heat'), ('structure', 'Structure'),
           ('heat', 'Heat in a solid'), ('zones', 'Several zones'))
SOLVERS = {'structure': 'ELASTICITY', 'heat': 'HEAT_EQUATION', 'zones': 'MULTIPHYSICS'}


def current(case):
    """The physics of the case, or None while no solver is chosen."""
    solver = str(case.get('SOLVER').value)
    if solver in ('None', 'NONE'):
        return None
    if solver == 'MULTIPHYSICS' or case.zone_scopes():
        return 'zones'
    for choice, name in SOLVERS.items():
        if solver == name:
            return choice
    if solver.startswith('INC_') and case.get('INC_ENERGY_EQUATION').value:
        return 'flow_heat'
    return 'flow'


def solver_rows(session, choice):
    """The edits that give the case this physics, before anything is taken out."""
    case, now = session.case, current(session.case)
    if choice in SOLVERS:
        rows = [dict(key='SOLVER', value=SOLVERS[choice])]
    else:
        rows = []
        solver = str(case.get('SOLVER').value)
        if flow_type(case) is None and now not in ('flow', 'flow_heat'):
            solver = 'INC_NAVIER_STOKES'                    # laminar flow is the start, Models has the rest
            rows.append(dict(key='SOLVER', value=solver))
            if not case.is_set('KIND_TURB_MODEL'):
                rows.append(dict(key='KIND_TURB_MODEL', value='NONE'))
        if solver.startswith('INC_') and (choice == 'flow_heat' or now == 'flow_heat'):
            rows.append(dict(key='INC_ENERGY_EQUATION', value='YES' if choice == 'flow_heat' else 'NO', raw=True))
    return rows


def removed(session, rows):
    """(scope, key) of the set values that the case reads now and would not read after the change."""
    draft = copy(session)
    draft.events = []
    draft.apply_fields(rows)
    edited = {row['key'] for row in rows}
    return [(scope, key) for scope, keys in session.active.items() for key in sorted(keys)
            if key not in edited and scope in session.case.scopes() and session.case.is_set(key, scope)
            and key not in draft.active.get(scope, ())]


def plan(session, choice):
    """(rows, removed) of a change to ``choice``. Both are empty when nothing has to change."""
    if choice == current(session.case):
        return [], []
    rows = solver_rows(session, choice)
    if not rows:
        return [], []
    gone = removed(session, rows)
    return rows + [dict(key=key, scope=scope, unset=True) for scope, key in gone], gone


def question(session, label, gone):
    """What the person agrees to before the change."""
    from .message_names import place_of
    zones = session.zones()
    lines = []
    for scope, key in gone:
        place = place_of(key, scope) or key
        lines.append(f'• {zones.get(scope, scope)}: {place}' if scope != 'master' else f'• {place}')
    return (f'{label} does not read these settings. They are removed from the configuration:\n\n'
            + '\n'.join(lines) + '\n\nUndo takes the change back.')


def bind(page, document):
    """Fill the group at the top of General and apply a chosen physics."""
    box = page.su2_physics

    def chosen(index):
        doc = document()
        if doc is None:
            return
        try:
            change(page.window(), doc, box.itemData(index), box.itemText(index))
        except (ValueError, ArithmeticError) as exc:
            from .boundary_names import shown
            page._solverPreviewSummary.setText(shown(exc))
        page.reload()
    box.activated.connect(chosen)


def change(window, doc, choice, label, ask=None):
    """One step of Undo. False when the person did not agree."""
    doc.current()
    rows, gone = plan(doc.session, choice)
    if not rows:
        return False
    if gone:
        if ask is None:
            from PySide6.QtWidgets import QMessageBox

            def ask(text):
                return QMessageBox.question(window, 'Physics', text) == QMessageBox.Yes
        if not ask(question(doc.session, label, gone)):
            return False
    doc.apply_solver(rows)
    from .desktop_config import apply_widgets, decode
    state = decode(doc.session.case)
    apply_widgets(window, state)
    doc.bound, doc.loaded = state, True
    doc.refresh()
    return True


def show(page, case):
    from PySide6.QtCore import QSignalBlocker
    with QSignalBlocker(page.su2_physics):
        found = current(case)
        page.su2_physics.setCurrentIndex(page.su2_physics.findData(found) if found else -1)
