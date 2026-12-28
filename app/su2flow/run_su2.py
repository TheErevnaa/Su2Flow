"""Linux case entry point. Run on Linux or WSL after reviewing manifest.json."""
from pathlib import Path
import argparse
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import signal
import struct
import threading
import tempfile
import time


def checksum(path):
    actual=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):
            actual.update(chunk)
    return actual.hexdigest()


def verify(root,manifest):
    if manifest['version']!='8.6.0' or manifest['target']!='Linux':
        raise ValueError('Wrong target build')
    for filename,digest in manifest['sha256'].items():
        path=(root/filename).resolve(strict=True)
        if not path.is_relative_to(root):
            raise ValueError('Input leaves the case folder')
        if checksum(path)!=digest:
            raise ValueError('Checksum mismatch for '+filename)


def solver_directory(manifest):
    """Honor the selected Linux solver before looking for an optional local build."""
    configured=os.environ.get('SU2_RUN')
    if configured:
        if not Path(configured).is_dir():
            raise FileNotFoundError(f'The SU2 folder named in SU2_RUN does not exist: {configured}')
        return Path(configured).resolve(strict=True)
    binary=shutil.which('SU2_CFD')
    if binary:
        return Path(binary).parent.resolve(strict=True)
    base=Path.home()/'su2_v8.6.0'
    direct={'direct':['SU2_CFD','case.cfg'],'check':['SU2_CFD','-d','case.cfg']}
    mode=manifest['mode']
    if manifest['ranks']==1 and mode in direct and manifest['argv']==direct[mode]:
        mlp=base/'install-mlp/bin'
        wall=base/'install-wall/bin'
        if (manifest.get('mlpcpp') is True and manifest.get('math_problem')=='DIRECT'
                and (mlp/'SU2_CFD').is_file()):
            tell('MLP interpolation · Using separate MLPCpp-enabled SU2_CFD')
            return mlp.resolve(strict=True)
        if manifest.get('equilibrium_wall') and (wall/'SU2_CFD').is_file():
            tell('Equilibrium wall model · Using separate LAPACK-enabled SU2_CFD')
            return wall.resolve(strict=True)
    mpi=base/'install-mpi/bin'
    if manifest['ranks']>1 and (mpi/'SU2_CFD').is_file() and serial_build(base/'install/bin'):
        tell('Several processes · Using separate MPI-enabled SU2')
        return mpi.resolve(strict=True)
    return (base/'install/bin').resolve(strict=True)


def solver_line(bin_dir):
    """The first line of console.log and of the console: which SU2 this run takes."""
    build=['without MPI' if serial_build(bin_dir) else 'with MPI']
    if build_option(bin_dir,'with-omp')=='true':
        build.append('with OpenMP')
    return f'Solver {bin_dir} · build {bin_dir.parent.name}, {", ".join(build)}'


class Tracebacks:
    """A stopped optimization interrupts the Python script of SU2. Its error text stays in console.log only."""
    def __init__(self):
        self.inside=False

    def hides(self,line,stopped):
        if line.startswith('Traceback (most recent call last)'):
            self.inside=self.inside or stopped()
        elif self.inside and line[:1] not in (' ','\t','\n') and not line.startswith(('During handling','The above')):
            self.inside=False
            return bool(re.match(r'[\w.]*(Error|Exception|Interrupt|Exit)\b',line))       # the last line of it
        return self.inside


def build_option(bin_dir,name):
    """A Meson option of a build made beside its sources. None when it is not recorded."""
    # install belongs to src/build and install-mpi to src/build-mpi. Another build's record says nothing about this one.
    kind=bin_dir.parent.name.removeprefix('install') if bin_dir.parent.name.startswith('install-') else ''
    settings=bin_dir.parent.parent/f'src/build{kind}/meson-private/cmd_line.txt'
    if settings.is_file():
        match=re.search(r'(?m)^\s*'+re.escape(name)+r'\s*=\s*(\S+)',settings.read_text(errors='replace'))
        if match:
            return match[1].strip("'\"").lower()
    return None


def serial_build(bin_dir):
    """True when this SU2 certainly has no MPI. mpirun would then start the whole case once per rank in one folder."""
    recorded=build_option(bin_dir,'with-mpi')
    if recorded in ('enabled','disabled'):      # 'auto' does not say what Meson found
        return recorded=='disabled'
    solver=bin_dir/'SU2_CFD'        # a copied or downloaded build has no build record beside it
    if not solver.is_file():
        return False
    data=solver.read_bytes()
    return data.startswith(b'\x7fELF') and b'MPI_Init' not in data


def launcher_version(found):
    # Read a file, not a pipe, and never wait without a limit.
    with tempfile.TemporaryFile() as output:
        probe=subprocess.Popen([found,'--version'],stdout=output,stderr=subprocess.STDOUT)
        try:
            probe.wait(timeout=30)
        except subprocess.TimeoutExpired:
            probe.kill()
            probe.wait()
            raise ValueError(found+' did not report its version.') from None
        output.seek(0)
        return output.read(4096).decode('utf8','replace')


def mpi_prefix(manifest):
    """The launcher of this Linux system. Refuse a choice it does not offer."""
    options=manifest.get('launch') or {}
    name=options.get('launcher')
    if name not in (None,'mpirun','mpiexec'):
        raise ValueError('Invalid MPI launcher')
    found=next((n for n in ([name] if name else ['mpirun','mpiexec']) if shutil.which(n)),None)
    if not found:
        raise FileNotFoundError(name or 'mpirun')
    prefix=[found]
    if options.get('oversubscribe'):
        version=launcher_version(found)
        if 'Open MPI' not in version and 'OpenRTE' not in version:
            raise ValueError('Running more ranks than cores needs Open MPI. '+found+' is another MPI.')
        prefix.append('--oversubscribe')
    return prefix


