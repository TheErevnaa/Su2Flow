"""Corrected units and texts on top of the generator tables, which stay unchanged.

The window and the API read the schema and the navigation through ``tables``. Each entry below names what SU2 8.6.0 does.
The mesh of a US case is in inches. Only SU2_CFD divides it by 12 (CPhysicalGeometry.cpp 85-110), and CConfig.cpp 5353-5390
converts the lengths that it lists there. SU2_GEO and SU2_DEF compare every other length with the mesh in inches.
"""
from dataclasses import replace
from functools import lru_cache
import re
from core.su2model import load_schema
from core.su2model.navigation import Group,Navigation,Panel,load_navigation
from . import setting_support,words


def unit(dimension,si,us=None):
    return dict(dimension=dimension,si=si,us=us or si)


INCH=unit('length','m','in')
FEET=unit('length','m','ft')
TWO=unit('length','m','in for the mesh deformation run, ft for the solver')
DEGREES=unit('angle','deg')
NACELLE=({'when':{'eq':['GEO_DESCRIPTION','NACELLE']},'unit':DEGREES},)

# Key: the unit of the value, or of every length among its parts.
UNITS={
    'GEO_NACELLE_LOCATION':INCH,                    # CPhysicalGeometry.cpp 9947-9949
    'GEO_WATERLINE_LOCATION':INCH,                  # CPhysicalGeometry.cpp 8927
    'FFD_AXIS':INCH,                                # CFreeFormDefBox.cpp 320-542
    'MESH_BOX_LENGTH':INCH,                         # CBoxMeshReaderFVM.cpp 47-54
    'MESH_BOX_OFFSET':INCH,
    'HOLD_GRID_FIXED_COORD':TWO,                    # CLinearElasticity.cpp 1243-1253, CMeshSolver.cpp 740
    'DEFORM_LIMIT':TWO,                             # CLinearElasticity.cpp 1265, CMeshSolver.cpp 725-727
    'RBF_GREEDY_TOLERANCE':TWO,                     # CRadialBasisFunctionInterpolation.cpp 135
    'OPT_LINE_SEARCH_BOUND':INCH,                   # CSurfaceMovement.cpp 318
    'RADIAL_BASIS_FUNCTION_PARAMETER':TWO,          # CRadialBasisFunction.cpp 109
    'THERMAL_CONDUCTIVITY_CONSTANT':unit('thermal_conductivity','W/(m*K)','lbf/(s*R)'),     # CEulerSolver.cpp 1060-1061, 1396
    'SPECIFIC_HEAT_CP':unit('specific_heat','J/(kg*K)','lbf*ft/(slug*R)'),                  # CHeatSolver.cpp 106-112
    'HEAT_SOURCE_VAL':unit('volumetric_heat_source','W/m^3','lbf/(s*ft^2)'),                 # CIncEulerSolver.cpp 1899
    'REF_AREA':unit('area','m^2','in^2, or in for 2D'),     # CConfig.cpp 5369-5371
    'CRITICAL_PRESSURE':unit('pressure','Pa','psf'),
    'CRITICAL_TEMPERATURE':unit('temperature','K','R'),
    'INLET_MATCHING_TOLERANCE':FEET,                # CSolver.cpp 4104
    'FIX_AZIMUTHAL_LINE':DEGREES,                   # CFlowOutput.cpp 2238-2245
    'ELECTRIC_FIELD_CONST':unit('permittivity','F/m'),          # CFEANonlinearElasticity.cpp 465-490
    'ELECTRIC_FIELD_MOD':unit('electric_field','V/m'),
}
# (key, field of a record): unit
FIELD_UNITS={('WALL_ROUGHNESS','roughness'):FEET}   # CTurbSASolver.cpp 278, CTurbSSTSolver.cpp 427
UNIT_WHEN={'GEO_BOUNDS':NACELLE}                    # CPhysicalGeometry.cpp 9901-9921

