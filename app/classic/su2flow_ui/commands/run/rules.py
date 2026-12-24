# -*- coding: utf-8 -*-
"""Rules of the Run page (``solution/run/process_information_page.py``):
plain functions over the workflow facade, shared by the page and the ``run``
operations. No widget here: texts are returned in English and the page passes
them through its own ``tr``.

The facade is a parameter (the page passes its own instance, an operation the
window's instance: :func:`facade`).
"""
from __future__ import annotations

NO_BATCH_PARAMETER = 'No batch parameter is defined.'

SOLVER_ACTIVE = 'A solver process is currently active.'


def facade():
    """The window's workflow facade (made the way the window makes it when
    there is none yet)."""
    from .. import run_state
    inst = run_state.facade()
    if inst is not None:
        return inst
    from su2flow_ui.services.workflow_api_facade import WorkflowAPIFacade
    return WorkflowAPIFacade.instance()


# --------------------------------------------------------------------------- status
def status_name(status) -> str:
    """The ``SolverStatus`` name, or 'NONE' for no status."""
    return getattr(status, 'name', None) or 'NONE'


def is_active(status) -> bool:
    """The solver waits or runs: the start buttons are disabled, Stop shows."""
    return status_name(status) in ('WAITING', 'RUNNING')


def status_text(status) -> str:
    name = status if isinstance(status, str) else status_name(status)
    if name == 'WAITING':
        return 'Waiting'
    if name == 'RUNNING':
        return 'Running'
    return 'Not Running'


def batch_mode_permission() -> tuple:
    """``(allowed, text template)``: whether batch mode may be entered (always for SU2)."""
    return True, ''


def app_name() -> str:
    """The application's full name, as the window shows it (read from the
    window's properties when they are loaded; never imports them)."""
    import sys
    props = getattr(sys.modules.get('app_properties'), 'flowAppProperties', None)
    return getattr(props, 'fullName', None) or 'SU2Flow'


# --------------------------------------------------------------------------- batch parameters
def user_parameters() -> dict:
    """``{name: {'value', 'usages'}}`` of the batch (user) parameters."""
    from su2flow_ui.coredb import coredb
    return coredb.CoreDB().getBatchParameters()


def max_doe_index(names) -> int:
    """The largest n of the cases named ``case_<n>`` (-1 for none)."""
    import re
    maxDoeIndex = -1
    for name in names:
        m = re.match(r"case_(\d+)$", str(name))
        if m:
            maxDoeIndex = max(maxDoeIndex, int(m.group(1)))
    return maxDoeIndex


def write_batch_table(df, parameter_names, file) -> None:
    """Write the batch table to ``file`` (``.xlsx``: Excel, else CSV). An
    empty table is written with the parameter names as its columns."""
    import pandas as pd
    if df.empty:
        columns = ['Case Name'] + list(parameter_names)
        df = pd.DataFrame(columns=columns)
        df.set_index(columns[0], inplace=True)

    if file.endswith('xlsx'):
        df.to_excel(file, index_label='Case Name')
    else:
        df.to_csv(file, sep=',', index_label='Case Name')


def stored_batch_cases():
    """The project's batch table (``pandas.DataFrame``, empty for none)."""
    import pandas as pd
    from su2flow_ui.coredb.filedb import FileDB
    from su2flow_ui.coredb.project import Project
    df = Project.instance().fileDB().getDataFrame(FileDB.Key.BATCH_CASES.value)
    return pd.DataFrame() if df is None else df
