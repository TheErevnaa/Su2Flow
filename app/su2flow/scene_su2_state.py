"""Save and restore the active SU2 result in the original Scenes page.

The inherited scene holds graphics, camera and look. The SU2 zone, time, scalar
field and its display live on the window, so they ride in the same look dictionary
under their own key. applyLook ignores unknown keys, and scenes without the key
keep the inherited behavior.
"""
from functools import wraps
import logging

KEY = 'su2'
_FLAGS = ('cell', 'log', 'legend')
logger = logging.getLogger(__name__)


def _digest(window):
    from core.source_store import digest_of
    return digest_of(window.su2_raw_mesh)


def capture(window):
    """Portable values only: no paths and no arrays. None when there is no SU2 project view."""
    import su2_results as results
    from .desktop_series import times
    from .desktop_viewport import _active_mode, _live_table
    if not results.active(window) or getattr(window, 'su2_surface_view', None):
        return None
    cell = getattr(window, 'su2_cell_field', None)
    field = cell or getattr(window, 'su2_field', None)
    table = _live_table(window)
    if table is None:
        field = None
    stamp = times(window)['selected']
    return dict(mesh=_digest(window), zone=results.region(window),
                time=None if stamp is None else str(stamp), mode=_active_mode(window),
                field=field, cell=bool(field and cell), log=bool(field and table.GetScale()),
                legend=bool(field and window.su2_props[1].GetVisibility()))


def check(state):
    if (not isinstance(state, dict) or set(state) != {'mesh', 'zone', 'time', 'mode', 'field', *_FLAGS}
            or any(type(state[k]) is not bool for k in _FLAGS)
            or not all(isinstance(state[k], str) for k in ('mesh', 'zone'))
            or not all(state[k] is None or isinstance(state[k], str) for k in ('time', 'mode', 'field'))):
        raise ValueError('The saved SU2 view of this scene is damaged. Update the scene from the view.')
    return state


def restore_data(window, state):
    """Select zone and time before the graphics are drawn. Returns (usable, warnings)."""
    import su2_results as results
    from . import desktop_series, desktop_zone_results
    if not results.active(window):
        return False, ['Load the SU2 mesh of this scene to restore its result view.']
    if getattr(window, 'su2_surface_view', None):
        return False, ['Return to the project view to restore the SU2 result of this scene.']
    if state['mesh'] != _digest(window):
        return False, ['This scene was saved with another SU2 mesh. Its result view was not restored.']
    if state['zone'] != results.region(window):
        if state['zone'] not in desktop_zone_results.info(window)['zones']:
            return False, [f"The result zone {state['zone']} of this scene is not loaded."]
        desktop_zone_results.select(window, state['zone'])
    if state['time'] is not None and state['time'] != desktop_series.times(window)['selected']:
        try:
            desktop_series.select(window, state['time'])
        except (ValueError, ArithmeticError, OSError) as exc:
            return True, [f"The time {state['time']} s of this scene was not restored. {exc}"]
    return True, []


def restore_display(window, state):
    """Draw the saved scalar after the scene's graphics, without moving the camera."""
    import su2_results as results
    from su2flow_ui.view.widgets.rendering_view import _modeName
    from . import desktop_images as images
    from .desktop_viewport import _active_mode, _live_table, _log_supported
    warnings = []
    data = window.su2_blocks[results.region(window)]['internalMesh'].dataSet
    arrays = data.GetCellData() if state['cell'] else data.GetPointData()
    array = arrays.GetArray(state['field']) if state['field'] else None
    if state['field'] and (array is None or array.GetNumberOfComponents() != 1):
        # Leave the current scalar rather than show a view the scene never had.
        return [f"The field {state['field']} of this scene is not in the loaded solution."]
    results.show_field(window)
    if state['mode'] and state['mode'] != _active_mode(window):
        combo = window.renderingView()._ui.renderingMode
        index = next((i for i in range(combo.count()) if _modeName(i) == state['mode']), None)
        if index is None:
            warnings.append(f"The display mode {state['mode']} of this scene is unavailable.")
        else:
            images._temporary_mode(window, index)
    if state['field']:
        results.show_field(window, state['field'], cell=state['cell'])
        log = state['log'] and _log_supported(_live_table(window))
        if state['log'] and not log:
            warnings.append('The log scale of this scene needs a positive field range. A linear scale is shown.')
        images._replay_appearance(window, dict(mode=_active_mode(window), log=log, legend=state['legend']))
        window.renderingView().refresh()
    return warnings


