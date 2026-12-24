"""What became of a run whose launcher ended without a final record.

WSL can stop while SU2 runs: wsl --terminate, wsl --shutdown, an update or a crash. No process is left then to
write run-status.json. The record says so only when it is certain that no process of the run is left.
"""
import json
import os
from pathlib import Path
import sys
import tempfile

CODE = 'interrupted'            # the diagnostic code in run-status.json


def look(folder):
    """Worker thread. 'stopped': WSL is down. 'gone': no process of the run is left. 'alive': one is. '': no answer."""
    from . import run_control
    from .left_run import base_command
    from .local_runtime import distribution_running
    if sys.platform == 'win32':
        running = distribution_running()
        if running is not True:
            return 'stopped' if running is False else ''
    try:
        answer = run_control.ask_helper([*run_control.kill_command(base_command(folder)), 'inside'], folder, 10)
    except (OSError, ValueError):
        return ''
    count = answer.get('inside')
    return '' if type(count) is not int else 'alive' if count else 'gone'


def describe(code, fate, started):
    """(diagnostic code, message)."""
    if fate == 'stopped':
        return CODE, ('WSL stopped while this run was going on. The run was interrupted. Output files written before are '
                      'kept and can be incomplete. Start the run again. SU2Flow starts WSL by itself.')
    if fate == 'gone' and started:
        return CODE, ('The run was interrupted. It wrote no final record and none of its processes is left. Output files '
                      'written before are kept and can be incomplete. Start the run again.')
    if fate == 'gone':
        return 'no_report', (f'The run script ended with code {code} before SU2 started. No process of this run is left. '
                             'Read the lines above, then start again.')
    return 'launcher_exit', (f'SU2 launcher exited with code {code} without a runner report. '
                             'Solver state is unknown. Check for an active solver before retrying.')


def record(job, folder, code, fate, cancelled):
    """Write the final record that the run itself could not write. Returns its code, or '' if there is none."""
    log = folder/'console.log'
    if fate == 'alive':
        job.log(f'SU2 launcher exited with code {code}, but processes of this run are still active. '
                'Open the project again to follow or stop the run.')
        return ''
    kind, message = describe(code, fate, log.is_file())
    data = dict(exit_code=code, cancelled=cancelled, versions=[], limits=[], diagnostic=dict(code=kind, message=message))
    try:
        if folder.resolve() != folder.absolute():
            raise OSError('Redirected run folder.')
        # Publish a complete record only if the runner has not won the race.
        stream = tempfile.NamedTemporaryFile('w', dir=folder, delete=False, encoding='utf8')
        temporary = Path(stream.name)
        try:
            with stream:
                json.dump(data, stream, indent=2)
            try:
                os.link(temporary, folder/'run-status.json')
            except FileExistsError:
                return ''
        finally:
            temporary.unlink(missing_ok=True)
        # A partial solver log is primary evidence. Never append to or replace it.
        try:
            with log.open('x', encoding='utf8') as text:
                for line in job.tail:
                    print(line[:1024], file=text)
                print(message, file=text)
        except FileExistsError:
            pass
    except OSError as exc:
        job.log(f'Could not save launcher evidence · {exc}')
    job.log(message)
    return kind
