"""End the solver process group of one SU2Flow run. Standard library only, Linux only.

run_control sends this file to a fresh ``python3 -I -`` whose working directory is
the run folder. It signals one session: the group of the leader that this folder's
run_su2.py started, then MPI ranks of the same session that are still alive. The
runner, WSL and every other process are left alone.

With arguments it serves a run that an earlier window started (left_run.py):
``find`` lists the live runs below the working directory, which is then SU2Runs, and signals nothing.
``inside`` counts the processes of this user that work in the run folder or below it.
``PID START BOOT`` ends or, with a trailing ``look``, only looks for exactly that solver of this folder.
"""
import json
import os
import signal
import sys
import time


def process(pid):
    """(state, parent, group, session, start time) from /proc/<pid>/stat, or None."""
    try:
        with open(f'/proc/{pid}/stat', encoding='utf8', errors='replace') as stream:
            fields = stream.read().rpartition(')')[2].split()
        return fields[0], int(fields[1]), int(fields[2]), int(fields[3]), int(fields[19])
    except (OSError, IndexError, ValueError):
        return None


def processes():
    rows = {}
    for name in os.listdir('/proc'):
        if name.isdigit():
            info = process(int(name))
            if info:
                rows[int(name)] = info
    return rows


def is_runner(pid, folder):
    try:
        with open(f'/proc/{pid}/cmdline', 'rb') as stream:
            argv = stream.read().split(b'\0')
        return (os.stat(f'/proc/{pid}').st_uid == os.getuid() and b'--run' in argv
                and any(item.rsplit(b'/', 1)[-1] == b'run_su2.py' for item in argv)
                # Stop makes a deleted run folder again. The runner is still in the old one.
                and (os.path.samefile(f'/proc/{pid}/cwd', folder)
                     or os.readlink(f'/proc/{pid}/cwd') == os.path.realpath(folder)+' (deleted)'))
    except OSError:
        return False


def leaders(rows, folder):
    """Session leaders whose parent is this folder's runner. An unreaped leader keeps its number."""
    runners = {pid for pid in rows if is_runner(pid, folder)}
    return [pid for pid, (_, parent, group, session, _) in rows.items()
            if parent in runners and pid == group == session]


def _arguments(pid):
    with open(f'/proc/{pid}/cmdline', 'rb') as stream:
        return [item.decode('utf8', 'replace') for item in stream.read().split(b'\0') if item]


def boot():
    with open('/proc/sys/kernel/random/boot_id', encoding='utf8') as stream:
        return stream.read().strip()


def _clock():
    with open('/proc/stat', encoding='utf8') as stream:
        return next(int(line.split()[1]) for line in stream if line.startswith('btime '))


def left_alone(rows, folder):
    """Session leaders of this folder whose runner is gone. The command must be the recorded one."""
    try:
        with open(os.path.join(folder, 'manifest.json'), encoding='utf8') as stream:
            wanted = json.load(stream)['argv']
        wanted = [str(item) for item in wanted]
    except (OSError, ValueError, TypeError, KeyError):
        return []
    if wanted and wanted[0] in ('mpirun', 'mpiexec', 'python3'):
        wanted = wanted[1:]             # run_su2.py writes the full path of these
    if not wanted:
        return []

    def here(pid):
        try:
            return os.stat(f'/proc/{pid}').st_uid == os.getuid() and os.path.samefile(f'/proc/{pid}/cwd', folder)
        except OSError:
            return False
    found = []
    for pid, (state, parent, group, session, _) in rows.items():
        if not pid == group == session or state in 'ZX' or not here(pid) or here(parent):
            continue
        try:
            names = {item.rsplit('/', 1)[-1] for item in _arguments(pid)}
        except OSError:
            continue
        if {item.rsplit('/', 1)[-1] for item in wanted} <= names:
            found.append(pid)
    return found


