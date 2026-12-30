"""Setup commands of the original interface, for SU2 markers, zones, initial values and monitors.

Every edit of the configuration is one validated transaction and one undo step.
References are to the SU2 8.6.0 source.
"""
from functools import wraps
from math import asin,atan2,degrees,hypot,isfinite,sqrt
import re

from core.su2model.objects.boundary import COMPANIONS
from .boundary_choices import KIND_BY_KEY,KIND_BY_NAME
from . import boundary_form as form
from .operating import FLOW,INC,energy

ZONE_COPY_PAGES=('models','numerical_conditions','initialization')
MOTION=('GRID_MOVEMENT','MOTION_ORIGIN','ROTATION_RATE','TRANSLATION_RATE')
EDITORS={'advanced':'MGLEVEL','linear_solvers':'LINEAR_SOLVER','scheme_overrides':'CONV_NUM_METHOD_FLOW',
         'relaxation_overrides':'CFL_NUMBER'}


def editor_key(case,scope,editor):
    """The key that a button of Numerical Conditions opens for the solver of this configuration."""
    solver=case.get('SOLVER',scope).value or ''
    if solver.startswith('FEM_'):
        return {'advanced':'QUADRATURE_FACTOR_STRAIGHT_FEM','scheme_overrides':'NUM_METHOD_FEM_FLOW'}.get(editor,EDITORS[editor])
    if solver=='HEAT_EQUATION' and editor=='scheme_overrides':
        return 'CONV_NUM_METHOD_HEAT'
    return EDITORS[editor]


# ------------------------------------------------------------------- guards
def session_of(window):
    doc=window.su2_document
    if doc.pending:
        raise ValueError('Apply or revert pending desktop edits first.')
    return doc.session


def confirmed(confirm):
    if confirm is not True:
        raise ValueError('Set confirm to true to proceed.')


def check_scope(session,scope):
    if scope not in session.case.scopes():
        raise ValueError(f'{scope!r} is not a configuration of this case. Use '+', '.join(session.case.scopes())+'.')


def mesh_zones(window,scope):
    """The mesh zones that one configuration describes."""
    import su2_results
    if not su2_results.active(window):
        raise ValueError('Load a mesh in this project first.')
    zones=window.su2_geometry[1].zones
    scopes=list(window.su2_document.session.case.zone_scopes())
    if scope=='master':
        return list(zones)
    if len(scopes)!=len(zones):
        raise ValueError('Link one case settings file to each mesh zone in Manage zones first.')
    return [zones[scopes.index(scope)]]


def markers(window,scope):
    return list(dict.fromkeys(m.name for z in mesh_zones(window,scope) for m in z.markers))


def check_marker(window,scope,name):
    names=markers(window,scope)
    if not isinstance(name,str) or name not in names:
        raise ValueError(f'{name!r} is not a marker of this mesh zone. Its markers are '+', '.join(names)+'.')


# --------------------------------------------------------------- boundaries
def copy_plan(session,scope,source,targets,names):
    """What a copy writes and what it replaces. Changes nothing."""
    if not isinstance(targets,list) or not targets or not all(isinstance(t,str) for t in targets):
        raise ValueError('Supply targets as a list of marker names.')
    unknown=[t for t in (source,*targets) if t not in names]
    if unknown:
        raise ValueError(f'{unknown[0]!r} is not a marker of this mesh zone. Its markers are '+', '.join(names)+'.')
    if source in targets:
        raise ValueError('The source marker cannot also be a target.')
    if len(set(targets))!=len(targets):
        raise ValueError('Name each target marker once.')
    owner,values=form.condition(session,scope,source)
    if not values or values['kind'] not in KIND_BY_NAME:
        raise ValueError(f'Set a boundary condition on {source} first.')
    kind=KIND_BY_NAME[values['kind']]
    if kind.partner:
        raise ValueError(kind.label+' joins two markers and cannot be copied.')
    overwrites=[]
    for target in targets:
        place,held=form.condition(session,scope,target)
        if not held or not held['kind']:
            continue
        if place!=owner:
            raise ValueError(f'{target} is set in another configuration scope. Edit it on its own.')
        lost=form.consequences(session,scope,target,kind.name)
        if held['kind']==kind.name:
            lost=[COMPANIONS[f][2] for f in stale(values,kind.name) if held.get(f) is not None]
        overwrites.append(dict(marker=target,condition=form.caption(session,scope,target),also_removes=lost))
    return dict(source=source,condition=form.caption(session,scope,source),scope=owner,targets=list(targets),
                overwrites=overwrites)


