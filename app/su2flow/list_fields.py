"""Ordered rows for SU2 settings with one value per input."""
import math
import re
from dataclasses import dataclass,field
from core.su2model.codecs import codec_for,decode,encode
from core.su2model.navigation import evaluate_condition
from .aligned_lists import PRIMARY,names,place
from .value_names import unit_text


# The box of one entry of a list of choices, named after what is chosen.
OPTION_LABELS = {'OUTPUT_FILES': 'File type', 'OBJECTIVE_FUNCTION': 'Objective', 'DV_KIND': 'Design variable',
                 'SA_OPTIONS': 'Model option', 'SST_OPTIONS': 'Model option', 'LM_OPTIONS': 'Model option',
                 'SURFACE_MOVEMENT': 'Movement', 'INC_INLET_TYPE': 'Inlet type', 'INC_OUTLET_TYPE': 'Outlet type',
                 'TURBOMACHINERY_KIND': 'Machine type', 'TURBO_PERF_KIND': 'Performance type',
                 'TOPOL_OPTIM_FILTER_KERNEL': 'Filter shape'}


def supported(spec):
    return (spec.name=="CUSTOM_OUTPUTS" or spec.codec in ('aligned_list','enum_list','file_list','marker_list','marker_pairs','token_list')
            or spec.codec in ('marker_stride','marker_enum_values'))


def turbulence_parts(case, scope):
    """CConfig.cpp 5977–5990. Do not infer a model on an incomplete case."""
    if case.get('SOLVER',scope).value not in ('RANS','INC_RANS'):
        return ()
    model=case.get('KIND_TURB_MODEL',scope).value
    return {'SA':('turbulent to laminar viscosity ratio',),
            'SST':('turbulence intensity','turbulent-to-laminar viscosity ratio')}.get(model,())


def check_turbulence(case,scope,counts):
    parts=turbulence_parts(case,scope)
    if parts:
        model=case.get('KIND_TURB_MODEL',scope).value
        for i,count in enumerate(counts,1):
            if count!=len(parts):
                error=ValueError(f'MARKER_INLET_TURBULENT row {i} has {max(0,count)} values. '
                                 f'{model} needs exactly {len(parts)} ({", ".join(parts)}).')
                error.key,error.scope='MARKER_INLET_TURBULENT',scope
                raise error


def source_pairs(rows):
    """Read earlier one-token drafts without shifting incomplete pair rows."""
    if rows and all(len(row) == 1 for row in rows):
        values = tuple(row[0] for row in rows)
        return tuple(values[i:i+2] for i in range(0, len(values), 2))
    return tuple(rows)


def _choices(session,key,scope,row,field):
    """The types SU2 accepts in this case. A type from the file stays for its own marker."""
    choices=field.get('allowed_values',())
    if key not in ('MARKER_GILES','MARKER_RIEMANN') or field['type']!='enum':
        return choices
    from .boundary_support import types
    refused=types(session.case,scope,key)
    held={r.kind for r in session.case.get(key,scope).value or () if row and r.marker==row[0]} if refused else ()
    return tuple(v for v in choices if v not in refused or v in held)


def _type_place(case,scope,key,index,row,rows):
    """The type of an inlet or outlet follows its name, also while rows are added and removed."""
    old=names(case,scope,key)
    if rows is None:
        return old.index(row[0]) if row and row[0] in old else index
    return place(old,[r[0] if r else '' for r in rows],index) if index<len(rows) else None


INC=('INC_EULER','INC_NAVIER_STOKES','INC_RANS')
#: SU2 compares the pressure of an incompressible inlet or outlet with a pressure that is 0 in the free stream
#: (CIncEulerSolver.cpp 2726-2746 and 2985). The other solvers take the pressure of the gas itself.
PRESSURES={'Total pressure':'Total pressure ({})','Static pressure':'Static pressure ({})',
           'Static pressure at mid-span':'Static pressure at mid-span ({})','Back pressure (static)':'Back pressure (static, {})',
           'Total nozzle pressure':'Total nozzle pressure ({})','Fan face pressure':'Fan face pressure ({})'}