# Help texts that were wrong or named another version.
HELP={
    'GEO_BOUNDS':'Bounds of the analysis, as ( lower, upper ): the Y range of a wing or the X range of a fuselage. For a NACELLE '
                 'they are angles in degrees. Use 0 as the lower angle, because the solver reads any other value in radians.',
    'GEO_NACELLE_LOCATION':'Nacelle location: highlight x, y, z, tilt angle and toe angle. The angles are in degrees.',
    'MARKER_ACTDISK':'Per disk: inlet and outlet face, two takeoff values and rev/min, two cruise values and rev/min, following '
                     'ACTDISK_TYPE. BLADE_ELEMENT uses the takeoff rev/min only.',
    'MARKER_DAMPER':'Damper boundaries: (boundary, damping constant, ...); force = -area x constant x velocity, so N s/m^3.',
    'MARKER_LOAD':'Load boundaries: (boundary, load, multiplier, direction x, y, z, ...). The load is a traction (force per area).',
    'SINE_LOAD_COEFF':'Amplitude (a load factor), frequency (Hz) and phase (rad) of the sine load: factor = A sin(2 pi f t + phase).',
    'ACTDISK_SU2_DEF':'Split the actuator disk surface also when the mesh deformation run reads the mesh.',
    'INITIAL_BCTHRUST':'Initial BC thrust guess for the POWER or drag-minus-thrust driver (4000 by default, N in SI and lbf in US).',
    'KIND_VERIFICATION_SOLUTION':'Exact or manufactured solution (vortex, Ringleb, Taylor-Green or MMS) used to verify the solver.',
    'READ_BINARY_RESTART':'Read restart files in binary rather than ASCII (YES by default). OUTPUT_FILES sets what the solver writes.',
    'NUM_METHOD_GRAD':'Method for the spatial gradients: Green-Gauss or weighted least squares.',
    'MARKER_NORMAL_DISPL':'The solver reads this and never applies it. Use MARKER_DISPLACEMENT.',
    'FREESTREAM_TEMPERATURE':'Freestream static temperature. ELASTICITY uses it as the solid temperature for thermal expansion.',
    'MARKER_NEARFIELD':'Surface inside the mesh where the solver reads the pressure for EQUIV_AREA. It applies no condition.',
}
HEAT_METHOD='The heat solver updates the solution with EULER_EXPLICIT and EULER_IMPLICIT only.'
RADIATION_METHOD='The P1 radiation solver updates the solution with EULER_IMPLICIT only.'
FEM_METHOD='The DG solvers have no such time integration and stop.'
UPWIND='The solver builds the same scalar upwind scheme for every upwind name.'
# Key: the reason for every value that the generator hides.
HIDDEN={'TIME_DISCRE_HEAT':HEAT_METHOD,'TIME_DISCRE_RADIATION':RADIATION_METHOD,'TIME_DISCRE_FEM_FLOW':FEM_METHOD,
        'TIME_DISCRE_FLOW':'Finite volume flow is not updated with this method. ADER_DG belongs to TIME_DISCRE_FEM_FLOW.',
        'CONV_NUM_METHOD_ADJTURB':'The turbulent adjoint has a scalar upwind scheme only.',
        'CONV_NUM_METHOD_HEAT':UPWIND,'CONV_NUM_METHOD_TURB':UPWIND,'CONV_NUM_METHOD_SPECIES':UPWIND}


def _length(value):
    return isinstance(value,dict) and value.get('dimension')=='length'


def _key(spec):
    changes={}
    if spec.key in UNITS and (spec.unit or not spec.fields or spec.codec in ('numeric_list','scalar')):
        changes['unit']=UNITS[spec.key]
    if any(key==spec.key for key,_ in FIELD_UNITS):
        changes['fields']=tuple({**f,'unit':FIELD_UNITS[spec.key,f['name']]} if (spec.key,f['name']) in FIELD_UNITS else f
                                for f in spec.fields)
    if any('arker' in f.get('label','') for f in spec.fields or ()):
        changes['fields']=tuple({**f,'label':plain(f.get('label',''))} for f in changes.get('fields',spec.fields))
    if spec.key in HIDDEN and spec.values_hidden:
        changes['values_hidden']=type(spec.values_hidden)({**row,'reason':HIDDEN[spec.key]} if 'v8.4' in row.get('reason','')
                                                          else row for row in spec.values_hidden)
    return replace(spec,**changes) if changes else spec