def stale(values,kind):
    """Optional records the source does not have, so a copy must not leave them on the target."""
    return [f for f in form.KIND_COMPANIONS.get(kind,()) if f in COMPANIONS and values.get(f) is None]


class _Together:
    """Join a finishing step to the single edit that the wrapped call makes."""
    def __init__(self,session,finish):
        self._session,self._finish=session,finish

    def __getattr__(self,name):
        return getattr(self._session,name)

    def edit(self,label,change):
        def both(case):
            change(case)
            self._finish(case)
        self._session.edit(label,both)


def copy_condition(session,scope,source,targets,plan,mesh,folder):
    values=form.condition(session,scope,source)[1]
    def finish(case):
        for target in targets:
            for field in stale(values,values['kind']):
                item=next(o for o in case.objects('Boundary',plan['scope']) if o.id==target)
                if item.fields().get(field) is not None:
                    item.set(field,None)
    from .boundary_copy import copy
    copy(_Together(session,finish),scope,source,targets,mesh,folder)
    return plan


def reset_type(session,scope,marker,handoff):
    """Put back the condition the FoamMesh export proposes for this marker."""
    if not handoff:
        raise ValueError('This mesh carries no FoamMesh boundary types. Choose the condition with boundary edit.')
    if scope!='master' or session.case.zone_scopes():
        raise ValueError('FoamMesh boundary types apply to a single-zone case only.')
    from .mesh_setup import transfer
    values,roles,_=transfer(handoff,session.case)
    if marker not in roles:
        paired=marker in {p['name'] for p in handoff['manifest']['patches']}
        raise ValueError(f'{marker} belongs to a two-sided relation in the FoamMesh file. Review both sides in FoamMesh '
                         'boundary settings.' if paired else f'{marker} is not in the FoamMesh file.')
    key=roles[marker]
    if not key:
        raise ValueError(f'The FoamMesh file gives {marker} no type that maps to one boundary condition.')
    kind=KIND_BY_KEY[key]
    before=form.caption(session,scope,marker)
    _,held=form.condition(session,scope,marker)
    if held and held['kind']==kind.name:
        return dict(marker=marker,before=before,condition=before,changed=False,also_removes=[])
    if kind.fields:
        raise ValueError(f'The FoamMesh file makes {marker} a {kind.label.lower()} ({key}) but carries no physical '
                         'values for it. Set the condition and its values with boundary edit.')
    if key not in session.active[scope]:
        raise ValueError(f'{key} does not act with the current solver.')
    lost=form.consequences(session,scope,marker,kind.name)
    form.apply(session,scope,marker,kind.name)
    return dict(marker=marker,before=before,condition=form.caption(session,scope,marker),changed=True,also_removes=lost)


# -------------------------------------------------------------------- zones
def zone_keys(session):
    """The settings pages of a zone. Materials, boundaries and file names are never copied."""
    pages={p.id:[e.key for panel in p.panels for g in panel.groups for e in g.items]
           for section in session.nav.sections for p in section.pages}
    never=set(pages['materials'])|set(pages['boundary_conditions'])|{'SOLVER'}
    keys=(*pages['zone_conditions'],*MOTION,*(k for name in ZONE_COPY_PAGES for k in pages[name]))
    return [k for k in dict.fromkeys(keys) if k not in never and not k.startswith('MARKER_') and 'FILENAME' not in k]


def same(first,second):
    """Equal records, whatever spacing and brackets the files use."""
    if first is None or second is None:
        return first is second
    return first.raw==second.raw or (first.value is not None and first.value==second.value)