def loaded_time(window, value, digits=None):
    """The key of the loaded time equal to ``value``, or None. ``digits``: the decimals an editor keeps."""
    from decimal import Decimal
    from .desktop_series import times
    keys = times(window)['seconds']
    found = next((k for k in keys if Decimal(k) == Decimal(str(value))), None)
    if found is None and digits is not None:
        found = next((k for k in keys if round(float(k), digits) == round(float(value), digits)), None)
    return found


def require(window, state):
    """A picture never falls back to other data. Refuse and name what is missing, before any change."""
    import su2_results as results
    from . import desktop_zone_results
    if not results.active(window):
        raise ValueError('Load the SU2 mesh of this scene to draw its picture.')
    if getattr(window, 'su2_surface_view', None):
        raise ValueError('Return to the project view to draw the picture of this scene.')
    if state['mesh'] != _digest(window):
        raise ValueError('This scene was saved with another SU2 mesh. Load that mesh to draw its picture.')
    if state['zone'] != results.region(window) and state['zone'] not in desktop_zone_results.info(window)['zones']:
        raise ValueError(f"The result zone {state['zone']} of this scene is not loaded.")
    if state['time'] is not None and loaded_time(window, state['time']) is None:
        raise ValueError(f"The time {state['time']} s of this scene is not loaded.")


def hold(window):
    """What show_data and restore_display change, for release. Views and clocks do not follow meanwhile."""
    from . import desktop_images as images
    from .desktop_series import times
    held = dict(geometry=window.su2_geometry, frames=getattr(window, 'su2_frames', None),
                solution=getattr(window, 'su2_solution', None), time=times(window)['selected'],
                mode=window.renderingView()._ui.renderingMode.currentIndex(),
                blocks=getattr(window, 'su2_blocks', None),      # stays in memory, so release() reads no file
                properties=images._mesh_appearance(window), moving=getattr(window, '_su2_time_moving', False))
    window._su2_time_moving = True
    return held


def held_project(window, held):
    """True while the mesh and the results are the ones of ``hold``. Zone and time may differ."""
    import su2_results as results
    from .project_store import ZoneSnapshot
    now, then = getattr(window, 'su2_solution', None), held['solution']
    return (results.active(window) and window.su2_geometry is held['geometry']
            and getattr(window, 'su2_frames', None) is held['frames']
            and (held['frames'] is not None or now is then
                 or isinstance(now, ZoneSnapshot) and isinstance(then, ZoneSnapshot) and now.sources is then.sources))


def show_data(window, state):
    """The saved time and zone for one picture. Menus, plots and selected cells keep the zone on screen."""
    import su2_results as results
    from . import desktop_series
    if state['time'] is not None:
        key = loaded_time(window, state['time'])
        if key != desktop_series.times(window)['selected']:
            desktop_series.select(window, key)
    if state['zone'] != results.region(window):
        window.su2_solution = window.su2_solution._replace(selected=state['zone'])


def show_display(window, state):
    """restore_display for a picture: anything that cannot be shown stops it."""
    warnings = restore_display(window, state)
    if warnings:
        raise ValueError(' '.join(warnings))


def release(window, held):
    """Zone, time, display mode and mesh look as they were at hold. The caller puts the scalar back."""
    import su2_results as results
    from . import desktop_images as images, desktop_series
    from .project_store import ZoneSnapshot
    try:
        if not held_project(window, held):
            return
        results.show_field(window)      # a mode change must not touch the scalar that comes back
        then = held['solution']
        if isinstance(then, ZoneSnapshot) and window.su2_solution.selected != then.selected:
            window.su2_solution = window.su2_solution._replace(selected=then.selected)
        if held['time'] is not None and held['time'] != desktop_series.times(window)['selected']:
            desktop_series.select(window, held['time'])
        if isinstance(then, ZoneSnapshot):
            window.su2_solution = then
        images._temporary_mode(window, held['mode'])
        for prop, saved in held['properties']:
            prop.DeepCopy(saved)
    finally:
        window._su2_time_moving = held['moving']


def _window():
    from su2flow_ui.app import app
    return getattr(app, 'window', None)


