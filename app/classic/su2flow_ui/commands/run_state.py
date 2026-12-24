# -*- coding: utf-8 -*-
"""Run state without loading Qt widgets.

The workflow facade (``su2flow_ui.services.workflow_api_facade``) imports
``qasync``, which loads PySide6.QtWidgets and QtGui. This module never imports
it: it reads the facade instance only when the window has already made one
(``sys.modules``). When no facade exists, nothing in this process can have
started a solver, so the answers are "not running".

The solver and workflow probes are the ones the Results layer uses
(``su2flow_ui.services.results_api._base``), so the two layers refuse on the
same rule.
"""
from __future__ import annotations

import sys
from typing import Optional

FACADE_MODULE = 'su2flow_ui.services.workflow_api_facade'


def facade():
    """The facade instance if the window made one; never constructs it."""
    mod = sys.modules.get(FACADE_MODULE)
    if mod is None:
        return None
    return getattr(getattr(mod, 'WorkflowAPIFacade', None), '_instance', None)


def _ask(name: str, default=False):
    inst = facade()
    if inst is None:
        return default
    try:
        return bool(getattr(inst, name)())
    except Exception:                       # noqa: BLE001 - a probe never raises
        return default


def solver_running() -> bool:
    """A solver process runs now (any case)."""
    from su2flow_ui.services.results_api._base import solver_running as probe
    return bool(probe(None))


def solver_active() -> bool:
    """A solver is running or still starting (what the window disables on)."""
    return _ask('is_solver_active')


def workflow_busy() -> bool:
    return False   # kept in the answers of app.info: SU2 jobs are reported as running


def solver_busy() -> bool:
    """The rule behind ``refused_while_solver_runs``."""
    return solver_running() or solver_active()


def run_state() -> Optional[str]:
    """The run state of the open case, or None when no window asks for it."""
    if facade() is None:
        return None
    return 'SERIAL_RUNNING' if solver_running() else 'IDLE'


def snapshot() -> dict:
    return {'solver_running': solver_running(), 'solver_active': solver_active(),
            'batch_running': False, 'workflow_busy': workflow_busy(),
            'run_state': run_state(), 'window_workflow': facade() is not None}


__all__ = ['facade', 'solver_running', 'solver_active', 'workflow_busy', 'solver_busy',
           'run_state', 'snapshot']