def zone_plan(session,source,target):
    case=session.case
    zones=list(case.zone_scopes())
    if len(zones)<2:
        raise ValueError('The solver meshes carry no cell zones. Copying needs a case with two or more zone configurations.')
    for name in (source,target):
        if name not in zones:
            raise ValueError(f'{name!r} is not a zone configuration. Use '+', '.join(zones)+'.')
    if source==target:
        raise ValueError('Choose two different zones.')
    solvers=[case.get('SOLVER',s).value for s in (source,target)]
    if solvers[0]!=solvers[1]:
        raise ValueError(f'The zones use different solvers ({solvers[0]} and {solvers[1]}). '
                         'Their materials and sources are not interchangeable.')
    own=[set(case.keys(s)) for s in (source,target)]
    changes=[]
    for key in zone_keys(session):
        new=case.get(key,source) if key in own[0] else None
        old=case.get(key,target) if key in own[1] else None
        if not same(new,old):
            new,old=(None if v is None else v.raw for v in (new,old))
            changes.append(dict(key=key,before=old,after=new))
    return dict(source=source,target=target,changes=changes)


def zone_copy(session,source,target):
    plan=zone_plan(session,source,target)
    if not plan['changes']:
        raise ValueError('Both zones already have the same settings.')
    def change(case):
        for row in plan['changes']:
            if row['after'] is None:
                case.unset(row['key'],target)
            else:
                session.write_field(case,row['key'],row['after'],target,True)
    session.edit('copy zone settings '+source,change)
    return plan


# ----------------------------------------------------------- initial values
def text(number):
    return format(float(number)+0.0,'.15g')


def numbers(raw):
    try:
        return [float(x) for x in (raw or '').strip(' ()').replace(',',' ').split()]
    except ValueError:
        return raw


def group(values):
    return '( '+', '.join(map(text,values))+' )'


def from_boundary(session,scope,marker,dimension):
    """Initial values that the marker's own record determines. Nothing is estimated."""
    case=session.case
    def get(key):
        return case.get(key,scope).value
    solver=get('SOLVER')
    if solver not in FLOW:
        raise ValueError('Choose an Euler, Navier-Stokes or RANS flow solver first.')
    owner,record=form.condition(session,scope,marker)
    if not record or not record['kind']:
        raise ValueError(f'Set a boundary condition on {marker} first.')
    kind=record['kind']
    if kind not in ('inlet','supersonic_inlet'):
        raise ValueError(f'{form.caption(session,scope,marker)} does not define a flow state. Choose an inlet marker.')
    values,notes={},[]
    if kind=='inlet' and solver in INC:
        choice=record.get('inc_inlet_type')
        direction=[float(x) for x in record['direction'][:dimension]]
        size=sqrt(sum(x*x for x in direction))
        if choice=='VELOCITY_INLET':
            # CIncEulerSolver.cpp:2662-2708: speed times the unit flow direction.
            if get('INLET_USE_NORMAL'):
                notes.append('INLET_USE_NORMAL takes the direction from the marker normal. Set the velocity yourself.')
            elif not size:
                notes.append('The inlet flow direction is zero, so no velocity follows from it.')
            else:
                vector=[float(record['b'])*x/size for x in direction]
                values['INC_VELOCITY_INIT']=group(vector+[0.]*(3-dimension))
        else:
            notes.append('The solver computes the velocity of a pressure inlet from the interior pressure, so none is proposed.'
                         if choice=='PRESSURE_INLET' else 'Choose the inlet type of this marker first.')
        if choice in ('VELOCITY_INLET','PRESSURE_INLET'):
            if energy(case,scope)[0]:
                values['INC_TEMPERATURE_INIT']=text(record['a'])
            else:
                notes.append('The energy equation is off, so the inlet temperature is not used.')
    elif kind=='inlet':
        # CEulerSolver.cpp:7227-7400: static state and speed come from the interior solution.
        notes.append('The solver computes the static state of a compressible inlet from the interior flow, '
                     'so no pressure, temperature or Mach number is proposed.')
    elif solver in INC:
        raise ValueError('A supersonic inlet does not act with an incompressible solver.')
    else:
        values.update(supersonic(get,record,dimension,notes,solver))
    values.update(turbulence(get,record,notes))
    species=record.get('inlet_species')
    if species is not None and get('KIND_SCALAR_MODEL')=='SPECIES_TRANSPORT':
        # CConfig.cpp:6087-6098 checks SPECIES_INIT and MARKER_INLET_SPECIES with the same bounds.
        if any(not 0<=float(x)<=1 for x in species) or sum(map(float,species))>1+1e-12:
            notes.append('The inlet species are outside 0 to 1, so they are not proposed.')
        else:
            values['SPECIES_INIT']=group(species)
    skipped=[k for k in values if k not in session.active[scope]]
    for key in skipped:
        del values[key]
        notes.append(f'{key} does not act with the current settings and is left out.')
    if not values:
        raise ValueError(f'{marker} determines no initial value. '+' '.join(notes))
    if solver not in INC and any(k!='SPECIES_INIT' for k in values):
        notes.append('These free-stream values also set the far-field state and the reference state of the coefficients.')
    fields=[dict(key=k,before=case.get(k,scope).raw,after=v) for k,v in values.items()
            if numbers(case.get(k,scope).raw)!=numbers(v)]
    return dict(boundary=marker,scope=scope,condition_scope=owner,values=values,changes=fields,notes=notes,applied=False)


