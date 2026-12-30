"""Text of the Validate window: what is wrong or missing in the settings, in words of the pages."""
import re
from types import SimpleNamespace

from .boundary_names import label as boundary_name,shown

EXPLICIT=re.compile(r'SU2 needs an explicit value here \(.*?\); set it before writing',re.S)      # the reason can hold brackets
ADJOINT=('DISCRETE_ADJOINT','CONTINUOUS_ADJOINT')
INTERNAL=re.compile(r'; it applies when .*\bis_\w.*',re.S)      # names of the generator that no page shows


def _place(session,item):
    """Zone and field of one diagnostic."""
    zones=session.zones()
    several=len(session.case.scopes())>1
    where=zones.get(item.scope,'Whole case' if item.scope=='master' else '') if several else ''
    label=''
    if item.key:
        label=item.key
        if session.schema.has(item.key):
            spec=session.schema.get(item.key)
            label=(boundary_name(item.key) if 'MARKER' in item.key else spec.label or item.key)
    return ' · '.join(filter(None,(where,label)))


def refusals(session):
    """The errors for which the run check refuses this case, and its warnings about boundaries, as rows of config.validate."""
    from .staging import prepare
    adjoint=session.case.get('MATH_PROBLEM').value in ADJOINT
    try:
        # Files that the user names at the start of the run are no matter of the settings.
        errors=prepare(session,mode='adjoint' if adjoint else 'direct',extras=['named-at-the-run'])[0]['errors']
    except ValueError as exc:
        errors=[str(exc)]
    scopes=session.case.scopes()
    for text in errors:
        parts=text.split(' / ')
        first=parts[0].split(' ')                # some lines join the zone and the option with a space
        if len(first)==2 and first[0] in scopes and session.schema.has(first[1]):
            parts[:1]=first
        scope=parts.pop(0) if parts[0] in scopes and len(parts)>1 else None
        key=parts.pop(0) if session.schema.has(parts[0]) and len(parts)>1 else None
        yield dict(severity='error',code='run_check',message=' / '.join(parts),key=key,line=None,scope=scope)
    yield from boundary_warnings(session)


def boundary_warnings(session):
    """The warnings of the boundary checks, which the run check shows too. Their errors are errors of the run check."""
    from .boundary_run_checks import checks
    for level,text in checks(session):
        parts=text.split(' / ',2)
        if level!='error' and len(parts)==3:
            yield dict(severity='warning',code='boundary_check',message=parts[2],key=parts[1],line=None,scope=parts[0])


def _text(session,row):
    text=EXPLICIT.sub('Choose a value. The solver has no usable default here.',row['message'])
    text=INTERNAL.sub('.',text)
    return ': '.join(filter(None,(_place(session,SimpleNamespace(**row)),shown(text))))


def interfaces(session,window=None):
    """Coupled pairs without a zone interface, and names that the loaded mesh does not have."""
    from .heat_guidance import unlinked
    found=unlinked(session.case)
    if window is None or not session.case.zone_scopes():
        return found
    from .setup_ops import markers
    names=set()
    for scope in session.case.zone_scopes():
        try:
            names.update(markers(window,scope))
        except (ValueError,KeyError,AttributeError):
            return found                # no mesh to compare with
    if not names:
        return found
    from .heat_guidance import NAMES,_pairs
    missing={}
    for key in ('MARKER_ZONE_INTERFACE',*NAMES):
        for ends in _pairs(session.case,key).values():
            for name in ends:
                if name not in names:
                    missing.setdefault(name,key)
    return found+[f'{key} / {name} is not a boundary of the loaded mesh.' for name,key in missing.items()]


BOUNDARIES,RUN='MENU_SETUP_BOUNDARY_CONDITIONS','MENU_SOLUTION_RUN'


def _row(severity,message,code='run_check',key=None,scope=None,page=None,place=None,box=None):
    return dict(severity=severity,message=message,code=code,key=key,scope=scope,page=page,place=place,box=box)


