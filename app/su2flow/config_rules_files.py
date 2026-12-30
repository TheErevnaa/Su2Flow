"""Read the auxiliary input files the way SU2 8.6.0 reads them, before a run starts.

``plan`` lists the readers of a configuration. ``check`` opens the staged files. A file that SU2
stops on, or whose values it would read as zero or as stale numbers, is an error. Anything that SU2
accepts but the user should know is a note.
"""
from io import TextIOWrapper
import re
import struct

from .config_rules import _Values,_names

MAGIC=535532                    # option_structure.hpp, SU2_RESTART_MAGIC_NUMBER
HEADER=5                        # option_structure.hpp 219
NAME=33                         # option_structure.hpp 205
LIBRARY=('Density','Energy','s','dsdrho_e','dsde','d2sdrho2','d2sdedrho','d2sde2')
NUMBER=re.compile(r'\s*([+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?)')
FLOW=('EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS')


class _Lines:
    """getline, with the end of the file made visible."""
    def __init__(self,raw):
        self.stream=TextIOWrapper(raw,encoding='latin-1',newline='\n')
        self.number=0

    def get(self):
        line=self.stream.readline()
        if not line:
            return None
        self.number+=1
        return line.rstrip('\r\n')

    def need(self,what):
        line=self.get()
        if line is None:
            raise ValueError(f'the file ends before {what}.')
        return line

    def filled(self):
        """GetNextNonEmptyLine of the table reader."""
        while True:
            line=self.get()
            if line is None or line.rstrip():
                return line if line is None else line.rstrip()


def _numbers(line,count):
    """The first ``count`` numbers of a line as a C++ stream reads them, or None."""
    values,at=[],0
    while len(values)<count:
        match=NUMBER.match(line,at)
        if match is None:
            return None
        values.append(float(match[1]))
        at=match.end()
    return values


def _count(text):
    match=re.match(r'\s*([+-]?\d+)',text)
    return int(match[1]) if match else 0


def _tagged(lines,tag):
    """SU2 drops as many characters as the tag has, without comparing them."""
    return lines.need(tag)[len(tag):]


def _dimension(case,scope):
    value=case.mesh_dimension(scope)
    return int(value) if value in (2,3) else None


def structural_name(case,scope,key):
    """The name that SU2 opens for inlet profiles, prestretch and reference geometry files."""
    name=case.get(key,scope).value
    if not name:
        return name
    if key=='INLET_FILENAME':
        from .species_profiles import opened_name
        return opened_name(case,scope)
    zones=case.zone_scopes()
    if key=='REFERENCE_GEOMETRY_FILENAME':       # CFEASolver.cpp 480-484
        return f'{name}_{zones.index(scope)}.csv' if zones else (
            f'{name}_0.csv' if case.get('MULTIZONE').value is True else f'{name}.csv')
    if key=='PRESTRETCH_FILENAME' and len(zones)>1:     # CFEASolver.cpp 405-409
        return f'{name}_{zones.index(scope)}.dat'
    return name


def extra_consumers(case,scope):
    """Files SU2 reads that have a default name or no option at all."""
    get=_Values(case,scope)
    keys=set()
    names=[]
    if get.yes('SPECIFIED_INLET_PROFILE') and get.rows('MARKER_SUPERSONIC_INLET'):
        keys.add('INLET_FILENAME')               # CDriver.cpp 1110
    if get('SOLVER')=='ELASTICITY':
        if get.yes('PRESTRETCH'):
            keys.add('PRESTRETCH_FILENAME')
        if get.yes('REFERENCE_GEOMETRY'):
            keys.add('REFERENCE_GEOMETRY_FILENAME')
        if get.yes('TOPOLOGY_OPTIMIZATION'):
            keys.add('FEA_FILENAME')             # CFEASolver.cpp 313-314
    if get('SOLVER') in FLOW and get.yes('WIND_GUST') and get('GUST_TYPE')=='VORTEX':
        names.append('vortex_distribution.txt')  # CFluidIteration.cpp 621
    return keys,names