def supersonic(get,record,dimension,notes,solver):
    model=get('FLUID_MODEL')
    if get('SYSTEM_MEASUREMENTS')!='SI':
        raise ValueError('Computing the Mach number from a supersonic inlet supports SI units only.')
    # CEulerSolver.cpp:878-888: STANDARD_AIR fixes both constants.
    if model=='STANDARD_AIR':
        gamma,gas=1.4,287.058
    elif model=='IDEAL_GAS':
        gamma,gas=float(get('GAMMA_VALUE')),float(get('GAS_CONSTANT'))
    else:
        raise ValueError(f'The speed of sound of {model} needs its own equation of state. Enter the free stream yourself.')
    if get('FREESTREAM_OPTION')!='TEMPERATURE_FS':
        raise ValueError('Set FREESTREAM_OPTION to TEMPERATURE_FS first. The solver replaces the temperature otherwise.')
    temperature,pressure=float(record['temperature']),float(record['pressure'])
    velocity=[float(x) for x in record['velocity'][:dimension]]
    speed=sqrt(sum(x*x for x in velocity))
    if min(temperature,pressure,gamma,gas)<=0 or not all(map(isfinite,(temperature,pressure,speed))):
        raise ValueError('The inlet needs a positive static temperature and pressure.')
    if not speed:
        raise ValueError('The inlet velocity is zero.')
    result=dict(FREESTREAM_TEMPERATURE=text(temperature),MACH_NUMBER=text(speed/sqrt(gamma*gas*temperature)))
    # CEulerSolver.cpp:932-941: 2D (cos a, sin a), 3D (cos a cos b, sin b, sin a cos b).
    if dimension==2:
        result['AOA']=text(degrees(atan2(velocity[1],velocity[0])))
    else:
        result['AOA']=text(degrees(atan2(velocity[2],velocity[0])) if hypot(velocity[0],velocity[2]) else 0.)
        result['SIDESLIP_ANGLE']=text(degrees(asin(max(-1.,min(1.,velocity[1]/speed)))))
    if solver!='EULER' and get('INIT_OPTION')=='REYNOLDS':
        # CEulerSolver.cpp:960-983
        notes.append('INIT_OPTION is REYNOLDS, so the solver computes the free-stream pressure from REYNOLDS_NUMBER. '
                     'The inlet pressure is not proposed.')
    else:
        result['FREESTREAM_PRESSURE']=text(pressure)
    return result


def turbulence(get,record,notes):
    held=record.get('inlet_turbulent')
    if held is None or get('SOLVER') not in ('RANS','INC_RANS'):
        return {}
    # CConfig.cpp:5978-5992: two values for SST, one for SA.
    keys={'SST':('FREESTREAM_TURBULENCEINTENSITY','FREESTREAM_TURB2LAMVISCRATIO'),
          'SA':('FREESTREAM_NU_FACTOR',)}.get(get('KIND_TURB_MODEL'),())
    if len(keys)!=len(held):
        notes.append('The inlet turbulence values do not match the turbulence model and are left out.')
        return {}
    return dict(zip(keys,map(text,held)))