#: What the values can be while the type of a Riemann or Giles boundary is not chosen. X, Y and Z name a Mach number.
OPEN={'First value (follows the Riemann type)':'Pressure or density',
      'Second value (follows the Riemann type)':'Temperature, velocity or density',
      'Direction (follows the Riemann type)':'Flow direction or Mach number',
      'First value (follows the Giles type)':'Pressure or mass flow',
      'Second value (follows the Giles type)':'Temperature or relaxation factor',
      'Mach number (x, y, z)':'Mach number'}
NORMAL,TANGENTIAL='Normal part of the flow direction','Tangential part of the flow direction'
SPAN,ANGLE='Span part of the flow direction','Angle towards the span'
DEPTH=dict(si='metre of depth',us='foot of depth')
#: The names that these values have in the API. A label can change, the name stays.
API_NAMES={NORMAL:'flow_direction_x',TANGENTIAL:'flow_direction_y',SPAN:'flow_direction_z',ANGLE:'flow_direction_z',
           **{'Total heat rate of the wall per '+depth:'total_heat_rate_of_the_wall' for depth in DEPTH.values()}}


def _clear(case,scope,key,label,unit,chosen):
    """(label, unit) where the text of the generator is wrong or says too little. ``chosen`` is the setting that gave it."""
    inc=case.get('SOLVER',scope).value in INC
    if inc and key=='MARKER_INLET' and label=='Total pressure' and chosen!='INC_INLET_TYPE':
        return 'Velocity magnitude or total pressure',None
    if inc and key=='MARKER_OUTLET' and label=='Back pressure (static)' and chosen!='INC_OUTLET_TYPE':
        return 'Back pressure or target mass flow',None
    if key=='MARKER_ACTDISK' and case.get('ACTDISK_TYPE',scope).value=='DRAG_MINUS_THRUST' and 'drag minus' in label:
        return label+' (coefficient)',None          # times 0.5 rho V^2 REF_AREA (CEulerSolver.cpp 3727, 3943-3945)
    if key=='MARKER_ACTDISK' and 'rev/min' in label and case.get('ACTDISK_TYPE',scope).value!='BLADE_ELEMENT':
        return label+' (unused)',None               # only the blade element disk reads it (CEulerSolver.cpp 4394)
    if label in PRESSURES:
        return PRESSURES[label].format('gauge' if inc else 'absolute'),unit
    return OPEN.get(label,label),unit


def _direction(case,scope,key,label,kind):
    """The names of a direction that is not X, Y and Z of the mesh, else None."""
    flat=case.mesh_dimension(scope)==2              # the third number is not read
    if key=='MARKER_GILES':                         # CEulerSolver.cpp 6529-6533, 6558-6565, 6584-6589
        third=ANGLE+(' (unused)' if flat else ' (rad)')
    elif key=='MARKER_RIEMANN' and kind=='TOTAL_CONDITIONS_PT' and case.get('MARKER_TURBOMACHINERY',scope).value:
        third=SPAN+(' (unused)' if flat else '')    # CEulerSolver.cpp 5839-5841
    elif key=='MARKER_RIEMANN' and kind=='TOTAL_CONDITIONS_PT' and flat:
        third=SPAN+' (unused)'                      # CEulerSolver.cpp 5354-5359
    else:
        return None
    return None if label.startswith('Not used') else (NORMAL,TANGENTIAL,third)