def root_in_wsl():
    if getattr(os,'geteuid',lambda:1)()!=0:
        return False
    try:
        return 'microsoft' in Path('/proc/sys/kernel/osrelease').read_text().lower()
    except OSError:
        return False


def launch_environment(manifest,bin_dir):
    """Variables for the chosen threads and the optimizer's own MPI calls."""
    options=manifest.get('launch') or {}
    env={}
    if manifest['ranks']>1 and root_in_wsl():
        # Open MPI refuses root. In WSL root is often the only user, and SU2 on one process runs as root there too.
        env.update(OMPI_ALLOW_RUN_AS_ROOT='1',OMPI_ALLOW_RUN_AS_ROOT_CONFIRM='1')
    threads=options.get('threads')
    if threads is not None:
        if type(threads) is not int or threads<1:
            raise ValueError('Invalid thread count')
        if threads>1 and build_option(bin_dir,'with-omp')!='true':
            raise ValueError('Several threads per rank need an SU2 build with OpenMP (-Dwith-omp=true). '
                             'This build does not record it. Use one thread per rank.')
        env['OMP_NUM_THREADS']=str(threads)
    if manifest['ranks']==1 and 'OMPI_MCA_osc' not in os.environ and build_option(bin_dir,'with-mpi')!='disabled':
        # Open MPI 4.1.2 of Ubuntu 22.04 stops an SU2 build with MPI on one rank: MPI_Win_create, invalid window.
        found=shutil.which('mpirun')
        if found and re.search(r'Open MPI\) 4\.',launcher_version(found)):
            env['OMPI_MCA_osc']='pt2pt'
    if (manifest['mode']=='optimization' and manifest['ranks']>1
            and (options.get('launcher') or options.get('oversubscribe'))):
        env['SU2_MPI_COMMAND']=' '.join(mpi_prefix(manifest))+' -n %i %s'
    return env


def command(manifest,bin_dir):
    args=manifest['argv']
    ranks=manifest['ranks']
    if type(ranks) is not int or ranks<1:
        raise ValueError('Invalid MPI rank count')
    def tool(name):
        path=bin_dir/name
        if not path.is_file():
            raise FileNotFoundError(path)
        return str(path)
    launcher=mpi_prefix(manifest) if ranks>1 else []
    drivers=[['python3','-I',name] for name in ('thermal_driver.py','inlet_driver.py','wrapper_driver.py')]
    adjoint=manifest['mode']=='adjoint' and args==drivers[2]
    # thermal.py stages wrapper_driver.py for several ranks. thermal_driver.py is serial.
    if (adjoint or (manifest['mode']=='direct' and args in drivers)) and (ranks==1 or args!=drivers[0]):
        if args[2] not in manifest['sha256']:
            raise ValueError('Missing formula driver checksum.')
        if 'thermal_driver.py' not in manifest['sha256']:
            raise ValueError('Missing thermal driver checksum.')
        module='pysu2ad' if adjoint else 'pysu2'
        tool(module+'.py')
        tool('_'+module+'.so')
        tool('SU2_CFD_AD' if adjoint else 'SU2_CFD')   # the driver reads its version
        if ranks==1:
            return [sys.executable,'-I','-u',args[2],str(bin_dir)]
        if importlib.util.find_spec('mpi4py') is None:
            raise ValueError('Formula runs on several ranks need mpi4py in this Python. Use one rank.')
        return launcher+['-np',str(ranks),sys.executable,'-I','-u',args[2],str(bin_dir),str(ranks)]
    if manifest['mode']=='optimization':
        if (len(args)!=14 or args[:5]!=['python3','shape_optimization.py','-f','case.cfg','-n']
            or args[5]!=str(ranks) or args[6]!='-g' or args[7] not in ('CONTINUOUS_ADJOINT','DISCRETE_ADJOINT','FINDIFF','NONE')
            or args[8]!='-o' or args[9] not in ('SLSQP','CG','BFGS','POWELL')
            or args[10]!='-z' or not args[11].isdigit() or args[12:]!=['-q','False']):
            raise ValueError('Invalid optimization arguments')
        tool('SU2_CFD')
        if args[7]=='DISCRETE_ADJOINT':
            tool('SU2_CFD_AD')
        return [sys.executable,tool('shape_optimization.py'),*args[2:]]
    if manifest['mode'] not in ('check','direct','adjoint','deformation'):
        raise ValueError('Unsupported run mode')
    prefix=['mpirun','-np',str(ranks)] if ranks>1 else []
    tail=['-d','case.cfg'] if manifest['mode']=='check' else ['case.cfg']
    # SU2_CFD solves the continuous adjoint, SU2_CFD_AD the discrete one.
    tools=('SU2_DEF',) if manifest['mode']=='deformation' else ('SU2_CFD','SU2_CFD_AD')
    for name in tools:
        if args==prefix+[name]+tail:
            return launcher+prefix[1:]+[tool(name)]+tail
    raise ValueError('Invalid solver command')


def stop_signal(root,mode='direct'):
    """SU2 catches SIGTERM. A steady run then saves its files and ends. A time-dependent run goes on, with one
    inner iteration for each later step, and writes those steps as results (COutput.cpp:1041).
    A flow run with a fixed lift ignores the request: CFluidIteration::Monitor replaces the stop by its lift check,
    which then changes the angle of attack every few iterations until the iteration limit."""
    try:
        text=(root/'case.cfg').read_text(encoding='utf8',errors='replace')
    except OSError:
        text=''
    keys='TIME_DOMAIN' if mode=='adjoint' else 'TIME_DOMAIN|FIXED_CL_MODE'
    return signal.SIGINT if re.search(rf'(?mi)^\s*(?:{keys})\s*=\s*YES\b',text) else signal.SIGTERM