# ----------------------------------------------------------------- monitors
def duplicate(session,scope,ident,name=None,context=None):
    from .custom_outputs import preview,read
    from .output_choices import reserved
    from .output_symbols import contexts
    case=session.case
    if not isinstance(ident,str) or not ident:
        raise ValueError('Supply the name of a custom output.')
    spec=case.table.get('CUSTOM_OUTPUTS')
    held=case.get('CUSTOM_OUTPUTS',scope)
    rows=[list(r) for r in read(spec,held.raw)] if held.is_set and held.value else []
    index=next((i for i,r in enumerate(rows) if r[0]==ident),None)
    if index is None:
        raise ValueError(f'{ident} is not a custom output. The solver writes a built-in history field once, so only '
                         'CUSTOM_OUTPUTS records can be duplicated'+
                         (' ('+', '.join(r[0] for r in rows)+').' if rows else '. This case has none.'))
    if rows[index][1]=='Macro':
        raise ValueError(f'{ident} is a macro. The solver does not report it as a monitor.')
    history=case.get('HISTORY_OUTPUT',scope)
    keys=[str(k) for k in history.value] if history.is_set and isinstance(history.value,(tuple,list)) else []
    taken={r[0].casefold() for r in rows}|{k.casefold() for k in keys}|reserved(case,scope)
    if name is None:
        name,count=ident+'_copy',2
        while name.casefold() in taken:
            name,count=f'{ident}_copy{count}',count+1
    elif not isinstance(name,str) or not re.fullmatch('[A-Za-z_][A-Za-z0-9_]*',name):
        raise ValueError('Use a variable name without spaces or punctuation.')
    elif name.casefold() in taken:
        raise ValueError(f'{name} already exists or conflicts with a history field.')
    rows.insert(index+1,[name,*rows[index][1:]])
    context=context or {}
    raw,warnings=preview(spec,rows,profiles=contexts(case,scope,context.get('dimension')),**context)
    fields=[dict(scope=scope,key='CUSTOM_OUTPUTS',value=raw,raw=True)]
    listed=ident in keys
    if listed:
        keys.insert(keys.index(ident)+1,name)
        fields.append(dict(scope=scope,key='HISTORY_OUTPUT',value='( '+', '.join(keys)+' )',raw=True))
    session.apply_fields(fields)
    from .original_commands_more import recorded
    written,note=recorded(session.case,scope,name,'CUSTOM')
    return dict(id=name,source=ident,operation=rows[index][1],in_history=written,
                warnings=[*warnings,note] if note else warnings)


# ---------------------------------------------------------------- contracts
SCOPE=dict(type='string',nullable=False,description='Configuration: master, or a zone identifier from the case zones.')
CONFIRM=dict(type='boolean',nullable=False,required_for_action=True,description='Set true to proceed.')
SOURCE=dict(type='string',nullable=False,description='Exact boundary whose condition is copied.')
TARGETS=dict(type='array',nullable=False,description='Exact boundaries that receive the condition.',
             schema=dict(type='array',minItems=1,uniqueItems=True,items=dict(type='string')))
ZONE=dict(type='string',nullable=False)


def result(description,**properties):
    return dict(type='object',description=description,properties=properties)


def contract(fn,described,**arguments):
    fn._su2_contract=arguments
    fn._su2_result=described
    return fn


TEXT=dict(type='string')
ROWS=dict(type='array',items=dict(type='object',properties=dict(key=TEXT,before=dict(type=['string','null']),
                                                                after=dict(type=['string','null']))))
COPIED=result('Condition copied and the target conditions it replaces.',source=TEXT,condition=TEXT,scope=TEXT,
              targets=dict(type='array',items=TEXT),overwrites=dict(type='array',items=dict(type='object')),
              notes=dict(type='array',items=TEXT))
ZONED=result('Zone configuration keys that differ, with the raw target value before and after. '
             'null means the key is not set in the zone.',source=TEXT,target=TEXT,changes=ROWS)


