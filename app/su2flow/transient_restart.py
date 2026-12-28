"""Verified continuation of local fixed-step 8.6.0 finite-volume flow jobs."""
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
from core.source_store import digest_of
import json
from pathlib import Path
import struct
import numpy as np

from .job_files import digest
from .model import Session
from .run_status import successful_status
from .staging import portable

RECORD = 'flow-checkpoint.json'
ORDERS = {'DUAL_TIME_STEPPING-1ST_ORDER': 1, 'DUAL_TIME_STEPPING-2ND_ORDER': 2}
INPUT = 'su2_previous'


def _plain(argv):
    """SU2_CFD on one process or more. The binary restart is the same for any number of processes."""
    argv = list(argv or ())
    if argv[:2]==['mpirun','-np'] and len(argv)==5:
        argv = argv[3:]
    return argv==['SU2_CFD','case.cfg']


def configure(report, case, restart):
    from .inlet import SOLVERS
    from .package_checks import old_geometry
    get = lambda key: case.get(key).value
    order = ORDERS.get(get('TIME_MARCHING'))
    if (not order or get('SOLVER') not in SOLVERS or not _plain(report['argv'])
            or not get('WRT_RESTART_COMPACT') or 'RESTART' not in (get('OUTPUT_FILES') or ())
            or report.get('restart_output',{}).get('prefix',restart).casefold()==INPUT or get('FIXED_CL_MODE')
            or old_geometry(case,'master')):     # SU2 would also need CSV files of the last two steps
        return
    report['checkpoint_spec'] = dict(order=order, steps=int(get('TIME_ITER')), solver=get('SOLVER'))


def _context(config):
    # Compare the emitted configuration, including unknown keys and continuation lines.
    allowed = {'TIME_ITER','MAX_TIME','RESTART_ITER','RESTART_SOL','SOLUTION_FILENAME',
               'READ_BINARY_RESTART','OUTPUT_WRT_FREQ',
               'WINDOW_START_ITER',     # when the averages begin. A continuation may have to move it
               'HISTORY_OUTPUT'}        # a run of an older version has no force coefficients, see force_output.py
    return [line.strip() for line in config.decode('utf-8-sig').splitlines()
            if line.strip() and not line.lstrip().startswith('%')
            and line.partition('=')[0].strip().upper() not in allowed]


def _inside(folder, name):
    path = folder/portable(name)
    if path.is_symlink() or not path.is_file() or path.resolve()!=folder.resolve()/name:
        raise ValueError(f'Missing or unsafe checkpoint input {name}.')
    return path


def stopped_status(record):
    """True for a run that the user stopped. SU2 ends at once then, and only its files up to that time count."""
    return (isinstance(record,dict) and record.get('cancelled') is True and record.get('exit_code')==130
            and record.get('versions')==['8.6.0'])


def _names(report, steps=None):
    """The restart files that a continuation reads. ``steps`` is the count of a stopped run, else all steps count."""
    spec = report['checkpoint_spec']
    count, order = spec['steps'] if steps is None else steps, spec['order']
    if type(count) is not int or order not in (1,2) or count < order:
        raise ValueError('Not enough completed time steps for this restart order.')
    from .output_names import restart_stem
    base = restart_stem(report['restart'])
    return {f'{INPUT}_{n:05d}.dat': f'{base}_{n:05d}.dat' for n in range(count-order,count)}


def _dimensions(mesh):
    with mesh.open('rb') as stream:
        dim = None
        for line in stream:
            key,_,value = line.partition(b'%')[0].partition(b'=')
            if key.strip()==b'NDIME':
                dim = int(value)
            if key.strip()==b'NPOIN' and dim in (2,3) and value.split():
                return dim,int(value.split()[0])
    raise ValueError('Cannot verify mesh point count.')


def _check_binary(path, dim, count, solver):
    """Bound memory for large checkpoints. Never read historic or reduced-precision layouts."""
    with path.open('rb') as stream:
        header=stream.read(20)
        if len(header)!=20:
            raise ValueError('Truncated checkpoint header.')
        magic,width,points,precision,reserved=struct.unpack('<5i',header)
        if (magic!=535532 or points!=count or points<=0 or not 1<=width<=65535 or
                precision not in (0,8) or reserved or path.stat().st_size!=20+33*width+8*points*width):
            raise ValueError('Checkpoint dimensions, precision or byte count do not match.')
        names=[stream.read(33).split(b'\0')[0].decode('utf8').strip(' "') for _ in range(width)]
        axes=list('xyz'[:dim])
        if solver.startswith('INC_'):
            required=axes+['Pressure']+['Velocity_'+k for k in axes]
        else:
            required=axes+['Density']+['Momentum_'+k for k in axes]+['Energy']
        if (names[:len(required)]!=required or len(set(names))!=width or not all(names)
                or ('RANS' in solver and width==len(required))):
            raise ValueError('Unexpected checkpoint solution fields.')
        digest_=sha256()
        stream.seek(0)
        digest_.update(stream.read(20+33*width))
        while chunk:=stream.read(1024*1024):
            if not np.isfinite(np.frombuffer(chunk,dtype='<f8')).all():
                raise ValueError('Nonfinite checkpoint data.')
            digest_.update(chunk)
    return names,digest_.hexdigest()