LAUNCHERS={'mpirun','mpiexec','orterun','prterun','prte','prted','orted','mpiexec.hydra','hydra_pmi_proxy'}


def started_processes(leader):
    """{pid: arguments} of the live processes of this run. MPI gives its ranks process groups of their own."""
    rows={}
    for name in os.listdir('/proc'):
        if not name.isdigit():
            continue
        try:
            fields=Path('/proc',name,'stat').read_text(errors='replace').rpartition(')')[2].split()
            if fields[0] not in 'ZX':
                rows[int(name)]=int(fields[1]),int(fields[3])
        except (OSError,IndexError,ValueError):
            continue                    # it ended meanwhile
    found={pid for pid,(_,session) in rows.items() if session==leader}
    while more:={pid for pid,(parent,_) in rows.items() if parent in found}-found:
        found|=more
    result={}
    for pid in found:
        try:
            result[pid]=[os.fsdecode(item) for item in Path('/proc',str(pid),'cmdline').read_bytes().split(b'\0')]
        except OSError:
            continue
    return result


def restart_names(manifest,root=None):
    """Names of the restart files of this run. An adjoint writes RESTART_ADJ_FILENAME plus its objective."""
    names=[*(manifest.get('zone_restarts') or [manifest.get('restart') or 'restart']),'restart_adj']
    for path in sorted(root.glob('*.cfg')) if root else ():
        try:
            text=path.read_text(encoding='utf8',errors='replace')
        except OSError:
            continue
        names+=re.findall(r'(?mi)^[ \t]*RESTART(?:_ADJ)?_FILENAME[ \t]*=[ \t]*([^\s%]+)',text)
    return list(dict.fromkeys(names))


def writes_restart(processes,manifest,root=None):
    """True while a process of the run holds a restart file open for writing. A stop now would cut that file."""
    names=restart_names(manifest,root)
    stems=tuple(re.sub(r'\.(dat|csv)$','',os.path.basename(name)) for name in names)
    for pid in processes:
        try:
            for fd in os.listdir(f'/proc/{pid}/fd'):
                if os.path.basename(os.readlink(f'/proc/{pid}/fd/{fd}')).startswith(stems):
                    flags=re.search(r'flags:\s*([0-7]+)',Path(f'/proc/{pid}/fdinfo/{fd}').read_text())
                    if flags and int(flags[1],8)&(os.O_WRONLY|os.O_RDWR):
                        return True
        except OSError:
            continue
    return False


PRINTED=[0]         # lines of the iteration table that SU2 has printed
PAUSE=2.


def step_files(root,manifest):
    """{stem: {number: [paths]}} of the restart files that this run has written, one for each time step."""
    found={}
    for name in dict.fromkeys(manifest.get('zone_steps',{}).get('restarts') or [manifest.get('restart') or 'restart']):
        base=root/re.sub(r'\.(dat|csv)$','',name)
        pattern=re.compile(re.escape(base.name)+r'((?:_[0-9]+)?)_([0-9]{5,})\.(?:dat|csv)')
        try:
            paths=sorted(base.parent.iterdir())
        except OSError:
            continue
        for path in paths:
            match=pattern.fullmatch(path.name)
            if match and path.relative_to(root).as_posix() not in manifest.get('sha256',{}):
                found.setdefault(name+match[1],{}).setdefault(int(match[2]),[]).append(path)
    return found


def results_open(processes,root,steps):
    """True while a process of the run holds a result file of these time steps open for writing.

    SU2 names each one after its step. The history stays open during the whole run, under any name."""
    marks=tuple(f'_{number:05d}' for number in steps)
    for pid in processes:
        try:
            for fd in os.listdir(f'/proc/{pid}/fd'):
                path=os.readlink(f'/proc/{pid}/fd/{fd}')
                if not path.startswith(f'{root}/') or not any(mark in path[len(str(root)):] for mark in marks):
                    continue
                flags=re.search(r'flags:\s*([0-7]+)',Path(f'/proc/{pid}/fdinfo/{fd}').read_text())
                if flags and int(flags[1],8)&(os.O_WRONLY|os.O_RDWR):
                    return True
        except OSError:
            continue
    return False


def end_of_step(process,root,finished,manifest):
    """Let SU2 end the time step that it computes and write its files. True when the run ended by itself meanwhile.

    SU2 has no request for this, but it writes a restart file in every time step of this run."""
    newest=lambda: {stem: max(steps) for stem,steps in step_files(root,manifest).items()}
    before=newest()
    if writes_restart(started_processes(process.pid),manifest,root):
        before={stem: number-1 for stem,number in before.items()}       # the step of this file ends now
    zones=len(manifest.get('zone_steps',{}).get('restarts') or [0])
    tell('SU2 ends the time step that it computes and writes its files. This can take minutes.')
    ready=None          # (time, iteration lines printed) when the restart files of the step were there
    while not finished.wait(.05 if ready else .15):
        now=newest()
        if len(now)<max(zones,1) or any(number<=before.get(stem,-1) for stem,number in now.items()):
            continue
        if ready is None:
            ready=time.monotonic(),PRINTED[0]
            continue
        if results_open(started_processes(process.pid),root,set(now.values())):
            ready=time.monotonic(),ready[1]
            continue
        # SU2 opens its files one after the other. A line of the next iteration says that all of them are written.
        # Without one, as with a rare screen output, a pause does.
        if PRINTED[0]>ready[1] or time.monotonic()-ready[0]>PAUSE:
            return False
    return True