def commands(window):
    from .setup_mesh import delete_mesh
    from .setup_charts import set_show

    def checked_copy(session,scope,source,targets):
        plan=copy_plan(session,scope,source,targets,markers(window,scope))
        if scope=='master':
            from .original_boundary import refuse_hidden
            values=form.condition(session,scope,source)[1]
            given=[f for f in COMPANIONS if values.get(f) is not None]
            for target in targets:
                for zone in session.case.zone_scopes():
                    if target in markers(window,zone):
                        refuse_hidden(session,zone,target,values['kind'],given,None)
        from .boundary_copy import Work
        return dict(plan,notes=Work(session,scope,source,mesh_of(scope)).notes(targets))

    def mesh_of(scope):
        return lambda marker:next((z for z in mesh_zones(window,scope) if any(m.name==marker for m in z.markers)),None)

    def boundary_copy_plan(source,targets,scope='master'):
        session=session_of(window)
        check_scope(session,scope)
        return checked_copy(session,scope,source,targets)

    def boundary_copy(source,targets,scope='master',confirm=False):
        session=session_of(window)
        check_scope(session,scope)
        confirmed(confirm)
        from .user_materials import project_root
        return copy_condition(session,scope,source,targets,checked_copy(session,scope,source,targets),mesh_of(scope),
                              lambda:project_root(window))

    def type_reset(marker,scope='master',confirm=False):
        session=session_of(window)
        check_scope(session,scope)
        check_marker(window,scope,marker)
        confirmed(confirm)
        return reset_type(session,scope,marker,getattr(window,'su2_handoff',None))

    def condition_plan(source,target):
        return zone_plan(session_of(window),source,target)

    def condition_copy(source,target,confirm=False):
        session=session_of(window)
        confirmed(confirm)
        return zone_copy(session,source,target)

    def compute(boundary,scope='master',apply=False):
        if type(apply) is not bool:
            raise ValueError('Apply must be a boolean.')
        session=session_of(window)
        check_scope(session,scope)
        check_marker(window,scope,boundary)
        dimension=next(z.ndime for z in mesh_zones(window,scope) if boundary in {m.name for m in z.markers})
        plan=from_boundary(session,scope,boundary,dimension)
        if apply and plan['changes']:
            session.apply_fields([dict(scope=scope,key=r['key'],value=r['after'],raw=True) for r in plan['changes']])
            plan['applied']=True
        return plan

    async def editor_open(editor,scope='master'):
        session=session_of(window)
        check_scope(session,scope)
        return await open_editor(window,editor,scope)

    async def motion_open(scope='master'):
        session=session_of(window)
        check_scope(session,scope)
        return await open_motion(window,scope)

    def monitor_duplicate(id,name=None,scope='master'):
        session=session_of(window)
        check_scope(session,scope)
        from .desktop_outputs import mesh_context
        return duplicate(session,scope,id,name,mesh_context(window,scope))

    def show_chart(id,show):
        return set_show(window,id,show)

    async def mesh_delete(confirm=False):
        session_of(window)
        confirmed(confirm)
        return await delete_mesh(window)

    zone=lambda text:dict(ZONE,description=text)
    return {
        'boundary.copy.plan':contract(boundary_copy_plan,COPIED,source=SOURCE,targets=TARGETS,scope=SCOPE),
        'boundary.copy':contract(boundary_copy,COPIED,source=SOURCE,targets=TARGETS,scope=SCOPE,confirm=CONFIRM),
        'boundary.type.reset':contract(type_reset,
            result('Condition before and after the FoamMesh type is restored.',marker=TEXT,before=TEXT,condition=TEXT,
                   changed=dict(type='boolean'),also_removes=dict(type='array',items=TEXT)),
            marker=dict(type='string',nullable=False,description='Exact boundary filled from a FoamMesh file.'),
            scope=SCOPE,confirm=CONFIRM),
        'cell_zones.condition.copy_plan':contract(condition_plan,ZONED,
            source=zone('Zone identifier whose sources, motion and materials are read.'),
            target=zone('Zone identifier that would receive them.')),
        'cell_zones.condition.copy':contract(condition_copy,ZONED,
            source=zone('Zone identifier whose sources, motion and materials are copied.'),
            target=zone('Zone identifier that receives them.'),confirm=CONFIRM),
        'initialization.compute_from_boundary':contract(compute,
            result('Initial values the marker record determines. Nothing is written unless apply is true.',
                   boundary=TEXT,scope=TEXT,condition_scope=TEXT,values=dict(type='object',additionalProperties=TEXT),
                   changes=ROWS,notes=dict(type='array',items=TEXT),applied=dict(type='boolean')),
            boundary=dict(type='string',nullable=False,description='Exact inlet or supersonic inlet marker.'),
            scope=SCOPE,apply=dict(type='boolean',nullable=False,description='Write the values as one undo step.')),
        'numerics.editor.open':contract(editor_open,
            result('Editor shown on the Numerical Conditions page.',editor=TEXT,key=TEXT,scope=TEXT),
            editor=dict(type='string',nullable=False,choices=list(EDITORS),description='Group of numerical settings.'),
            scope=SCOPE),
        'dynamic_mesh.motion_definition.open':contract(motion_open,
            result('Window shown for the Dynamic Mesh page.',window=TEXT,scope=TEXT),scope=SCOPE),
        'results.monitors.duplicate':contract(monitor_duplicate,
            result('New custom output.',id=TEXT,source=TEXT,operation=TEXT,in_history=dict(type='boolean'),
                   warnings=dict(type='array',items=TEXT)),
            id=dict(type='string',nullable=False,description='Name of a CUSTOM_OUTPUTS record.'),
            name=dict(type='string',nullable=True,description='Name of the copy. Omit it for the next free name.'),
            scope=SCOPE),
        'results.monitors.set_show_chart':contract(show_chart,
            result('Chart visibility.',id=TEXT,show=dict(type='boolean'),hidden=dict(type='array',items=TEXT)),
            id=dict(type='string',nullable=False,
                    description='Chart title (Pressure probes, Force coefficients, Moment coefficients) or one series in it.'),
            show=dict(type='boolean',nullable=False,description='True shows the chart, false hides it.')),
        'mesh.delete':contract(mesh_delete,
            result('Mesh taken out of the project. The configuration is unchanged.',name=TEXT,sha256=TEXT,
                   kept=dict(type='array',items=TEXT),cleared_su2flow_monitors=dict(type='boolean')),confirm=CONFIRM),
    }