def _part(key,part):
    if key in UNITS and _length(part.unit):
        part=replace(part,unit=UNITS[key])
    return replace(part,unit_when=UNIT_WHEN[key]) if key in UNIT_WHEN else part


# Settings that SU2 8.6.0 ignores and that no page shows (guided_geometry.show_row): CConfig.cpp 2841 and 3095, and UPDATE_IH only feeds a number that nothing reads
# (CConfig.cpp 5151-5175). A file that holds one keeps it.
IDLE={'SPECIAL_OUTPUT','DECOMPOSED','UPDATE_IH'}


def plain(text):
    """'marker' in the texts of the generator as the window says it. Names of settings stay for the tooltips."""
    text=words.TITLES.get(text,text or '')
    text=re.sub(r'\bboundary (?=markers?\b)|(?<=Markers whose )boundary ','',text)
    return re.sub(r'\b([Mm])arker(s?)\b(?!s)',lambda m:(('B' if m[1]=='M' else 'b')+('oundaries' if m[2] else 'oundary')),text)


# Labels of the client where the generator's label does not say what the number is.
LABELS={**words.LABELS,'OUTPUT_WRT_FREQ':'Write files every N iterations','WINDOW_START_ITER':'Averaging starts at time step',
        'WINDOW_FUNCTION':'Averaging window'}


def _item(item,schema):
    key=item.key
    text=HELP.get(key) or item.help or schema.get(key).description or ''
    more=setting_support.needs(key)
    changes={}
    help_text=plain(' '.join(filter(None,(text,more))))
    if key in HELP or more or help_text!=text:
        changes['help']=help_text
    if plain(item.label)!=(item.label or ''):
        changes['label']=plain(item.label)
    if key in LABELS:
        changes['label']=LABELS[key]
    if item.parts and (key in UNITS or key in UNIT_WHEN):
        changes['parts']=tuple(_part(key,part) for part in item.parts)
    return replace(item,**changes) if changes else item


# Adjoint settings that the generator lists on pages of Solution: (title of the group, its keys).
ADJOINT=(
    ('Discrete Adjoint System',('DISCADJ_LIN_SOLVER','DISCADJ_LIN_PREC')),
    ('Adjoint and Sensitivity Files',('SOLUTION_ADJ_FILENAME','RESTART_ADJ_FILENAME','VOLUME_ADJ_FILENAME',
                                      'SURFACE_ADJ_FILENAME','VOLUME_SENS_FILENAME','SURFACE_SENS_FILENAME')),
    ('Shared-Memory Parallelism (OpenMP)',('EDGE_COLORING_RELAX_DISC_ADJ',)),
)


def _without(page,keys):
    """The page without these keys. A group or panel that becomes empty goes too."""
    panels=[]
    for panel in page.panels:
        groups=[replace(g,items=tuple(i for i in g.items if i.key not in keys)) for g in panel.groups]
        groups=tuple(g for g in groups if g.items)
        if groups:
            panels.append(replace(panel,groups=groups))
    return replace(page,panels=tuple(panels))


def _optimization(sections):
    """Every optimization and adjoint setting on the page of the Optimization section that shows it.

    The adjoint settings of Solution go to Adjoint, and Objectives and Constraints become two pages."""
    found={i.key:(g,i) for s in sections for p in s.pages for n in p.panels for g in n.groups for i in g.items}
    moved={key for _,keys in ADJOINT for key in keys}
    files=Panel('adjoint_system','Adjoint System and Files','Linear system, files and threads of adjoint runs.','box',None,
                tuple(Group('adjoint_'+str(n),title,'box',found[keys[0]][0].applies_when,tuple(found[k][1] for k in keys),
                            'adjoint_system') for n,(title,keys) in enumerate(ADJOINT,1)),page_id='adjoint')
    result=[]
    for section in sections:
        pages=[]
        for page in section.pages:
            page=_without(page,moved)
            if page.id=='adjoint':
                page=replace(page,panels=page.panels+(files,))
            if page.id!='objectives':
                pages.append(page)
                continue
            own=tuple(replace(n,page_id='constraints') for n in page.panels if n.object=='Constraint')
            pages+=[replace(page,title='Objectives',summary='The Objective objects and their options.',
                            panels=tuple(n for n in page.panels if n.object!='Constraint')),
                    replace(page,id='constraints',title='Constraints',summary='The Constraint objects.',object='Constraint',
                            panels=own)]
        result.append(replace(section,pages=tuple(pages)))
    return tuple(result)


