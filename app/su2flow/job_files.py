"""Build isolated, reproducible project runs without changing the open configuration."""
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path

from tempfile import mkdtemp

from .staging import prepare,portable,optional_input,leave_out,include
from .output_names import restart_extensions,restart_stem
from . import input_folder,package_checks
from core.source_store import StoredBytes
from core.su2model.package import mesh_file_name

def digest(path):
    h=sha256()
    with path.open('rb') as f:
        for part in iter(lambda:f.read(1024*1024),b''):
            h.update(part)
    return h.hexdigest()

def linux_text(read,write):
    """Copy with LF line ends when the content is text. Returns the checksums of the source and of the copy.

    SU2 on Linux takes the CR of a Windows line end as a part of the line, and then rejects .mlp files and
    meshes with an FFD box. A binary file has a zero byte near its start and stays as it is."""
    source,copy=sha256(),sha256()
    part=read(1024*1024)
    text=b'\0' not in part
    while part:
        if text and part.endswith(b'\r'):       # its LF may be in the next part
            part+=read(1)
        source.update(part)
        if text:
            part=part.replace(b'\r\n',b'\n')
        copy.update(part)
        write(part)
        part=read(1024*1024)
    return source.hexdigest(),copy.hexdigest()

class Parts:
    """read(size) for bytes and for stored bytes."""
    def __init__(self,data):
        self.data,self.at=data,0

    def read(self,size):
        part=self.data[self.at:self.at+size]
        self.at+=len(part)
        return part

def input_hashes(report,name):
    """The checksums of a run input: as it lies in the run folder, and as it was before its line ends changed."""
    return [table[name] for table in (report['sha256'],report.get('source_sha256',{})) if name in table]

def is_mesh_of(report,digest):
    """True when a mesh with this checksum is the one of the run."""
    return digest in input_hashes(report,report['mesh'])

@dataclass
class JobFiles:
    project: Path
    report: dict
    configs: dict
    inputs: dict
    restart: str
    mesh: str
    boundaries: dict
    readers: tuple = ()     # input files to read before the start, from config_rules_files.plan
    folder: Path | None = None      # the case input folder, if one was read. Never written to the run.
    from_folder: tuple = ()         # the inputs read from it

    def stage(self):
        from .config_rules_files import verify_jobs
        verify_jobs(self.readers,self.report,{**self.configs,**self.inputs})    # before a folder is made
        base=self.project/'SU2Runs'
        if base.resolve().parent!=self.project.resolve() or base.is_symlink():
            raise ValueError('Run folder must be inside the current project.')
        base.mkdir(exist_ok=True)
        folder=Path(mkdtemp(dir=base,prefix=datetime.now().strftime('%Y%m%d-%H%M%S-')))
        checks,sources={},{}
        for name,data in {**self.configs,**self.inputs}.items():
            target=folder/name
            if not target.resolve().is_relative_to(folder.resolve()):
                raise ValueError('Input outside the job folder.')
            target.parent.mkdir(parents=True,exist_ok=True)
            with target.open('xb') as stream:
                if isinstance(data,(bytes,StoredBytes)):

                    before,checks[name]=linux_text(Parts(data).read,stream.write)
                else:
                    with data.open('rb') as source:
                        before,checks[name]=linux_text(source.read,stream.write)
            if before!=checks[name]:
                sources[name]=before
        for name,expected in self.report.get('continuation',{}).get('sha256',{}).items():
            if name=='boundary.dat' and self.report.get('mesh_boundary')==name:
                continue  # Compared below, after generating from the staged mesh.
            if expected not in (checks.get(name),sources.get(name)):
                raise ValueError(f'Continuation input changed: {name}. The solver was not started.')
        self.report['warnings'].extend(input_folder.changed(base,checks,self.from_folder,sources))
        self.report.update(sha256=checks,mesh=self.mesh,restart=self.restart)
        if sources:
            self.report['source_sha256']=sources
        package_checks.attach(self.report,self.boundaries,lambda name:(folder/name).open('rb'))
        from . import mesh_export
        sidecar=mesh_export.generate(self.report,self.boundaries,lambda name:(folder/name).open('rb'))
        if sidecar is not None:
            with (folder/mesh_export.NAME).open('xb') as stream:
                stream.write(sidecar)
            checks[mesh_export.NAME]=sha256(sidecar).hexdigest()
        expected=self.report.get('continuation',{}).get('sha256',{})
        if mesh_export.NAME in expected and checks.get(mesh_export.NAME)!=expected[mesh_export.NAME]:
            raise ValueError('Continuation input changed: boundary.dat. The solver was not started.')
        (folder/'manifest.json').write_text(json.dumps(self.report,indent=2),encoding='utf8')
        return folder