def plan(case,mode,needs):
    """One entry per file and reader. ``needs`` is the input list of the preflight report."""
    jobs=[]
    zones=case.zone_scopes()

    def add(kind,scope,name,**settings):
        if isinstance(name,str) and name in needs:
            jobs.append(dict(kind=kind,scope=scope,name=name,**settings))
    if mode in ('deformation','optimization'):
        variables=_design(case,mode)
        if variables and variables[0][0].startswith('FFD_') and variables[0][0]!='FFD_SETTING':
            get=_Values(case,'master')
            settings=dict(variables=variables,mode=get('FFD_CONTINUITY'),blending=get('FFD_BLENDING'),
                          polar=get('FFD_COORD_SYSTEM')=='POLAR',
                          planes={axis:tuple(map(float,get.rows('FFD_FIX_'+axis.upper()))) for axis in 'ijk'})
            meshes={}                            # SU2_DEF moves every zone with the same variables
            for scope in zones or ['master']:
                if case.get('MESH_FORMAT',scope).value=='SU2' and 'DV_KIND' not in (case.keys(scope) if zones else ()):
                    meshes.setdefault(_mesh(case,scope),scope)
            for name,scope in meshes.items():
                add('ffd',scope,name,**settings)
            if mode=='optimization':             # each design point deforms its own mesh, SU2/eval/functions.py 535-537,657-659
                for name in dict.fromkeys(map(str,get.rows('MULTIPOINT_MESH_FILENAME'))):
                    if name not in meshes:
                        add('ffd','master',name,advice=True,**settings)
    if mode=='deformation':
        return jobs
    points='SU2' if not zones and case.get('MESH_FORMAT').value=='SU2' else None
    mesh=_mesh(case) if points else None
    for scope in zones or ['master']:
        get=_Values(case,scope)
        dim=_dimension(case,scope)
        solver=get('SOLVER')
        inlets=_names(get,('MARKER_INLET','MARKER_SUPERSONIC_INLET'))
        if get.yes('SPECIFIED_INLET_PROFILE') and inlets:
            turbulence={'SA':1,'SST':2}.get(get('KIND_TURB_MODEL'),0) if solver in ('RANS','INC_RANS') else 0
            species=len(get.rows('SPECIES_INIT')) if get('KIND_SCALAR_MODEL') not in (None,'NONE') else 0
            add('inlet',scope,structural_name(case,scope,'INLET_FILENAME'),markers=inlets,
                columns=2*dim+2+turbulence+species if dim else None,nemo=str(solver).startswith('NEMO'))
        if get.rows('MARKER_ACTDISK'):
            if get('ACTDISK_TYPE')=='VARIABLE_LOAD':
                add('disk',scope,get('ACTDISK_FILENAME'),dim=dim,
                    pairs=[(row.marker,row.partner) for row in get.rows('MARKER_ACTDISK')])
            elif get('ACTDISK_TYPE')=='BLADE_ELEMENT':
                add('blade',scope,get('BEM_PROP_FILENAME'))
        if get('FLUID_MODEL') in ('DATADRIVEN_FLUID','FLUID_FLAMELET'):
            files=get.rows('FILENAMES_INTERPOLATOR')
            if get('INTERPOLATION_METHOD')=='LUT' and files:
                from .chemistry_inputs import table_variables
                names=LIBRARY if get('FLUID_MODEL')=='DATADRIVEN_FLUID' else table_variables(case,scope)
                add('table',scope,files[0],variables=tuple(map(str,names)))
            elif get('INTERPOLATION_METHOD')=='MLP':     # MLPCpp reads every file, CDataDrivenFluid.cpp 52
                from .chemistry_inputs import table_variables
                named=tuple(dict.fromkeys(map(str,files)))
                inputs=set(map(str,get.rows('CONTROLLING_VARIABLE_NAMES')))
                wanted=(tuple(name for name in map(str,table_variables(case,scope)) if name not in inputs)
                        if get('FLUID_MODEL')=='FLUID_FLAMELET' else ())
                for i,name in enumerate(named):
                    # The networks share the outputs, so the last one compares them all.
                    add('network',scope,name,files=named,variables=wanted if i==len(named)-1 else ())
        if get('FLUID_MODEL')=='FLUID_CANTERA':
            add('mechanism',scope,get('CANTERA_MECHANISM_FILE'),phase=str(get('CANTERA_PHASE_NAME') or ''),
                species=tuple(map(str,get.rows('CANTERA_SPECIES_NAMES'))),count=len(get.rows('SPECIES_INIT'))+1)
        if get('FLUID_MODEL')=='MUTATIONPP':
            add('mixture',scope,f"{get('GAS_MODEL')}.xml")
        if solver=='ELASTICITY':
            topology=get.yes('TOPOLOGY_OPTIMIZATION')
            add('elements',scope,get('FEA_FILENAME'),mesh=mesh,
                columns=6 if topology else 5 if get.yes('FEA_ADVANCED_MODE') else 2)
            if get.yes('PRESTRETCH'):
                add('prestretch',scope,structural_name(case,scope,'PRESTRETCH_FILENAME'),mesh=mesh,dim=dim)
            if get.yes('REFERENCE_GEOMETRY'):
                add('reference',scope,structural_name(case,scope,'REFERENCE_GEOMETRY_FILENAME'),mesh=mesh,dim=dim)
        if extra_consumers(case,scope)[1]:
            add('vortex',scope,'vortex_distribution.txt')
        from .motion_inputs import jobs as motion_jobs
        jobs.extend(motion_jobs(case,scope,mode,needs,mesh))
        fem=str(solver).startswith('FEM_')
        for name,reasons in needs.items():
            if any(reason in (scope+' restart',scope+' primal solution') for reason in reasons):
                add('restart',scope,name,binary=get.yes('READ_BINARY_RESTART'),mesh=None if fem else mesh,
                    turbulence=get('KIND_TURB_MODEL') if solver in ('RANS','INC_RANS') else None)
    return jobs


