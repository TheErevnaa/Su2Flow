"""Local SU2 lifecycle for the original desktop Run controls and console."""
import asyncio
import qasync
import hashlib
from core.source_store import digest_of
from collections import deque
from queue import Queue,Empty,Full
from threading import Event
from copy import deepcopy
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
import json
import time
import os
import sys
from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QDialog,QFileDialog,QMessageBox,QTableWidgetItem,QVBoxLayout
from shiboken6 import isValid
from su2flow_ui.app import app
from su2flow_ui.coredb.project import Project
from su2flow_ui.view.main_window.main_window import CloseState
from su2flow_ui.view.solution.run.process_information_page import ProcessInformationPage,RunningMode
from su2flow_ui.coredb.project import SolverStatus
from .boundary_names import shown as plain_text
from .motion_frames import steady_volume,volume_only
from .job_files import freeze,result_file,zone_results,fixed_frames,input_hashes,is_mesh_of,matching_zones
from . import input_files, input_folder, transient_restart, run_discovery, run_fate, run_volumes, run_results
from .local_runtime import launch
from .mesh_choice import MeshDiffers,ask as ask_mesh
from .run_progress import Progress,speed_counter
from .run_status import time_reports,time_summary
from .model import Session
import su2_results

PLATFORM='WSL' if sys.platform=='win32' else 'Linux'
REVIEW_BYTES=8*1024*1024
OTHER_FILES=('The time series on the screen came from other files. Loading the result of a run takes its place. '
             'Save the project first if you want to keep it.')