def columns(session,key,scope,index,row,rows=None):
    """(label, type, choices) of each value of one row. ``rows`` are all rows of an open list editor."""
    spec=session.case.table.get(key)
    if key=='CUSTOM_OUTPUTS':
        from .custom_outputs import columns as output_columns
        return output_columns(session,scope,row)
    if key == 'USER_SOURCE_NAMES':
        return [('Production source', 'text', ()), ('Consumption source', 'text', ())]
    if spec.codec in ('enum_list','aligned_list'):
        return [(OPTION_LABELS.get(key,'Choice'),'enum',session.options(key,scope))]
    if spec.codec in ('token_list','file_list','marker_list'):
        return [({'file_list':'File','token_list':'Name','marker_list':'Boundary'}[spec.codec],'text',())]
    case=session.case
    result=[]
    system='us' if case.get('SYSTEM_MEASUREMENTS',scope).value=='US' else 'si'
    selection={}
    for field in session.schema.get(key).fields:
        label=field['label']
        unit=field.get('unit')
        kind=field['type']
        chosen=''
        for rule in field.get('label_when',()):
            if not evaluate_condition(rule.get('when'),case,scope,session.nav.definitions):
                continue
            name=rule.get('key')
            value=selection.get(rule.get('field'))
            if name and case.table.has(name):
                value=case.get(name,scope).value
                if isinstance(value,(tuple,list)):
                    at=_type_place(case,scope,key,index,row,rows) if PRIMARY.get(name)==key else index
                    value=value[at] if at is not None and at<len(value) else None
            if value in rule['labels']:
                label=rule['labels'][value]
                unit=rule.get('units',{}).get(value)
                chosen=name
                break
        label,unit=_clear(case,scope,key,label,unit,chosen)
        if key=='MARKER_HEATFLUX' and unit and case.get('INTEGRATED_HEATFLUX',scope).value is True:
            # SU2 divides the value by the area of the wall (CIncNSSolver.cpp:490, CHeatSolver.cpp:431).
            # In 2D the area is the length of the wall in the plane, also in an axisymmetric case (CGeometry.cpp:2809-2840).
            flat=case.mesh_dimension(scope)==2
            label='Total heat rate of the wall'+(' per '+DEPTH[system] if flat else '')
            unit={'si':'W/m','us':'lbf/s'} if flat else {'si':'W','us':'lbf*ft/s'}
        elif key=='MARKER_OUTLET' and unit and unit.get('si')=='kg/s' and case.mesh_dimension(scope)==2 and case.get('AXISYMMETRIC',scope).value is not True:
            unit={'si':'kg/(s*m)','us':'slug/(s*ft)'}       # of the flow through one metre of depth
        elif key=='MARKER_ENGINE_INFLOW' and unit and unit.get('us')=='slug/s':
            unit={**unit,'us':'lbm/s'}      # SU2 divides by 32.174 (CEulerSolver.cpp:7898)
        if kind=='enum':
            selection[field['name']]=row[len(result)] if len(row)>len(result) else ''
        suffix=f" ({unit_text(unit[system])})" if unit and unit.get(system) else ''
        if kind=='vec3':
            parts=_direction(case,scope,key,label,next(iter(selection.values()),''))
            result.extend((text,'float',()) for text in parts or [label+' '+axis+suffix for axis in 'XYZ'])
        elif kind in ('float_list','record_list'):
            if key in ('MARKER_INLET_SPECIES','MARKER_WALL_SPECIES'):
                paired=key=='MARKER_WALL_SPECIES'
                width=2 if paired else 1
                count=(len(row)-1)//width if row else 0
                if rows is None or not row:         # an open list editor pads its row by itself
                    from .species_inlets import scalar_count
                    count=max(count,scalar_count(case,scope))
                for n in range(max(1,count)):
                    if case.get('KIND_SCALAR_MODEL',scope).value=='FLAMELET':
                        from .flame_labels import boundary
                        name=boundary(case,scope,key,n,row)
                        if paired:
                            result.append((name+' condition','enum',spec.enum_values))
                            choice=row[2*n+1] if 2*n+1<len(row) else ''
                            name+=' '+({'VALUE':'value','FLUX':'flux'}.get(choice,'flux or value'))
                        result.append((name,'float',()))
                        continue
                    from .plain_names import species
                    name=species(case,n,scope)
                    if paired:
                        result.append((f'{name} condition','enum',spec.enum_values))
                    result.append((f'{name} '+('flux or value' if paired else 'mass fraction'),'float',()))
                continue
            parts=field.get('components',())
            for rule in field.get('components_when',()):
                selected=selection.get(rule.get('field'))
                if 'key' in rule:
                    selected=case.get(rule['key'],scope).value
                parts=rule['components'].get(selected,())
            for part in parts:
                units=part.get('unit') or {}
                caption=part['label']+(f' ({unit_text(units[system])})' if units.get(system) else suffix)
                if part['name']=='nu_factor':
                    caption='Turbulent to laminar viscosity ratio'     # the SU2 name is in the tooltip
                if part['name']=='rans_model':
                    result.append((caption,'enum',('NONE','SA','SST')))
                else:
                    result.append((caption,'integer' if part['name']=='n_points' else 'float',()))
            if key=='MARKER_INLET_TURBULENT':
                while len(result)<max(2,len(row)):
                    names=('Turbulence intensity (SST) or nu factor (SA)','Viscosity ratio (SST)')
                    at=len(result)-1
                    result.append((names[at] if at<2 else f'Surplus turbulence value {at+1}','float',()))
        else:
            result.append((label+suffix,kind,_choices(session,key,scope,row,field)))
    if key=='MARKER_WALL_FUNCTIONS':
        from .wall_functions import choices
        result[1]=(*result[1][:2],choices(session,scope))
    if key=='MARKER_ACTDISK' and case.get('ACTDISK_TYPE',scope).value=='VARIABLES_JUMP':
        ratio=case.get('ACTDISK_JUMP',scope).value=='RATIO'
        for offset,band in ((2,'Mach < 0.5'),(5,'Mach ≥ 0.5')):
            for i,quantity in enumerate(('pressure','temperature')):
                name,kind,options=result[offset+i]
                text=('Total '+quantity+' ratio (out/in)' if ratio else
                      'Static '+name.split(' ',1)[1])
                result[offset+i]=(band+' · '+text,kind,options)
            result[offset+2]=(band+' · RPM (unused)',*result[offset+2][1:])
    if key=='MARKER_ACTDISK' and case.get('ACTDISK_TYPE',scope).value=='BLADE_ELEMENT':
        # SU2 reads the first rev/min only (CEulerSolver.cpp 4385-4400).
        for i in (2,3,5,6,7):
            if i<len(result) and '(unused)' not in result[i][0]:
                result[i]=(result[i][0]+' (unused)',*result[i][1:])
    return result


