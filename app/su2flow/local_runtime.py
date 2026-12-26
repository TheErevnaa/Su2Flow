"""Local execution. A Windows client always names its WSL distribution.

Only this module (and the title bar meter during a run) may start wsl.exe.
Those calls run inside ``su2_wsl()``; wsl_guard refuses every other one.
There is no keep-alive: the run's own wsl.exe keeps the distribution up.
"""
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryFile
import threading

START_TIMEOUTS=(30,60)
_context=threading.local()


@contextmanager
def su2_wsl():
    """Mark WSL calls made on this thread as SU2Flow's own."""
    _context.depth=getattr(_context,'depth',0)+1
    try:
        yield
    finally:
        _context.depth-=1


def in_su2_wsl():
    return getattr(_context,'depth',0)>0


def stored():
    """The distribution and program folder saved under Settings > Solver Environment."""
    settings=sys.modules.get('su2flow_ui.coredb.app_settings')      # a worker has no window and no settings
    return settings.AppSettings.getSolverEnvironment() if settings else {}


def usual():
    """What applies where nothing is saved: the environment variables, then the defaults."""
    return dict(distribution=os.environ.get('SU2FLOW_WSL_DISTRO') or 'Ubuntu-22.04',
                bin_dir=os.environ.get('SU2FLOW_WSL_RUN' if sys.platform=='win32' else 'SU2_RUN') or None)


def distribution():
    """The WSL distribution that runs SU2."""
    return stored().get('distribution') or usual()['distribution']


def program_folder():
    """The chosen SU2 program folder, or None to search for SU2. On Linux the runner reads SU2_RUN itself."""
    return stored().get('bin_dir') or usual()['bin_dir']


def hidden():
    """Popen arguments that keep a console window from flashing on Windows."""
    flag=getattr(subprocess,'CREATE_NO_WINDOW',0) if sys.platform=='win32' else 0
    return dict(creationflags=flag) if flag else {}


def _message(data):
    # wsl.exe writes its own messages in UTF-16, programs inside write UTF-8.
    text=data.decode('utf-16-le' if b'\0' in data[:8] else 'utf8','replace')
    return ' '.join(text.replace('\0','').replace('\ufeff','').split())[:400]


def distribution_running(distro=None):
    """True, False, or None without an answer. This listing starts no distribution."""
    distro=distro or distribution()
    with TemporaryFile() as output:
        try:
            with su2_wsl():
                code=subprocess.run(['wsl.exe','--list','--running','--quiet'],stdin=subprocess.DEVNULL,stdout=output,
                                    stderr=subprocess.DEVNULL,timeout=10,**hidden()).returncode
        except (OSError,subprocess.TimeoutExpired):
            return None
        output.seek(0)
        data=output.read()
    text=data.decode('utf-16-le' if b'\0' in data[:8] else 'utf8','replace')
    if distro in [line.strip('\ufeff\r\0 ') for line in text.split('\n')]:
        return True
    # With no running distribution wsl.exe prints a sentence and can return a code other than 0.
    return False if code==0 or text.strip() else None


def _end(process):
    """End a hung check that this module started, with its children."""
    try:
        import psutil
        for child in psutil.Process(process.pid).children(recursive=True):
            try:
                child.kill()
            except psutil.Error:
                pass
    except Exception:
        pass
    try:
        process.kill()
        process.wait(timeout=5)
    except (OSError,subprocess.TimeoutExpired):
        pass


def ensure_started(distro=None,timeouts=START_TIMEOUTS):
    """Start the SU2 distribution if it is stopped. A no-op on Linux."""
    if sys.platform!='win32':
        return
    distro=distro or distribution()
    argv=['wsl.exe','--distribution',distro,'--exec','true']
    for timeout in timeouts:
        with TemporaryFile() as output:
            try:
                with su2_wsl():
                    process=subprocess.Popen(argv,stdin=subprocess.DEVNULL,stdout=output,
                                             stderr=subprocess.STDOUT,**hidden())
            except OSError as exc:
                raise ValueError('WSL could not be started on this computer. The solver was not launched. '+str(exc)) from exc
            try:
                code=process.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                _end(process)
                continue
            if code==0:
                return
            output.seek(0)
            detail=_message(output.read())
            raise ValueError(f'The WSL distribution {distro} could not be started. The solver was not launched. '
                             +(detail or f'WSL returned code {code}.'))
    raise ValueError(f'The WSL distribution {distro} did not answer within {sum(timeouts)} seconds. '
                     'The check was ended and the solver was not launched. Check that WSL works, then run again.')


def _translate_wsl_path(folder, distro):
    # A WSL relay can inherit a PIPE and prevent communicate() from returning
    # after a timeout. Capture only the short path in a private file instead.
    argv = ['wsl.exe', '--distribution', distro, '--exec', 'wslpath', '-a', str(folder)]
    with TemporaryFile() as output:
        try:
            with su2_wsl():
                subprocess.run(argv, stdout=output, stdin=subprocess.DEVNULL, check=True, timeout=30, **hidden())
        except subprocess.TimeoutExpired as exc:
            raise ValueError(
                f'WSL path conversion timed out after 30 seconds in {distro}. '
                'The solver was not launched. Check the distribution and network share, '
                'or move the case to a Windows drive and retry.'
            ) from exc
        output.seek(0)
        linux = output.read().decode('utf8').strip()
    if not linux.startswith('/') or '\n' in linux or '\r' in linux:
        raise ValueError('The case folder is unavailable in the selected WSL distribution.')
    return linux

def command(folder,run=False,distro=None,bin_dir=None):
    folder=Path(folder).resolve(strict=True)
    if not (folder/'run_su2.py').is_file():
        raise ValueError('Choose an extracted SU2Flow solver package.')
    args=['python3','-u','run_su2.py']+(['--run'] if run else [])
    if sys.platform=='win32':
        distro=distro or distribution()
        # WSL --cd accepts absolute Windows drive paths directly.
        if len(folder.drive)==2 and folder.drive[1]==':':
            linux=str(folder)
        else:
            linux=_translate_wsl_path(folder,distro)
        bin_dir=bin_dir or program_folder()
        env=['env','SU2_RUN='+bin_dir] if bin_dir else []
        return ['wsl.exe','--distribution',distro,'--cd',linux,'--exec',*env,*args]
    if sys.platform!='linux':
        raise ValueError('Use Windows with WSL or native Linux.')
    bin_dir=bin_dir or stored().get('bin_dir')
    return (['env','SU2_RUN='+bin_dir] if bin_dir else [])+args

def launch(folder,run=False,**kwargs):
    argv=command(folder,run,**kwargs)
    # A network folder was already translated inside the distribution, which started it.
    if sys.platform=='win32' and len(argv[4])>1 and argv[4][1]==':':
        ensure_started(argv[2])
    with su2_wsl():
        # On Linux a closed terminal or Ctrl+C must not end a run together with the window.
        return subprocess.Popen(argv,cwd=folder,start_new_session=sys.platform!='win32',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                text=True,encoding='utf8',errors='replace',**hidden())
