"""Read-only discovery of local run attempts and their recorded transient checkpoint."""
import json

from .job_files import digest
from .run_status import successful_status, time_reports
from .transient_restart import _inside, checkpoint_files, stopped_after


def interrupted(record):
    """True for a run that ended without its own final record, for example because WSL stopped."""
    from .run_fate import CODE
    note=record.get('diagnostic')
    return isinstance(note,dict) and note.get('code')==CODE


def saved_on_stop(folder):
    """True when SU2 wrote its files for the iteration in which it was stopped, and then ended by itself.

    A steady run answers a stop with a line, ends its iteration, lists the files it writes and ends with
    'Exit Success' (COutput.cpp 55 and 1041). SU2Flow reads this from the end of console.log."""
    from .run_status import ordinary_run_file
    log=ordinary_run_file(folder/'console.log')
    if log is None:
        return False
    try:
        with (folder/'console.log').open('rb') as stream:
            stream.seek(max(0,log.st_size-256*1024))
            text=stream.read().decode('utf8','replace')
    except OSError:
        return False
    asked=text.rfind('received, saving files and exiting.')
    files=text.rfind('File Writing Summary')
    return 0<=asked<files<text.rfind('Exit Success (SU2_CFD')


def attempts(base):
    """Ignore links and untrusted file types. Save As preserves individual file mtimes."""
    dates=[]
    for folder in base.iterdir():
        try:
            if not folder.is_dir() or folder.is_symlink() or folder.resolve()!=folder:
                continue
            for name in ('run-status.json','manifest.json','case.cfg'):
                path=folder/name
                if path.is_file() and not path.is_symlink():
                    dates.append((path.stat().st_mtime_ns,folder))
                    break
        except OSError:
            continue
    for _,folder in sorted(dates,reverse=True):
        info=dict(folder=folder.name,state='Incomplete')
        try:
            if not (folder/'run-status.json').is_file():
                yield folder,info,None
                continue
            run=json.loads(_inside(folder,'run-status.json').read_text(encoding='utf8'))
            if not isinstance(run,dict):
                raise ValueError('Invalid run status.')
            completed = successful_status(folder,run)
            if 'cancelled' in run and type(run['cancelled']) is not bool:
                info['state']='Unreadable'
            elif run.get('cancelled') or run.get('exit_code')==130 or (
                    not completed and (folder/'cancel.request').exists()):
                info['state']='Cancelled'
                kept=stopped_after(folder)      # a run in time keeps the steps that it had written
                report=None
                if run.get('versions')==['8.6.0']:
                    from .zone_restart import stopped_whole
                    report=json.loads(_inside(folder,'manifest.json').read_text(encoding='utf8'))
                    kept=kept or stopped_whole(folder,report)
                    report=report if kept or saved_on_stop(folder) else None
                if (isinstance(report,dict) and report.get('mode')=='direct'
                        and (kept is not None or not report.get('time_domain'))):
                    info['saved']=True      # its result counts like that of a finished run
                    yield folder,info,report
                    continue
            elif type(run.get('exit_code')) is not int:
                info['state']='Unreadable'
            elif run['exit_code']!=0:
                info['state']='Interrupted' if interrupted(run) else 'Failed'
            elif run.get('versions')!=['8.6.0']:
                info['state']='Unverified'
            else:
                report=json.loads(_inside(folder,'manifest.json').read_text(encoding='utf8'))
                if not isinstance(report,dict):
                    raise ValueError('Invalid run manifest.')
                if report.get('mode')!='direct':
                    continue
                info['state']='Finished'
                if reports:=time_reports(run):
                    info['time_reports']=reports
                yield folder,info,report
                continue
        except (ValueError,OSError):
            info['state']='Unreadable'
        yield folder,info,None


def matching_console(folder, raw, expected):
    """Validate only the diagnostic association. Never authorize a restart."""
    from .job_files import is_mesh_of, matching_zones
    try:
        from .run_status import ordinary_run_file
        log = ordinary_run_file(folder/'console.log')
        if not log or not log.st_size:
            return False
        manifest = _inside(folder, 'manifest.json')
        # Keep discovery bounded on a project with a corrupt manifest.
        info = ordinary_run_file(manifest)
        if not info or info.st_size > 8 * 1024 * 1024:
            return False
        report = json.loads(manifest.read_text(encoding='utf8'))
        if report.get('version') != '8.6.0' or report.get('mode') != 'direct':
            return False
        if report.get('boundary_check', {}).get('zones'):
            return matching_zones(report, raw)
        return is_mesh_of(report, expected)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return False


def verify_files(checks):
    for path,sha in checks.items():
        if digest(path)!=sha:
            raise ValueError(f'Changed file {path.name}. Review the run before continuing.')

