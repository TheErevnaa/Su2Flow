"""Entries of the View menu and of the View button that need a mesh, results or a graphic (A36)."""
import json

from .button_state import action_state

NO_GRAPHIC = 'Open a graphic under Results first.'
NO_VIEW = 'Load a mesh or open a graphic first.'
NO_RESULTS = 'Load results first.'
NO_CELL_FIELD = 'Generate the mesh-quality fields first.'
NOTHING_TO_RESTORE = 'The project view is shown already.'
NO_SAVED = 'No view is saved in this graphic yet.'


def view_menu(window):
    """The main View menu."""
    import su2_results
    from .pressure_level import FIELD
    results = su2_results.active(window) and getattr(window, 'su2_solution', None) is not None
    needs = {'Relative velocity from grid velocity': '' if results or getattr(window, 'su2_relative', False) else NO_RESULTS,
             'Co-rotating view': '' if results or getattr(window, 'su2_corotating', False) else NO_RESULTS,
             FIELD + '\u2026': '' if results else NO_RESULTS,
             'Restore project view': '' if 'su2_surface_view' in window.__dict__ else NOTHING_TO_RESTORE}
    for action in window._ui.menuView.actions():
        if action.text() in needs:
            action_state(action, needs[action.text()])
    for name, reason in (('su2_fields', NO_RESULTS), ('su2_cell_menu', NO_CELL_FIELD)):
        menu = getattr(window, name, None)
        if menu is not None:
            action_state(menu.menuAction(), '' if menu.actions() else reason)


def tool_menu(tools, menu):
    """The menu of the View button. Background works without a graphic and is left alone."""
    import su2_results
    canvas = tools._graphicCanvas()
    shown = canvas is not None or su2_results.active(tools._window)
    settings = tools._viewSettingActions
    for action in menu.actions():
        if action.isSeparator() or action.menu() or action in settings.values():
            continue                                    # Look along, Isometric, Fit, Snap
        if not shown:
            action.setEnabled(False)
            action.setToolTip(NO_VIEW)
        elif action.toolTip() == NO_VIEW:
            action.setEnabled(True)
            action.setToolTip(action.text())
    for key, action in settings.items():
        if key.startswith('background.'):
            continue
        reason = '' if canvas is not None else NO_GRAPHIC
        if not reason and key == 'views.restore' and not json.loads(
                canvas._graphic.renderOptions.get('views.named', '{}')):
            reason = NO_SAVED
        action_state(action, reason)
    menu.setToolTipsVisible(True)


def install():
    """The View button's menu asks ``tool_menu`` each time it opens, after the older rules."""
    from su2flow_ui.view.shell.viewport_tools import ViewportTools
    made = ViewportTools._installView
    if getattr(made, '_su2_entries', False):
        return

    def install_view(tools):
        made(tools)
        menu = next(m for m in tools._viewSettingActions['lights'].associatedObjects() if hasattr(m, 'aboutToShow'))
        menu.aboutToShow.connect(lambda: tool_menu(tools, menu))
    install_view._su2_entries = True
    ViewportTools._installView = install_view