def _metadata(folder, report, stopped=False):
    manifest=_inside(folder,'manifest.json')
    status=_inside(folder,'run-status.json')
    run=json.loads(status.read_text(encoding='utf8'))
    if (not (stopped_status(run) if stopped else successful_status(folder, run)) or report.get('mode')!='direct' or not report.get('flow_step')
            or report.get('version')!='8.6.0' or not _plain(report.get('argv'))
            or json.loads(manifest.read_text(encoding='utf8'))!=json.loads(json.dumps(report))):
        raise ValueError('Expected a successful matching direct run.')
    return {'manifest':digest(manifest),'status':digest(status)}


def _check_inputs(report):
    known={'case.cfg','run_su2.py',report['mesh']}
    if report.get('mesh_boundary')=='boundary.dat':
        known.add('boundary.dat')
    if set(report['sha256'])-known-set(report.get('continuation',{}).get('sha256',{})):
        raise ValueError('Use Solver package for runs requiring additional input files.')


def _last_steps(folder, report):
    """Step counts that a stopped run could continue from, newest first: its last files must follow each other."""
    from .output_names import restart_stem
    spec=report['checkpoint_spec']
    base=folder/restart_stem(report['restart'])
    found=set()
    for path in base.parent.glob(base.name.replace('[','[[]')+'_*.dat'):
        number=path.stem[len(base.name)+1:]
        if number.isdigit() and len(number)>=5:
            found.add(int(number))
    return [n+1 for n in sorted(found,reverse=True)
            if n+1<=spec['steps'] and all(n-k in found for k in range(spec['order']))]


def seal(folder, report, stopped=False):
    """Called once for a newly completed or stopped run, never while discovering previous jobs."""
    proof=_metadata(folder,report,stopped)
    _check_inputs(report)
    for name,checksum in report['sha256'].items():
        if digest(_inside(folder,name))!=checksum:
            raise ValueError(f'Input changed during solve: {name}.')
    dim,count=_dimensions(folder/report['mesh'])
    if stopped:
        # The stop can cut the newest file off. The set before it is then the last whole one.
        problem='The run was stopped before SU2 had written enough time steps to continue.'
        for steps in _last_steps(folder,report)[:3]:
            try:
                proof['files'],proof['steps']=_check_files(folder,report,dim,count,steps),steps
                break
            except (ValueError,OSError) as exc:
                problem=str(exc)
        else:
            raise ValueError(problem)
    else:
        proof['files']=_check_files(folder,report,dim,count)
    with (folder/RECORD).open('x',encoding='utf8') as stream:
        json.dump(proof,stream,indent=2)
    return proof.get('steps',report['checkpoint_spec']['steps'])


def _check_files(folder,report,dim,count,steps=None):
    fields=None
    hashes={}
    for name in _names(report,steps).values():
        columns,checksum=_check_binary(_inside(folder,name),dim,count,report['checkpoint_spec']['solver'])
        if fields is not None and columns!=fields:
            raise ValueError('Checkpoint field layouts differ.')
        fields=columns
        hashes[name]=checksum
    return hashes


def _proof(folder):
    """The checkpoint record, with the step count of a stopped run or None."""
    proof=json.loads(_inside(folder,RECORD).read_text(encoding='utf8'))
    steps=proof.get('steps') if isinstance(proof,dict) else None
    if steps is not None and (type(steps) is not int or steps<1):
        raise ValueError('Invalid checkpoint record.')
    return proof,steps


def stopped_after(folder):
    """Steps from which a stopped run can continue, or None."""
    try:
        return _proof(folder)[1]
    except (OSError,ValueError,RecursionError):
        return None


