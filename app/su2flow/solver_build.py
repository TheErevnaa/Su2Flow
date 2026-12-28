"""What the chosen SU2 was built with: MLPCpp, which reads fluid data from neural networks, and MPI.

CDataDrivenFluid.cpp 53 and CFluidFlamelet.cpp 96 stop with a sentence that stands only in a program without MLPCpp."""
import asyncio
import subprocess
import sys
import time
from tempfile import TemporaryFile

TEXT = ('This SU2 was built without MLPCpp, so it cannot read the neural networks of this case. '
        'Choose another SU2 program folder under Settings, Solver environment.')
KNOWN = {}      # (distribution, program folder): True, False or None


def needed(case, scopes=None):
    return any(case.get('FLUID_MODEL', scope).value in ('DATADRIVEN_FLUID', 'FLUID_FLAMELET')
               and case.get('INTERPOLATION_METHOD', scope).value == 'MLP'
               for scope in scopes or case.zone_scopes() or ('master',))


def _key(env):
    return env['distribution'], env['bin_dir']


def learn(env, mlpcpp):
    KNOWN[_key(env)] = mlpcpp
    ONE_RANK_ONLY.pop(_key(env), None)     # the check was asked for: the MPI answer is read again too


ONE_RANK = 'This SU2 build runs on one rank only. Choose 1, or choose a build with MPI.'
ONE_RANK_ONLY = {}      # (distribution, program folder): True or False, kept for the session
_NO_ANSWER = {}         # (distribution, program folder): when SU2 last gave no answer
# The folder of run_su2.solver_directory for more than one rank, and the test of run_su2.serial_build.
MPI_PROBE = '''d="$1"; [ -n "$d" ] || d="$SU2_RUN"
if [ -z "$d" ]; then p=$(command -v SU2_CFD) && d=$(dirname "$(readlink -f "$p")"); fi
if [ -z "$d" ]; then
  [ -x "$HOME/su2_v8.6.0/install-mpi/bin/SU2_CFD" ] && { echo "MPI-BUILD yes"; exit 0; }
  d="$HOME/su2_v8.6.0/install/bin"
fi
k=$(basename "$(dirname "$d")"); case "$k" in install-*) k="${k#install}";; *) k="";; esac
r=$(sed -n 's/^[[:space:]]*with-mpi[[:space:]]*=[[:space:]]*//p' "$d/../../src/build$k/meson-private/cmd_line.txt" 2>/dev/null | head -n 1 | tr -cd 'A-Za-z' | tr 'A-Z' 'a-z')
case "$r" in
enabled) echo "MPI-BUILD yes";;
disabled) echo "MPI-BUILD no";;
*) if [ -f "$d/SU2_CFD" ]; then
     if grep -q -a MPI_Init "$d/SU2_CFD"; then echo "MPI-BUILD yes"
     elif [ "$(head -c 4 "$d/SU2_CFD" | tail -c 3)" = ELF ]; then echo "MPI-BUILD no"; fi
   fi;;
esac
exit 0'''


def _ask_mpi(env, timeout=30, script=MPI_PROBE):
    """The lines of MPI_PROBE. OSError or TimeoutExpired when SU2 cannot be asked."""
    from .local_runtime import _end, hidden, su2_wsl
    argv = ['sh', '-c', script, 'sh', *([env['bin_dir']] if env['bin_dir'] else [])]
    if env['backend'] == 'wsl':
        argv = ['wsl.exe', '--distribution', env['distribution'], '--exec', *argv]
    elif sys.platform == 'win32':
        raise OSError('No WSL distribution.')
    with TemporaryFile() as output:
        with su2_wsl():
            process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=output, stderr=subprocess.DEVNULL,
                                       **hidden())
        try:
            process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            _end(process)
            raise
        output.seek(0)
        return output.read(4096).decode('utf8', 'replace').splitlines()


# What several processes need besides an SU2 with MPI. Open MPI gives one slot per processor core, not per thread.
SLOT_PROBE = '''echo "CORES $(nproc 2>/dev/null)"
echo "PHYSICAL $(lscpu -p=Core,Socket 2>/dev/null | grep -v '^#' | sort -u | wc -l)"
command -v mpirun >/dev/null || command -v mpiexec >/dev/null || echo "LAUNCHER no"
mpirun --version 2>/dev/null | head -n 1 | sed 's/^/MPIRUN /'
'''
NO_MPI = ('This SU2 has no MPI, so it runs on one process only. Build SU2 with MPI in ~/su2_v8.6.0/install-mpi, '
          'as INSTALL.md describes, or choose a folder with such a build under Settings, Solver environment.')


def preflight(count):
    """What Parallel > Environment checks before it stores ``count``: (why it cannot run or '', what was found)."""
    from .original_commands import _environment
    if count < 2:
        return '', ''
    env = _environment()
    place = f"WSL {env['distribution']}" if env['backend'] == 'wsl' else 'This computer'
    try:
        lines = _ask_mpi(env, script=SLOT_PROBE + MPI_PROBE)
    except (OSError, subprocess.TimeoutExpired):
        lines = []

    def number(name):
        return next((int(line.split()[1]) for line in lines if line.startswith(name + ' ') and line[len(name):].strip().isdigit()), 0)
    if 'MPI-BUILD no' in lines:
        return NO_MPI, ''
    if 'LAUNCHER no' in lines:
        return f'mpirun was not found. {place} needs Open MPI for several processes.', ''
    threads, cores = number('CORES'), number('PHYSICAL')
    if threads and count > threads:
        return f'{count} processes are more than the {threads} processor threads of {place}.', ''
    if any('Open MPI' in line for line in lines) and cores and count > cores:
        return (f'{place} has {cores} processor cores. mpirun starts one process per core and refuses {count}. '
                f'Use 2 to {cores}.'), ''
    if 'MPI-BUILD yes' not in lines:
        return '', f'{place} gave no answer, so MPI was not checked. The start of a run checks it.'
    return '', f'{place}: SU2 with MPI and mpirun are ready.' + (f' {cores} cores, {threads} threads.' if cores and threads else '')


def one_rank_only():
    """True when the chosen SU2 has no MPI. False when it has, or when nothing can be said."""
    from .original_commands import _environment
    env = _environment()
    key = _key(env)
    if key not in ONE_RANK_ONLY:
        if time.monotonic() - _NO_ANSWER.get(key, -60.0) < 60:
            return False
        try:
            lines = _ask_mpi(env)
        except (OSError, subprocess.TimeoutExpired):
            lines = []
        for line, serial in (('MPI-BUILD yes', False), ('MPI-BUILD no', True)):
            if line in lines:
                ONE_RANK_ONLY[key] = serial
                break
        else:
            _NO_ANSWER[key] = time.monotonic()
    return ONE_RANK_ONLY.get(key, False)


def lacks_mlp():
    from .original_commands import _environment
    return KNOWN.get(_key(_environment())) is False


async def look():
    """Ask the chosen SU2 once. Without an answer nothing is known, and the start of the run tells why."""
    from .original_commands import _environment, _probe
    env = _environment()
    if KNOWN.get(_key(env)) is None:
        try:
            await asyncio.to_thread(_probe, env)
        except (ValueError, OSError):
            pass


async def require():
    KNOWN.clear()               # another SU2 can lie in the same folder now
    await look()
    if lacks_mlp():
        raise ValueError(TEXT)