def _mesh(case,scope='master'):
    from core.su2model.package import mesh_file_name
    return mesh_file_name(case.get('MESH_FILENAME',scope).value,case.get('MESH_FORMAT',scope).value)


def _design(case,mode):
    """(kind, parameters) of the design variables this run uses."""
    get=_Values(case,'master')
    if mode=='deformation':
        kinds=[str(kind) for kind in get.rows('DV_KIND')]
        params=get.rows('DV_PARAM')
    else:
        rows=get.rows('DEFINITION_DV')
        kinds=[str(getattr(row,'kind','')) for row in rows]
        params=[getattr(row,'params',()) for row in rows]
    return tuple((kind,tuple(row) if isinstance(row,(tuple,list)) else ()) for kind,row in zip(kinds,params))


def _scan_mesh(raw):
    """Counts from a native SU2 mesh, without keeping it in memory. ffd_boxes reads the FFD section."""
    found=dict(points=None,elements=None)
    for line in raw:
        # Data rows start with a digit or white space.
        if not line[:1].isalpha():
            continue
        key,_,value=line.partition(b'=')
        key,text=key.strip(),value.decode('latin-1').strip()
        if key==b'NPOIN' and found['points'] is None:
            found['points']=_count(text)
        elif key==b'NELEM' and found['elements'] is None:
            found['elements']=_count(text)
    return found