class Job:
    def __init__(self,window):
        self.window=window
        self.left_run=False     # a live run of an earlier window, see left_run.py
        self._reset()

    def mesh_changed(self):
        if self.active:
            raise ValueError('Finish the active run before changing the mesh.')
        from . import desktop_residuals
        self._reset()
        desktop_residuals.clear(self.window)
        self.refresh()

    def _reset(self):
        self.phase='Idle'
        self.surface_plan=None
        self.surface_status=dict(outputs=[],errors=[])
        self.task=None
        self.folder=None
        self.files=None
        self.process=None
        self.progress=Progress()
        self.optimizer={}
        self.tail=deque(maxlen=250)
        self.cancel=False
        self.code=None
        self.limits=[]
        self._time_reports={}
        self.saved_stop=False
        self.wall_reports={}
        self.started=''
        self.clock=self.clock_end=None     # time.monotonic at the start and end of the run
        self.last=None
        self.last_mesh_hash=None
        self.restart_folder=None
        self.zone_last=None
        self.series_last=None
        self.volume_last=None
        self.time_last=None     # the newest run in time that zone_restart.py can continue, also without a result to show
        self.other_last=None    # (folder, manifest, file, name) of a newer adjoint or optimization result
        self.recovered_console=None
        self.discovery=[]
        self.checkpoint_problem=''
        self._review=None
        self.ask=False          # a start from the window may ask about the restart file
        self.choice=None        # (restart files, what Load latest shows for them)
        self.auto=None          # the task that loads the result of a finished run by itself

    def discover(self):
        if self.active:
            return
        self.last=None
        self.last_mesh_hash=None
        self.restart_folder=None
        self.zone_last=None
        self.series_last=None
        self.volume_last=None
        self.time_last=None
        self.other_last=None
        self.recovered_console=None
        self.discovery=[]
        self.checkpoint_problem=''
        self._review=None
        root=Path(Project.instance().path).resolve()
        base=root/'SU2Runs'
        raw=getattr(self.window,'su2_raw_mesh',None)
        if not base.is_dir() or base.resolve()!=base:
            return
        if raw is None:         # nothing to load yet, but the runs of the project are listed
            for _,info,data in run_discovery.attempts(base):
                if not (data and data.get('batch')):
                    self.discovery.append(info)
                if len(self.discovery)==20:
                    break
            return
        expected=digest_of(raw)
        for folder,info,data in run_discovery.attempts(base):
            if data is not None and data.get('batch'):
                continue  # A batch case is loaded from the batch list.
            if (data is not None and info['state']=='Cancelled' and self.recovered_console is None
                    and run_discovery.matching_console(folder,raw,expected)):
                self.recovered_console=folder
            if data is None:
                if len(self.discovery)<20:
                    if (self.recovered_console is None and info['state'] in ('Failed','Interrupted','Cancelled')
                            and run_discovery.matching_console(folder,raw,expected)):
                        self.recovered_console=folder
                    self.discovery.append(info)
                continue
            if self.time_last is None and data.get('zone_steps') and (
                    matching_zones(data,raw) if data.get('boundary_check',{}).get('zones') else is_mesh_of(data,expected)):
                self.time_last=(folder,data,None)
            try:
                if data.get('zone_restarts') or data.get('zone_multiblock') or data.get('boundary_check',{}).get('zones'):
                    paths=zone_results(folder,data,raw)
                    if paths:
                        self.zone_last=(folder,data,paths)
                        self.discovery.append(info)
                        break
                    if data.get('zone_multiblock'):
                        if matching_zones(data,raw):
                            info.update(state='Incomplete',reason='Missing or changed multizone VTM outputs.')
                            self.discovery.append(info)
                            break
                    continue
                if not is_mesh_of(data,expected):
                    continue
                if data.get('checkpoint_spec'):
                    self.discovery.append(info)
                    # A damaged latest success must never promote an older checkpoint.
                    try:
                        frames=fixed_frames(folder,data)
                        if not frames:
                            raise ValueError('Missing time-series restart files.')
                        series=(folder,data,frames)
                        if not (folder/transient_restart.RECORD).is_file():
                            self.series_last=series
                            self.checkpoint_problem='No recorded checkpoint. Review the raw output in Solver package.'
                            info.update(state='Unverified',reason=self.checkpoint_problem)
                            break
                        checks=run_discovery.checkpoint_files(folder,data)
                        if sum(p.stat().st_size for p in checks)>REVIEW_BYTES:
                            info['state']='Checking'
                            self.checkpoint_problem='Checking the saved restart files.'
                            self._unreviewed=series,checks,info
                            self._review=asyncio.create_task(self._review_checkpoint(*self._unreviewed))
                        else:
                            run_discovery.verify_files(checks)
                            self.series_last=series
                    except (OSError,ValueError,TypeError,KeyError,AttributeError) as exc:
                        self.checkpoint_problem=f'Checkpoint unavailable. {exc}'
                        info.update(state='Damaged',reason=self.checkpoint_problem)
                    break
                frames=fixed_frames(folder,data)
                if frames:
                    self.series_last=(folder,data,frames)
                    self.discovery.append(info)
                    break
                if volume_only(data):
                    path=steady_volume(folder,data)
                    if path:
                        self.volume_last=(folder,data,path)
                    else:
                        info.update(state='Incomplete',reason='Volume files missing or changed.')
                    self.discovery.append(info)
                    break
                if 'motion_series' in data:
                    info.update(state='Incomplete',reason='Moving volume files missing or changed.')
                    self.discovery.append(info)
                    break
                result=result_file(folder,data)
                if not result and 'restart_output' in data:
                    if data['restart_output']['extensions']:
                        info.update(state='Incomplete',reason='No matching restart files.')
                    else:
                        info.update(reason='No restart or supported volume configured for Load latest.')
                    self.discovery.append(info)
                    break
                if result and not result.is_symlink():
                    self.last=result
                    self.restart_folder=folder
                    self.last_mesh_hash=expected
                    self.discovery.append(info)
                    break
            except (OSError,ValueError,TypeError,KeyError,AttributeError):
                continue
        self.find_other()

    def result_folder(self):
        """The folder of the newest result of a direct run."""
        found=self.zone_last or self.series_last or self.volume_last
        return found[0] if found else self.restart_folder or (self.last and self.last.parent)

    def find_other(self):
        """Adjoint and optimization runs count too, when they are newer than the newest direct result."""
        raw=getattr(self.window,'su2_raw_mesh',None)
        self.other_last=None
        if raw is not None and Project.instance().path:
            self.other_last=run_results.other(Path(Project.instance().path).resolve()/'SU2Runs',raw,self.result_folder())

    async def _review_checkpoint(self,series,checks,info):
        error=''
        try:
            await asyncio.to_thread(run_discovery.verify_files,checks)
        except (OSError,ValueError) as exc:
            error=f'Checkpoint unavailable. {exc}'
        if self._review is not asyncio.current_task() or self.window.su2_job is not self or self.active:
            return
        self._review=None
        self.checkpoint_problem=error
        if error:
            info.update(state='Damaged',reason=error)
        else:
            info['state']='Finished'
            self.series_last=series
            if self.files:              # the console and the residuals already show a run of this session
                self.refresh()
                return
            from .desktop_console import restore
            restore(self.window)
            from . import desktop_residuals
            await desktop_residuals.refresh(self, restore=True)
        self.refresh()

    @property
    def active(self):
        return self.task is not None and not self.task.done()

    def _solver_ended(self):
        # The Linux runner publishes this only after waiting for the solver.
        # WSL may still own the pipe, even after the last line has been read.
        return (self.code is not None
                or (self.process is not None and self.process.poll() is not None)
                or (self.folder is not None and (self.folder/'run-status.json').is_file()))

    @property
    def can_stop(self):
        return (self.active and not self.cancel and self.phase in ('Preparing','Running')
                and not self._solver_ended())

    @property
    def time_reports(self):
        if self.files is not None:
            return self._time_reports
        return next((info.get('time_reports',{}) for info in self.discovery
                     if info['state']=='Finished'),{})

    def pace(self):
        """Elapsed time, speed and time left of the run that this window started or follows."""
        progress=self.progress
        going=self.active and self.phase in ('Preparing','Running')
        elapsed=None if self.clock is None else (self.clock_end or time.monotonic())-self.clock
        speed=None if self.clock is None else progress.speed()
        left=progress.seconds_left() if going and speed else None
        return dict(elapsed_seconds=None if elapsed is None else round(elapsed,1),
                    iterations_per_second=None if speed is None else round(speed,3),
                    speed_unit='time steps' if progress.counter=='Time_Iter' else 'iterations',
                    seconds_left=None if left is None else round(left),
                    speed_note='not enough iterations yet' if going and speed is None else None)

    def why_not_stopped(self):
        """Why a stop request was not taken."""
        if self.active and self.cancel:
            return 'A stop was already requested. Follow the run with run.status.'
        if self.code is not None:
            return f'The run already finished (exit code {self.code}).'
        if self.active:
            return 'The solver has already ended. SU2Flow is finishing the run.'
        return 'No run is active.'

    def status(self):
        checkpoint,problem=transient_restart.checkpoint_hint(self.series_last)
        frames={}
        inlet=self.series_last and 'inlet_step' in self.series_last[1]
        moving=self.series_last and 'motion_series' in self.series_last[1]
        flow=self.series_last and not inlet and not any(k in self.series_last[1] for k in ('heat_step','wrapper_step'))
        if self.series_last:
            frames={t:p.relative_to(self.series_last[0]).as_posix() for t,p in self.series_last[2]}
        restart=self.last.name if self.last else None
        if self.last and self.restart_folder and self.last.is_relative_to(self.restart_folder):
            restart=self.last.relative_to(self.restart_folder).as_posix()
        volume=self.volume_last[2].relative_to(self.volume_last[0]).as_posix() if self.volume_last else None
        output=None
        if (self.phase=='Finished' or self.saved_stop) and self.files:
            if self.files.report.get('mesh_output'):
                output=self.files.report['mesh_output']
            elif self.last and (self.restart_folder or self.last.parent)==self.folder:
                output=restart
            elif volume:
                output=volume
        zone_outputs,zone_frames={},{}
        if self.zone_last:
            root,_,latest=self.zone_last
            moving=getattr(latest,'moving','zone_volumes' in self.zone_last[1])
            def relative(paths):
                return {k:p.relative_to(root).as_posix() for k,p in paths.items()}
            zone_outputs=relative(latest)
            zone_frames={t:relative(paths) for t,paths in getattr(latest,'frames',())}
        return dict(surface_output=self.surface_status,heat_outputs={} if inlet or flow else frames,inlet_outputs=frames if inlet else {},
                    flow_outputs=frames if flow else {},moving_geometry=bool(moving),
                    zone_outputs=zone_outputs,zone_frames=zone_frames,time_reports=dict(self.time_reports),
                    state=self.phase,wall_reports=dict(self.wall_reports),limits=list(self.limits),active=self.active,can_stop=self.can_stop,exit_code=self.code,
                    platform=PLATFORM,started=self.started,progress=self.progress.snapshot(),optimizer=dict(self.optimizer),
                    **self.pace(),
                    folder=str(self.folder) if self.folder else None,
                    mode=self.files.report['mode'] if self.files else None,
                    boundary_check=self.files.report.get('boundary_check') if self.files and self.folder else None,
                    output=output,volume_output=volume,available_restart=restart,
                    load_latest=self.shown(),
                    continuation=self.files.report.get('continuation') if self.files else None,
                    discovery=list(self.discovery),
                    console_attempt=(self.recovered_console.name if self.recovered_console
                                     and self.phase=='Idle' and self.folder is None else None),
                    transient_checkpoint=checkpoint,
                    transient_checkpoint_problem=self.checkpoint_problem or problem)

    def log(self,text):
        self.tail.extend(text.splitlines())
        self.window.appendConsole(text.removesuffix('\n'))

    def update_progress(self):
        for page in self.window.findChildren(ProcessInformationPage):
            if page._runningMode==RunningMode.BATCH_RUNNING_MODE:
                continue
            if hasattr(page,'su2_details'):
                from .run_page import show
                show(page)
            table=page.statusTable
            index=table.rowCount()-1
            if index<0 or not table.item(index,0) or table.item(index,0).text()!='Last report':
                continue
            for col,value in enumerate(self.progress.row()[1:],1):
                item=table.item(index,col)
                if item and item.text()!=value:
                    item.setText(value)
                    item.setToolTip(value)
        from .optimization_run import RunView
        for page in self.window.findChildren(RunView):
            page.show_run()

    def refresh(self):
        label=getattr(self.window,'su2_run_label',None)
        if label is not None:
            label.setText(f'● SU2 8.6.0 · {PLATFORM} · {self.phase}')
        state=self.solver_status
        self._state_in_bar()
        self.window._shell.onSolverStatus(state)
        for page in self.window.findChildren(ProcessInformationPage):
            page._updateStatus(SolverStatus.RUNNING if self.active else SolverStatus.NONE)
        self.update_progress()

    @property
    def solver_status(self):
        if self.active:
            return SolverStatus.RUNNING
        if self.phase in ('Failed','Interrupted'):
            return SolverStatus.ERROR
        return SolverStatus.ENDED if self.phase in ('Finished','Cancelled') else SolverStatus.NONE

    def tell(self):
        """One signal at the start and one at the end of every run. The pages listen to it."""
        if Project.loaded() and self.window.su2_job is self:
            Project.instance().updateSolverStatus(None,self.solver_status)
            self._state_in_bar()        # the signal knows no stopped run

    def _state_in_bar(self):
        self.window._statusWidgets.setSolverStatus('STOPPED' if self.phase=='Cancelled' else self.solver_status)

    def _ended(self,_):
        from . import run_result_card
        self.clock_end=time.monotonic()
        if self.folder is None or self.result_folder()!=self.folder:
            self.find_other()       # a check or a failed run leaves the results as they were
        self.refresh()
        run_result_card.ended(self)
        self.tell()

    def start(self,session=None,source=None,resume=False,document=None,prepared=None,ask=False,**params):
        if params.get('ranks') is None:
            from .run_control import project_ranks
            params['ranks']=project_ranks(params.get('mode','check'))
        if getattr(self.window,'su2_transform_busy',False):
            raise ValueError('Wait for the result of the last run to load.' if self.auto and not self.auto.done()
                             else 'Finish the current mesh edit first.')
        if self.active:
            raise ValueError('A run is already active.')
        w=self.window
        document=session is None if document is None else document
        session=session or w.su2_document.current()
        case=session.case
        if source is not None:
            source=Path(source)
        if source is None and case.path:
            source=Path(case.path).resolve().parent
        raw=None

        if document and su2_results.active(w):
            path=w.su2_geometry[2]
            if source is None and path.is_file():
                source=path.parent
            from .mesh_choice import for_run
            raw=for_run(w,case,source,resume)
        restart=None
        files=prepared
        from . import zone_restart
        steps=zone_restart.last_run(self,case) if resume and case.get('TIME_DOMAIN').value else None
        if steps or resume and case.zone_scopes() and case.get('TIME_DOMAIN').value:
            files=zone_restart.time_continuation(session,Project.instance().path,raw,steps,source,params)
        elif resume and case.get('TIME_DOMAIN').value:
            if self.checkpoint_problem:
                raise ValueError(self.checkpoint_problem)
            files=transient_restart.continuation(session,Project.instance().path,raw,self.series_last,params)
        elif resume and case.zone_scopes():
            session,restart=zone_restart.continuation(session,Project.instance().path,raw,self.zone_last)
            w.appendConsole(f'Continue from {self.zone_last[0].name} · {len(restart)} zones\n')
        elif resume:
            if not self.last or not self.last.is_file():
                raise ValueError('No completed steady restart in this project session.')
            import hashlib
            if raw is None or self.last_mesh_hash!=digest_of(raw):
                raise ValueError('Continue requires the same loaded mesh.')
            session=Session()
            session.replace(deepcopy(case,{id(case.table):case.table}))
            session.apply_fields([dict(key=k,value=v,raw=True) for k,v in (
                ('RESTART_SOL','YES'),('SOLUTION_FILENAME','su2_previous'),
                ('READ_BINARY_RESTART','YES' if self.last.suffix=='.dat' else 'NO'))])
            restart=('su2_previous'+self.last.suffix,self.last)
        if resume:
            from .setup_check import restart_cycle
            text=restart_cycle(case,restarted=True)
            if text:
                w.appendConsole(text+'\n')
        if files is None:
            if document and params.get('mode','check')!='check':
                from .setup_check import window_rows
                stops=[row['message'] for row in window_rows(session,w,raw is not None) if row['severity']=='error']
                if stops:
                    raise ValueError('\n'.join(stops))
            if document:
                input_folder.note(w,case)
            files=freeze(session,Project.instance().path,source,raw,restart,**params)
        before=dict(zone_last=self.zone_last,series_last=self.series_last,volume_last=self.volume_last,time_last=self.time_last,
                    checkpoint_problem=self.checkpoint_problem),self._review and self._unreviewed
        self.other_last=None
        self._review=None
        self.recovered_console=None
        self.discovery=[]
        self.checkpoint_problem=''
        self.files=files
        self.ask=ask
        self.surface_plan=None
        self.surface_status=dict(outputs=[],errors=[])
        if document and files.report['mode']=='direct' and su2_results.active(w):
            from . import surface_output
            try:
                self.surface_plan=surface_output.capture(case,files.report['warnings'])
            except Exception as exc:
                self.surface_status['errors'].append(str(exc))
                files.report['warnings'].append('Surface output unavailable · '+str(exc))
        self.zone_last=None
        self.series_last=None
        self.volume_last=None
        self.time_last=None
        self.folder=None
        self.limits=[]
        self._time_reports={}
        self.saved_stop=False
        self.wall_reports={}
        self.started=datetime.now().isoformat(timespec='seconds')
        self.clock,self.clock_end=time.monotonic(),None
        self.cancel=False
        self.code=None
        self.tail.clear()
        from .run_page import kind
        counter,target=speed_counter(case)
        if files.report['mode'] not in ('direct','adjoint'):
            target=None                     # a check or an optimization has no one iteration count
        self.progress=Progress(kind(case),counter,target)
        self.optimizer={}
        from . import desktop_residuals
        desktop_residuals.clear(self.window)
        from . import monitor_display
        monitor_display.prepare(self.window)
        self.phase='Preparing'
        self.window.showConsole()
        console=self.window.consoleView()
        console._cancelReads()
        console._fullLog=False
        console._setTruncated(False)
        self.task=asyncio.create_task(self.execute(before))
        self.task.add_done_callback(self._ended)
        self.refresh()
        self.tell()
        return self.task

    def stop(self):
        if not self.can_stop:
            return False
        from .run_page import stop_said
        said=stop_said(self)
        if self.folder:
            try:
                said=self._ask_runner() or said
            except FileExistsError:
                return False
            except OSError as exc:
                said=f'The stop request could not be written to the run folder. Use Force Stop to end the solver · {exc}'
        self.cancel=True
        self.phase='Stopping'
        self.log(said)
        self.refresh()
        return True

    def _ask_runner(self):
        """Write cancel.request. The runner looks for it by its full path, also when the folder was deleted."""
        request=self.folder/'cancel.request'
        try:
            request.touch(exist_ok=False)
        except FileNotFoundError:
            try:
                self.folder.mkdir(parents=True,exist_ok=True)
            except FileExistsError as exc:      # a file is in the way, which is not an earlier request
                raise NotADirectoryError(*exc.args) from exc
            request.touch(exist_ok=False)
            return 'Stop requested. The run folder was deleted during the run, and the results in it are gone.'

    def _before_launch(self, error=None):
        """No runner owns this freshly staged folder yet."""
        from .run_su2 import prelaunch_status
        self.code = 130 if error is None else 1
        try:
            status = self.folder/'run-status.json'
            if status.is_symlink() or status.exists() or self.folder.resolve() != self.folder.absolute():
                raise FileExistsError('Run folder already recorded or redirected.')
            with (self.folder/'console.log').open('x', encoding='utf8') as log:
                prelaunch_status(self.folder, log, [], error)
        except OSError as exc:
            self.log(f'Could not save prelaunch evidence · {exc}')

    async def _accept_restart(self):
        """False when the user does not want to start with a restart file that does not suit the case."""
        from .config_rules_files import unsuitable_restart
        from widgets.async_message_box import frontParent
        texts=unsuitable_restart(self.files.report['warnings'])
        if not texts:
            return True
        box=QMessageBox(QMessageBox.Icon.Warning,'Restart file',plain_text('\n\n'.join(name+': '+text for _,name,text in (t.split(' / ',2) for t in texts))),
                        parent=frontParent(self.window))
        box.setObjectName('su2UnsuitableRestart')
        go=box.addButton('Start Anyway',QMessageBox.ButtonRole.AcceptRole)
        no=box.addButton(QMessageBox.StandardButton.Cancel)
        box.setDefaultButton(no)
        box.setEscapeButton(no)
        box.show()
        while box.isVisible():
            if self.cancel:             # stopped through the local interface meanwhile
                box.close()
            await asyncio.sleep(.1)
        accepted=box.clickedButton() is go
        box.deleteLater()
        return accepted

    async def _save_project(self):
        """The mesh and the settings of a run stay with the project that has its folder."""
        project=Project.instance()
        if project.isTempProject or not project.isModified:
            return
        self.log('Saving the project first.')
        if not await project.saveInBackground(report=False):
            await project.waitForBackgroundSaves()      # a newer save took its place

    async def execute(self,before=None):
        reader=None
        discard=Event()
        try:
            files=self.files
            await self._save_project()
            if files.report.get('mlpcpp') and files.report['mode']!='check':
                from . import solver_build
                await solver_build.require()
            self.log(f"Run {files.report['mode']} · {PLATFORM} · preparing inputs")
            self.folder=await asyncio.to_thread(files.stage)
            if Project.instance().isTempProject:        # closing it asks, because the run would be lost
                Project.fileDB()._modifiedAfterSaved=True
            self.log(f'Run folder  {self.folder}')
            if 'continuation' in files.report:
                info=files.report['continuation']
                self.log(f"Continue at RESTART_ITER={info['restart_iter']} from {info['source']}.")
            if 'zone_continuation' in files.report:
                info=files.report['zone_continuation']
                self.log(f"Continue at RESTART_ITER={info['restart_iter']} from {info['source']}.")
            if files.report.get('step_save'):
                from .step_save import note
                self.log(note(files.report))
            if files.report.get('added_outputs'):
                self.log('Force coefficients of the monitored boundaries are written to the history of this run.')
            for warning in files.report['warnings']:
                if self.cancel or warning not in files.report['boundary_check']['warnings']:
                    self.log('Warning · '+warning)
            if self.ask and not self.cancel and files.report['mode']!='check' and not await self._accept_restart():
                self.cancel=True
            if self.cancel:
                self.phase='Cancelled'
                self._before_launch()
                self.log('Launch canceled before solver start.')
                return
            try:
                process=self.process=await asyncio.to_thread(launch,self.folder,True)
            except Exception as error:
                if self.cancel:
                    self.phase='Cancelled'
                    self._before_launch()
                    self.log(f'Launch canceled before solver start. Launcher error · {error}')
                    return
                self._before_launch(error)
                raise
            queue=Queue(maxsize=2048)
            def read():
                with process.stdout as stream:
                    for line in stream:
                        while not discard.is_set():
                            try:
                                queue.put(line,timeout=.1)
                                break
                            except Full:
                                continue
            reader=asyncio.create_task(asyncio.to_thread(read))
            self.phase='Stopping' if self.cancel else 'Running'
            self.refresh()
            from . import desktop_residuals
            last_chart=last_update=next_check=0.
            while not reader.done() or not queue.empty() or process.poll() is None:
                now=asyncio.get_running_loop().time()
                if self.phase!='Finalizing' and now>=next_check:
                    next_check=now+.25
                    if self._solver_ended():
                        self.phase='Finalizing'
                        self.refresh()
                if reader.done() and reader.exception() is not None:
                    await reader
                lines=[]
                for _ in range(128):
                    try:
                        lines.append(queue.get_nowait())
                    except Empty:
                        break
                if lines:
                    self.progress.feed(lines)
                    self.log(''.join(lines))
                    now=asyncio.get_running_loop().time()
                    if now-last_update>=.25:
                        self.update_progress()
                        last_update=now
                now=asyncio.get_running_loop().time()
                if now-last_chart>=1.:
                    await desktop_residuals.refresh(self)
                    last_chart=now
                await asyncio.sleep(.025)
            await reader
            self.code=await asyncio.to_thread(self.process.wait)
            self.phase='Finalizing'
            self.refresh()
            await desktop_residuals.refresh(self)
            self.process=None
            status=self.folder/'run-status.json'
            if self.code and not os.path.lexists(status):
                fate=await asyncio.to_thread(run_fate.look,self.folder)
                run_fate.record(self,self.folder,self.code,fate,self.cancel or self.code==130)
            record=json.loads(status.read_text(encoding='utf8')) if status.is_file() else {}
            stopped=bool(record.get('cancelled') or (self.cancel and self.code==130))
            self.limits=[] if stopped else record.get('limits',[])      # a wanted stop is no limit
            self._time_reports=time_reports(record)
            if self._time_reports:
                self.log('Time report · '+time_summary(self._time_reports))
            self.wall_reports=record.get('wall_reports',{})
            where='the log_*.out files of the design steps' if record.get('solver_logs') else 'console.log'
            if self.wall_reports.get('nonconvergence'):
                self.log(f"Warning · Wall coefficients failed to converge in {self.wall_reports['nonconvergence']} solver reports. Review y+ in {where}.")
            if self.wall_reports.get('below_minimum'):
                self.log(f"Wall functions · {self.wall_reports['below_minimum']} reports of y+ below the configured minimum. Review {where}.")
            self.optimizer=record.get('optimizer',{})
            if self.optimizer.get('termination'):
                self.log('Optimizer · '+self.optimizer['termination'])
            if self.limits:
                self.log('Iteration limit reached · '+', '.join(self.limits)+'. Convergence was not established.')
            # A steady run writes its files when it is stopped. They hold the last iteration, so they are its result.
            self.saved_stop=bool(stopped and files.report.get('mode')=='direct' and not files.report.get('time_domain')
                                 and record.get('versions')==['8.6.0']
                                 and await asyncio.to_thread(run_discovery.saved_on_stop,self.folder))
            # A run in time goes on from the last steps that SU2 had written.
            steps=None
            if (stopped and files.report.get('mode')=='direct' and files.report.get('time_domain')
                    and 'checkpoint_spec' in files.report):
                try:
                    steps=await asyncio.to_thread(transient_restart.seal,self.folder,files.report,True)
                    self.saved_stop=True
                except (ValueError,OSError) as exc:
                    self.log(f'This run cannot be continued. {exc}')
            elif stopped and files.report.get('zone_steps'):
                from .zone_restart import stopped_whole
                steps=await asyncio.to_thread(stopped_whole,self.folder,files.report)
                self.saved_stop=steps is not None
            if stopped:
                self.phase='Cancelled'
                from .run_page import stopped_by_you
                self.log(stopped_by_you(self,steps))
            if stopped and not self.saved_stop:
                pass
            elif not stopped and (self.code or record.get('exit_code')!=0):
                self.phase='Interrupted' if run_discovery.interrupted(record) else 'Failed'
            else:
                if not stopped:
                    self.phase='Finished'
                if '8.6.0' not in record.get('versions',[]):
                    self.log('The solver did not report a verified version.')
                if files.report.get('mesh_output'):
                    self.log('Review the deformed mesh in Optimization > Run Optimization · '+files.report['mesh_output'])
                tables=[name for name in files.report.get('sensitivity_outputs',())
                        if (self.folder/name).is_file()]
                if tables:
                    self.log('Available sensitivity tables · '+', '.join(tables)+'. Open them in Run tables.')
                if files.report.get('mode')=='direct' and files.report.get('zone_steps'):
                    self.time_last=(self.folder,files.report,None)
                result=result_file(self.folder,files.report)
                if 'restart_output' in files.report or 'motion_series' in files.report:
                    self.last=None
                    self.last_mesh_hash=None
                    self.restart_folder=None
                if volume_only(files.report) and files.report['fixed_volumes']['step'] is None:
                    path=steady_volume(self.folder,files.report)
                    if path:
                        self.volume_last=(self.folder,files.report,path)
                        self.log(f'Available volume result  {path.name}')
                    else:
                        self.log('Missing or changed volume result. Review VOLUME_FILENAME and OUTPUT_FILES.')
                elif files.report.get('time_domain') or any(k in files.report for k in ('motion_series','flow_step')):
                    result=None
                    frames=fixed_frames(self.folder,files.report)
                    if frames:
                        self.series_last=(self.folder,files.report,frames)
                        self.log(f'Available time series · {len(frames)} frames')
                        self._announce(files.report,frames)
                        if 'checkpoint_spec' in files.report and not stopped:
                            try:
                                await asyncio.to_thread(transient_restart.seal,self.folder,files.report)
                                self.log('Verified transient checkpoint. Increase TIME_ITER to continue.')
                            except (ValueError,OSError) as exc:
                                self.log(f'Transient continuation unavailable · {exc}')
                    elif volume_only(files.report):
                        self.log('Missing or changed volume series. Review VOLUME_FILENAME and OUTPUT_FILES.')
                    elif 'motion_series' in files.report:
                        self.log('No matching moving VTK, VTU or multiblock output. Review VOLUME_FILENAME and OUTPUT_FILES.')
                if files.report.get('zone_restarts') or files.report.get('zone_multiblock') or 'zones' in files.report.get('time_frames',()):
                    result=None
                    paths=zone_results(self.folder,files.report,getattr(self.window,'su2_raw_mesh',None))
                    self.zone_last=(self.folder,files.report,paths) if paths else None
                    if getattr(paths,'frames',None):
                        self.log(f'Available results · {len(paths)} zones · {len(paths.frames)} times')
                    elif paths:
                        self.log(f'Available zone results · {len(paths)} files')
                        self._announce(files.report,paths)
                    elif files.report.get('zone_multiblock'):
                        self.log('No complete multiblock set. Check zone meshes, VTM indexes and the recorded volume files.')
                    else:
                        self.log('No complete steady result set matching the active zone meshes. Moving cases require serial VTK or VTU volumes.')
                if result:
                    self.last=result
                    self.restart_folder=self.folder
                    known=input_hashes(files.report,files.mesh)
                    raw=getattr(self.window,'su2_raw_mesh',None)
                    self.last_mesh_hash=digest_of(raw) if raw is not None and digest_of(raw) in known else next(iter(known),None)
                    self.log(f'Available restart  {self.last.relative_to(self.folder).as_posix()}')
                    self._announce(files.report,result)
                elif ('restart_output' in files.report and not self.series_last and not self.volume_last
                      and not volume_only(files.report) and 'motion_series' not in files.report):
                    self.log('No matching restart files.' if files.report['restart_output']['extensions']
                             else 'No restart or supported volume configured for Load latest.')
                if self.surface_plan:
                    from . import surface_output
                    try:
                        await surface_output.finish(self)
                    except Exception as exc:
                        self.surface_status['errors'].append(str(exc))
                        self.log('Surface output unavailable · '+str(exc))
            self.log(f'Run · {self.phase} · exit {self.code}')
        except Exception as exc:
            self.phase='Failed'
            self.log(f'Run failed · {exc}')
            if self.process is not None:
                # Keep the only stdout owner draining even if GUI delivery failed
                # with a full queue. communicate() would compete for the same pipe.
                discard.set()
                try:
                    if not self.cancel and not self._solver_ended():
                        self._ask_runner()
                except FileExistsError:
                    pass
                except OSError as error:
                    self.log(f'The stop request could not be written to the run folder. The solver goes on · {error}')
                finally:
                    if reader is not None:
                        await asyncio.gather(reader,return_exceptions=True)
                    self.code=await asyncio.to_thread(self.process.wait)
                    self.process=None
        finally:
            if before and ((self.phase!='Finished' and not self.saved_stop) or (self.files.report['mode']!='direct'
                                                      and not (self.zone_last or self.series_last or self.volume_last))):
                results,unreviewed=before               # a check, a deformation or a failed run brings no new result
                vars(self).update(results)
                if self.series_last and self.phase!='Finished':
                    self.log(f'Previous transient checkpoint retained · {Path(self.series_last[0]).name}')
                if unreviewed:
                    self._review=asyncio.create_task(self._review_checkpoint(*unreviewed))
            if self.last and (self.restart_folder or self.last.parent)!=self.folder and self.phase in ('Failed','Interrupted','Cancelled'):
                self.log(f'Previous restart retained · {self.last.name} from {self.last.parent.name}')

    def _latest(self):
        """(kind, arguments, options) of the newest result set, after every check that needs no volume data."""
        if self.other_last and not self.active:
            folder,report,path,name=self.other_last
            if not su2_results.active(self.window) or not is_mesh_of(report,digest_of(self.window.su2_raw_mesh)):
                raise ValueError('Load the matching mesh first.')
            if not path.is_file():
                raise ValueError('The result files changed. Review the run folder.')
            if name=='adjoint':
                return 'single',(path,),{}
            return 'design',([('0',path)],),dict(moving=True)      # a design has moved points, not times
        if (not self.active and su2_results.active(self.window)
                and len(self.window.su2_geometry[1].zones)>1):

            if not self.zone_last:
                self.discover()
            if not self.zone_last:
                raise ValueError('No complete multizone result set matches this mesh. Check zone files and VTM indexes. Moving cases require serial VTK or VTU volumes.')
            folder,report,original=self.zone_last
            paths=zone_results(folder,report,self.window.su2_raw_mesh)
            if (paths!=original or getattr(paths,'digests',None)!=getattr(original,'digests',None)
                    or getattr(paths,'frames',None)!=getattr(original,'frames',None)):
                raise ValueError('The zone inputs or result files changed. Review the run folder.')
            from .desktop_zone_results import info
            moving=getattr(paths,'moving','zone_volumes' in report)
            if getattr(paths,'frames',None):
                return ('timeline',(paths.frames,info(self.window)['selected']),
                        dict(moving=moving,digests=paths.digests,structural_zones=paths.structural_zones))
            return 'zones',(paths,info(self.window)['selected']),dict(moving=moving)
        if not self.active and self.series_last:
            folder,report,frames=self.series_last
            if not su2_results.active(self.window) or not is_mesh_of(report,digest_of(self.window.su2_raw_mesh)):
                raise ValueError('Load the matching time-series mesh first.')

            if fixed_frames(folder,report)!=frames:
                raise ValueError('The time-series file list changed. Review the run folder.')
            from .multiblock import checks
            return 'series',(frames,),dict(moving='motion_series' in report,
                                           volume_checks=checks(folder,report,(p for _,p in frames)))
        if self.active or not (self.last or self.volume_last):
            raise ValueError('Finish a direct run with a restart or supported volume first.')
        if not su2_results.active(self.window):
            raise ValueError('Load the matching mesh first.')
        path=self.last
        expected=self.last_mesh_hash and [self.last_mesh_hash]
        receipt={}
        if self.volume_last:
            folder,report,path=self.volume_last
            if steady_volume(folder,report)!=path:
                raise ValueError('The volume result changed. Review the run folder.')
            from .multiblock import checks
            receipt=checks(folder,report,[path])
            expected=input_hashes(report,report['mesh'])
        if expected:
            if digest_of(self.window.su2_raw_mesh) not in expected:
                folder=self.volume_last[0] if self.volume_last else self.restart_folder or path.parent
                raise ValueError(f'The result belongs to {_mesh_of(folder)}. The window shows '
                                 f'{self.window.su2_geometry[2].name}. Load the mesh of the run first.')
        return 'single',(path,),receipt

    def _restarts(self,kind,values):
        """(folder, manifest, restart files) when the newest result set comes from restarts, else None."""
        if self.other_last:
            return None
        if kind=='zones' and self.zone_last:
            folder,report,files=*self.zone_last[:2],values[0]
        elif kind=='series' and self.series_last:
            folder,report,files=*self.series_last[:2],values[0]
        elif kind=='single' and self.last and self.restart_folder and not self.volume_last:
            folder,files=self.restart_folder,values[0]
            try:
                report=json.loads((folder/'manifest.json').read_text(encoding='utf8'))
            except (OSError,ValueError):
                return None
        else:
            return None
        if not isinstance(report,dict) or volume_only(report) or 'motion_series' in report:
            return None
        if any(p.suffix not in ('.dat','.csv') for p in run_volumes.flat(files)):
            return None
        return folder,report,files

    def _chosen(self,files):
        """The earlier comparison for these restart files, while no compared file changed."""
        if self.choice and self.choice[0]==files and self.choice[1].current():
            return self.choice[1]

    def _apply(self,choice,source,values,options):
        """The arguments of the loader for the chosen files."""
        if not choice.volume:
            return values,options
        from .multiblock import checks
        folder,report,_=source
        receipts=getattr(choice.files,'digests',None)
        if receipts is None:
            receipts=checks(folder,report,run_volumes.flat(choice.files))
        if isinstance(choice.files,list):
            options=dict(options,volume_checks=receipts)
        elif not isinstance(choice.files,dict):
            options=receipts
        files,joined=choice.files,choice.joined
        if joined:      # the volume with the fields that only the restart holds
            if isinstance(files,dict):
                files={zone:joined.get(p,p) for zone,p in files.items()}
            elif isinstance(files,list):
                files=[(time,joined.get(p,p)) for time,p in files]
            else:
                files=joined.get(files,files)
        return (files,*values[1:]),options

    def _tell(self,choice,source):
        """Say which file is on screen, and what a compact restart leaves out."""
        lines=[run_volumes.told(choice,source[0],source[2])] if source else []
        lines.append(run_volumes.left_out(self.window)[1])
        for line in filter(None,lines):
            self.log(line+'\n')
        note=lines[-1] or (choice.reason if choice else '')
        if note:        # the list of notifications keeps it, a long line in the status bar does not
            from su2flow_ui.view.results.graphics import results_notice
            results_notice.tell(note)

    def _announce(self,report,restart):
        if any(p.suffix not in ('.dat','.csv') for p in run_volumes.flat(restart)):
            return
        try:
            volume=run_volumes.candidates(self.folder,report,restart)
        except (OSError,ValueError,KeyError,TypeError) as exc:
            self.log(f'Load latest uses the restart. {exc}')
            return
        if volume:
            self.log(f'Load latest compares {run_volumes.label(volume)} with the restart. '
                     'It shows the volume when the values are the same.')

    def shown(self):
        """What Load latest shows. ``compared`` is false until the volume files were compared with the restart."""
        if self.other_last:
            folder,_,path,name=self.other_last
            return dict(folder=folder.name,files=[path.relative_to(folder).as_posix()],count=1,
                        volume=path.suffix=='.vtu',compared=True,reason='',design=None if name=='adjoint' else name)
        found=self.zone_last or self.series_last or self.volume_last
        folder,files=(found[0],found[2]) if found else (self.result_folder(),self.last)
        if not files:
            return None
        restart=not self.volume_last and all(p.suffix in ('.dat','.csv') for p in run_volumes.flat(files))
        choice=self.choice[1] if restart and self.choice and self.choice[0]==files else None
        if choice:
            files=choice.files
        def name(path):
            return path.relative_to(folder).as_posix() if path.is_relative_to(folder) else path.name
        paths=run_volumes.flat(files)
        return dict(folder=folder.name,files=[name(p) for p in paths[:20]],count=len(paths),
                    volume=choice.volume if choice else not restart,compared=bool(choice) or not restart,
                    reason=choice.reason if choice else '')

    def allow(self,replace):
        """A time series from other files is replaced only after a clear yes. Results of the runs can be loaded again."""
        from .run_result_card import on_screen
        if not replace and getattr(self.window,'su2_frames',None) and not on_screen(self.window):
            raise ValueError(OTHER_FILES)

    def load_result(self,replace=False):
        """Load the newest result set on the calling thread."""
        kind,values,options=self._latest()
        self.allow(replace)
        folder=self.shown()['folder']
        source=self._restarts(kind,values)
        choice=None
        if source:
            choice=self._chosen(source[2]) or run_volumes.choose(self.window,*source)
            self.choice=source[2],choice
            values,options=self._apply(choice,source,values,options)
        out=self._load(kind,values,options)
        self._mark(folder)
        self._tell(choice,source)
        return out

    def _mark(self,folder):
        from .run_result_card import mark
        mark(self.window,folder)

    def _load(self,kind,values,options):
        from . import desktop_series,desktop_zone_results,multiblock
        if kind=='design':
            with TemporaryDirectory(prefix='su2flow-convert-',ignore_cleanup_errors=True) as place:
                rows=[(t,self._on_points(p,place)) for t,p in values[0]]
                return desktop_series.load_series(self.window,rows,**options)
        if kind=='single':
            multiblock.verify(*values,options)
            return su2_results.load_snapshot(self.window,*values)
        load=dict(timeline=desktop_zone_results.load_timeline,zones=desktop_zone_results.load,
                  series=desktop_series.load_series)[kind]
        return load(self.window,*values,**options)

    def _on_points(self,path,place):
        return run_results.on_moved_points(path,self.window.su2_base,self.window.su2_geometry[1].zones[0].ndime,place)

    async def import_result(self,replace=False):
        """load_result with the files read in a worker. Cancel returns None and changes nothing."""
        await self.auto_loaded()
        kind,values,options=self._latest()
        self.allow(replace)
        return await self._show(kind,values,options,self._restarts(kind,values),folder=self.shown()['folder'])

    async def auto_loaded(self):
        """Wait for the result that loads by itself after a run."""
        task=self.auto
        if task is not None and task is not asyncio.current_task() and not task.done():
            await asyncio.wait([task])

    async def import_stopped(self,folder,report,path,replace=False):
        """Show what a stopped run has saved: a file, times, or the files of each zone. Continue keeps its own run."""
        await self.auto_loaded()
        if self.active or not su2_results.active(self.window):
            raise ValueError('Load the matching mesh first, and wait for the active run.')
        if run_results.files_of(folder,report,self.window.su2_raw_mesh)!=path:
            raise ValueError('The mesh or the result files changed. Review the run folder.')
        self.allow(replace)
        kind,values,options=self._of(folder,report,path)
        source=(folder,report,path) if all(p.suffix in ('.dat','.csv') for p in run_volumes.flat(path)) and not volume_only(report) else None
        if await self._show(kind,values,options,source,False,folder.name) is not None:
            name=run_volumes.label(self.choice[1].files if source else path)
            self.log(f'Showing {name} from {folder.name}. The run was stopped, so it may not be converged. '
                     'Continue does not use it.')

    def _of(self,folder,report,files):
        """(kind, arguments, options) for the loader, from the files that a run has saved."""
        from .multiblock import checks
        if isinstance(files,dict):
            from .desktop_zone_results import info
            zone,moving=info(self.window)['selected'],getattr(files,'moving','zone_volumes' in report)
            if getattr(files,'frames',None):
                return 'timeline',(files.frames,zone),dict(moving=moving,digests=files.digests,
                                                           structural_zones=files.structural_zones)
            return 'zones',(files,zone),dict(moving=moving)
        if isinstance(files,list):
            return 'series',(files,),dict(moving='motion_series' in report,volume_checks=checks(folder,report,(p for _,p in files)))
        return 'single',(files,),checks(folder,report,[files])

    async def _show(self,kind,values,options,source,current=True,folder=None):
        from . import import_worker
        from core.source_store import Cancelled
        choice=None
        if source:
            choice=self._chosen(source[2])
            if choice is None:
                try:
                    choice=await import_worker.run(self.window,'Result','Comparing the volume with the restart…',
                                                   lambda host,cancelled,say:run_volumes.choose(host,*source,cancelled,say))
                except Cancelled:
                    return import_worker.cancelled(self.window,run_volumes.label(source[2]))
            self.choice=source[2],choice
            values,options=self._apply(choice,source,values,options)
        out=await self._import(kind,values,options)
        if out is not None:
            if folder:
                self._mark(folder)
            self._tell(choice,source if current else None)
        return out

    async def _import(self,kind,values,options):
        from . import desktop_series,desktop_zone_results,import_worker,multiblock
        from core.source_store import Cancelled
        if kind=='design':
            with TemporaryDirectory(prefix='su2flow-convert-',ignore_cleanup_errors=True) as place:
                rows=[(t,await asyncio.to_thread(self._on_points,p,place)) for t,p in values[0]]
                return await desktop_series.import_series(self.window,rows,**options)
        if kind=='single':
            if options:
                try:
                    await import_worker.run(self.window,'Result',f'Checking {values[0].name}…',
                                            lambda *_:multiblock.verify(*values,options))
                except Cancelled:
                    return import_worker.cancelled(self.window,values[0].name)
            return await su2_results.load(self.window,*values)
        load=dict(timeline=desktop_zone_results.import_timeline,zones=desktop_zone_results.import_zones,
                  series=desktop_series.import_series)[kind]
        return await load(self.window,*values,**options)