def thin(root,manifest,ended=False):
    """Remove the restart files that only a stop needs. SU2 saves every step in this run, see step_save.py.

    What SU2 itself would have saved stays (CFlowOutput.cpp 4112), and so do the newest steps."""
    plan=manifest.get('step_save')
    if not plan:
        return
    every,order,total=plan['every'],plan['order'],plan['steps']
    keep=plan.get('newest',order)
    for steps in step_files(root,manifest).values():
        newest=sorted(steps)[-(keep if ended else keep+1):]
        for number,paths in steps.items():
            if (number in newest or number%every==0 or number+1==total
                    or order==2 and ((number+1)%every==0 or number+2==total)):
                continue
            for path in paths:
                try:
                    path.unlink()
                except OSError:
                    pass            # the next round tries again


def thin_while(root,manifest,finished):
    while not finished.wait(2):
        thin(root,manifest)


def aeroelastic_places(memory,maps,spec):
    """Where a CConfig object of this zone keeps its aeroelastic state: [(address, bytes to write)]. None: still empty.

    CConfig.hpp 1045-1056: three vectors [boundary][displacement, speed][mode], the six section values, two arrays."""
    pointer=lambda address,count: struct.unpack(f'<{count}Q',os.pread(memory,8*count,address))
    count=len(spec['n'])
    mark=struct.pack('<6d',*spec['constants'])
    found=[]
    for line in maps.splitlines():
        fields=line.split()
        if not fields[1].startswith('rw') or len(fields)>5 and fields[5] in ('[vvar]','[vsyscall]'):
            continue
        start,end=(int(part,16) for part in fields[0].split('-'))
        while start<end:
            try:
                block=os.pread(memory,min(end-start,1<<26),start)
            except OSError:
                break
            at=block.find(mark)
            while at>=0:
                found.append(start+at)
                at=block.find(mark,at+8)
            if len(block)<=len(mark):
                break
            start+=len(block)-len(mark)+8 if start+len(block)<end else len(block)
    result=[]
    for place in dict.fromkeys(found):
        try:
            head=pointer(place-72,9)
            if any(head[i+1]-head[i]!=24*count or not head[i] for i in (0,3,6)):
                continue            # a configuration without a moving surface
            writes=[]
            for vector,values in zip((head[0],head[3],head[6]),(spec['n'],spec['n'],spec['n1'])):
                for i,rows in enumerate(values):
                    begin,end=pointer(vector+24*i,2)
                    if end-begin!=48:
                        raise ValueError
                    for j,row in enumerate(rows):
                        begin2,end2=pointer(begin+24*j,2)
                        if end2-begin2!=16:
                            raise ValueError
                        writes.append((begin2,struct.pack('<2d',*row)))
            for array,values in zip(pointer(place+48,2),(spec['plunge'],spec['pitch'])):
                writes.append((array,struct.pack(f'<{count}d',*values)))
            if any(os.pread(memory,len(data),address).strip(b'\0') for address,data in writes):
                raise ValueError('SU2 has already moved the surface.')
        except OSError:
            continue
        except (ValueError,struct.error) as exc:
            raise ValueError(str(exc) or 'This build of SU2 keeps it in another form.') from exc
        result.append(writes)
    return result


def restore_aeroelastic(process,manifest):
    """Give SU2 the pitch and plunge of the last run. It keeps them in memory and has no file or setting for them.

    All ranks stand still meanwhile. Nothing is written unless every one of them has the expected, still empty place."""
    tries=0         # SU2 runs only between two of them. A slow computer gets the same number.
    while True:
        ranks=[pid for pid,argv in started_processes(process.pid).items() if os.path.basename(argv[0]).startswith('SU2_CFD')]
        opened=[]
        try:
            for pid in ranks:
                os.kill(pid,signal.SIGSTOP)
            for pid in ranks:
                while Path(f'/proc/{pid}/stat').read_text(errors='replace').rpartition(')')[2].split()[0] not in 'Tt':
                    time.sleep(.001)
            plans=[]
            for pid in ranks:
                memory=os.open(f'/proc/{pid}/mem',os.O_RDWR)
                opened.append(memory)
                maps=Path(f'/proc/{pid}/maps').read_text(errors='replace')
                plans.append([aeroelastic_places(memory,maps,spec) for spec in manifest['aeroelastic']])
            shapes=[[len(places) for places in plan] for plan in plans]
            if len(ranks)==manifest['ranks'] and all(shapes[0]) and all(shape==shapes[0] for shape in shapes):
                for memory,plan in zip(opened,plans):
                    for address,data in (item for places in plan for writes in places for item in writes):
                        if os.pwrite(memory,data,address)!=len(data):
                            raise ValueError('Its memory could not be written.')
                return
        finally:
            for memory in opened:
                os.close(memory)
            for pid in ranks:
                try:
                    os.kill(pid,signal.SIGCONT)
                except ProcessLookupError:
                    pass
        tries+=1
        if tries>20 or process.poll() is not None:
            raise ValueError('The place for them was not found in this build of SU2.')
        time.sleep(.05)


def line_by_line(argv,env):
    """SU2 holds its lines back in blocks when it writes to a pipe. stdbuf sends each one at once, also for mpirun.

    It then becomes the program itself, with the same process id. A program that is missing still fails at the start."""
    path=env.get('PATH')
    if os.name!='posix' or not shutil.which('stdbuf',path=path) or not shutil.which(argv[0],path=path):
        return []
    return ['stdbuf','-oL','-eL']