def _inlet(job,raw,facts):
    """CMarkerProfileReaderFVM.cpp 75-195."""
    lines=_Lines(raw)
    while True:
        line=lines.get()
        if line is None:
            raise ValueError('no NMARK= line was found.')
        if 'NMARK=' in line:
            break
    total=_count(line[6:])
    if total<1:
        raise ValueError(f'line {lines.number} must start with NMARK= and the number of profiles.')
    notes,tags,headers=[],[],set()
    short=0
    for _ in range(total):
        tag=re.sub(r'[ \r\n]','',_tagged(lines,'MARKER_TAG='))
        rows,columns=_count(_tagged(lines,'NROW=')),_count(_tagged(lines,'NCOL='))
        if rows<1 or columns<1:
            raise ValueError(f'the lines after MARKER_TAG= {tag} must be NROW= and NCOL= with positive numbers.')
        line=lines.need(f'the data of {tag}')
        header=line.startswith('# COORD')
        headers.add(header)
        for row in range(rows):
            if header or row:
                line=lines.need(f'row {row+1} of {rows} for {tag}')
            short+=_numbers(line,columns) is None
        tags.append(tag)
        if tag in job['markers'] and job['columns'] and columns!=job['columns']:
            notes.append(f'{tag} has {columns} columns. This case uses {job["columns"]} '
                         '(coordinates, two inlet values, direction, turbulence, species).')
    if len(headers)>1:
        raise ValueError('give every profile a "# COORD" header line, or none. The solver applies one choice to all.')
    if short:
        notes.append(f'{short} rows hold fewer numbers than NCOL. The solver reads the missing ones as zero.')
    missing=sorted(set(job['markers'])-set(tags))
    if missing:
        text=f'no profile for {", ".join(missing)}. '
        if not job.get('nemo'):          # CDriver.cpp 1103-1149, CFVMFlowSolverBase.inl 112-120
            from .profile_shapes import MAKER
            action=(' Open the boundary window of an inlet with a built profile and press OK. This makes the file again.'
                    if MAKER.fullmatch(job['name']) else '')
            raise ValueError(text+'The solver leaves the flow values of these inlets at zero.'+action)
        notes.append(text[0].upper()+text[1:]+'NEMO supersonic inlets use MARKER_SUPERSONIC_INLET.')
    return notes


def _disk(job,raw,facts):
    """CEulerSolver.cpp 4175-4245."""
    lines=_Lines(raw)
    dim=job['dim'] or 1
    found=set()
    while (line:=lines.get()) is not None:
        if 'MARKER_ACTDISK=' not in line:
            continue
        names=line[15:].split()[:2]
        if len(names)<2:
            raise ValueError(f'line {lines.number} must read MARKER_ACTDISK= inlet outlet, separated by spaces.')
        if not any(set(names)&set(pair) for pair in job['pairs']):
            continue
        found.update(names)
        for tag,count in (('CENTER=',dim),('AXIS=',dim),('RADIUS=',1),('ADV_RATIO=',1)):
            if _numbers(_tagged(lines,tag),count) is None:
                raise ValueError(f'line {lines.number} must start with {tag} and {count} number(s).')
        rows=_count(_tagged(lines,'NROW='))
        if rows<1:
            raise ValueError(f'line {lines.number} must start with NROW= and a positive number.')
        lines.need('the column header')
        for row in range(rows):
            if _numbers(lines.need(f'row {row+1} of {rows}'),4) is None:
                raise ValueError(f'line {lines.number} needs four numbers: r/R, dCT, dCP, dCR.')
    missing=[' / '.join(map(str,pair)) for pair in job['pairs'] if not set(pair)&found]
    return [f'No data for the disk {name}.' for name in missing]


def _blade(job,raw,facts):
    """CEulerSolver.cpp 4413-4470."""
    lines=_Lines(raw)
    lines.need('the title')
    for name in ('the number of blades','the diameter','the hub radius','the blade angle at 75 % radius'):
        if _numbers(lines.need(name),1) is None:
            raise ValueError(f'line {lines.number} must start with {name}.')
    lines.need('the section header')
    counts=_numbers(lines.need('the section and angle counts'),2)
    if counts is None or min(counts)<1:
        raise ValueError(f'line {lines.number} needs the numbers of sections and angles of attack.')
    sections,angles=map(int,counts)
    lines.need('the section table header')
    for row in range(sections):
        if _numbers(lines.need(f'section {row+1} of {sections}'),4) is None:
            raise ValueError(f'line {lines.number} needs four numbers: section, radius, chord, angle.')
    for section in range(sections):
        lines.need(f'the polar header of section {section+1}')
        for row in range(angles):
            if _numbers(lines.need(f'angle {row+1} of section {section+1}'),3) is None:
                raise ValueError(f'line {lines.number} needs three numbers: angle, lift, drag.')
    return []