def _mesh_of(folder):
    """The mesh file of a run, for a message."""
    try:
        return json.loads((folder/'manifest.json').read_text(encoding='utf8'))['mesh'] or 'another mesh'
    except (OSError,ValueError,KeyError,TypeError):
        return 'another mesh'

async def in_folder(owner):
    """False when the project still has no folder. The question before the first run of a new project."""
    from widgets.async_message_box import AsyncMessageBox
    if not Project.instance().isTempProject:
        return True
    window=app.window
    yes=QMessageBox.StandardButton.Yes
    if await AsyncMessageBox().question(owner,'Save Required','The project must be saved before running the solver.\n'
                                        'Would you like to save now?',yes|QMessageBox.StandardButton.Cancel)!=yes:
        return False
    if not await window._saveCurrentPage() or not await window._saveProjectAs():
        return False
    while window._windowCommandHost.loading() or getattr(window,'su2_transform_busy',False):
        await asyncio.sleep(.05)        # the window reads the project again from its new folder
    if not Project.loaded() or Project.instance().isTempProject or hasattr(Project.fileDB(),'su2_error'):
        return False                    # the window has said why
    return True

def after_save(owner,start):
    """start() at once, or after the project has got its folder. False when it was refused at once."""
    if not Project.instance().isTempProject or app.window.su2_job.active:
        return start(owner)
    async def later():
        if await in_folder(owner):
            start(owner if isValid(owner) else app.window)
    return asyncio.ensure_future(later())