def supervise(process,root,finished,cancelled,manifest):
    """Stop the run after cancel.request. This runs inside Linux, so it reaches MPI ranks and driver children.

    The MPI launcher gets no signal: mpirun sends SIGTERM to its ranks and kills them one second later, also while
    they write a restart file. A steady run may take as long as it needs to write its files. Force Stop is the way
    out. Every other run ends at once, but not while it writes a restart file. In an optimization the driver ends
    too, so no further step starts. main() waits for the SU2 that it leaves behind. SU2_DEF and the other tools
    catch SIGTERM but go on, so they get SIGINT."""
    while not finished.wait(.15):
        if (root/'cancel.request').is_file():
            break
    else:
        return
    if manifest.get('step_stop') and end_of_step(process,root,finished,manifest):
        return
    save=stop_signal(root,manifest['mode'])==signal.SIGTERM and manifest['mode'] in ('direct','adjoint','optimization')
    asked=set()
    deadline=None
    while True:
        processes=started_processes(process.pid)
        if save or asked or not writes_restart(processes,manifest,root):
            for pid,argv in processes.items():
                names={os.path.basename(item) for item in argv[:2]}
                if pid in asked or names&LAUNCHERS:
                    continue
                solver=not any(name.startswith('SU2_') and not name.startswith('SU2_CFD') for name in names)
                try:
                    os.kill(pid,signal.SIGTERM if save and solver else signal.SIGINT)
                except ProcessLookupError:
                    continue
                if not asked:
                    cancelled.set()
                    deadline=time.monotonic()+5
                    if save:
                        tell('SU2 ends its iteration and writes its files. This can take minutes.')
                    else:
                        tell('The time step is written. SU2 ends now.' if manifest.get('step_stop') else
                             'This run ends at once. Files that SU2 has already written are kept.')
                asked.add(pid)
        if finished.wait(.5 if save else .1):   # a process that was just being started is asked in the next round
            return
        if not save and asked and time.monotonic()>deadline:
            try:
                os.killpg(process.pid,signal.SIGKILL)
            except ProcessLookupError:
                pass
            return


def follow_logs(root,finished,read):
    """Read what SU2 prints in an optimization with CONSOLE= CONCISE or QUIET. The SU2 scripts then send it to
    log files in the design folders (SU2_PY/SU2/eval/functions.py 187), not to the pipe of this script."""
    places={}
    wait=1.
    last=False
    while not last:
        last=finished.wait(wait)
        start=time.monotonic()
        for folder,_,names in os.walk(root):
            for name in names:
                if not (name.startswith('log_') and name.endswith('.out')):
                    continue
                path=os.path.join(folder,name)
                try:
                    with open(path,'rb') as stream:
                        stream.seek(places.get(path,0))
                        for line in stream:
                            if not line.endswith(b'\n') and not last:
                                break               # SU2 is still writing this line
                            places[path]=places.get(path,0)+len(line)
                            read(line.decode('utf8','replace'))
                except OSError:
                    continue
        wait=max(2.,10*(time.monotonic()-start))    # many design folders on a slow disk


def tell(text,end='\n'):
    """Print for the window. SU2 and its record go on when the window is gone."""
    try:
        print(text,end=end,flush=True)
    except OSError:
        os.dup2(os.open(os.devnull,os.O_WRONLY),1)


def publish_status(root, record):
    """Readers must see a complete terminal record, even while output drains."""
    stream=tempfile.NamedTemporaryFile(mode='w', encoding='utf8', dir=root, delete=False)
    path=Path(stream.name)
    try:
        with stream:
            json.dump(record,stream,indent=2)
        path.replace(root/'run-status.json')
    finally:
        path.unlink(missing_ok=True)


def propulsion_tables(root,lines):
    """Extract CEulerSolver's numeric report blocks at printed precision."""
    import csv
    import math
    header=re.compile(r'^(Actuator disk|Engine) surfaces: ([^,]+), (.+)\.$')
    number=r'[-+]?(?:\d+(?:\.\d+)?(?:[eE][-+]?\d+)?|nan|inf)'
    datum=re.compile(r'(.+?): ('+number+r')(%?)\.?(?: |$)',re.I)
    groups={}
    key=None
    row={}
    def finish():
        if key and any(k.startswith('Net Thrust (') for k in row) and any(k.startswith('Power (') for k in row):
            groups.setdefault(key,[]).append(row)
    for text in lines:
        line=text.strip()
        match=header.fullmatch(line)
        if match:
            finish()
            key=match.groups()
            row={}
        elif key and line.startswith(('---','|')):
            finish()
            key=None
        elif key and line:
            if line.startswith('CG ('):
                label,sep,tail=line.partition('). ')
                if not sep:
                    continue
                units,_,coords=label.partition(': (')
                for axis,value in zip('XYZ',coords.split(',')):
                    row[units.replace('CG','CG '+axis)]=float(value)
                line=tail
            for label,value,pct in datum.findall(line):
                label=label.replace('Open surfaces Thurst','Open surfaces Thrust')
                row[label+(' (%)' if pct else '')]=float(value)
    finish()
    reports=[]
    for i,((kind,left,right),rows) in enumerate(groups.items(),1):
        columns=list(dict.fromkeys(k for row in rows for k in row))
        columns.sort(key=lambda k:not k.startswith('Net Thrust ('))
        slug=re.sub('[^a-zA-Z0-9_-]','_',left+'_'+right)[:80]
        prefix='actuator' if kind=='Actuator disk' else 'engine'
        name=f'su2flow_{prefix}_{i}_{slug}.csv'
        with (root/name).open('x',encoding='utf8',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['Report',*columns])
            for index,row in enumerate(rows,1):
                writer.writerow([index,*(row.get(k,math.nan) for k in columns)])
        reports.append(dict(file=name,kind=kind,inlet=left,outlet=right,reports=len(rows)))
    return reports