def _flag(lines,line,flag):
    while line is None or flag not in line:
        line=lines.get()
        if line is None:
            raise ValueError(f'{flag} was not found.')


def _table(job,raw,facts):
    """CFileReaderLUT.cpp 37-325."""
    lines=_Lines(raw)
    _flag(lines,'','<Header>')
    levels,flat=None,True
    counts={'[Number of points]':None,'[Number of triangles]':None,'[Number of hull points]':None}
    variables,names=0,[]

    def integer(what):
        line=lines.filled()
        if line is None or not re.match(r'\s*[+-]?\d',line):
            raise ValueError(f'{what} needs a whole number (line {lines.number}).')
        return _count(line)
    while (line:=lines.filled()) is not None and line!='</Header>':
        if line=='[Version]':
            version=lines.filled()
            if version not in ('1.0.1','1.1.0'):
                raise ValueError(f'table version {version} is not supported. The solver reads 1.0.1 and 1.1.0.')
            flat=version=='1.0.1'
            if flat:
                levels=1
        elif line=='[Number of table levels]':
            levels=integer(line)
        elif line in counts:
            if levels is None:
                raise ValueError(f'{line} comes before the number of table levels.')
            counts[line]=[integer(line) for _ in range(levels)]
        elif line=='[Table levels]':
            values=[_numbers(lines.filled() or '',1) for _ in range(levels or 0)]
            if None in values:
                raise ValueError('[Table levels] needs one number per level.')
            if any(a>=b for a,b in zip(values,values[1:])):
                raise ValueError('table levels must be ascending without duplicates.')
        elif line=='[Number of variables]':
            variables=integer(line)
        elif line=='[Variable names]':
            names=[(lines.filled() or '').split(':',1)[-1] for _ in range(variables)]
    if line is None:
        raise ValueError('</Header> was not found.')
    if not variables or any(value is None or 0 in value for value in counts.values()):
        raise ValueError('the numbers of points, triangles, hull points and variables must be given and not zero.')
    if len(names)!=variables:
        raise ValueError(f'{variables} variables are announced and {len(names)} are named.')
    missing=[name for name in job['variables'] if name not in names]
    if missing:
        raise ValueError(f'the table has no variable {", ".join(missing)}.')
    for block,key,width in (('Data','[Number of points]',variables),('Connectivity','[Number of triangles]',3),
                            ('Hull','[Number of hull points]',1)):
        _flag(lines,None,f'<{block}>')
        seen,level=[0],0
        while (line:=lines.filled()) is not None and line!=f'</{block}>':
            if line=='<Level>':
                continue
            if line=='</Level>':
                seen.append(0)
                continue
            if _numbers(line,width) is None:
                raise ValueError(f'line {lines.number} in <{block}> needs {width} number(s).')
            seen[-1]+=1
        if line is None:
            raise ValueError(f'</{block}> was not found.')
        seen=seen[:1] if flat else seen[:-1]
        if seen!=counts[key]:
            raise ValueError(f'<{block}> holds {seen} rows and the header announces {counts[key]}.')
    return []


TURBULENCE=dict(SA=('nu_tilde',),SST=('turb_kin_energy','omega'))       # CFlowOutput.cpp 1356-1381
UNSUITABLE='The solver reads the turbulence values by their position in the file'


