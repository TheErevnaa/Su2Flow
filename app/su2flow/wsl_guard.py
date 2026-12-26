"""Keep other code away from WSL.

SU2Flow runs SU2 through local_runtime alone, so every other
wsl.exe call is refused before a process exists. asyncio subprocesses on
Windows construct subprocess.Popen as well, so one gate covers both.
"""
from functools import wraps
import ntpath
import os
import subprocess
import sys

from .local_runtime import in_su2_wsl

REASON=('SU2Flow runs the solver in its own WSL environment only. '
        'This other WSL call was not started.')
# These answer from the registry and start no distribution.
_LISTING={'-l','--list','--status','--version','-v','--verbose','-q','--quiet','--running','--all','--online','-o'}


class OtherCallRefused(FileNotFoundError):
    """A subclass of FileNotFoundError: base code already handles a missing wsl.exe."""


def _words(args):
    if isinstance(args,(str,bytes,os.PathLike)):
        text=os.fsdecode(args)
        # A command line. Paths with spaces are quoted; the program name is enough here.
        return [part for part in text.replace('"',' ').split() if part]
    try:
        return [os.fsdecode(part) for part in args]
    except TypeError:
        return []


def _is_wsl(word):
    return ntpath.basename(word).lower() in ('wsl','wsl.exe','wslhost.exe')


def refused(args,executable=None):
    """True when a call would reach WSL from outside SU2Flow's own runtime."""
    if in_su2_wsl():
        return False
    words=_words(args)
    if executable is not None and _is_wsl(os.fsdecode(executable)):
        return not (len(words)>1 and all(word.lower() in _LISTING for word in words[1:]))
    # cmd /c, powershell and terminals can carry wsl.exe as a later word.
    shells={'cmd','cmd.exe','powershell','powershell.exe','pwsh','pwsh.exe','wt','wt.exe','start','conhost.exe'}
    for index,word in enumerate(words):
        if _is_wsl(word) and (index==0 or any(ntpath.basename(w).lower() in shells for w in words[:index])):
            rest=words[index+1:]
            return not (rest and all(item.lower() in _LISTING for item in rest))
    return False


def _install_gate():
    original=subprocess.Popen.__init__
    if getattr(original,'_su2flow_gate',False):
        return

    @wraps(original)
    def start(self,args,*rest,**kwargs):
        executable=kwargs.get('executable') or (rest[1] if len(rest)>1 else None)
        if refused(args,executable):
            # Popen.__del__ reads these when construction stops early.
            self.returncode=None
            self._child_created=False
            raise OtherCallRefused(REASON)
        return original(self,args,*rest,**kwargs)

    start._su2flow_gate=True
    subprocess.Popen.__init__=start


def install():
    """Call before the main window is built. Safe to call again."""
    if sys.platform=='win32':
        _install_gate()