def checkpoint_hint(series):
    """Inspect the two small control records only. Resume still verifies all inputs."""
    if not series:
        return None, ''
    folder,report,_=series
    spec=report.get('checkpoint_spec')
    if not isinstance(spec,dict) or not isinstance(spec.get('solver'),str):
        return None, ''
    try:
        steps=stopped_after(folder)
        for name in ('manifest.json','case.cfg',*_names(report,steps).values()):
            _inside(folder,name)
        status=_inside(folder,'run-status.json').read_bytes()
        run=json.loads(status.decode('utf8'))
        if not (successful_status(folder,run) if steps is None else stopped_status(run)):
            return None, 'Continue requires a successful matching run. Review run-status.json and any cancellation request.'
        proof=json.loads(_inside(folder,RECORD).read_text(encoding='utf8'))
        if not isinstance(proof,dict) or proof.get('status')!=sha256(status).hexdigest():
            return None, 'Continue unavailable. The run status no longer matches the recorded checkpoint.'
    except (OSError,ValueError,TypeError,KeyError,RecursionError):
        return None, 'Continue unavailable. Review missing or unreadable checkpoint files in Solver package.'
    return dict(spec,steps=spec['steps'] if steps is None else steps), ''


def available(series):
    return checkpoint_hint(series)[0]


def checkpoint_files(folder,report):
    proof,steps=_proof(folder)
    if (not isinstance(proof,dict) or not isinstance(proof.get('files'),dict) or
            any(proof.get(k)!=v for k,v in _metadata(folder,report,steps is not None).items())):
        raise ValueError('The restart file was changed after the run.')
    if set(proof['files'])!=set(_names(report,steps).values()):
        raise ValueError('Incomplete checkpoint file set.')
    checks=dict(proof['files'])
    for key in ('case.cfg',report['mesh']):
        checks[key]=report['sha256'][key]
    if report.get('mesh_boundary')=='boundary.dat':
        checks['boundary.dat']=report['sha256']['boundary.dat']
    return {_inside(folder,name):sha for name,sha in checks.items()}


def continuation(session, project, raw, series, params):
    """Prepare only the clone. A separate stage-time digest check covers each copy."""
    from .job_files import freeze,is_mesh_of
    case=session.case
    spec,problem=checkpoint_hint(series)
    if problem:
        raise ValueError(problem)
    if (not spec or raw is None or case.zone_scopes() or case.get('RESTART_SOL').value
            or params.get('mode')!='direct' or params.get('extras')):
        raise ValueError('Continue requires a verified local fixed-step flow checkpoint and the original mesh.')
    folder,report,_=series
    base=Path(project).resolve()/'SU2Runs'
    if (folder.is_symlink() or base.is_symlink() or folder.resolve().parent!=base or
            not is_mesh_of(report,digest_of(raw))):
        raise ValueError('Continue requires the same project and mesh.')
    checks=checkpoint_files(folder,report)
    count=spec['steps']
    mappings=_names(report,count)
    _check_inputs(report)
    paths={dest:_inside(folder,name) for dest,name in mappings.items()}
    if int(case.get('TIME_ITER').value)<=count:
        raise ValueError(f'Increase TIME_ITER to a total greater than {count} before continuing.')
    final_index=int(case.get('TIME_ITER').value)-1
    if Decimal(str(float(case.get('MAX_TIME').value)))<final_index*Decimal(report['flow_step']):
        raise ValueError('Increase MAX_TIME to cover the last requested physical step.')
    if case.is_set('WINDOW_START_ITER') and int(case.get('WINDOW_START_ITER').value)<count:
        raise ValueError('Set WINDOW_START_ITER at or after the restart index or use Solver package.')
    clone=Session()
    clone.replace(deepcopy(case,{id(case.table):case.table}))
    clone.apply_fields([dict(key=k,value=v,raw=True) for k,v in (
        ('RESTART_SOL','YES'),('RESTART_ITER',str(count)),('SOLUTION_FILENAME',INPUT),
        ('READ_BINARY_RESTART','YES'))])
    files=freeze(clone,project,None,raw,paths,**dict(params,extras=list(paths)))
    previous=_inside(folder,'case.cfg').read_bytes()
    if (sha256(previous).hexdigest()!=report['sha256']['case.cfg']
            or _context(previous)!=_context(files.configs['case.cfg'])
            or files.report.get('flow_step')!=report['flow_step'] or not files.report.get('checkpoint_spec')):
        raise ValueError('Flow settings changed. Keep the original solver, time step and physics to continue.')
    inputs={dst:checks[paths[dst]] for dst in mappings}
    inputs[files.mesh]=report['sha256'][report['mesh']]
    if report.get('mesh_boundary')=='boundary.dat':
        boundary=_inside(folder,'boundary.dat')
        if digest(boundary)!=checks[boundary]:
            raise ValueError('The checkpoint boundary.dat changed. Start a fresh run.')
        inputs['boundary.dat']=checks[boundary]
    files.report['continuation']=dict(source=folder.name,restart_iter=count,sha256=inputs,
                                      step_seconds=report['flow_step'])
    files.report['warnings'].append('Restarted Cur_Time can be run-relative. Use Time_Iter × TIME_STEP '
                                    'for absolute times. Running averages may restart.')
    return files