def solvers(rows, folder):
    """(solver, whether its runner lives) of one run folder."""
    # After Stop the driver of an optimization has ended, and its SU2 still writes.
    live = {session for state, _, _, session, _ in rows.values() if state not in 'ZX'}
    return ([(pid, True) for pid in leaders(rows, folder) if pid in live]
            or [(pid, False) for pid in left_alone(rows, folder)])


def find():
    """Every run folder directly below the working directory with one live solver."""
    base, rows, folders, out = os.getcwd(), processes(), set(), []
    for pid in rows:
        try:
            where = os.readlink(f'/proc/{pid}/cwd')
            if os.stat(f'/proc/{pid}').st_uid == os.getuid() and os.path.samefile(os.path.dirname(where), base):
                folders.add(where)
        except OSError:
            continue
    for folder in sorted(folders):
        found = solvers(rows, folder)
        if len(found) == 1:
            (pid, runner), = found
            start = rows[pid][4]
            out.append(dict(run=os.path.basename(folder), pid=pid, start=start, boot=boot(), runner=runner,
                            started=_clock()+start/os.sysconf('SC_CLK_TCK')))
        elif found:
            out.append(dict(run=os.path.basename(folder), pid=0, reason='ambiguous'))
    return dict(runs=out)


def inside(folder=None):
    """Processes that work in this folder or below. The helper and the processes that started it do not count."""
    folder, rows, count = os.path.realpath(folder or os.getcwd()), processes(), 0
    own, pid = set(), os.getpid()
    while pid in rows and pid not in own:
        own.add(pid)
        pid = rows[pid][1]
    for pid, row in rows.items():
        try:
            where = os.readlink(f'/proc/{pid}/cwd')
            count += (pid not in own and row[0] not in 'ZX' and os.stat(f'/proc/{pid}').st_uid == os.getuid()
                      and (where == folder or where.startswith(folder+'/')))
        except OSError:
            continue
    return dict(inside=count)


def same(rows, folder, pid, start, started_boot):
    """This solver, by number, start time, boot of the system and run folder."""
    return (started_boot == boot() and pid in rows and rows[pid][4] == start
            and [p for p, _ in solvers(rows, folder)] == [pid])


def main(wanted=None):
    folder = os.getcwd()
    rows = processes()
    found = leaders(rows, folder)
    if wanted is not None:
        if not same(rows, folder, *wanted):
            return dict(killed=False, reason='another')
        found = [wanted[0]]
    if len(found) != 1:
        return dict(killed=False, reason='no_solver' if not found else 'ambiguous')
    leader = found[0]
    session = {pid: row[4] for pid, row in rows.items() if row[3] == leader and pid != leader}
    now = process(leader)
    if now is None or now[1:] != rows[leader][1:]:
        return dict(killed=False, reason='no_solver')
    try:
        os.killpg(leader, signal.SIGKILL)
    except ProcessLookupError:
        return dict(killed=False, reason='no_solver')
    except PermissionError:
        return dict(killed=False, reason='not_permitted')
    left = []
    for turn in range(30):
        time.sleep(.1)
        left = [pid for pid, started in session.items()
                if (info := process(pid)) and info[3] == leader and info[4] == started and info[0] not in 'ZX']
        if not left:
            break
        if turn == 9:           # MPI puts ranks in groups of their own. A hung rank outlives its mpirun.
            for pid in left:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
    return dict(killed=True, reason='', remaining=len(left))


if __name__ == '__main__':
    if sys.platform != 'linux':
        sys.exit('Linux only')
    if sys.argv[1:] == ['find']:
        print(json.dumps(find()))
    elif sys.argv[1:] == ['inside']:
        print(json.dumps(inside()))
    elif len(sys.argv) >= 4:
        which = int(sys.argv[1]), int(sys.argv[2]), sys.argv[3]
        print(json.dumps(dict(alive=same(processes(), os.getcwd(), *which)) if sys.argv[4:] == ['look'] else main(which)))
    else:
        print(json.dumps(main()))