async def open_editor(window,editor,scope):
    if editor=='region_numerics':
        raise ValueError('The solver keeps numerics per zone configuration. Use one of '+', '.join(EDITORS)+
                         ' with the scope of that zone.')
    if editor not in EDITORS:
        raise ValueError('Choose '+', '.join(EDITORS)+'.')
    panel=await open_panel(window,'MENU_SOLUTION_NUMERICAL_CONDITIONS','Numerical Conditions',scope)
    key=editor_key(panel.document.session.case,scope,editor)
    if not panel.reveal(key):
        raise ValueError(key+' does not act with the current solver and models.')
    return dict(editor=editor,key=key,scope=scope)


async def open_motion(window,scope):
    from .settings_window import show
    panel=await open_panel(window,'MENU_SETUP_DYNAMIC_MESH','Dynamic Mesh',scope)
    if show(panel,'motion_definition') is None:
        raise ValueError('Mesh motion does not act with the current solver and models.')
    return dict(window='motion_definition',scope=scope)


async def open_panel(window,item,title,scope):
    """Shows one outline page and returns its SU2 panel, set to one configuration."""
    import asyncio
    from su2flow_ui.view.main_window.navigator_view import MenuItem
    from .desktop_native import valid
    from .page_visits import reveal
    menu=MenuItem[item].value
    window._navigatorView.setCurrentMenu(menu)
    for _ in range(60):        # the page change is a queued slot that may first ask to save the old page
        page=window._menuPages[menu].widget
        panel=getattr(page,'su2_native',None) if page is not None else None
        if valid(panel) and window._contentView.currentPage() is page and panel.container is not None:
            break
        if page is not None and window._contentView.currentPage() is page:
            reveal(page)          # a narrow window minimises the settings sheet, and a hidden page builds no rows
        await asyncio.sleep(.05)
    else:
        raise ValueError(title+' did not open. Review the page that is open now.')
    index=panel.scope.findData(scope)
    if index<0:
        raise ValueError(f'That zone is not listed on {title}.')
    if index!=panel.scope.currentIndex():
        panel.scope.setCurrentIndex(index)
        panel.change_scope()
    return panel