def _turbulence(job,names):
    """CTurbSolver::LoadRestart takes the columns after the flow variables and does not look at their names."""
    wanted=job.get('turbulence')
    if wanted not in TURBULENCE:
        return []           # SU2 leaves out the turbulence values of a laminar or inviscid run
    names={name.strip(' "\r\n').lower() for name in names}
    if names.issuperset(TURBULENCE[wanted]):
        return []
    found=next((model for model,fields in TURBULENCE.items() if names.issuperset(fields)),None)
    if found:
        text=f'It comes from a run with the {found} turbulence model, and this case uses {wanted}.'
    elif 'momentum_x' in names or 'velocity_x' in names:        # the names that SU2 8.6.0 writes
        text=f'It holds no turbulence values, and this case uses the {wanted} turbulence model.'
    else:
        return []           # another version with other names
    return [f'{text} {UNSUITABLE}, so the run starts with wrong ones and gives no error. '
            f'Use a file of a run with {wanted}, or set RESTART_SOL= NO in a direct run.']


def unsuitable_restart(warnings):
    """The warnings about restart files that a start from the window asks about."""
    return [text for text in warnings if UNSUITABLE in text]


def _restart(job,raw,facts):
    """CSolver.cpp 2996-3395 and 3397-3407."""
    if len(job['name'].encode())>99:
        raise ValueError('the file name is longer than the 99 characters the solver can hold (CSolver.cpp 2996).')
    points=facts.get('points')
    head=raw.read(4*HEADER)
    magic=struct.unpack('<i',head[:4])[0] if len(head)>=4 else None
    if job['binary']:
        if magic!=MAGIC or len(head)<4*HEADER:
            raise ValueError('this is not a binary file. For a CSV file set READ_BINARY_RESTART= NO.')
        _,fields,rows,precision,_=struct.unpack('<5i',head)
        if precision not in (0,1,4,8):
            raise ValueError('the header has an invalid number precision.')
        size=8 if precision in (0,1) else precision
        left=NAME*fields+fields*rows*size
        if fields<1 or rows<1:
            raise ValueError('the header has no fields or points.')
        table=raw.read(min(left,NAME*fields,1<<20))
        left-=len(table)
        notes=_turbulence(job,[table[i:i+NAME].split(b'\0',1)[0].decode('utf8','replace')
                               for i in range(0,len(table),NAME)])
        while left>0 and (block:=raw.read(min(left,1<<20))):
            left-=len(block)
        if left:
            raise ValueError('the file is shorter than its header says. It may be an incomplete copy.')
        if points and rows!=points:
            ranks=facts['ranks']
            if ranks>1 and ranks%2:
                raise ValueError(f'it holds {rows} points and the mesh {points}. The solver interpolates it only with one rank '
                                 'or an even number of ranks (CSolver.cpp 3402).')
            notes.append(f'It holds {rows} points and the mesh {points}. The solver interpolates it to this mesh.')
        return notes
    if magic==MAGIC:
        raise ValueError('this is a binary file. Set READ_BINARY_RESTART= YES.')
    raw.seek(0)
    lines=_Lines(raw)
    names=lines.need('the header').split(',')
    fields=len(names)
    if fields<2:
        raise ValueError('the first line is not a CSV header.')
    rows=0
    while (points is None or rows<points) and (line:=lines.get()) is not None:
        if line.count(',')<fields-1:
            if points is None:
                break           # Metadata lines may follow the points.
            raise ValueError(f'line {lines.number} has fewer values than the header.')
        rows+=1
    if points and rows<points:
        raise ValueError(f'it holds {rows} points and the mesh {points}. The solver interpolates only binary files.')
    return _turbulence(job,names)


def _rows(job,raw,total,parse,what):
    lines=_Lines(raw)
    lines.need('the header')
    row=0
    while total is None or row<total:
        line=lines.get()
        if line is None:
            break
        if not parse(line):
            if total is None and not line.strip():
                break
            raise ValueError(f'line {lines.number} needs {what}.')
        row+=1
    if total and row<total:
        raise ValueError(f'it has {row} data rows and the mesh needs {total}.')
    return []


def _elements(job,raw,facts):
    return _rows(job,raw,facts.get('elements'),lambda line:_numbers(line,job['columns']) is not None,
                 f'{job["columns"]} numbers, the element index first')