def invoke(owner,**params):
    if params.get('mode')!='check':
        return after_save(owner,lambda owner:_invoke(owner,**params))
    return _invoke(owner,**params)

def _invoke(owner,**params):

    try:
        if params.get('mode')=='direct' and 'session' not in params and not app.window.su2_job.active:
            from . import check_list
            if check_list.refused(app.window):
                return None
        return app.window.su2_job.start(ask=True,**params)
    except input_folder.MissingInputs as exc:
        session=params.get('session') or app.window.su2_document.session
        if input_files.choose_missing(owner,session.case,exc):
            return _invoke(owner,**params)
    except MeshDiffers:
        ask_mesh(app.window,lambda:invoke(owner,**params))
    except Exception as exc:
        from .run_page import warn
        warn(owner,exc)

def start(page,*_):
    invoke(page,mode='direct')

def solver_only(page,*_):
    path,_=QFileDialog.getOpenFileName(page,'Run saved case settings','','Case settings (*.cfg)')
    if path:
        try:
            session=Session()
            session.open(path)
            invoke(page,session=session,mode='direct')
        except Exception as exc:
            QMessageBox.warning(page,'Run',plain_text(exc))

async def review_deformed(window):
    """The finished deformation of this project, beside the mesh of the case. Nothing changes before Replace mesh."""
    try:
        from .desktop_replace import browse
        await browse(window)
    except Exception as exc:
        QMessageBox.warning(window,'Mesh deformation',plain_text(exc))