def window_rows(session,window,used=None):
    """What the open mesh and the chosen SU2 build say about a run. ``used``: the run takes the loaded mesh."""
    from . import input_folder,solver_build
    from .structural_check import missing,missing_text
    from .zone_meshes import staged
    case,rows,mesh=session.case,[],getattr(window,'su2_geometry',None)
    if solver_build.needed(case) and solver_build.lacks_mlp():
        rows.append(_row('error',solver_build.TEXT,'solver_build',place='Settings › Solver environment',box='Program folder'))
    if mesh is None or getattr(window,'su2_raw_mesh',None) is None:
        return rows
    zones,loaded=len(case.zone_scopes()) or 1,len(mesh[1].zones)
    if used is None:
        used=input_folder.uses_loaded_mesh(window,case)
    if zones>loaded and not staged(case,window.su2_raw_mesh):
        separate=all('MESH_FILENAME' in case.keys(z) for z in case.zone_scopes())
        if separate:
            rows.append(_row('note',f'Only {loaded} of {zones} zone meshes are loaded. The run can start, but its results '
                                    'are shown only when all are loaded. Use File > Load mesh > zone meshes.','zone_mesh'))
        elif used:
            names=', '.join(session.zones().get(z,z) for z in case.zone_scopes()[loaded:])
            rows.append(_row('error',f'No mesh for {names}. The loaded mesh has {loaded} zone{"s"*(loaded>1)}, the case has {zones}. '
                                     'Load the meshes of all zones with File > Load mesh > zone meshes.','zone_mesh'))
    absent=missing(session,window) if used or zones>1 else None
    if absent:
        rows.append(_row('error',missing_text(case,absent),'boundary_missing',page=BOUNDARIES,
                         place='Setup › Boundary Conditions',box=absent[0]))
    if used:
        from .periodic_given import apart
        rows+=[_row('note',f'The periodic boundaries {one} and {two} do not match in the loaded mesh, so the result of a run is wrong. '
                           f'Check the rotation and the translation. {reason}','periodic_pair',scope=scope,page=BOUNDARIES,
                    place='Setup › Boundary Conditions',box=one) for scope,one,two,reason in apart(case,mesh[1].zones)]
    return rows


def _file_rows(window):
    from .input_folder import overview
    mode='adjoint' if window.su2_document.session.case.get('MATH_PROBLEM').value in ADJOINT else 'direct'
    try:
        rows=overview(window,mode)
    except ValueError:
        return []                       # a wrong file name, which the run check has told
    say=dict(missing='The input file {} was not found.',unclear='Different files have the name {}. Choose one.')
    return [_row('error',say[r['state']].format(r['name'])+' Use Browse under Input Files on the Run page.','input_file',
                 page=RUN,place='Solution › Run',box=r['name']) for r in rows if r['state'] in say]


def restart_cycle(case,scope='master',restarted=False):
    """A restarted run uses the V-cycle, whatever is chosen (CConfig.cpp 5060-5063). '' where nothing changes."""
    if not (restarted or case.get('RESTART_SOL',scope).value) or not case.get('MGLEVEL',scope).value:
        return ''
    cycle=case.get('MGCYCLE',scope).value
    name=dict(W_CYCLE='W-cycle',FULLMG_CYCLE='Full multigrid').get(cycle)
    return f'A restarted run uses the V-cycle, so {name} has no effect.' if name else ''


def _case_rows(session):
    refused=list(refusals(session))
    def stops(row):
        return row['code']=='run_check' or any(row['message'] in r['message'] and r['scope'] in (None,row['scope'])
                                               for r in refused if r['severity']=='error')
    rows=[_row('error' if stops(row) else 'note',_text(session,row),row['code'],row['key'],row['scope'])
          for row in session.check_case(refused)]
    case=session.case
    for scope in case.zone_scopes() or ['master']:
        text=restart_cycle(case,scope)
        if text:
            row=dict(message=text,key='MGCYCLE',scope=scope)
            rows.append(_row('note',_text(session,row),'multigrid_restart','MGCYCLE',scope))
    if not session.case.is_set('SOLVER','master') and not any(r['key']=='SOLVER' for r in rows):
        rows.append(_row('error','Select an solver before starting a run.',key='SOLVER',scope='master'))
    return rows


def blockers(session,window=None):
    """The one list of the check: the errors that stop a run first, then the notes, each with its page and box."""
    from .case_cache import of
    from .structural_check import problems as structural
    rows=[dict(row) for row in of(session,'check',lambda:_case_rows(session))]
    if window is not None:
        rows+=window_rows(session,window)+_file_rows(window)
    rows+=[_row('note',text,'interface',key=text.partition(' / ')[0]) for text in interfaces(session,window)]
    rows+=[_row('note',text,'structural',key='LINEAR_SOLVER_ITER' if 'linear solver' in text else 'MARKER_CLAMPED')
           for text in structural(session)]
    if window is not None:
        from .optimization_pages import place
        for row in rows:
            if row['page'] is None and row['key'] and session.schema.has(row['key']):
                row['page'],row['place']=(BOUNDARIES,'Setup › Boundary Conditions') if row['key'].startswith('MARKER_') else (
                    place(session.nav,row['key']) or (None,None))
                row['box']=session.schema.get(row['key']).label or row['key']
    rows.sort(key=lambda row:row['severity']!='error')
    return list({row['message']:row for row in reversed(rows)}.values())[::-1]


def problems(session,window=None):
    return [row['message'] for row in blockers(session,window)]





def remarks(session):
    from .inlet_profile import report as profiles
    lines=[*profiles(session)]
    if not session.case.is_set('MESH_FILENAME','master'):
        lines.append('MESH_FILENAME is not set. A run uses the loaded mesh. A configuration that you save for another program needs it.')
    return lines+['This looks at the settings only. The solver has not checked the case.']