def _prestretch(job,raw,facts):
    dim=job['dim'] or 1
    return _rows(job,raw,facts.get('points'),lambda line:_numbers(line,dim+1) is not None,
                 'one stretch value per direction and the point index')


def _reference(job,raw,facts):
    used={2:(3,4),3:(4,5,6)}.get(job['dim'],())

    def parse(line):
        parts=line.split(',')
        try:
            return all(float(parts[i]) is not None for i in used)
        except (ValueError,IndexError):
            return False
    return _rows(job,raw,facts.get('points'),parse,'comma separated values with the displacements in columns '
                 +' and '.join(str(i+1) for i in used))


def _vortex(job,raw,facts):
    """CFluidIteration.cpp 627-641."""
    lines=_Lines(raw)
    lines.need('the header')
    rows=0
    while (line:=lines.get()) is not None:
        if not line:
            continue
        if _numbers(line,4) is None:
            raise ValueError(f'line {lines.number} needs four numbers: x, y, strength, core radius.')
        rows+=1
    return [] if rows else ['It lists no vortex, so the gust is zero.']


def _ffd(job,raw,facts):
    """The design variables against the boxes of the mesh, CSurfaceMovement.cpp 180-290 and 995-1062."""
    from .ffd_boxes import read,review
    errors,notes=review(read(raw),job['variables'],job['mode'],job['planes'],job['blending'],job['polar'])
    if errors and not job.get('advice'):
        raise ValueError('\n'.join(errors))
    return errors+notes


def _positions(job,raw,facts):
    from .motion_inputs import check_positions
    return check_positions(job,raw,facts['open_input'],facts['cache'])


LIMIT=16<<20


def _text(raw):
    """A whole text file, or None above 16 MB."""
    data=raw.read(LIMIT+1)
    if not data.strip():
        raise ValueError('the file is empty.')
    if data[:2] in (b'\xff\xfe',b'\xfe\xff'):
        return data[:len(data)&~1].decode('utf-16','replace')
    if b'\0' in data:
        raise ValueError('this is not a text file.')
    return None if len(data)>LIMIT else data.decode('utf-8-sig','replace')


def _network_outputs(text):
    """The names below [output names] of an MLPCpp file."""
    lines=[line.strip() for line in text.splitlines()]
    if '[output names]' not in lines:
        return set()
    names=set()
    for line in lines[lines.index('[output names]')+1:]:
        if line.startswith(('[','<')):
            break
        names.add(line)
    return names-{''}


def _network(job,raw,facts):
    """MLPCpp is not part of the SU2 source, so a doubtful layout is a note."""
    text=_text(raw)
    if text is None:
        return []
    absent=[mark for mark in ('<header>','[output names]','</header>','[weights per layer]','[biases per layer]')
            if mark not in text]
    notes=['It has no '+', '.join(absent)+'. Check that this is a complete MLPCpp network.'] if absent else []
    if job['variables']:
        known=_network_outputs(text)
        for name in job['files']:
            stream=facts['open_input'](name) if name!=job['name'] else None
            if stream is not None:
                with stream:
                    known|=_network_outputs(stream.read(LIMIT).decode('utf-8-sig','replace'))
        missing=[name for name in job['variables'] if name not in known]
        if missing:
            notes.append(f'No network of FILENAMES_INTERPOLATOR has the output {", ".join(missing)}, which the solver looks up '
                         '(CFluidFlamelet.cpp 165-250).')
    return notes


def _phase_species(data,phase):
    """Species of a phase, or None when other sections or files take part."""
    listed=phase.get('species','all')
    if 'skip-undeclared-elements' in phase:
        return None
    if listed=='all':
        rows=data.get('species')
        listed=[row.get('name') if isinstance(row,dict) else None for row in rows] if isinstance(rows,list) else None
    return listed if isinstance(listed,list) and all(isinstance(name,str) for name in listed) else None