def _disk(sections):
    """One heading for the actuator disk: its list beside its type, the blade lists beside the blade file."""
    lists={'actuator_disk':('MARKER_ACTDISK',),'bem':('MARKER_ACTDISK_BEM_CG','MARKER_ACTDISK_BEM_AXIS')}
    found={i.key:i for s in sections for p in s.pages for n in p.panels for g in n.groups for i in g.items}
    def page(p):
        if p.id!='boundary_conditions':
            return p
        p=_without(p,{key for keys in lists.values() for key in keys})
        return replace(p,panels=tuple(replace(n,groups=tuple(
            replace(g,items=g.items[:1]+tuple(found[k] for k in lists[g.id])+g.items[1:]) if g.id in lists else g
            for g in n.groups)) for n in p.panels))
    return tuple(replace(s,pages=tuple(map(page,s.pages))) for s in sections)


@lru_cache(maxsize=1)
def tables():
    """(schema, navigation) with the entries above. The cached generator tables are copied, not edited."""
    from copy import copy
    base=load_schema()
    schema=copy(base)
    schema._keys={name:_key(spec) for name,spec in base._keys.items()}
    sections=tuple(replace(s,pages=tuple(replace(p,panels=tuple(replace(n,groups=tuple(
        replace(g,title=plain(g.title),items=tuple(_item(i,schema) for i in g.items)) for g in n.groups)) for n in p.panels))
        for p in s.pages)) for s in load_navigation().sections)
    return schema,Navigation(_disk(_optimization(sections)),schema)


def label_unit(session,scope,key):
    """The unit behind the label of a single value. Lists show it at every box."""
    spec=session.schema.get(key)
    found=spec.unit
    if not found or spec.codec!='scalar' or len(spec.fields or ())>1:
        return ''
    return found['us' if session.case.get('SYSTEM_MEASUREMENTS',scope).value=='US' else 'si']


# ---------------------------------------------------------------- grey text in empty boxes
def grey(case,scope,key,index,example):
    """SU2's default for one value, or an example that says so. ``example`` is the template text."""
    spec=case.table.get(key)
    default=spec.default
    if key=='THERMAL_CONDUCTIVITY_CONSTANT':        # CConfig.cpp 4313
        return '0.01485' if case.get('SYSTEM_MEASUREMENTS',scope).value=='US' else '0.0257'
    if isinstance(default,(tuple,list)) and default:
        if index<len(default):
            value=default[index]
        else:
            return ''
    elif default is not None and not isinstance(default,(tuple,list)):
        value=default if index==0 else None
    else:
        value=None
    if value is not None and str(value).strip() not in ('','NONE'):
        return f'{value:.10g}' if isinstance(value,float) else str(value)
    return f'e.g. {example}' if example and example.upper()!='NONE' else ''


def solver_default(case,scope,key):
    """(text, reason) of a default that SU2 changes for this kind of case. None: the default of the generator holds."""
    if key=='LINEAR_SOLVER_ILU_LEVEL_SCHEDULING' and case.get('SOLVER',scope).value=='ELASTICITY':       # CConfig.cpp 4240-4245
        return 'YES','The solver turns this on for structures unless you switch it off.'
    unsteady=case.get('TIME_DOMAIN',scope).value
    if unsteady and key in ('HISTORY_WRT_FREQ_INNER','HISTORY_WRT_FREQ_OUTER'):                           # CConfig.cpp 4158
        return '0','The solver writes only time steps to the history of an unsteady run.'
    if key=='INNER_ITER' and not unsteady and not case.zone_scopes() and not case.get('MULTIZONE').value:  # CConfig.cpp 4652-4658
        return str(case.get('ITER',scope).raw or ''),'The solver takes the number of iterations.'
    return None
