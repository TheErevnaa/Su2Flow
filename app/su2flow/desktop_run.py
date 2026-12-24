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
import json
import os
import sys
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFileDialog,QMessageBox,QTableWidgetItem
from su2flow_ui.app import app
from su2flow_ui.coredb.project import Project
from su2flow_ui.view.main_window.main_window import CloseState
from su2flow_ui.view.solution.run.process_information_page import ProcessInformationPage,RunningMode
from su2flow_ui.coredb.project import SolverStatus
from .boundary_names import shown as plain_text
from .motion_frames import steady_volume,volume_only
from .job_files import freeze,result_file,zone_results,fixed_frames
from . import transient_restart, run_discovery, run_fate, run_volumes
from .local_runtime import launch
from .run_progress import Progress
from .run_status import time_reports,time_summary
from .model import Session
import su2_results

PLATFORM='WSL' if sys.platform=='win32' else 'Linux'
REVIEW_BYTES=8*1024*1024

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
        self.wall_reports={}
        self.started=''
        self.last=None
        self.last_mesh_hash=None
        self.restart_folder=None
        self.zone_last=None
        self.series_last=None
        self.volume_last=None
        self.recovered_console=None
        self.discovery=[]
        self.checkpoint_problem=''
        self._review=None
        self.choice=None        # (restart files, what Load latest shows for them)

    def discover(self):
        if self.active:
            return
        self.last=None
        self.last_mesh_hash=None
        self.restart_folder=None
        self.zone_last=None
        self.series_last=None
        self.volume_last=None
        self.recovered_console=None
        self.discovery=[]
        self.checkpoint_problem=''
        self._review=None
        root=Path(Project.instance().path).resolve()
        base=root/'SU2Runs'
        raw=getattr(self.window,'su2_raw_mesh',None)
        if raw is None or not base.is_dir() or base.resolve()!=base:
            return
        expected=digest_of(raw)
        for folder,info,data in run_discovery.attempts(base):
            if data is not None and data.get('batch'):
                continue  # A batch case is loaded from the batch list.
            if data is None:
                if len(self.discovery)<20:
                    if (self.recovered_console is None and info['state'] in ('Failed','Interrupted','Cancelled')
                            and run_discovery.matching_console(folder,raw,expected)):
                        self.recovered_console=folder
                    self.discovery.append(info)
                continue
            try:
                if data.get('zone_restarts') or data.get('zone_multiblock'):
                    paths=zone_results(folder,data,raw)
                    if paths:
                        self.zone_last=(folder,data,paths)
                        self.discovery.append(info)
                        break
                    if data.get('zone_multiblock'):
                        from .job_files import matching_zones
                        if matching_zones(data,raw):
                            info.update(state='Incomplete',reason='Missing or changed multizone VTM outputs.')
                            self.discovery.append(info)
                            break
                    continue
                if data['sha256'][data['mesh']]!=expected:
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

    def status(self):
        checkpoint,problem=transient_restart.checkpoint_hint(self.series_last)
        frames={}
        inlet=self.series_last and 'inlet_step' in self.series_last[1]
        moving=self.series_last and 'motion_series' in self.series_last[1]
        flow=self.series_last and ('flow_step' in self.series_last[1] or moving)
        if self.series_last:
            frames={t:p.relative_to(self.series_last[0]).as_posix() for t,p in self.series_last[2]}
        restart=self.last.name if self.last else None
        if self.last and self.restart_folder and self.last.is_relative_to(self.restart_folder):
            restart=self.last.relative_to(self.restart_folder).as_posix()
        volume=self.volume_last[2].relative_to(self.volume_last[0]).as_posix() if self.volume_last else None
        output=None
        if self.phase=='Finished' and self.files:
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
            table=page.statusTable
            index=table.rowCount()-1
            if index<0 or not table.item(index,0) or table.item(index,0).text()!='Last report':
                continue
            for col,value in enumerate(self.progress.row()[1:],1):
                item=table.item(index,col)
                if item and item.text()!=value:
                    item.setText(value)
                    item.setToolTip(value)

    def refresh(self):
        label=getattr(self.window,'su2_run_label',None)
        if label is not None:
            label.setText(f'● SU2 8.6.0 · {PLATFORM} · {self.phase}')
        state=SolverStatus.RUNNING if self.active else SolverStatus.ERROR if self.phase in ('Failed','Interrupted') else SolverStatus.ENDED if self.phase=='Finished' else SolverStatus.NONE
        self.window._statusWidgets.setSolverStatus(state)
        self.window._shell.onSolverStatus(state)
        for page in self.window.findChildren(ProcessInformationPage):
            page._updateStatus(SolverStatus.RUNNING if self.active else SolverStatus.NONE)
        self.update_progress()

    def start(self,session=None,source=None,resume=False,document=None,prepared=None,**params):
        if params.get('ranks') is None:
            from .run_control import project_ranks
            params['ranks']=project_ranks(params.get('mode','check'))
        if getattr(self.window,'su2_transform_busy',False):
            raise ValueError('Finish the current mesh edit first.')
        if self.active:
            raise ValueError('An SU2 job is already active.')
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
            expected=case.get('MESH_FILENAME').value
            from core.su2model.package import mesh_file_name
            from .zone_meshes import combined
            if (combined(w.su2_raw_mesh) or getattr(w,'su2_transform',None) or getattr(w,'su2_replacement',None)
                    or getattr(w.su2_geometry[1].zones[0],'su2_fem',None)):
                from .desktop_transform import solver_mesh
                raw=solver_mesh(w,case,source,resume=resume)
            elif path.name in (expected,Path(mesh_file_name(expected,case.get('MESH_FORMAT').value)).name) or not case.is_set('MESH_FILENAME','master'):
                raw=w.su2_raw_mesh
            elif source is None or not (source/expected).is_file():
                raise ValueError(f'The configured mesh {expected} differs from {path.name}. Review MESH_FILENAME.')
        restart=None
        files=prepared
        if resume and case.get('TIME_DOMAIN').value:
            if self.checkpoint_problem:
                raise ValueError(self.checkpoint_problem)
            files=transient_restart.continuation(session,Project.instance().path,raw,self.series_last,params)
        elif resume:
            if not self.last or not self.last.is_file():
                raise ValueError('No completed steady restart in this project session.')
            if case.zone_scopes() or case.get('TIME_DOMAIN').value:
                raise ValueError('For time-dependent or multizone restarts, specify exact filenames in Solver package.')
            import hashlib
            if raw is None or self.last_mesh_hash!=digest_of(raw):
                raise ValueError('Continue requires the same loaded SU2 mesh.')
            session=Session()
            session.replace(deepcopy(case,{id(case.table):case.table}))
            session.apply_fields([dict(key=k,value=v,raw=True) for k,v in (
                ('RESTART_SOL','YES'),('SOLUTION_FILENAME','su2_previous'),
                ('READ_BINARY_RESTART','YES' if self.last.suffix=='.dat' else 'NO'))])
            restart=('su2_previous'+self.last.suffix,self.last)
        if files is None:
            files=freeze(session,Project.instance().path,source,raw,restart,**params)
        before=dict(zone_last=self.zone_last,series_last=self.series_last,volume_last=self.volume_last,
                    checkpoint_problem=self.checkpoint_problem),self._review and self._unreviewed
        self._review=None
        self.recovered_console=None
        self.discovery=[]
        self.checkpoint_problem=''
        self.files=files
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
        self.folder=None
        self.limits=[]
        self._time_reports={}
        self.wall_reports={}
        self.started=datetime.now().isoformat(timespec='seconds')
        self.cancel=False
        self.code=None
        self.tail.clear()
        self.progress=Progress()
        self.optimizer={}
        from . import desktop_residuals
        desktop_residuals.clear(self.window)
        self.phase='Preparing'
        self.window.showConsole()
        console=self.window.consoleView()
        console._cancelReads()
        console._fullLog=False
        console._setTruncated(False)
        self.task=asyncio.create_task(self.execute(before))
        self.task.add_done_callback(lambda _:self.refresh())
        self.refresh()
        return self.task

    def stop(self):
        if not self.can_stop:
            return False
        said='Stop requested. Completed output files will be kept.'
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

    async def execute(self,before=None):
        reader=None
        discard=Event()
        try:
            files=self.files
            self.log(f"SU2 {files.report['mode']} · {PLATFORM} · preparing inputs")
            self.folder=await asyncio.to_thread(files.stage)
            Project.fileDB()._modifiedAfterSaved=True
            self.log(f'Run folder  {self.folder}')
            if 'continuation' in files.report:
                info=files.report['continuation']
                self.log(f"Continue at RESTART_ITER={info['restart_iter']} from {info['source']}.")
            for warning in files.report['warnings']:
                if self.cancel or warning not in files.report['boundary_check']['warnings']:
                    self.log('Warning · '+warning)
            if self.cancel:
                self.phase='Cancelled'
                self._before_launch()
                self.log('Launch cancelled before solver start.')
                return
            try:
                process=self.process=await asyncio.to_thread(launch,self.folder,True)
            except Exception as error:
                if self.cancel:
                    self.phase='Cancelled'
                    self._before_launch()
                    self.log(f'Launch cancelled before solver start. Launcher error · {error}')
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
            self.limits=record.get('limits',[])
            self._time_reports=time_reports(record)
            if self._time_reports:
                self.log('SU2 time report · '+time_summary(self._time_reports))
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
            if record.get('cancelled') or (self.cancel and self.code==130):
                self.phase='Cancelled'
            elif self.code or record.get('exit_code')!=0:
                self.phase='Interrupted' if run_discovery.interrupted(record) else 'Failed'
            else:
                self.phase='Finished'
                if '8.6.0' not in record.get('versions',[]):
                    self.log('The solver did not report a verified version.')
                if files.report.get('mesh_output'):
                    self.log('Review deformed mesh in Case Tools · '+files.report['mesh_output'])
                tables=[name for name in files.report.get('sensitivity_outputs',())
                        if (self.folder/name).is_file()]
                if tables:
                    self.log('Available sensitivity tables · '+', '.join(tables)+'. Open them in Run tables.')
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
                elif any(k in files.report for k in ('heat_step','inlet_step','flow_step','wrapper_step','motion_series')):
                    result=None
                    frames=fixed_frames(self.folder,files.report)
                    if frames:
                        self.series_last=(self.folder,files.report,frames)
                        self.log(f'Available time series · {len(frames)} frames')
                        self._announce(files.report,frames)
                        if 'checkpoint_spec' in files.report:
                            try:
                                await asyncio.to_thread(transient_restart.seal,self.folder,files.report)
                                self.log('Verified transient checkpoint. Increase TIME_ITER to continue.')
                            except (ValueError,OSError) as exc:
                                self.log(f'Transient continuation unavailable · {exc}')
                    elif volume_only(files.report):
                        self.log('Missing or changed volume series. Review VOLUME_FILENAME and OUTPUT_FILES.')
                    elif 'motion_series' in files.report:
                        self.log('No matching moving VTK, VTU or multiblock output. Review VOLUME_FILENAME and OUTPUT_FILES.')
                if files.report.get('zone_restarts') or files.report.get('zone_multiblock'):
                    result=None
                    paths=zone_results(self.folder,files.report,getattr(self.window,'su2_raw_mesh',None))
                    self.zone_last=(self.folder,files.report,paths) if paths else None
                    if getattr(paths,'frames',None):
                        self.log(f'Available multiblock results · {len(paths)} zones · {len(paths.frames)} times')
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
                    self.last_mesh_hash=files.report['sha256'].get(files.mesh)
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
            self.log(f'SU2 · {self.phase} · exit {self.code}')
        except Exception as exc:
            self.phase='Failed'
            self.log(f'SU2 job failed · {exc}')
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
            if before and (self.phase!='Finished' or (self.files.report['mode']!='direct'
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
        if (not self.active and su2_results.active(self.window)
                and len(self.window.su2_geometry[1].zones)>1):
            if getattr(self.window,'su2_frames',None):
                raise ValueError('Preserve the active time series before importing another result set.')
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
            if not su2_results.active(self.window) or digest_of(self.window.su2_raw_mesh)!=report['sha256'][report['mesh']]:
                raise ValueError('Load the matching time-series mesh first.')
            if getattr(self.window,'su2_frames',None):
                raise ValueError('Preserve the active time series before importing another.')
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
        expected=self.last_mesh_hash
        receipt={}
        if self.volume_last:
            folder,report,path=self.volume_last
            if steady_volume(folder,report)!=path:
                raise ValueError('The volume result changed. Review the run folder.')
            from .multiblock import checks
            receipt=checks(folder,report,[path])
            expected=report['sha256'][report['mesh']]
        if expected:
            if expected!=digest_of(self.window.su2_raw_mesh):
                raise ValueError('The loaded mesh differs from the solver input.')
        if getattr(self.window,'su2_frames',None):
            raise ValueError('Save the active time series before loading a separate result through File.')
        return 'single',(path,),receipt

    def _restarts(self,kind,values):
        """(folder, manifest, restart files) when the newest result set comes from restarts, else None."""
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
        return (choice.files,*values[1:]),options

    def _tell(self,choice,source):
        """Say which file is on screen, and what a compact restart leaves out."""
        lines=[run_volumes.told(choice,source[0],source[2])] if source else []
        lines.append(run_volumes.left_out(self.window)[1])
        for line in filter(None,lines):
            self.log(line+'\n')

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
        found=self.zone_last or self.series_last or self.volume_last
        folder,files=(found[0],found[2]) if found else (self.restart_folder or (self.last and self.last.parent),self.last)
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

    def load_result(self):
        """Load the newest result set on the calling thread."""
        kind,values,options=self._latest()
        source=self._restarts(kind,values)
        choice=None
        if source:
            choice=self._chosen(source[2]) or run_volumes.choose(self.window,*source)
            self.choice=source[2],choice
            values,options=self._apply(choice,source,values,options)
        out=self._load(kind,values,options)
        self._tell(choice,source)
        return out

    def _load(self,kind,values,options):
        from . import desktop_series,desktop_zone_results,multiblock
        if kind=='single':
            multiblock.verify(*values,options)
            return su2_results.load_snapshot(self.window,*values)
        load=dict(timeline=desktop_zone_results.load_timeline,zones=desktop_zone_results.load,
                  series=desktop_series.load_series)[kind]
        return load(self.window,*values,**options)

    async def import_result(self):
        """load_result with the files read in a worker. Cancel returns None and changes nothing."""
        from . import import_worker
        from core.source_store import Cancelled
        kind,values,options=self._latest()
        source=self._restarts(kind,values)
        choice=None
        if source:
            choice=self._chosen(source[2])
            if choice is None:
                try:
                    choice=await import_worker.run(self.window,'SU2 solution','Comparing the volume with the restart…',
                                                   lambda host,cancelled,say:run_volumes.choose(host,*source,cancelled,say))
                except Cancelled:
                    return import_worker.cancelled(self.window,run_volumes.label(source[2]))
            self.choice=source[2],choice
            values,options=self._apply(choice,source,values,options)
        out=await self._import(kind,values,options)
        if out is not None:
            self._tell(choice,source)
        return out

    async def _import(self,kind,values,options):
        from . import desktop_series,desktop_zone_results,import_worker,multiblock
        from core.source_store import Cancelled
        if kind=='single':
            if options:
                try:
                    await import_worker.run(self.window,'SU2 solution',f'Checking {values[0].name}…',
                                            lambda *_:multiblock.verify(*values,options))
                except Cancelled:
                    return import_worker.cancelled(self.window,values[0].name)
            return await su2_results.load(self.window,*values)
        load=dict(timeline=desktop_zone_results.import_timeline,zones=desktop_zone_results.import_zones,
                  series=desktop_series.import_series)[kind]
        return await load(self.window,*values,**options)

def invoke(owner,**params):
    try:
        return app.window.su2_job.start(**params)
    except Exception as exc:
        QMessageBox.warning(owner,'SU2 run',plain_text(exc))

def start(page,*_):
    invoke(page,mode='direct')

def solver_only(page,*_):
    path,_=QFileDialog.getOpenFileName(page,'Run saved SU2 configuration','','SU2 (*.cfg)')
    if path:
        try:
            session=Session()
            session.open(path)
            invoke(page,session=session,mode='direct')
        except Exception as exc:
            QMessageBox.warning(page,'SU2 run',plain_text(exc))

def install(cls):
    from . import desktop_console, desktop_residuals
    desktop_console.install()
    desktop_residuals.install()
    init=cls.__init__
    def setup(window):
        window.su2_job=Job(window)
        init(window)
        async def load():
            try:
                await window.su2_job.import_result()
            except Exception as exc:
                text=str(exc)
                # After this task has ended, so the message box can run its own event loop.
                QTimer.singleShot(0,lambda:QMessageBox.warning(window,'SU2 result',plain_text(text)))
        window._ui.menuFile.addAction('Load latest SU2 run result',lambda:asyncio.create_task(load()))
        window._ui.menuCaseTools.addAction('Check SU2 case',lambda:invoke(window,mode='check'))
        async def review():
            try:
                from .desktop_replace import browse
                await browse(window)
            except Exception as exc:
                QMessageBox.warning(window,'SU2 deformation',plain_text(exc))
        window._ui.menuCaseTools.addAction('Review deformed mesh…',lambda:asyncio.create_task(review()))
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
        return reset(window,*args,**kwargs)
    cls._resetForReload=reload
    close=cls._asyncCloseSteps
    def reading(window):
        """True after a message: the window still reads a project, for example after Save As."""
        host=getattr(window,'_windowCommandHost',None)
        if host is None or not host.loading():
            return False
        QMessageBox.information(window,'SU2','SU2Flow is still reading the project. Try again when it is shown.')
        return True
    async def closing(window,*args,**kwargs):
        if reading(window):
            window._closeState=CloseState.NONE
            return False
        if (window.su2_job.active and not window.su2_job.left_run) or getattr(window,'su2_transform_busy',False):
            window._closeState=CloseState.NONE
            message=('Stop the active SU2 job before closing the project.' if window.su2_job.can_stop
                     else 'SU2 is still ending and writing its files. Wait until it has ended, or choose Force Stop.'
                     if window.su2_job.phase=='Stopping'
                     else 'Wait for the active operation to finish before closing the project.')
            QMessageBox.information(window,'SU2',plain_text(message))
            return False
        return await close(window,*args,**kwargs)
    cls._asyncCloseSteps=closing
    save=cls._saveProjectAs
    async def save_as(window,*args,**kwargs):
        if reading(window):
            return False
        job=window.su2_job
        if job.active or getattr(window,'su2_transform_busy',False):
            QMessageBox.information(window,'SU2','Wait for the job to finish before moving its run folder.')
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
            QMessageBox.information(window,'SU2','Wait for the job to finish before saving a copy.')
            return False
        done=await write(window,path,progress)
        if done and window.su2_job is job and not job.active:
            desktop_residuals.clear(window)
            job._reset()
            job.discover()
        return done
    cls._writeProjectAs=write_as
    page=ProcessInformationPage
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
            title=next(title for key,title in [('inlet_step','Inlet results'),('heat_step','Thermal results'),
                                               ('flow_step','Flow results'),('wrapper_step','Formula results'),('motion_series','Moving volumes')] if key in job.series_last[1])
            rows[-2]=(title,f'{len(frames)} frames',f'{frames[0][0]} to {frames[-1][0]} s')
        if job.zone_last:
            paths=job.zone_last[2]
            rows[-2]=('Moving volumes' if 'zone_volumes' in job.zone_last[1] else 'Restart',f'{len(paths)} zone files',' · '.join(f'{k} {p.name}' for k,p in paths.items()))
            if hasattr(paths,'digests'):
                frames=paths.frames
                summary=f'{len(frames)} times · {frames[0][0]} to {frames[-1][0]} s' if frames else 'Steady'
                rows[-2]=('Moving multiblock' if paths.moving else 'Multiblock',f'{len(paths)} zones',summary)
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
        if not job:
            return update(self,value)
        update(self,SolverStatus.RUNNING if job.active else value)
        self._ui.status.setText(job.phase)
        if self._runningMode!=RunningMode.BATCH_RUNNING_MODE:
            enabled=job.can_stop
            self._ui.cancelCalculation.setEnabled(enabled)
            self._ui.saveAndStopCalculation.setEnabled(enabled)
        self._ui.saveAndStopCalculation.setText('Save and Stop\n(keep completed checkpoints)')
        self._ui.id.setText(str(job.process.pid) if job.process else '-')
        self._ui.createTime.setText(job.started or '-')
        if not job.active and self._runningMode!=RunningMode.BATCH_RUNNING_MODE:
            for button in (self._ui.generateAndRun,self._ui.runSolverOnly):
                button.setEnabled(True)
                button.setToolTip('Use SU2 8.6.0 in an isolated project run folder.')
            checkpoint,problem=transient_restart.checkpoint_hint(job.series_last)
            document=getattr(job.window,'su2_document',None)
            transient=bool(document and document.session.case.get('TIME_DOMAIN').value)
            if job.last and not transient:
                problem=''
            if transient and job.series_last and 'motion_series' in job.series_last[1]:
                problem='Moving volumes are for Results. Continue requires a verified fixed-mesh checkpoint.'
            if job.volume_last or (job.series_last and volume_only(job.series_last[1])):
                problem='Visualization files contain Results. Continue requires a solver restart.'
            self._ui.continueFromLatest.setEnabled(bool(checkpoint if transient else job.last) and not problem)
            if transient:
                text=job.checkpoint_problem or problem or (
                    f"Increase TIME_ITER above {checkpoint['steps']} to continue the verified flow run."
                    if checkpoint else 'No verified checkpoint of a time-dependent run is available.')
            else:
                text=problem or ('Continue from the last steady SU2 restart in this session.' if job.last
                                 else 'No completed steady restart in this session.')
            self._ui.continueFromLatest.setToolTip(text)
    page._updateStatus=status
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
                job.log('Only existing SU2 checkpoints are kept. Save the project before closing.')
                from .desktop_force_stop import watch
                watch(self,app.window)
        except Exception as exc:
            QMessageBox.warning(self,'SU2 stop',plain_text(exc))
    def save_stop(self,*_):
        job=app.window.su2_job
        running=getattr(self,'su2_save_stop',None)
        if job.can_stop and (running is None or running.done()):
            self.su2_save_stop=asyncio.ensure_future(save_then_stop(self,job))
    page._saveAndStopCalculationClicked=save_stop