def close_package(window):
    dialog=getattr(window,'su2_package',None)
    window.su2_package=None
    if dialog is not None and isValid(dialog):
        dialog.close()

def solver_package(window):
    """Case Tools > Solver package: check and direct runs. The other workflows are in Optimization > Run Optimization."""
    from .design_package import Package
    close_package(window)
    dialog=QDialog(window)
    dialog.setAttribute(Qt.WA_DeleteOnClose)
    dialog.setWindowTitle('Solver package')
    dialog.resize(460,440)
    layout=QVBoxLayout(dialog)
    dialog.package=Package(window.su2_document,('check','direct'))
    layout.addWidget(dialog.package)
    dialog.package.check.setDefault(True)         # Enter reviews, it does not add a file row
    window.su2_package=dialog
    dialog.show()
    return dialog

def install(cls):
    from . import desktop_console, desktop_residuals
    desktop_console.install()
    desktop_residuals.install()
    from . import run_result_card
    run_result_card.install()
    from . import finish_notice
    finish_notice.install(Job)
    init=cls.__init__
    def setup(window):
        window.su2_job=Job(window)
        init(window)
        async def load():
            try:
                await run_result_card.load(window,window.su2_job.import_result)
            except Exception as exc:
                text=str(exc)
                # After this task has ended, so the message box can run its own event loop.
                QTimer.singleShot(0,lambda:QMessageBox.warning(window,'Result',plain_text(text)))
        from . import file_menu
        file_menu.add(window,'Load latest run result',lambda:asyncio.create_task(load()))
        window._ui.menuCaseTools.addAction('Solver package…',lambda:solver_package(window))
    cls.__init__=setup
    opened=cls._projectOpened
    def restored(window):
        result=opened(window)
        job=window.su2_job
        if not job.active:
            job.discover()
            desktop_console.restore(window)
            asyncio.create_task(desktop_residuals.refresh(job, restore=True))
            from . import left_run
            window.su2_left_run=asyncio.ensure_future(left_run.look(window))
        return result
    cls._projectOpened=restored
    reset=cls._resetForReload
    def reload(window,*args,**kwargs):
        if window.su2_job.left_run:
            window.su2_job.task.cancel()        # it only follows the run, which goes on
        window.su2_job=Job(window)
        close_package(window)                   # it shows the case of the project that closes
        result=reset(window,*args,**kwargs)
        from . import project_closed
        project_closed.clear(window)
        return result
    cls._resetForReload=reload
    close=cls._asyncCloseSteps
    def reading(window):
        """True after a message: the window still reads a project, for example after Save As."""
        host=getattr(window,'_windowCommandHost',None)
        if host is None or not host.loading():
            return False
        QMessageBox.information(window,'SU2Flow','SU2Flow is still reading the project. Try again when it is shown.')
        return True
    async def closing(window,*args,**kwargs):
        if reading(window):
            window._closeState=CloseState.NONE
            return False
        if (window.su2_job.active and not window.su2_job.left_run) or getattr(window,'su2_transform_busy',False):
            window._closeState=CloseState.NONE
            message=('Stop the active run before closing the project.' if window.su2_job.can_stop
                     else 'The solver is still ending and writing its files. Wait until it has ended, or choose Force Stop.'
                     if window.su2_job.phase=='Stopping'
                     else 'Wait for the active operation to finish before closing the project.')
            QMessageBox.information(window,'SU2Flow',plain_text(message))
            return False
        return await close(window,*args,**kwargs)
    cls._asyncCloseSteps=closing
    save=cls._saveProjectAs
    async def save_as(window,*args,**kwargs):
        if reading(window):
            return False
        job=window.su2_job
        if job.active or getattr(window,'su2_transform_busy',False):
            QMessageBox.information(window,'SU2Flow','Wait for the job to finish before moving its run folder.')
            return False
        done=await save(window,*args,**kwargs)
        if done and job.folder and Project.loaded():
            job.folder=Path(Project.instance().path)/'SU2Runs'/job.folder.name
            job.discover()
        return done
    cls._saveProjectAs=save_as
    write=cls._writeProjectAs
    async def write_as(window,path,progress):
        """File > Save As copies settings and mesh only, so the new project starts without a run."""
        job=window.su2_job
        if job.active:
            progress.close()
            QMessageBox.information(window,'SU2Flow','Wait for the job to finish before saving a copy.')
            return False
        done=await write(window,path,progress)
        if done and window.su2_job is job and not job.active:
            desktop_residuals.clear(window)
            job._reset()
            job.discover()
        return done
    cls._writeProjectAs=write_as
    page=ProcessInformationPage
    from . import run_page
    run_page.install(page)
    original_table=page._updateStatusTable
    def table(self):
        job=getattr(app.window,'su2_job',None)
        if not job or self._runningMode==RunningMode.BATCH_RUNNING_MODE:
            return original_table(self)
        report=job.files.report if job.files else {}
        rows=[('Run Mode',report.get('mode','Idle'),job.phase),
              ('Limits',', '.join(job.limits) or '—','Convergence unverified' if job.limits else 'Check the solver history'),
              ('Configuration','SU2 8.6.0','Frozen at launch' if report else 'Open project settings'),
              ('Execution',PLATFORM,'Local solver'),
              ('MPI ranks',str(report.get('ranks',1)),'Serial' if report.get('ranks',1)==1 else 'MPI'),
              ('Exit code',str(job.code) if job.code is not None else '—',str(job.folder or '')),
              ('Restart',job.last.name if job.last else '—',str(job.last or '')),job.progress.row()]
        document=getattr(job.window,'su2_document',None)
        if not report and document and not job.active:
            from . import page_hints
            if not job.limits:
                rows[1]=('Limits','—',page_hints.iterations(document.session.case))
            rows[2]=('Configuration','SU2 8.6.0','Open project settings · '+
                     page_hints.run_summary(document.session,job.window))
        if job.time_reports:
            rows[1]=('Limits',', '.join(job.limits) or 'Time',time_summary(job.time_reports)
                     + (' · Convergence unverified' if job.limits else ''))
        if job.volume_last:
            path=job.volume_last[2]
            rows[-2]=('Volume result',path.name,str(path))
        if job.series_last:
            frames=job.series_last[2]
            title=next((title for key,title in [('inlet_step','Inlet results'),('heat_step','Thermal results'),
                                               ('flow_step','Flow results'),('wrapper_step','Formula results'),('motion_series','Moving volumes')] if key in job.series_last[1]),'Time results')
            rows[-2]=(title,f'{len(frames)} frames',f'{frames[0][0]} to {frames[-1][0]} s')
        if job.zone_last:
            paths=job.zone_last[2]
            rows[-2]=('Moving volumes' if 'zone_volumes' in job.zone_last[1] else 'Restart',f'{len(paths)} zone files',' · '.join(f'{k} {p.name}' for k,p in paths.items()))
            if getattr(paths,'digests',None):
                frames=paths.frames
                summary=f'{len(frames)} times · {frames[0][0]} to {frames[-1][0]} s' if frames else 'Steady'
                rows[-2]=('Moving multiblock' if paths.moving else 'Multiblock',f'{len(paths)} zones',summary)
            elif getattr(paths,'frames',None):
                frames=paths.frames
                rows[-2]=('Moving volumes' if paths.moving else 'Time results',f'{len(paths)} zones',
                          f'{len(frames)} times · {frames[0][0]} to {frames[-1][0]} s')
        if job.optimizer:
            details=' · '.join(f"{value} {key.replace('_',' ')}" for key,value in job.optimizer.items()
                              if key in ('iterations','function_evaluations','gradient_evaluations'))
            rows.insert(-1,('Optimizer',job.optimizer.get('termination','—'),details or '—'))
        self.statusTable.setRowCount(len(rows))
        for i,row in enumerate(rows):
            for j,value in enumerate(row):
                item=QTableWidgetItem(value)
                item.setToolTip(value)
                self.statusTable.setItem(i,j,item)
        from su2flow_ui.view.solution.panel_fit import sizeColumnsCapped
        sizeColumnsCapped(self.statusTable)
    page._updateStatusTable=table
    update=page._updateStatus
    def status(self,value):
        job=getattr(app.window,'su2_job',None)
        document=getattr(app.window,'su2_document',None)
        transient=bool(document and document.session.case.get('TIME_DOMAIN').value)
        # A steady run has iterations and no time.
        self._ui.continueFromLatest.setText('Continue From Latest Time' if transient else 'Continue From Last Result')
        if not job:
            return update(self,value)
        update(self,SolverStatus.RUNNING if job.active else value)
        self._ui.status.setText(job.phase)
        if self._runningMode!=RunningMode.BATCH_RUNNING_MODE:
            enabled=job.can_stop
            self._ui.cancelCalculation.setEnabled(enabled)
            self._ui.saveAndStopCalculation.setEnabled(enabled)
        run_page.buttons(self,job)
        self._ui.id.setText(str(job.process.pid) if job.process else '-')
        self._ui.createTime.setText(job.started or '-')
        if not job.active and self._runningMode!=RunningMode.BATCH_RUNNING_MODE:
            for button in (self._ui.generateAndRun,self._ui.runSolverOnly):
                button.setEnabled(True)
                button.setToolTip('Use the solver in an isolated project run folder.')
            if self.isVisible():
                from . import check_list
                self._ui.generateAndRun.setToolTip(check_list.first_error(job.window) or self._ui.generateAndRun.toolTip())
            checkpoint,problem=transient_restart.checkpoint_hint(job.series_last)
            zones=bool(document and document.session.case.zone_scopes())
            saved=None
            from . import zone_restart
            steps=zone_restart.last_run(job,document.session.case) if document and transient else None
            if steps:
                saved,problem=zone_restart.time_hint(document.session.case,steps)
            elif zones:
                saved,problem=(None,'') if transient else zone_restart.hint(document.session.case,job.zone_last)
            elif job.last and not transient:
                problem=''
            if not (zones or steps) and job.volume_last or (not steps and job.series_last and volume_only(job.series_last[1])):
                problem='Visualization files contain Results. Continue requires a solver restart.'
            self._ui.continueFromLatest.setEnabled(bool(saved if zones or steps else checkpoint if transient else job.last) and not problem)
            if steps or zones and transient:
                text=problem or (f'Increase TIME_ITER above {saved} to continue'+(' every zone.' if zones else '.') if saved
                                 else 'No saved run in time with zones is available.')
            elif transient:
                text=job.checkpoint_problem or problem or (
                    f"Increase TIME_ITER above {checkpoint['steps']} to continue the verified flow run."
                    if checkpoint else 'No verified checkpoint of a time-dependent run is available.')
            elif zones:
                text=problem or ('Continue every zone from its last saved file.' if saved
                                 else 'No saved run with zones in this session.')
            else:
                text=problem or ('Continue from the last steady restart in this session.' if job.last
                                 else 'No completed steady restart in this session.')
            self._ui.continueFromLatest.setToolTip(text)
        run_page.show(self)
    page._updateStatus=status
    input_files.install(page)
    page._startCalculationClicked=start
    page._runSolverOnlyClicked=solver_only
    page._continueSimulationClicked=lambda self,*_:invoke(self,mode='direct',resume=True)
    def cancel(self,*_):
        if app.window.su2_job.stop():
            from .desktop_force_stop import watch
            watch(self,app.window)
    page._cancelCalculationClicked=cancel
    async def save_then_stop(self,job):
        try:
            project=Project.instance()
            if not project.isTempProject and not await project.saveInBackground(report=False):
                await project.waitForBackgroundSaves()      # a newer save took its place
            if app.window.su2_job is job and job.stop():
                job.log('Only existing checkpoints are kept. Save the project before closing.')
                from .desktop_force_stop import watch
                watch(self,app.window)
        except Exception as exc:
            QMessageBox.warning(self,'The solver stop',plain_text(exc))
    def save_stop(self,*_):
        job=app.window.su2_job
        running=getattr(self,'su2_save_stop',None)
        if job.can_stop and (running is None or running.done()):
            self.su2_save_stop=asyncio.ensure_future(save_then_stop(self,job))
    page._saveAndStopCalculationClicked=save_stop
