"""Relative velocity and co-rotating view: the switches, with the solution read again in a worker.

A refusal, a failure or Cancel keeps the current result and the current setting.
"""
import asyncio

from .boundary_names import shown
from . import desktop_restore
from .desktop_rotating import FIELD

CANCELLED = 'Changing the view was cancelled. The current result is unchanged.'


async def _switch(window, setting, enabled):
    """Change a setting and read the held solution again. False when there is nothing to read."""
    import su2_results
    if type(enabled) is not bool:
        raise ValueError('Use true or false.')
    if not su2_results.active(window) or getattr(window, 'su2_solution', None) is None:
        if enabled:
            raise ValueError('Load an SU2 solution first.')
        setattr(window, setting, False)     # a setting that refuses new files can always be turned off
        return False
    if enabled != getattr(window, setting, False) and not await desktop_restore.replay(window, **{setting: enabled}):
        raise ValueError(CANCELLED)
    return True


async def corotating(window, enabled):
    """Draw the loaded solution on the unmoved mesh, or as written. A refusal keeps the current result."""
    before = getattr(window, 'su2_corotating', False)
    loaded = await _switch(window, 'su2_corotating', enabled)
    if loaded and enabled != before:
        window.appendConsole(
            'Co-rotating view: every frame is on the unmoved mesh and vectors follow the mesh axes. '
            'Limiters and turbulent stress components keep the solver axes.\n' if enabled
            else 'Co-rotating view off. The solution is shown as written.\n')
    return dict(enabled=enabled, zones=list(window.su2_blocks) if loaded else [])


async def apply(window, enabled):
    """Add or remove the field for the loaded solution. A refusal keeps the current result."""
    before = getattr(window, 'su2_relative', False)
    if not await _switch(window, 'su2_relative', enabled):
        return dict(enabled=False, field=None, zones=[])
    if enabled != before:
        window.appendConsole(f'{FIELD} = Velocity - Grid_Velocity, in the units of the file.\n' if enabled
                             else f'{FIELD} removed. The solution is unchanged.\n')
    found = [name for name, block in window.su2_blocks.items()
             if block['internalMesh'].dataSet.GetPointData().HasArray(FIELD)]
    if enabled and not found:
        window.su2_relative = False         # no field was added, so the result needs no second read
        raise ValueError('No zone has a Grid_Velocity vector. Add GRID_VELOCITY to VOLUME_OUTPUT and run again.')
    return dict(enabled=enabled, field=FIELD if enabled else None, zones=found)


def choose(window, change, checked, title, refresh):
    """Run a switch from its menu entry. The entry shows the real setting when the change has ended."""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QMessageBox

    async def body():
        try:
            await change(window, checked)
        except Exception as exc:
            text = str(exc)
            if text == CANCELLED:
                window.appendConsole(shown(text + '\n'))
            else:       # after this task, so the box can run its own event loop
                QTimer.singleShot(0, lambda: QMessageBox.warning(window, title, shown(text)))
        finally:
            refresh()
    return asyncio.ensure_future(body())