def _mechanism(job,raw,facts):
    """CFluidCantera.cpp 40-111. A valid file that this reader cannot follow is a note."""
    import yaml
    if job['name'].lower().endswith(('.cti','.xml')):
        return ['Current Cantera versions read YAML mechanisms only. Convert this file if the solver refuses it.']
    text=_text(raw)
    if text is None:
        return ['It is larger than 16 MB, so its phases and species were not checked.']
    try:
        data=yaml.load(text,Loader=getattr(yaml,'CBaseLoader',yaml.BaseLoader))
    except (yaml.YAMLError,RecursionError) as exc:
        mark=getattr(exc,'problem_mark',None)
        return ['SU2Flow cannot read it as YAML'+(f' (line {mark.line+1})' if mark else '')+'. Cantera may stop on it.']
    phases=data.get('phases') if isinstance(data,dict) else None
    if not isinstance(phases,list) or not all(isinstance(row,dict) for row in phases) or not phases:
        raise ValueError('it has no Cantera phases.')
    found=[row for row in phases if job['phase'] in ('',row.get('name'))]
    if not found:
        raise ValueError(f"it has no phase {job['phase']}. Set CANTERA_PHASE_NAME to one of: "
                         +', '.join(str(row.get('name')) for row in phases)+'.')
    species=_phase_species(data,found[0])
    if species is None:
        return ['The phase takes species from other sections or files, so CANTERA_SPECIES_NAMES was not checked.']
    known={name.casefold() for name in species}  # Cantera accepts another case when the name stays unique.
    missing=[name for name in job['species'] if name.casefold() not in known]
    if missing:
        raise ValueError(f"the phase has no species {', '.join(missing)} of CANTERA_SPECIES_NAMES. The solver stops.")
    if not job['species'] and job['count']!=len(species):
        raise ValueError(f'without CANTERA_SPECIES_NAMES all {len(species)} species of the phase are transported. '
                         f'SPECIES_INIT then needs {len(species)-1} values.')
    return []


def _mixture(job,raw,facts):
    text=_text(raw)
    return [] if text is None or '<mixture' in text else ['It has no <mixture> element. Check that this is a Mutation++ mixture.']


READERS=dict(network=_network,mechanism=_mechanism,mixture=_mixture,positions=_positions,inlet=_inlet,disk=_disk,blade=_blade,table=_table,restart=_restart,elements=_elements,
             prestretch=_prestretch,reference=_reference,vortex=_vortex,ffd=_ffd)


def check(jobs,open_input,ranks=1):
    """Errors and notes. ``open_input(name)`` returns a seekable binary stream, or None."""
    errors,notes=[],[]
    meshes={}
    cache={}
    for job in jobs:
        mesh=job.get('mesh')
        if mesh and mesh not in meshes:
            stream=open_input(mesh)
            if stream is None:
                meshes[mesh]=None
            else:
                with stream:
                    meshes[mesh]=_scan_mesh(stream)
        facts=meshes.get(mesh)
        stream=open_input(job['name'])
        if stream is None:
            continue
        label=f"{job['scope']} / {job['name']} / "
        with stream:
            try:
                found=READERS[job['kind']](job,stream,dict(facts or {},ranks=ranks,open_input=open_input,cache=cache))
            except ValueError as exc:
                text=str(exc)
                errors.append(label+text[0].upper()+text[1:])
            else:
                notes.extend(label+text for text in found)
    return errors,notes


def opener(inputs):
    """Open bytes or paths of a staged input table."""
    from io import BytesIO

    def open_input(name):
        data=inputs.get(name)
        if data is None:
            return None
        return BytesIO(data) if isinstance(data,(bytes,bytearray)) else open(getattr(data,'path',data),'rb')
    return open_input


def verify(case,report,inputs):
    """Refuse unreadable inputs and add the notes to the report."""
    verify_jobs(plan(case,report['mode'],report['inputs']),report,inputs)


def verify_jobs(jobs,report,inputs):
    """The part of ``verify`` that reads the files. It needs no configuration, so a worker can run it."""
    errors,notes=check(jobs,opener(inputs),report['ranks'])
    if errors:
        raise ValueError('\n'.join(errors))
    report['warnings'].extend(notes)
