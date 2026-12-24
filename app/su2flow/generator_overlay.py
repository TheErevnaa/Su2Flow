"""Corrected units and texts on top of the generator tables, which stay unchanged.

The window and the API read the schema and the navigation through ``tables``. Each entry below names what SU2 8.6.0 does.
The mesh of a US case is in inches. Only SU2_CFD divides it by 12 (CPhysicalGeometry.cpp 85-110), and CConfig.cpp 5353-5390
converts the lengths that it lists there. SU2_GEO and SU2_DEF compare every other length with the mesh in inches.
"""
from dataclasses import replace
from functools import lru_cache
import re
from core.su2model import load_schema
from core.su2model.navigation import Navigation,load_navigation
from . import setting_support


def unit(dimension,si,us=None):
    return dict(dimension=dimension,si=si,us=us or si)


INCH=unit('length','m','in')
FEET=unit('length','m','ft')
TWO=unit('length','m','in for SU2_DEF, ft for SU2_CFD')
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
                 'they are angles in degrees. Use 0 as the lower angle, because SU2 reads any other value in radians.',
    'GEO_NACELLE_LOCATION':'Nacelle location: highlight x, y, z, tilt angle and toe angle. The angles are in degrees.',
    'MARKER_ACTDISK':'Per disk: inlet and outlet face, two takeoff values and rev/min, two cruise values and rev/min, following '
                     'ACTDISK_TYPE. BLADE_ELEMENT uses the takeoff rev/min only.',
    'MARKER_DAMPER':'Damper boundaries: (boundary, damping constant, ...); force = -area x constant x velocity, so N s/m^3.',
    'MARKER_LOAD':'Load boundaries: (boundary, load, multiplier, direction x, y, z, ...). The load is a traction (force per area).',
    'SINE_LOAD_COEFF':'Amplitude (a load factor), frequency (Hz) and phase (rad) of the sine load: factor = A sin(2 pi f t + phase).',
    'ACTDISK_SU2_DEF':'Split the actuator disk surface also when SU2_DEF reads the mesh.',
    'INITIAL_BCTHRUST':'Initial BC thrust guess for the POWER or drag-minus-thrust driver (4000 by default, N in SI and lbf in US).',
    'KIND_VERIFICATION_SOLUTION':'Exact or manufactured solution (vortex, Ringleb, Taylor-Green or MMS) used to verify the solver.',
    'READ_BINARY_RESTART':'Read SU2 native restart files in binary rather than ASCII (YES by default). OUTPUT_FILES sets what SU2 writes.',
    'NUM_METHOD_GRAD':'Method for the spatial gradients: Green-Gauss or weighted least squares.',
    'MARKER_NORMAL_DISPL':'SU2 8.6.0 reads this and never applies it. Use MARKER_DISPLACEMENT.',
    'FREESTREAM_TEMPERATURE':'Freestream static temperature. ELASTICITY uses it as the solid temperature for thermal expansion.',
    'MARKER_NEARFIELD':'Surface inside the mesh where SU2 reads the pressure for EQUIV_AREA. It applies no condition.',
}
HEAT_METHOD='The heat solver updates the solution with EULER_EXPLICIT and EULER_IMPLICIT only.'
RADIATION_METHOD='The P1 radiation solver updates the solution with EULER_IMPLICIT only.'
FEM_METHOD='The DG solvers have no such time integration and stop.'
UPWIND='SU2 builds the same scalar upwind scheme for every upwind name.'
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


TITLES={'Marker Roles':'Boundary Roles','Copied Marker':'Copied Boundary','Wall-function markers':'Wall functions'}


def plain(text):
    """'marker' in the texts of the generator as the window says it. Names of settings stay for the tooltips."""
    text=TITLES.get(text,text or '')
    text=re.sub(r'\bboundary (?=markers?\b)|(?<=Markers whose )boundary ','',text)
    return re.sub(r'\b([Mm])arker(s?)\b(?!s)',lambda m:(('B' if m[1]=='M' else 'b')+('oundaries' if m[2] else 'oundary')),text)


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
    if item.parts and (key in UNITS or key in UNIT_WHEN):
        changes['parts']=tuple(_part(key,part) for part in item.parts)
    return replace(item,**changes) if changes else item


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
    return schema,Navigation(sections,schema)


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