def optimizer_summary(root):
    """Read only the end of a local log. Zero process exit is not a convergence test."""
    log=Path(root)/'console.log'
    if log.is_symlink() or not log.is_file():
        return {}
    try:
        with log.open('rb') as stream:
            stream.seek(max(0,stream.seek(0,2)-16384))
            lines=stream.read().decode('utf8',errors='replace').splitlines()
    except OSError:
        return {}
    report={}
    for raw in lines:
        line=raw.strip()
        if match:=re.fullmatch(
                r'(?:(?:.*:\s*)?(?:OptimizeWarning|RuntimeWarning|Warning):\s*)?'
                r'(NaN result encountered|The result is outside of the provided bounds)\.?',line):
            report={'termination':match[1]}
        elif 'precision loss' in line.lower():
            report={'termination':'Precision loss'}
        elif 'Maximum number of iterations has been exceeded' in line:
            report={'termination':'Iteration limit'}
        elif 'Maximum number of function evaluations has been exceeded' in line:
            report={'termination':'Function evaluation limit'}
        elif match:=re.fullmatch(r'(.+?)\s*\(Exit mode (-?\d{1,3})\)',line):
            report={'termination':match[1][:150],'exit_mode':int(match[2])}
        elif line.startswith('Optimization terminated successfully'):
            report={'termination':'Optimization terminated successfully'}
        elif report.get('termination') and (match:=re.fullmatch(
                r'Current function value:\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[Ee][+-]?\d+)?)',line)):
            value=float(match[1])
            if math.isfinite(value):
                report['function_value']=value
        elif match:=re.fullmatch(r'(Iterations|Function evaluations|Gradient evaluations):\s*(\d{1,12})',line):
            report[match[1].lower().replace(' ','_')]=int(match[2])
    return report


def prepare_volume_folder(root,manifest):
    for name in manifest.get('output_parents',()):
        prepare_output_parent(root,name)
    spec=manifest.get('motion_series') or manifest.get('fixed_volumes') or manifest.get('zone_multiblock')
    if spec:
        prepare_output_parent(root,spec['prefix'])
    restart=manifest.get('restart_output')
    if restart and restart.get('extensions'):
        prepare_output_parent(root,restart['prefix'])


def prepare_output_parent(root,name):
    if not name or Path(name).is_absolute() or '..' in Path(name).parts or '\\' in name or ':' in name:
        raise ValueError('Invalid volume path.')
    folder=root
    for part in Path(name).parent.parts:
        folder=folder/part
        if folder.is_symlink() or folder.resolve()!=folder:
            raise ValueError('Redirected volume directory.')
        folder.mkdir(exist_ok=True)


def multiblock_inventory(index,*,hash_volume=True,zone_id=0):
    """Only inspect SU2's fixed adjacent folder, never follow paths from XML."""
    zone=index.with_suffix('')/f'zone_{zone_id}'
    if (index.is_symlink() or index.resolve()!=index or not index.is_file()
            or not 0<index.stat().st_size<=8*1024*1024 or zone.resolve()!=zone or not zone.is_dir()):
        return None
    files={}
    for path in zone.iterdir():
        if path.suffix=='.vtu':
            if path.is_symlink() or not path.is_file() or path.resolve()!=path:
                return None
            size=path.stat().st_size
            if not size:
                return None
            files[path.name]=size
    if 'Internal.vtu' not in files:
        return None
    record=dict(index_sha256=checksum(index),files=files)
    if hash_volume:
        record['internal_sha256']=checksum(zone/'Internal.vtu')
    return record


def zone_inventory(root, spec):
    """The staged runner has no imports from the desktop package."""
    base=root/spec['prefix']
    if not base.is_relative_to(root) or '..' in base.parts or base.parent.resolve()!=base.parent:
        raise ValueError('Invalid zone output folder.')
    suffix=r'_[0-9]{5,}' if spec['step'] is not None else ''
    pattern=re.compile(re.escape(base.name)+suffix+r'\.vtm')
    records={}
    for index in base.parent.iterdir():
        if not pattern.fullmatch(index.name):
            continue
        zones=[]
        for number in range(spec['count']):
            record=multiblock_inventory(index,zone_id=number)
            if not record:
                raise ValueError(f'Incomplete {index.name} zone {number}.')
            zones.append(record)
        records[index.name]=zones
    return records


def motion_inventory(root,spec):
    base=root/spec['prefix']
    if base.parent.resolve()!=base.parent or not base.parent.is_dir():
        return {}
    index=r'()' if spec.get('step') is None else r'_([0-9]{5,})'
    pattern=re.compile(re.escape(base.name)+index+r'(\.vt[kum]|\.dat|\.cgns)')
    sizes={}
    for path in base.parent.iterdir():
        match=pattern.fullmatch(path.name)
        if (match and match[2] in spec['extensions'] and not path.is_symlink()
                and path.is_file()):
            sizes[path.name]=multiblock_inventory(path) if match[2]=='.vtm' else path.stat().st_size
    return sizes


def time_report(line, reports):
    """Record what the direct driver printed. A time horizon is not a failed solve."""
    line=line.strip()
    if line=='All windowed time-averaged convergence criteria are fullfilled.':
        reports['windowed_convergence']=True
    elif match:=re.fullmatch(r'Maximum number of time iterations reached \(TIME_ITER = ([0-9]{1,20})\)\.',line):
        reports['TIME_ITER']=int(match[1])
    elif match:=re.fullmatch(r'Maximum time reached \(MAX_TIME = ([0-9.]+(?:[eE][+-]?\d+)?)s\)\.',line):
        try:
            seconds=float(match[1])
        except ValueError:
            return
        if math.isfinite(seconds):
            reports['MAX_TIME']=seconds