@dataclass(frozen=True)
class ListDraft:
    rows: tuple
    # Alternate wall method inputs belong to this pending editor, never the config.
    alternatives: tuple=field(default=(),compare=False,repr=False)

    @classmethod
    def read(cls,spec,raw):
        if not raw:
            return cls(())
        if spec.name=='CUSTOM_OUTPUTS':
            from .custom_outputs import read
            return cls(read(spec,raw))
        entries=decode(spec,raw)
        rows=[]
        for entry in entries:
            if spec.codec=='marker_pairs':
                values=entry
            elif spec.codec=='marker_stride':
                values=(entry.marker,*((entry.partner,) if entry.partner is not None else ()),*entry.values)
            elif spec.name=='MARKER_WALL_SPECIES':
                values=(entry.marker,*(v for pair in entry.species for v in pair))
            elif spec.codec=='marker_enum_values':
                values=(entry.marker,entry.kind,*entry.values)
            else:
                values=(entry,)
            rows.append(tuple('' if v is None else getattr(v,"text",str(v)) for v in values))
        if spec.name == 'USER_SOURCE_NAMES':
            return cls(source_pairs(rows))
        return cls(tuple(rows))

    @classmethod
    def fault(cls,spec,raw):
        """Why a saved list cannot be shown in boxes, or nothing. A template file can hold a mark such as __NAME__."""
        try:
            cls.read(spec,raw)
        except ValueError as exc:
            return str(exc)
        return ''

    def filled(self,spec):
        """Without the new rows that nobody has typed in. Where the place of a row counts, only the last rows go."""
        kind=1 if spec.name=='CUSTOM_OUTPUTS' else None         # a new output already has its type
        def blank(row):
            return not any(str(text).strip() for j,text in enumerate(row) if j!=kind)
        rows=list(self.rows)
        while rows and blank(rows[-1]):
            rows.pop()
        if spec.codec!='aligned_list' and spec.name!='USER_SOURCE_NAMES':
            rows=[row for row in rows if not blank(row)]
        return self if len(rows)==len(self.rows) else ListDraft(tuple(rows))

    def serialize(self,session,key,scope,*,defer_context=False):
        spec=session.case.table.get(key)
        if key=='CUSTOM_OUTPUTS':
            from .custom_outputs import preview
            return preview(spec,self.rows)[0]
        values=[]
        rows = source_pairs(self.rows) if key == 'USER_SOURCE_NAMES' else self.rows
        if key=='MARKER_INLET_TURBULENT' and not defer_context:
            check_turbulence(session.case,scope,(len(row)-1 for row in rows))
        if key=='MARKER_WALL_FUNCTIONS' and not defer_context:
            from .wall_functions import check_methods
            check_methods(session,scope,(row[1].strip() if len(row)>1 else '' for row in rows))
        for i,row in enumerate(rows):
            cols=columns(session,key,scope,i,row,rows)
            if key=='MARKER_WALL_FUNCTIONS':
                # Syntax is checked here. Solver compatibility uses the final batch.
                cols[1]=(*cols[1][:2],spec.enum_values)
            if key in ('MARKER_GILES','MARKER_RIEMANN') and defer_context:
                cols[1]=(*cols[1][:2],spec.enum_values)
            if key=='MARKER_INLET_TURBULENT' and defer_context and len(row)>=2:
                # The same transaction can switch SST to SA after this row.
                cols=cols[:len(row)]
            if len(cols)!=len(row):
                raise ValueError(f'{key} row {i+1} needs {len(cols)} fields.')
            clean=[]
            for (label,kind,options),raw in zip(cols,row):
                text=raw.strip()
                prefix=f'{key} row {i+1} / {label}'
                if not text or re.search(r'[\s,();%]',text):
                    raise ValueError(f'{prefix} needs a single value.')
                if kind=='enum' and text not in options:
                    raise ValueError(f'{prefix} needs an available option.')
                if kind=='integer' and not re.fullmatch('[0-9]+',text):
                    raise ValueError(f'{prefix} needs a nonnegative integer.')
                if kind=='float' and (not re.fullmatch(r'[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[Ee][+-]?[0-9]+)?',text)
                                      or not math.isfinite(float(text))):
                    raise ValueError(f'{prefix} needs one finite number.')
                clean.append(text)
            if key == 'USER_SOURCE_NAMES':
                values.extend(clean)
            elif spec.codec=='marker_pairs':
                values.append(tuple(clean))
            elif spec.codec in ('marker_stride','marker_enum_values'):
                records=decode(spec,', '.join(clean))
                if len(records)!=1:
                    raise ValueError(f'{key} row {i+1} needs one boundary record.')
                values.append(records[0])
            else:
                values.append(clean[0])
        result=encode(spec,tuple(values))
        typed=decode(spec,result)
        if len(typed)!=len(values) and not (values==['NONE'] and spec.codec=='enum_list'):
            raise ValueError(f'{key} contains a reserved name or incomplete row.')
        for issue in codec_for(spec).check(typed,spec):
            if issue.severity=='error':
                raise ValueError(issue.message)
        return result