def freeze(session,project,source=None,mesh_bytes=None,restart_input=None,chosen=False,remember=True,start_from=None,**params):
    """``source`` is the folder of the configuration or mesh. ``chosen`` means it was selected for this run."""
    case=session.case
    if params.get('mode')!='deformation' and not case.is_set('SOLVER','master'):
        raise ValueError('Select a solver before starting a run.')
    report,configs=prepare(session,**params)
    if report['errors']:
        raise ValueError('\n'.join(report['errors']))
    from . import force_output,step_save
    written=step_save.add(session,configs,report)
    force_output.add(written,configs,report)
    if report['mode']=='direct' and step_save.ends_with_a_step(written.case):
        report['step_stop']=True        # run_su2.supervise lets the running time step end first
    configs['run_su2.py']=Path(__file__).with_name('run_su2.py').read_bytes()
    fmt=case.get('MESH_FORMAT').value
    name=portable(mesh_file_name(case.get('MESH_FILENAME').value,fmt)) if fmt not in ('BOX','RECTANGLE') else ''
    from .zone_meshes import staged
    embedded=staged(case,mesh_bytes)
    if embedded:
        name=''
    inputs={}
    outside=[]
    if report['mode']=='adjoint' or start_from is not None:
        from . import adjoint_start
        mesh=adjoint_start.mesh_file(case,name,source,chosen,project)
        restart_input=adjoint_start.attach(report,session,project,mesh_bytes,adjoint_start.mesh_digest(mesh_bytes,mesh),
                                           start_from,source if chosen else None)
    for filename in dict.fromkeys((*report['inputs'],*report.get('optional_inputs',()))):
        if optional_input(report,filename) and not input_folder.candidates(case,filename,source,chosen,project):
            leave_out(report,filename)
            continue
        include(report,filename)
        if filename in ('console.log','cancel.request','run-status.json'):
            raise ValueError(f'Reserved runtime file {filename}')
        if filename in embedded:
            inputs[filename]=embedded[filename]
        elif mesh_bytes is not None and filename==name and fmt=='SU2':
            inputs[filename]=mesh_bytes
        elif isinstance(restart_input,dict) and filename in restart_input:
            inputs[filename]=restart_input[filename]
        elif isinstance(restart_input,tuple) and filename==restart_input[0]:
            inputs[filename]=restart_input[1]
        else:
            inputs[filename]=None       # keeps the order of the report
            outside.append(filename)
    found=input_folder.locate(case,outside,source,chosen,project) if outside else {}
    inputs.update(found)
    folder=input_folder.main_folder(found)
    if remember:
        if chosen and source:
            input_folder.remember(case,source,chosen)
        input_folder.keep(case,found)
    if case.zone_scopes() and not case.get('TIME_DOMAIN').value and report['mode']=='direct':
        report['zone_restarts']=[portable(case.get('RESTART_FILENAME',scope).value or 'restart')
                                 for scope in case.zone_scopes()]
        # SU2 adds the zone number only with this option (CConfig.cpp 9010-9011).
        report['zone_numbered']=[case.get('MULTIZONE_ADAPT_FILENAME',scope).value is not False
                                 for scope in case.zone_scopes()]
        if any(case.get('DEFORM_MESH',scope).value for scope in case.zone_scopes()):
            report['zone_volumes']=[portable(case.get('VOLUME_FILENAME',scope).value or 'flow')
                                    for scope in case.zone_scopes()]
    from .motion_inputs import moves
    if (report['mode']=='direct' and not case.zone_scopes() and fmt=='SU2'
            and case.get('TIME_DOMAIN').value
            and (not case.get('RESTART_SOL').value or isinstance(restart_input,dict))
            and not case.get('DEFORM_MESH').value and not moves(case)
            and case.get('GRID_MOVEMENT').value=='NONE' and not float(case.get('UNST_CFL_NUMBER').value)
            and float(case.get('TIME_STEP').value)>0):
        from .inlet import SOLVERS
        step=str(float(case.get('TIME_STEP').value))
        if case.get('SOLVER').value=='HEAT_EQUATION':
            report['heat_step']=step
        elif report['argv']==['python3','-I','inlet_driver.py']:
            report['inlet_step']=step
        elif report['argv']==['python3','-I','wrapper_driver.py']:
            # Its frames load. Continue uses flow_step, so it does not offer these runs.
            if case.get('SOLVER').value in SOLVERS:
                report['wrapper_step']=step
        elif (case.get('SOLVER').value in (*SOLVERS,'FEM_EULER','FEM_NAVIER_STOKES','FEM_LES') and case.get('MATH_PROBLEM').value=='DIRECT'
              and case.get('TIME_MARCHING').value in ('DUAL_TIME_STEPPING-1ST_ORDER',
                                                      'DUAL_TIME_STEPPING-2ND_ORDER','TIME_STEPPING')):
            report['flow_step']=step
    from . import run_times,zone_restart
    from .transient_restart import _plain as plain
    if report['mode']=='direct' and (times:=run_times.plan(case)):
        report['time_frames']=times
    restart=portable(case.get('RESTART_FILENAME').value or 'restart')
    if 'flow_step' in report:
        from .transient_restart import configure
        configure(report,case,restart)
    if (report['mode']=='direct' and 'checkpoint_spec' not in report and (case.zone_scopes() or plain(report['argv']))
            and (levels:=zone_restart.levels(case))):
        report['zone_steps']=levels
    from .config_rules_files import plan
    return JobFiles(Path(project),report,configs,inputs,restart,name,package_checks.snapshot(case),
                    tuple(plan(case,report['mode'],report['inputs'])),folder,tuple(outside))

