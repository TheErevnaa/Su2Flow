"""Route the original Console host and log pager to this SU2 project."""
from inspect import Parameter, Signature
from pathlib import Path
import asyncio
import re

from su2flow_ui.commands import execute
from su2flow_ui.commands.console.ops import operations
from su2flow_ui.commands.monitoring import log
from su2flow_ui.commands.shell import host
from su2flow_ui.coredb.project import Project
from su2flow_ui.view.dock_widgets import console_dock as dock
from .desktop_surfaces import message_of


def run_log(window):
    job=window.su2_job
    folder=job.folder
    if folder is None and job.phase=='Idle':
        recovered=job.series_last or job.zone_last or getattr(job,'volume_last',None) or getattr(job,'time_last',None)
        diagnostic=getattr(job,'recovered_console',None)
        if diagnostic is not None:
            folder=diagnostic
        elif recovered:
            folder=recovered[0]
        elif job.last:
            folder=getattr(job,'restart_folder',None) or job.last.parent
    if not folder or not Project.loaded():
        return None
    runs=Path(Project.instance().path).resolve()/'SU2Runs'
    path=folder/'console.log'
    from .run_status import ordinary_run_file
    if folder.parent != runs or ordinary_run_file(path) is None:
        return None
    return path


def commands(window):
    def route(command):
        def invoke(**params):
            provider=host.attached('console')
            if provider is None or provider._view is not window.consoleView():
                raise ValueError('No console attached to the active window.')
            reply=execute(command.id,params)
            if not reply['ok']:
                raise ValueError(message_of(reply['error']))
            return reply['result']
        invoke._su2_provider_id = command.id
        invoke.__signature__=Signature([Parameter(p.name,Parameter.KEYWORD_ONLY,
            default=Parameter.empty if p.required else p.default) for p in command.params])
        return invoke
    return {c.id:route(c) for c in operations()}


def install():
    if getattr(dock.ConsoleView,'_su2_console',False):
        return
    from su2flow_ui.app import app
    dock.ConsoleView._su2_console=True
    dock._STEP=re.compile(dock._STEP.pattern+r'|^\s*\|\s*(?:Inner|Outer|Time)_Iter\s*\||^(?:\./)?DESIGNS/DSN_\d+/?\s*$')
    dock._PROBLEM=re.compile(dock._PROBLEM.pattern+r'|SU2 job failed|Run failed|(?:SU2|Run) · (?:Failed|Interrupted)|Iteration limit reached|segmentation fault',re.I)
    original=log.log_path

    def path(stream,root=None):
        if root is not None or not hasattr(app.window,'su2_job'):
            return original(stream,root)
        if stream!='stdout':
            raise log.PreconditionFailed('The solver combines stderr with stdout. Request stdout.',reason='no_log')
        current=run_log(app.window)
        if current is None:
            raise log.PreconditionFailed('No saved console log for this run.',reason='no_log')
        return current
    log.log_path=path
    previous=dock.ConsoleView._readAllLog

    async def read(view):
        window=app.window
        if not hasattr(window,'su2_job') or window.consoleView() is not view:
            return await previous(view)
        current=run_log(window)
        if current and not window.su2_job.active:
            generation=view._readGeneration
            try:
                result=await asyncio.to_thread(dock.readLogText,current,
                    None if view._fullLog else dock.TAIL_BYTES,view._readCancel,maxLines=dock.MAX_LINES+1)
            except OSError as exc:
                if generation==view._readGeneration:
                    view._ingest(f'Error reading log · {exc}')
                return
            if result is None or generation!=view._readGeneration or current!=run_log(window):
                return
            text,skipped,_=result
            if skipped:
                view._setTruncated(True)
                view._ingest(f'[Earlier output not shown · {skipped:,} bytes. Load full log]')
            if text:
                await view._ingestChunked(text.removesuffix('\n'),generation)
    dock.ConsoleView._readAllLog=read


def restore(window):
    if run_log(window) is None:
        return
    view=window.consoleView()
    job=window.su2_job
    async def load():
        await asyncio.sleep(0)
        if window.su2_job is not job or job.active or not run_log(window):
            return
        view._cancelReads()
        view._clearAll()
        view._fullLog=False
        view._loadTask=asyncio.current_task()
        await view._readAllLog()
    asyncio.create_task(load())