def _attempt(call, *args):
    try:
        return call(*args)
    except Exception as exc:  # The inherited page logs and continues. Do the same, but say so.
        logger.exception('SU2 scene view not restored')
        return [f'The SU2 view of this scene was not restored. {exc}']


def unread_time(window, scene):
    """The time of a scene that a worker has to read first, or None. applyScene names every problem."""
    from su2flow_ui.view.results.graphics import scene_tools as st
    from .desktop_series import waiting
    try:
        state = check(st.splitSceneCamera(scene.cameraJson)[1].get(KEY))
        if state['time'] is None or state['mesh'] != _digest(window) or waiting(window, state['time']) is None:
            return None
        return state['time']
    except (ValueError, ArithmeticError, AttributeError):
        return None


async def read_time(window, scene):
    """Read the time of a scene in a worker, so that applying it only exchanges the arrays."""
    from .desktop_series import ready
    time = unread_time(window, scene)
    if time is None:
        return
    choice = window._su2_time_choice = object()
    if not await ready(window, time, lambda: window._su2_time_choice is choice):
        raise ValueError('Another time or result was chosen while the scene was read. The scene was not applied.')


def wait_for_time(window, scene):
    """read_time for a macro step, which has to end before the next one starts. The window stays live."""
    import asyncio
    from PySide6.QtCore import QEventLoop
    from .modal_tasks import aside
    if unread_time(window, scene) is None:
        return
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return          # nothing can wait: applyScene reads the time itself
    from su2flow_ui.core_utils.tasks import spawn
    loop = QEventLoop()
    task = spawn(read_time(window, scene), name='su2-macro-time', report=False)
    task.add_done_callback(lambda _: loop.quit())
    aside(loop.exec)()
    if not task.done():
        task.cancel()
        raise ValueError('The macro was ended while a scene was read.')
    task.result()


def _click(scene, apply):
    """The Apply button of a scene. A large time is read in a worker first. The last click wins."""
    from .desktop_series import ready
    window = _window()
    choice = window._su2_time_choice = object()
    time = unread_time(window, scene)
    if time is None:
        return apply()

    async def later():
        if not await ready(window, time, lambda: window._su2_time_choice is choice):
            return False
        apply()
        return True
    from su2flow_ui.core_utils.tasks import spawn
    return spawn(later(), name='su2-scene-time')        # Save image waits for it


def install():
    import su2_results as results
    from su2flow_ui.view.results.graphics import results_notice, scene_tools as st
    from su2flow_ui.view.results.workspace.scenes_page import ScenesPage
    if getattr(ScenesPage.applyScene, '_su2_state', False):
        return
    capture_into, apply_scene = ScenesPage._captureInto, ScenesPage.applyScene

    @wraps(capture_into)
    def captured(page, scene, uids=None):
        capture_into(page, scene, uids)
        window = _window()
        if not results.active(window):
            return
        camera, look = st.splitSceneCamera(scene.cameraJson)
        look.pop(KEY, None)
        try:
            state = capture(window)
        except Exception:
            logger.exception('SU2 scene view not captured')
            results_notice.tell('The SU2 result view could not be read, so the scene does not hold it.')
            state = None
        if state is not None:
            look[KEY] = state
        scene.cameraJson = st.joinSceneCamera(camera, look)

    @wraps(apply_scene)
    def applied(page, scene):
        page._su2SceneWarnings = []
        window = _window()
        state = st.splitSceneCamera(scene.cameraJson)[1].get(KEY)
        if state is None or not hasattr(window, 'su2_document'):
            return apply_scene(page, scene)
        usable, warnings = False, []

        def prepare():
            nonlocal usable
            usable, found = restore_data(window, check(state))
            return found
        warnings += _attempt(prepare)
        keys = apply_scene(page, scene)
        if usable:
            warnings += _attempt(restore_display, window, state)
        page._su2SceneWarnings = warnings
        if warnings:
            results_notice.tell(' '.join(warnings))
        return keys

    actions = ScenesPage._entryActions

    @wraps(actions)
    def entries(page, kind, key, payload):
        found = actions(page, kind, key, payload)
        return (lambda: _click(payload, found[0]), *found[1:]) if kind == 'scene' else found

    applied._su2_state = True
    ScenesPage._entryActions = entries
    ScenesPage._captureInto = captured
    ScenesPage.applyScene = applied