def prelaunch_status(root,log,argv,error=None):
    """Record a verified attempt that ended before any solver process started."""
    cancelled=error is None
    code=130 if cancelled else 1
    if cancelled:
        message='Launch canceled before solver start.'
    else:
        detail=' '.join(str(error).split())[:1024]
        message=f'SU2 job failed before solver start · {type(error).__name__}: {detail}'
    print(message,file=log,flush=True)
    publish_status(root,dict(exit_code=code,cancelled=cancelled,versions=[],argv=argv,limits=[],
                             diagnostic=dict(code='prelaunch_cancelled' if cancelled else 'prelaunch_failed',
                                             message=message)))
    tell(message)
    return code


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--run',action='store_true',help='Start the prepared task after verification')
    args=parser.parse_args()
    if sys.platform!='linux':
        parser.error('Execution is restricted to WSL on Windows or native Linux')
    root=Path(__file__).resolve().parent
    manifest=json.loads((root/'manifest.json').read_text())
    verify(root,manifest)
    check=manifest.get('boundary_check',{})
    messages=[]
    if check:
        zones=check.get('zones',{})
        if zones:
            count=sum(len(z['markers']) for z in zones.values())
            messages.append(f"Boundary preflight {check['state']} · {len(zones)} zones · {count} boundaries")
            messages.extend(f"{scope} · {z['mesh']} · {z['state']}" for scope,z in zones.items())
            messages.append(check['limits'])
        else:
            messages.append(f"Boundary preflight {check['state']} · {len(check.get('markers',[]))} boundaries")
        messages.extend('Warning · '+msg for msg in check['warnings'])
    if args.run and os.path.lexists(root/'run-status.json'):
        raise FileExistsError('This run already has a status record. Stage a new job.')
    try:
        bin_dir=solver_directory(manifest)
        os.environ['SU2_RUN']=str(bin_dir)
        if manifest['ranks']>1 and serial_build(bin_dir):
            raise ValueError('This SU2 build has MPI disabled. Choose one rank.')
        argv=command(manifest,bin_dir)
        launch_env=launch_environment(manifest,bin_dir)
        solver=solver_line(bin_dir)
    except (OSError,ValueError) as exc:
        for message in messages:
            tell(message)
        if not args.run:
            raise
        with (root/'console.log').open('x',encoding='utf8') as log:
            for message in messages:
                print(message,file=log)
            return prelaunch_status(root,log,manifest['argv'],exc)
    messages.insert(0,solver)
    for message in messages:
        tell(message)
    tell(json.dumps(dict(argv=argv,version_required=manifest['version'],working_directory=str(root))))
    if not args.run:
        return 0
    env=dict(os.environ)
    env['PATH']=str(bin_dir)+os.pathsep+env['PATH']
    env.update(launch_env)
    env['PYTHONPATH']=str(bin_dir)+os.pathsep+env.get('PYTHONPATH','')
    finished=threading.Event()
    cancelled=threading.Event()
    output_record={}
    with (root/'console.log').open('x',encoding='utf8') as log:
        for message in messages:
            print(message,file=log,flush=True)
        if (root/'cancel.request').exists():
            return prelaunch_status(root,log,argv)
        try:
            prepare_volume_folder(root,manifest)
            process=subprocess.Popen([*line_by_line(argv,env),*argv],cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                                     text=True,errors='replace',start_new_session=True)
        except OSError as exc:
            return prelaunch_status(root,log,argv,exc)
        monitor=threading.Thread(target=supervise,args=(process,root,finished,cancelled,manifest),daemon=True)
        monitor.start()
        thinner=None
        if manifest.get('step_save') and manifest['mode']=='direct':
            thinner=threading.Thread(target=thin_while,args=(root,manifest,finished),daemon=True)
            thinner.start()
        tell(f'SU2 process {process.pid}')
        seen=set()
        root_refused=False
        limits=set()
        time_reports={}
        solver_reports=dict(converged=0, limited=0)
        wall_reports={'below_minimum':0,'nonconvergence':0}
        reading=threading.Lock()
        def inspect(line,end=signal.SIGTERM):
            with reading:
                if 'Computation of wall coefficients (y+) did not converge' in line:
                    wall_reports['nonconvergence']+=1
                if 'y+ < ' in line and 'points' in line:
                    wall_reports['below_minimum']+=1
                if 'before convergence' in line:
                    limits.add('solver')
                    solver_reports['limited']+=1
                elif line.strip()=='All convergence criteria satisfied.':
                    solver_reports['converged']+=1
                if 'Iteration limit reached' in line or 'Maximum number of iterations has been exceeded' in line:
                    limits.add('optimizer')
                for version in re.findall(r'\b(?:Release|Version)\s+v?(\d+\.\d+\.\d+)',line):
                    seen.add(version)
                    if version!='8.6.0' and 'diagnostic' not in output_record:
                        try:
                            os.killpg(process.pid,end)
                        except ProcessLookupError:
                            pass
                        message='Stopped. This SU2 reports version '+version+'. SU2Flow needs version 8.6.0.'
                        output_record['diagnostic']=dict(code='runtime_version',scopes=[],message=message)
                        print(message,file=log,flush=True)
                        tell(message)
        def inspect_log(line):
            output_record['solver_logs']=True
            inspect(line,signal.SIGINT)     # SU2 is past its banner here and catches SIGTERM
        follower=None
        if manifest['mode']=='optimization':
            follower=threading.Thread(target=follow_logs,args=(root,finished,inspect_log),daemon=True)
            follower.start()
        traceback=Tracebacks()
        waiting=bool(manifest.get('aeroelastic'))
        for line in process.stdout:
            if manifest['mode']=='direct':
                time_report(line,time_reports)
            log.write(line)
            log.flush()
            if not traceback.hides(line,(root/'cancel.request').is_file):
                tell(line,end='')
            if 'has detected an attempt to run as root' in line:
                root_refused=True
            if re.match(r'\|\s*[0-9]+\|',line):
                PRINTED[0]+=1
            inspect(line)
            if waiting and ('Geometry Preprocessing' in line or 'Begin Solver' in line):
                waiting=False           # every configuration is read, and no iteration has run
                try:
                    restore_aeroelastic(process,manifest)
                    message='The pitch and plunge of the last run are restored.'
                except (OSError,ValueError) as exc:
                    reason=('Linux does not let SU2Flow write to it. Set kernel.yama.ptrace_scope to 1 or 0.'
                            if isinstance(exc,PermissionError) else str(exc))
                    message='Stopped. The pitch and plunge of the last run could not be given to SU2. '+reason
                    output_record['diagnostic']=dict(code='aeroelastic_state',scopes=[],message=message)
                    for pid,words in started_processes(process.pid).items():
                        if os.path.basename(words[0]).startswith('SU2_CFD'):
                            try:
                                os.kill(pid,signal.SIGKILL)
                            except ProcessLookupError:
                                pass
                print(message,file=log,flush=True)
                tell(message)
        # The pipe can end before SU2: a stopped optimization driver leaves its SU2, which writes its files.
        # The driver is not reaped before that, because Force Stop finds the run by its process number.
        while started_processes(process.pid):
            time.sleep(.2)
        finished.set()
        monitor.join()
        if thinner:
            thinner.join()
        if follower:
            follower.join()
        status=process.wait()
        if status and manifest.get('step_stop') and (root/'cancel.request').is_file():
            cancelled.set()         # Force Stop while SU2 ended its time step
        thin(root,manifest,status==0 and not cancelled.is_set())
        if waiting and not status:
            message='The pitch and plunge of the last run were not given to SU2, so these results do not continue it.'
            output_record['diagnostic']=dict(code='aeroelastic_state',scopes=[],message=message)
            print(message,file=log,flush=True)
            tell(message)
        if 'diagnostic' in output_record:
            status=status or 1
        if cancelled.is_set():
            status=130
        elif (manifest.get('axisymmetric_euler') and manifest['mode']=='direct'
              and seen=={'8.6.0'} and status in (-signal.SIGSEGV,128+signal.SIGSEGV)):
            message=('SU2 8.6.0 stopped with SIGSEGV. Axisymmetric Euler has a known radial '
                     'velocity gradient failure on the tested build. Verify the solver and '
                     'review AXISYMMETRIC. A successful dry check does not test iterations.')
            print(message,file=log,flush=True)
            tell(message)
            output_record['diagnostic']=dict(code='axisymmetric_euler_runtime',
                                              scopes=manifest['axisymmetric_euler'],message=message)
        elif root_refused and status:
            message=('SU2 did not start. mpirun refuses to run as the user root, and SU2 runs as root on this system. '
                     'Give Linux an ordinary default user, or choose one MPI rank.')
            print(message,file=log,flush=True)
            tell(message)
            output_record['diagnostic']=dict(code='mpi_root',scopes=[],message=message)
    reports=[]
    if status==0 and manifest['mode']=='deformation':
        mesh=root/manifest['mesh_output']
        if not mesh.is_file() or mesh.is_symlink() or mesh.resolve().parent!=root or not mesh.stat().st_size:
            tell('SU2_DEF did not produce the configured output mesh.')
            status=1
        else:
            output_record['mesh_output_sha256']=checksum(mesh)
            tell('Deformed mesh · '+mesh.name)
    if status==0:
        try:
            with (root/'console.log').open(encoding='utf8') as lines:
                reports=propulsion_tables(root,lines)
        except (OSError,ValueError) as exc:
            tell(f'Propulsion tables could not be exported · {exc}')
        for item in reports:
            tell(f"Propulsion table · {item['file']} · {item['reports']} reports")
    if status==0 and ('motion_series' in manifest or 'fixed_volumes' in manifest):
        moving='motion_series' in manifest
        key='motion_volumes' if moving else 'fixed_volumes'
        try:
            output_record[key]=motion_inventory(root,manifest['motion_series' if moving else key])
        except OSError as exc:
            output_record[key]={}
            tell(f'Volume inventory unavailable · {exc}')
    if status==0 and 'zone_multiblock' in manifest:
        try:
            output_record['zone_multiblock']=zone_inventory(root,manifest['zone_multiblock'])
        except (OSError,ValueError) as exc:
            output_record['zone_multiblock']={}
            tell(f'Multizone volume inventory unavailable · {exc}')
    optimizer=optimizer_summary(root) if manifest['mode']=='optimization' else {}
    if manifest['mode']=='optimization':
        output_record['solver_reports']=solver_reports
    if time_reports:
        output_record['time_reports']=time_reports
    publish_status(root,dict(wall_reports=wall_reports,optimizer=optimizer,propulsion=reports,
                             exit_code=status,limits=sorted(limits),cancelled=cancelled.is_set(),
                             versions=sorted(seen),argv=argv,**output_record))
    return status


if __name__=='__main__':
    sys.exit(main())