def is_output(folder, report, path):
    """Do not present an unchanged staged input as solver output."""
    if path.is_symlink() or not path.is_file() or not path.stat().st_size:
        return False
    root = folder.resolve()
    resolved = path.resolve()
    if not resolved.is_relative_to(root):
        return False
    relative = resolved.relative_to(root)
    checks = report.get('sha256', {})
    expected = checks.get(relative.as_posix())
    if expected is None and Path('A') == Path('a'):
        expected = next((sha for key,sha in checks.items() if Path(key) == relative),None)
    if expected is not None:
        return digest(path) != expected
    return not any(Path(name)==relative for name in report.get('inputs',{}))


def fixed_frames(folder,report):
    """Read the actual file indices, including gaps caused by OUTPUT_WRT_FREQ."""
    import re
    from . import run_times
    from .series import timeline
    from .motion_frames import discover,volume_only
    if volume_only(report) and report['fixed_volumes']['step'] is None:
        return []
    if 'motion_series' in report or volume_only(report):
        return discover(folder,report)
    times=run_times.of_run(folder,report)
    if report.get('mode')!='direct' or not times or 'zones' in times:
        return []
    dt=run_times.step_of(times)
    base=folder/restart_stem(report['restart'])
    if not base.parent.resolve().is_relative_to(folder.resolve()) or not base.parent.is_dir():
        return []
    pattern=re.compile(re.escape(base.name)+r'_([0-9]{5,})\.(dat|csv)')
    groups={ext:[] for ext in restart_extensions(report)}
    for path in base.parent.iterdir():
        match=pattern.fullmatch(path.name)
        if match and path.suffix in groups and is_output(folder,report,path):
            groups[path.suffix].append((dt*int(match[1]),path))
    found=(run_times.finished(folder,rows) for rows in groups.values() if rows)
    return next((timeline(rows) for rows in found if rows),[])


heat_frames=fixed_frames


def result_file(folder,report):
    from .motion_frames import volume_only
    if (not report or report['mode']!='direct' or volume_only(report)
            or 'motion_series' in report or report.get('time_domain')):
        return None
    try:
        base=restart_stem(report['restart'])
        extensions=restart_extensions(report)
    except (KeyError,ValueError):
        return None
    for ext in extensions:
        path=folder/(base+ext)
        if is_output(folder,report,path):
            return path
    return None

def matching_zones(report,raw):
    """Check shared and separate meshes with the same zone order used at staging."""
    from .zone_meshes import combined,unpack
    checks=report.get('boundary_check',{}).get('zones',{})
    if report.get('mode')!='direct' or not raw or not isinstance(checks,dict) or len(checks)<2:
        return False
    meshes=list(unpack(raw).items()) if combined(raw) else None
    if meshes is not None and len(meshes)!=len(checks):
        return False
    shared_hash=sha256(raw).hexdigest() if meshes is None else None
    for i in range(len(checks)):
        checked=checks.get(f'zone:{i}',{})
        if meshes is not None:
            mesh,data=meshes[i]
            if checked.get('mesh')!=mesh:
                return False
            expected=sha256(data).hexdigest()
        else:
            expected=shared_hash
        if expected not in (checked.get('sha256'),report.get('source_sha256',{}).get(checked.get('mesh'))):
            return False
    return True


def zone_results(folder,report,raw):
    """Never mix restart files and VTM volumes within the same set."""
    if not matching_zones(report,raw):
        return None
    if report.get('time_domain') or 'time_frames' in report:
        from . import run_times,zone_multiblock
        found=zone_multiblock.discover(folder,report) if report.get('zone_multiblock') else None
        if found:
            return found
        rows=run_times.zone_frames(folder,report)
        return zone_multiblock.ZonePaths(rows[-1][1],rows,None,
                                         dict(moving=run_times.of_run(folder,report)['zones']['moving'])) if rows else None
    moving='zone_volumes' in report
    names=report.get('zone_volumes' if moving else 'zone_restarts')
    suffixes=('.vtu','.vtk') if moving else ('.dat','.csv')
    vtm=report.get('zone_multiblock')
    if vtm and (names is None or vtm.get('step') is not None or vtm.get('moving')):
        from .zone_multiblock import discover
        return discover(folder,report)
    if not isinstance(names,list) or len(names)!=len(report['boundary_check']['zones']):
        return None
    paths={}
    for i,name in enumerate(names):
        stem=portable(name) if moving else restart_stem(name)
        tail=f'_{i}' if (report.get('zone_numbered') or [True]*len(names))[i] else ''
        candidates=[folder/f'{stem}{tail}{suffix}' for suffix in suffixes]
        existing=[p for p in candidates if is_output(folder,report,p)]
        if len(existing)!=1:
            if vtm:
                from .zone_multiblock import discover
                return discover(folder,report)
            return None
        paths[f'zone{i}']=existing[0]
    return paths

