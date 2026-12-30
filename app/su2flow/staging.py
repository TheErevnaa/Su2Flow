"""Create a portable case without invoking any local solver."""
from pathlib import Path,PurePosixPath
import hashlib
import json
import re
from zipfile import ZipFile,ZIP_DEFLATED
from core.su2model.package import mesh_file_name

GRADIENTS=('DISCRETE_ADJOINT','CONTINUOUS_ADJOINT','FINDIFF','NONE')
OPTIMIZERS=('SLSQP','CG','BFGS','POWELL')
AUXILIARY=('ACTDISK_FILENAME','BEM_PROP_FILENAME','INLET_FILENAME','CANTERA_MECHANISM_FILE',
           'FEA_FILENAME','PRESTRETCH_FILENAME','REFERENCE_GEOMETRY_FILENAME',
           'FILENAMES_INTERPOLATOR','MULTIPOINT_MESH_FILENAME')
MODES=('check','direct','adjoint','optimization','deformation')


def default_gradient(case):
    """The gradient of a case that names none in GRADIENT_METHOD: the adjoint that MATH_PROBLEM asks for."""
    return 'CONTINUOUS_ADJOINT' if case.get('MATH_PROBLEM').value=='CONTINUOUS_ADJOINT' else 'DISCRETE_ADJOINT'


def gradient_check(case,gradient):
    """Case-specific controls in verification/gradient-check, never a correction factor."""
    if gradient not in ('DISCRETE_ADJOINT','CONTINUOUS_ADJOINT') or case.zone_scopes():
        return ''
    def value(key):
        return case.get(key).value
    if value('SOLVER')!='EULER' or value('TIME_DOMAIN') or value('OPT_OBJECTIVE') is None:
        return ''
    objectives=value('OPT_OBJECTIVE')
    variables=value('DEFINITION_DV')
    if not (isinstance(objectives,(tuple,list)) and len(objectives)==1 and
            getattr(objectives[0],'name',None)=='DRAG' and isinstance(variables,(tuple,list)) and
            any(getattr(dv,'kind',None)=='HICKS_HENNE' and dv.params and dv.params[0]==1 for dv in variables)):
        return ''
    flux=value('CONV_NUM_METHOD_FLOW')
    if gradient=='CONTINUOUS_ADJOINT':
        if flux!='JST' or value('CONV_NUM_METHOD_ADJFLOW')!='JST':
            return ''
        result=('Continuous JST reversed the drag slope at 50% chord (+0.025449 versus −0.100590). '
                'At 30% chord the sign agreed and the difference was 3.50%.')
    else:
        levels=value('MGLEVEL')
        if not isinstance(levels,int) or levels<=0:
            return ''
        if flux=='JST':
            difference='42.64% and 6.15% for JST'
        elif flux=='ROE' and value('MUSCL_FLOW') is False:
            difference='25.92% and 3.06% for first-order Roe'
        else:
            return ''
        result=(f'At 50% and 30% chord, discrete drag gradients with MGLEVEL=2 differed from centered '
                f'differences by {difference}, respectively. Both differences fell below 0.02% '
                'with MGLEVEL=0 for the adjoint.')
    return ('NACA0012 upper Hicks–Henne tests. '+result+
            ' Check your own gradient with small paired perturbations.')


def method_guidance(optimizer,gradient,case=None):
    constrained=optimizer=='SLSQP'
    advice=['SLSQP uses design bounds and equality and inequality constraints.' if constrained else
            f'{optimizer} is unconstrained in the solver. Use SLSQP for bounds or constraints.']
    if optimizer=='POWELL':
        advice.append('Powell uses function values only. Select NONE for Gradient.')
    elif gradient=='NONE':
        advice.append('SciPy estimates gradients numerically. Each variable can require an extra solve.')
    elif gradient=='FINDIFF':
        advice.append('The solver estimates gradients using perturbed designs.')
    elif gradient=='CONTINUOUS_ADJOINT':
        advice.append('Check adjoint numerics, nondimensionalization and convergence fields.')
    else:
        advice.append('Discrete adjoints require the adjoint build of the solver (SU2_CFD_AD).')
    advice.append('One optimizer iteration may evaluate many designs.')
    if case is not None and optimizer!='POWELL':
        check=gradient_check(case,gradient)
        if check:
            advice.append(check)
    return ' '.join(advice)


def slsqp_settings(case,errors,warnings):
    import math
    for index,dv in enumerate(case.get('DEFINITION_DV').value or (),1):
        if dv.scale is not None and float(dv.scale)==0:
            errors.append(f'DEFINITION_DV row {index} has zero scale. SLSQP divides the initial value by this scale.')
    factor=float(case.get('OPT_RELAX_FACTOR').value)
    if factor==0:
        return None
    lower=float(case.get('OPT_BOUND_LOWER').value)/factor
    upper=float(case.get('OPT_BOUND_UPPER').value)/factor
    accuracy=float(case.get('OPT_ACCURACY').value)*float(case.get('OPT_GRADIENT_FACTOR').value)
    objectives=case.get('OPT_OBJECTIVE').value or ()
    if len(objectives)==1 and objectives[0].scale is not None:
        accuracy*=float(objectives[0].scale)
    if not all(map(math.isfinite,(lower,upper,accuracy))):
        errors.append('Scaled SLSQP bounds and accuracy must be finite.')
        return None
    if lower>upper:
        errors.append('OPT_BOUND_LOWER must not exceed OPT_BOUND_UPPER after division by OPT_RELAX_FACTOR.')
    if accuracy<=0:
        warnings.append('The effective SLSQP accuracy is nonpositive. Check accuracy and scaling factors.')
    return dict(lower=lower,upper=upper,accuracy=accuracy)


def portable(name):
    if not isinstance(name,str) or not name or '\\' in name or ':' in name:
        raise ValueError(f'Expected a relative Linux filename, got {name!r}')
    p=PurePosixPath(name)
    if p.is_absolute() or '..' in p.parts or not p.parts or any(x.startswith('-') for x in p.parts):
        raise ValueError(f'Unsafe package path {name!r}')
    return p.as_posix()


def optional_input(report,name):
    """Whether SU2 can run without this file, because a library also looks in its own data folders."""
    return name in report.get('optional_inputs',{}) and 'additional input' not in report['inputs'].get(name,())


def leave_out(report,name):
    """An optional input that the case folder does not hold."""
    report['inputs'].pop(name,None)
    note=report['optional_inputs'][name]
    if note not in report['warnings']:
        report['warnings'].append(note)


def include(report,name):
    """An input that the case folder holds. The note on a missing optional file is then untrue."""
    report['inputs'].setdefault(name,['optional library file'])
    note=report.get('optional_inputs',{}).get(name)
    report['warnings'][:]=[text for text in report['warnings'] if text!=note]


def check_package_paths(files,needs):
    """Every staged file must be writable as a file on both desktop platforms."""
    reserved={'console.log','cancel.request','run-status.json'}
    names=[*files,*needs,'manifest.json','run_su2.py']
    paths={name.casefold():name for name in names}
    if len(paths)!=len(names):
        raise ValueError('Duplicate or reserved package path')
    for folded,name in paths.items():
        root=folded.partition('/')[0]
        if root in reserved:
            raise ValueError(f'Reserved runtime file {root}. Choose a different input path for {name}.')
        for parent in PurePosixPath(folded).parents:
            if parent.as_posix() in paths:
                raise ValueError(f'Package file {paths[parent.as_posix()]} cannot also be a folder for {name}.')


def prepare(session,mode='check',ranks=1,gradient=None,optimizer='SLSQP',extras=None,launch=None):
    if gradient is None:
        gradient=default_gradient(session.case)
    if mode not in MODES or gradient not in GRADIENTS or optimizer not in OPTIMIZERS:
        raise ValueError('Unknown driver or method')
    if type(ranks) is not int or ranks<1:
        raise ValueError('MPI ranks must be a positive integer')
    if extras is not None and not isinstance(extras,list):
        raise ValueError('Additional input paths must be a list')
    from .launch_options import validate as validate_launch
    launch=validate_launch(launch,ranks)
    case=session.case
    from .viscosity_diagnostics import scoped_diagnostics
    def concerns(d):
        # Only the Python optimization driver reads OPT_OBJECTIVE (CConfig.cpp 3083).
        if d.code=='opt_objective_order' and mode!='optimization':
            return False
        # Only SU2_CFD needs these (CConfig.cpp 5312, CDriver.cpp 1620). SU2_DEF runs without them.
        return not (mode=='deformation' and d.code=='explicit_value_missing' and d.key in ('SOLVER','CONV_NUM_METHOD_FLOW'))
    errors=[f'{d.scope} / {d.key or d.code} / {d.message}' for d in scoped_diagnostics(case)
            if d.severity=='error' and concerns(d)]
    warnings=[]
    from .package_checks import audit_formats,primal_names,restart_names
    errors.extend(audit_formats(case))
    from . import solver_build
    from .wrapper_driver import PREFIX
    if mode in ('direct','adjoint') and PREFIX not in case.document().to_text():
        errors.extend(f'{scope} / PYTHON_CUSTOM_SOURCE / The case asks for a source that Python supplies, but SU2Flow has no source '
                      'formula. The solver would run without the source. Enter the formula, or switch this off.'
                      for scope in case.scopes() if 'PYTHON_CUSTOM_SOURCE' in case.keys(scope)
                      and case.get('PYTHON_CUSTOM_SOURCE',scope).value is True)
    if mode!='deformation':                     # SU2_DEF reads no boundary values
        from .boundary_run_checks import checks
        for level,text in checks(session):
            (errors if level=='error' else warnings).append(text)
    files={}
    needs={}
    optional={}
    invalid_paths=set()
    disk_options=('ACTDISK_FILENAME','BEM_PROP_FILENAME')
    unused_disks={(scope,key):None for scope in case.scopes() for key in disk_options
                  if key in case.keys(scope)}
    mlp=False
    axisymmetric_zones=[]

    def checked_path(name, scope, reason):
        try:
            return portable(name)
        except ValueError as exc:
            if (scope, name) not in invalid_paths:
                errors.append(f'{reason} / {exc}. Place the file inside the selected input folder '
                              'and use a relative Linux filename within that folder.')
                invalid_paths.add((scope, name))
            return None

    def require(name,reason,*,label=None):
        if name:
            path=checked_path(name,scope,label or reason)
            if path:
                needs.setdefault(path,[]).append(reason)
    zones=case.zone_scopes()
    if zones and mode in ('check','direct') and case.get('TIME_DOMAIN').value:
        from decimal import Decimal
        step=Decimal(str(float(case.get('TIME_STEP').value)))
        stop=Decimal(str(float(case.get('MAX_TIME').value)))
        count=int(case.get('TIME_ITER').value)
        if (not case.get('RESTART_SOL').value and not float(case.get('UNST_CFL_NUMBER').value)
                and 0 < stop < step * (count-1)):
            warnings.append('With several zones the solver can continue beyond MAX_TIME when driver CUR_TIME stays at zero. '
                            'Review TIME_ITER and TIME_STEP and verify the actual output times.')
    separate=zones and all('MESH_FILENAME' in case.keys(z) for z in zones)
    for scope in case.scopes():
        name='case.cfg' if scope=='master' else portable(case.zone_filename(scope))
        if name in files:
            raise ValueError('Conflicting config filenames')
        files[name]=case.to_bytes(scope)
        from .wall_heat_conditions import audit as audit_wall_heat
        wall_heat_errors,wall_heat_notes=audit_wall_heat(case,scope,mode)
        errors.extend(f'{scope} / {item}' for item in wall_heat_errors)
        warnings.extend(f'{scope} / {item}' for item in wall_heat_notes)
        def get(k):
            return case.get(k,scope).value
        if scope!='master' or not zones:
            from .config_rules import audit as audit_rules
            rule_errors,rule_notes=audit_rules(case,scope,mode,gradient)
            errors.extend(f'{scope} / {item}' for item in rule_errors)
            warnings.extend(f'{scope} / {item}' for item in rule_notes)
        if mode!='deformation' and (scope!='master' or not zones):
            if solver_build.needed(case,(scope,)):
                mlp=True
                warnings.append(f'{scope} / INTERPOLATION_METHOD / MLP requires a build '
                                'with MLPCpp enabled (-Denable-mlpcpp=true). Check the selected solver '
                                'and all FILENAMES_INTERPOLATOR inputs before running.')
            if get('FLUID_MODEL')=='MUTATIONPP':
                # CMutationTCLib.cpp 34 gives the library a mixture name. SU2 has no option for its file or folder.
                mixture=str(get('GAS_MODEL') or '')
                note=(f'{scope} / GAS_MODEL / Mutation++ looks for the mixture {mixture} itself. A file {mixture}.xml in the '
                      'case folder is copied with the case. Otherwise the data folder of the library on the machine '
                      'that runs the solver must hold it.')
                warnings.append(note)
                if re.fullmatch(r'\w[\w.+-]*',mixture):
                    optional[mixture+'.xml']=note
            from .species_inlets import missing_composition
            from .species import input_issues, transport_notice
            review=transport_notice(case,scope)
            if review:
                warnings.append(f'{scope} / {review.key} / {review.message}')
            for issue in input_issues(case,scope):
                target=warnings if mode=='check' else errors
                target.append(f'{scope} / {issue.key} / {issue.message}')
            composition=missing_composition(case,scope)
            if composition:
                target=warnings if mode=='check' else errors
                target.append(f'{scope} / {composition.key} / {composition.message}')
            from .inverse_inputs import audit as audit_pressure_inputs
            audit_pressure_inputs(case,scope,mode,require,errors,warnings,extras)
            from .operating import audit as audit_operating
            from .radiation import audit as audit_radiation
            invalid,notes=audit_operating(case,scope)
            from .inverse_heat import audit as audit_inverse_heat
            heat_errors,heat_notes=audit_inverse_heat(case,scope,mode)
            invalid.extend(heat_errors)
            notes.extend(heat_notes)
            if get('KIND_SCALAR_MODEL') == 'FLAMELET' and get('FLUID_MODEL') == 'FLUID_FLAMELET':
                count = len(get('USER_SCALAR_NAMES') or ())
                if len(get('USER_SOURCE_NAMES') or ()) != 2 * count:
                    invalid.append(f'USER_SOURCE_NAMES needs one production and consumption pair for each of the {count} user scalars.')
            from .startup_aids import audit as audit_startup
            startup_errors,startup_notes=audit_startup(case,scope)
            invalid.extend(startup_errors)
            notes.extend(startup_notes)
            from .linear_settings import audit as audit_linear
            linear_errors,linear_notes=audit_linear(case,scope)
            invalid.extend(linear_errors)
            notes.extend(linear_notes)
            from .reconstruction import audit as audit_reconstruction
            reconstruction_errors,reconstruction_notes=audit_reconstruction(case,scope)
            invalid.extend(reconstruction_errors)
            notes.extend(reconstruction_notes)
            from .materials import audit as audit_materials
            material_errors,material_notes=audit_materials(case,scope)
            invalid.extend(material_errors)
            notes.extend(material_notes)
            from .chemistry_inputs import compositions as audit_compositions
            composition_errors,composition_notes=audit_compositions(case,scope)
            invalid.extend(composition_errors)
            notes.extend(composition_notes)
            from .liquid_properties import audit as audit_liquid
            liquid_errors,liquid_notes=audit_liquid(case,scope)
            invalid.extend(liquid_errors)
            notes.extend(liquid_notes)
            from .transport_review import audit as audit_transport
            transport_errors,transport_notes=audit_transport(case,scope)
            invalid.extend(transport_errors)
            notes.extend(transport_notes)
            problems,notices=audit_radiation(case,scope)
            from .turbulence import audit as audit_turbulence
            failures,advice_turb=audit_turbulence(case,scope)
            from .wall_functions import audit as audit_walls
            wall_errors,wall_notes=audit_walls(case,scope)
            invalid.extend(wall_errors)
            notes.extend(wall_notes)
            from .dg_pressure_output import warnings as dg_warnings
            notes.extend(dg_warnings(case,scope))
            from .volume_choices import warnings as volume_warnings
            notes.extend(volume_warnings(case,scope))
            from .output_choices import overlaps,suggestions
            for output_key in ('HISTORY_OUTPUT','SCREEN_OUTPUT'):
                selected=get(output_key)
                if isinstance(selected,(tuple,list)):
                    notes.extend(overlaps(output_key,selected,suggestions(case,scope,output_key)))
            if get('ACTDISK_TYPE')=='BLADE_ELEMENT':
                pairs=get('MARKER_ACTDISK')
                if isinstance(pairs,(list,tuple)) and len(pairs)>1:
                    # CEulerSolver.cpp (v8.6.0), lines 4372–4401 and 4496–4507.
                    notes.append('The solver shares one center, axis and rotational speed across BLADE_ELEMENT '
                                 'actuator disks. Mesh boundary order can change which disk reports zero thrust. '
                                 'Use one MARKER_ACTDISK pair per run for independent blade-element loads.')
            invalid.extend(failures)
            notes.extend(advice_turb)
            invalid.extend(problems)
            notes.extend(notices)
            errors.extend(f'{scope} / {item}' for item in invalid)
            warnings.extend(f'{scope} / {item}' for item in notes)
            from .axisymmetric import euler_notice,uses_ideal_source
            notice=euler_notice(case,scope)
            if notice:
                warnings.append(f'{scope} / AXISYMMETRIC / {notice}')
                if uses_ideal_source(case,scope):
                    axisymmetric_zones.append(scope)
            from .expressions import audit as audit_expression,uses_custom_objective
            invalid_outputs=False
            for key in ('CUSTOM_OUTPUTS','CUSTOM_OBJFUNC'):
                if not case.is_set(key,scope):
                    continue
                if key=='CUSTOM_OBJFUNC' and not uses_custom_objective(case,scope,optimizer=mode=='optimization'):
                    continue
                blocking=[]
                audit_expression(key,case.get(key,scope).raw,blocking=blocking)
                errors.extend(f'{scope} / {key} / {message}' for message in blocking)
                if key=='CUSTOM_OBJFUNC' and not blocking:
                    from .output_symbols import objective_notes
                    warnings.extend(f'{scope} / {key} / {note}' for note in objective_notes(case,scope))
                if key=='CUSTOM_OUTPUTS' and blocking:
                    invalid_outputs=True
            if case.is_set('CUSTOM_OUTPUTS',scope) and not invalid_outputs:
                from .custom_outputs import read,preview
                from .output_symbols import contexts
                spec=case.table.get('CUSTOM_OUTPUTS')
                try:
                    rows=read(spec,case.get('CUSTOM_OUTPUTS',scope).raw)
                    _,notes=preview(spec,rows,profiles=contexts(case,scope))
                except ValueError as exc:
                    notes=[str(exc)]
                warnings.extend(f'{scope} / CUSTOM_OUTPUTS / {note}' for note in notes)
        fmt=get('MESH_FORMAT')
        # A master without a mesh entry supplies a default only for zones that need it.
        if (fmt not in ('BOX','RECTANGLE') and
                ((scope=='master' and (not separate or 'MESH_FILENAME' in case.keys())) or
                 (scope!='master' and case.is_set('MESH_FILENAME',scope)))):
            mesh_name=mesh_file_name(get('MESH_FILENAME'),fmt)
            require(mesh_name,scope+' mesh',label=scope+' / MESH_FILENAME')
        # SU2 reads these files even when the filename line is absent. Only
        # request the defaults for consumers enabled in a physical scope.
        consumers=set()
        if mode!='deformation' and (scope!='master' or not zones):
            if get('SPECIFIED_INLET_PROFILE') and get('MARKER_INLET'):
                consumers.add('INLET_FILENAME')
            if get('MARKER_ACTDISK'):
                disk=get('ACTDISK_TYPE')
                if disk=='VARIABLE_LOAD':
                    consumers.add('ACTDISK_FILENAME')
                elif disk=='BLADE_ELEMENT':
                    consumers.add('BEM_PROP_FILENAME')
            from .config_rules_files import extra_consumers
            more,unnamed=extra_consumers(case,scope)
            consumers|=more
            if mode!='check':
                for filename in unnamed:
                    require(filename,scope+' gust vortices')
                from .motion_inputs import external_files
                try:
                    for filename in external_files(case,scope,mode):
                        require(filename,scope+' surface positions')
                except ValueError as exc:
                    errors.append(str(exc))
        for key in AUXILIARY:
            if key=='INLET_FILENAME' and mode=='deformation':
                continue
            if key in disk_options:
                if key not in consumers:
                    continue
                owner=scope if key in case.keys(scope) else 'master'
                unused_disks.pop((owner,key),None)
            if not case.is_set(key,scope):
                if key not in consumers:
                    continue
                from .config_rules_files import structural_name
                warnings.append(f'{scope} / {key} / the solver uses the default input file {structural_name(case,scope,key)}. '
                                'Include it in the selected input folder or specify a filename.')
            elif key not in consumers and key not in session.active[scope]:
                continue
            value=get(key)
            if key in ('INLET_FILENAME','PRESTRETCH_FILENAME','REFERENCE_GEOMETRY_FILENAME'):
                # SU2 opens these names with a suffix.
                from .config_rules_files import structural_name
                if key not in consumers:
                    continue
                opened=structural_name(case,scope,key)
                if key=='INLET_FILENAME' and case.is_set(key,scope) and opened!=value:
                    literal='The solver uses NONE as a literal filename here. ' if value=='NONE' else ''
                    warnings.append(f'{scope} / {key} / {literal}The solver opens {opened} for {key}= {value}. '
                                    'Give the profile that name.')
                require(opened,scope+' '+key)
                continue
            if key in consumers and value=='NONE':
                warnings.append(f'{scope} / {key} / the solver uses NONE as a literal filename here. '
                                'Set a filename or unset the field to use its default.')
                require(value,scope+' '+key)
            else:
                for filename in value if isinstance(value,(list,tuple)) else [value]:
                    if key=='CANTERA_MECHANISM_FILE' and str(filename or '').startswith('/'):
                        warnings.append(f'{scope} / {key} / {filename} is outside the case folder. SU2Flow does not copy or '
                                        'check it. It must exist on the machine that runs the solver.')
                    elif filename and filename!='NONE':
                        require(filename,scope+' '+key)
                        path=checked_path(filename,scope,scope+' '+key) if key=='CANTERA_MECHANISM_FILE' else None
                        if path:
                            # CFluidCantera.cpp: newSolution searches the run folder, then the folders of the library.
                            note=(f'{scope} / {key} / {filename} is not in the case folder. Cantera then looks in its own '
                                  'data folders, which hold mechanisms such as gri30.yaml. Add the file to the case '
                                  'folder if it is your own.')
                            optional[path]=note
                            folder=Path(case.path).parent if case.path else None
                            if folder and not (folder/path).exists():
                                warnings.append(note)
        if mode=='adjoint' and (scope!='master' or not zones):
            try:
                names=primal_names(case,scope)
            except ValueError as exc:
                errors.append(f'{scope} / {exc}')
                names=()
            if names is None and not extras:
                errors.append(f'{scope} / Add the exact primal solution file names for this adjoint run.')
            for filename in names or ():
                require(filename,scope+' primal solution')
            if get('RESTART_SOL'):
                from .design_names import first_adjoint
                first_adjoint(case,scope,files,name,extras,warnings)
        elif mode not in ('deformation','adjoint') and get('RESTART_SOL'):
            ext='.dat' if get('READ_BINARY_RESTART') else '.csv'
            base=get('SOLUTION_FILENAME')
            if get('TIME_DOMAIN') or case.zone_scopes():
                if extras:
                    warnings.append(scope+' requires explicit time or zone restart files')
                elif scope!='master' or not zones:
                    try:
                        names=restart_names(case,scope)
                    except ValueError as exc:
                        errors.append(f'{scope} / {exc}')
                        names=()
                    if names is None:
                        errors.append('Add the exact restart file names for time-dependent or multizone cases')
                    for filename in names or ():
                        old=ext=='.dat' and filename.endswith('.csv')
                        require(filename,scope+(' node positions' if old else ' restart'))
            elif base:
                from .output_names import restart_stem
                require(restart_stem(base)+ext,scope+' restart')
        for k in case.keys(scope):
            if session.schema.has(k) and session.nav.widget(k)=='file' and k!='CONFIG_LIST':
                value=get(k)
                if k=='CANTERA_MECHANISM_FILE' and str(value).startswith('/'):
                    continue                     # legal for Cantera, noted above
                if isinstance(value,str) and value:
                    checked_path(value,scope,scope+' / '+k)
    if mode=='deformation' and 'SURFACE_FILE' in (case.get('DV_KIND').value or ()):
        # config_template.cfg 2310-2323: SU2_DEF reads the new surface positions here.
        scope='master'
        require(case.get('DV_FILENAME').value,'master DV_FILENAME')
    for owner,key in unused_disks:
        warnings.append(f'{owner} / {key} / No matching disk reader uses this setting. '
                        'The filename remains in the configuration.')
    for item in extras or []:
        needs.setdefault(portable(item),[]).append('additional input')
    from .equivalent_inputs import review as review_equivalent_area
    equivalent=review_equivalent_area(case,mode,needs,errors,warnings)
    if (mode!='deformation' and case.get('FIXED_CL_MODE').value and
            (mode=='optimization' or case.get('MATH_PROBLEM').value in (None,'DIRECT'))):
        extra=int(case.get('ITER_DCL_DALPHA').value)
        if extra:
            warnings.append(f'Fixed lift adds {extra} flow iterations for lift derivatives '
                            '(ITER_DCL_DALPHA). This applies to direct solves.')
        if mode=='direct':
            from .output_names import fixed_lift_stop
            warnings.append(fixed_lift_stop(case))
    constraints=[]
    targets=None
    output=None
    slsqp=None
    if mode=='deformation':
        if case.zone_scopes() or case.get('MESH_FORMAT').value!='SU2':
            errors.append('Deformation requires one mesh zone. Convert a CGNS mesh to .su2 under Mesh first.')
        if case.get('MESH_OUT_FORMAT').value not in (None,'SU2'):
            errors.append('Set MESH_OUT_FORMAT to SU2. SU2Flow can only review a text .su2 mesh after deformation.')
        if not case.is_set('DV_KIND') or not case.is_set('DV_PARAM'):
            errors.append('Set solver design variables DV_KIND and DV_PARAM before deformation.')
        if 'AIRFOIL' in (case.get('DV_KIND').value or ()):
            errors.append('DV_KIND= AIRFOIL asks for its file on the keyboard, so the mesh deformation run stops here. '
                          'Choose another kind. (CSurfaceMovement.cpp 3933-3947)')
        if case.get('DEFORM_KIND').value=='RBF':
            warnings.append('DEFORM_KIND= RBF needs a mesh deformation program built with MPI. A serial build crashes. '
                            '(CRadialBasisFunctionInterpolation.cpp 300-323)')
        if any(str(case.get(k).value).startswith('PASTIX') for k in ('DEFORM_LINEAR_SOLVER','DEFORM_LINEAR_SOLVER_PREC')):
            warnings.append('PaStiX requires a compatible SU2 build. The tested WSL 8.6.0 binary lacks HAVE_PASTIX.')
        factor=float(case.get('OPT_RELAX_FACTOR').value)
        if factor!=1:
            warnings.append(f'OPT_RELAX_FACTOR is {factor:g}. The mesh deformation run scales control point motion. Review DV_VALUE before running.')
        from .output_names import mesh_output
        output=portable(mesh_output(case))
        if '/' in output:
            errors.append('Use a filename without folders for MESH_OUT_FILENAME.')
        if output.casefold() in {n.casefold() for n in needs}:
            errors.append('MESH_OUT_FILENAME must differ from every input filename.')
        warnings.extend(d.message for d in case.validate() if d.severity=='warning' and d.code.startswith(('ffd_','dv_'))
                        and d.code not in ('dv_ffd_tag_unknown',      # the mesh review checks the box names
                                           'dv_value_missing','dv_marker_missing'))     # errors of check_deformation
        from .design_driver import check_deformation,check_ffd
        check_deformation(case,errors)
        check_ffd(case,errors,warnings)
        argv=(['mpirun','-np',str(ranks)] if ranks>1 else [])+['SU2_DEF','case.cfg']
    elif mode=='optimization':
        from .design_targets import check_driver,review
        check_driver(case,gradient,errors,warnings,optimizer)
        from .design_names import complete
        complete(case,files,errors,warnings)            # the scripts stop at a name that is not in the file
        targets=review(case,errors,warnings)
        for c in case.get('OPT_CONSTRAINT').value or ():
            constraints.append(dict(field=c.name,op=c.op,bound=float(c.value)))
        quantities=[c['field'] for c in constraints]+[v.name for v in case.get('OPT_OBJECTIVE').value or ()]
        if any(k.startswith(('AIRFOIL_','WING_','FUSELAGE_','NACELLE_')) or
               re.match(r'^STATION[0-9]+_',k) for k in quantities):
            if not case.is_set('GEO_MARKER') or not case.get('GEO_MARKER').value:
                warnings.append('Select GEO_MARKER for geometry objectives or constraints. The geometry evaluation can report zero geometry without it.')
        for key,say in (('OPT_OBJECTIVE','Add an objective under Optimization > Objectives.'),
                        ('DEFINITION_DV','Add a design variable under Optimization > Design Variables.')):
            if not case.is_set(key):
                errors.append(say)
        if case.is_set('GRADIENT_METHOD') and case.get('GRADIENT_METHOD').value!=gradient:
            errors.append('Driver gradient conflicts with GRADIENT_METHOD')
        asked=case.get('MATH_PROBLEM').value
        if not case.is_set('GRADIENT_METHOD') and asked in ('DISCRETE_ADJOINT','CONTINUOUS_ADJOINT') and gradient!=asked:
            warnings.append(f'MATH_PROBLEM of the case is {asked}. The gradient chosen here is {gradient}.')
        argv=['python3','shape_optimization.py','-f','case.cfg','-n',str(ranks),
              '-g',gradient,'-o',optimizer,'-z',str(max(1,len(case.zone_scopes()))),'-q','False']
        if optimizer!='SLSQP':
            # -1E10 and 1E10 are SU2's own values for no bound: nothing is ignored then.
            bounds=[key for key,sign in (('OPT_BOUND_LOWER',-1),('OPT_BOUND_UPPER',1))
                    if case.is_set(key) and not sign*float(case.get(key).value)>=1e10]
            ignored=bounds+(['OPT_CONSTRAINT'] if constraints else [])
            if ignored:
                clear=(' Or clear Lower Bound and Upper Bound in Optimization > Settings.' if bounds and not constraints else '')
                errors.append(f"{optimizer} ignores {', '.join(ignored)} in the solver. Select SLSQP to enforce them.{clear}")
        if optimizer=='POWELL' and gradient!='NONE':
            errors.append('POWELL does not use gradients. Choose NONE or a gradient-based optimizer.')
        if gradient=='CONTINUOUS_ADJOINT' and case.get('REF_DIMENSIONALIZATION').value=='DIMENSIONAL':
            warnings.append('The continuous adjoint solver recommends a nondimensional flow solution. Review REF_DIMENSIONALIZATION.')
        if case.is_set('OPT_RELAX_FACTOR') and case.get('OPT_RELAX_FACTOR').value==0:
            errors.append('OPT_RELAX_FACTOR cannot be zero. The driver divides the design bounds by it.')
        if optimizer=='SLSQP':
            slsqp=slsqp_settings(case,errors,warnings)
        warnings.append(method_guidance(optimizer,gradient,case))
    else:
        problem=case.get('MATH_PROBLEM').value
        if mode=='direct' and problem not in ('DIRECT',None):
            errors.append('This case is set to an adjoint run. Start it under Optimization > Run Optimization, '
                          'or set the problem to Direct under Optimization.')
        if mode=='adjoint' and problem not in ('DISCRETE_ADJOINT','CONTINUOUS_ADJOINT'):
            errors.append('Set MATH_PROBLEM to DISCRETE_ADJOINT or CONTINUOUS_ADJOINT for an adjoint run.')
        elif mode=='adjoint' and problem=='CONTINUOUS_ADJOINT' and (
                zones or case.get('SOLVER').value not in ('EULER','NAVIER_STOKES','RANS')):
            errors.append('The continuous adjoint of the solver needs one zone and SOLVER EULER, NAVIER_STOKES or RANS.')
        exe='SU2_CFD_AD' if problem=='DISCRETE_ADJOINT' else 'SU2_CFD'
        argv=(['mpirun','-np',str(ranks)] if ranks>1 else [])+[exe]
        if mode=='check':
            argv.append('-d')
        argv.append('case.cfg')
    from .config_rules import audit_run,audit_zones
    program=next((word for word in argv if word.startswith('SU2_')),'SU2_CFD')
    rule_errors,rule_notes=audit_run(case,mode,ranks,program)
    errors.extend(rule_errors+audit_zones(case,mode))
    warnings.extend(rule_notes)
    from .heat_guidance import unlinked
    warnings.extend(unlinked(case))
    from .thermal import stage as stage_thermal
    argv=stage_thermal(case,mode,ranks,files,errors,warnings,argv)
    from .inlet import stage as stage_inlet
    argv=stage_inlet(case,mode,ranks,files,errors,warnings,argv)
    from . import mesh_export
    auxiliary=mesh_export.plan(case,ranks,needs,warnings) if mode=='direct' else {}
    staged_names=list(files)
    if 'mesh_boundary' in auxiliary:
        staged_names.append(auxiliary['mesh_boundary'])
    check_package_paths(staged_names,dict.fromkeys((*needs,*optional)))
    from .output_names import destinations
    outputs=destinations(case,staged_names,needs,warnings) if mode=='direct' else {}
    if mode=='adjoint' and argv==['python3','-I','wrapper_driver.py']:
        # Written by wrapper_driver.py beside the SU2 outputs.
        outputs['sensitivity_outputs']=['load_sensitivity.csv','displacement_sensitivity.csv']
        taken={name.casefold() for name in (*staged_names,*needs)}
        for name in outputs['sensitivity_outputs']:
            if name in taken:
                errors.append(f'{name} is reserved for the adjoint sensitivity output. Rename that input.')
    if zones and mode=='direct':
        from .zone_multiblock import plan as zone_plan
        spec=zone_plan(case,staged_names,needs,ranks,warnings)
        if spec:
            outputs['zone_multiblock']=spec
    from .motion_frames import plan as motion_plan
    from .motion_inputs import moves
    motion=motion_plan(case,files,needs,warnings) if mode=='direct' else None
    equilibrium=any(row.kind=='EQUILIBRIUM_WALL_MODEL'
                    for scope in zones or ['master']
                    for row in case.get('MARKER_WALL_FUNCTIONS',scope).value or ())
    return dict(version='8.6.0',target='Linux',mode=mode,ranks=ranks,argv=argv,
                **({'axisymmetric_euler':axisymmetric_zones} if axisymmetric_zones else {}),
                **({'equivalent_area':equivalent} if equivalent else {}),
                **({'mlpcpp':True,'math_problem':case.get('MATH_PROBLEM').value or 'DIRECT'} if mlp else {}),
                **({'equilibrium_wall':True} if equilibrium else {}),
                **({'slsqp':slsqp} if slsqp else {}),
                **({('motion_series' if moves(case) else 'fixed_volumes'):motion} if motion else {}),
                **({'launch':launch} if launch else {}),
                **outputs,**auxiliary,
                **({'mesh_output':output} if output else {}),
                **({'targets':targets} if targets else {}),
                **({'optional_inputs':optional} if optional else {}),
                constraints=constraints,inputs=needs,errors=errors,warnings=warnings,configs=list(files)),files


def export(session,path,root,*,active_mesh=None,project=None,start_from=None,**params):
    report,configs=prepare(session,**params)
    if report['errors']:
        raise ValueError('\n'.join(report['errors']))
    from . import package_checks
    boundaries=package_checks.snapshot(session.case)
    source=Path(root).resolve(strict=True)
    from .companion_files import follow
    follow(report,source,configs)
    path=Path(path)
    if path.suffix.lower()!='.zip':
        raise ValueError('Choose a new .zip package')
    from .zone_meshes import staged
    embedded=staged(session.case,active_mesh)
    inputs={}
    from . import adjoint_start
    mesh=next((source/name for name,why in report['inputs'].items() if 'master mesh' in why),None)
    primal=adjoint_start.attach(report,session,project,active_mesh,adjoint_start.mesh_digest(active_mesh,mesh),start_from
                                ) if report['mode']=='adjoint' else {}
    absent=[name for name in report['inputs'] if name not in embedded and name not in primal and not optional_input(report,name)
            and not (active_mesh is not None and not embedded and 'master mesh' in report['inputs'][name])
            and not (source/name).exists()]
    if absent:                      # all of them at once, so that one look at the case folder is enough
        raise FileNotFoundError(f"Missing case input {', '.join(absent)}. Looked in {root}. No package was created.")
    for name in dict.fromkeys((*report['inputs'],*report.get('optional_inputs',()))):
        if optional_input(report,name) and not (source/name).exists():
            leave_out(report,name)
            continue
        include(report,name)
        if name in primal:
            inputs[name]=primal[name]
            continue
        if name in embedded:
            configs[name]=embedded[name]
            continue
        if active_mesh is not None and not embedded and 'master mesh' in report['inputs'][name]:
            configs[name]=active_mesh
            continue
        f=(source/name).resolve(strict=True)
        if not f.is_file() or not f.is_relative_to(source):
            raise ValueError(f'Input outside case folder: {name}')
        inputs[name]=f
    from .config_rules_files import verify
    from .job_files import Parts,linux_text
    verify(session.case,report,{**configs,**inputs})
    report['sha256']={}
    configs['run_su2.py']=Path(__file__).with_name('run_su2.py').read_bytes()
    with path.open('x+b') as out:
        try:
            with ZipFile(out,'w',compression=ZIP_DEFLATED) as bundle:
                for name,data in configs.items():
                    if name in report['inputs']:        # a mesh of the project
                        with bundle.open(name,'w',force_zip64=True) as dst:
                            before,report['sha256'][name]=linux_text(Parts(data).read,dst.write)
                        if before!=report['sha256'][name]:
                            report.setdefault('source_sha256',{})[name]=before
                        continue
                    bundle.writestr(name,data)
                    report['sha256'][name]=hashlib.sha256(data).hexdigest()
                for name,f in inputs.items():
                    with f.open('rb') as src,bundle.open(name,'w',force_zip64=True) as dst:
                        before,report['sha256'][name]=linux_text(src.read,dst.write)
                    if before!=report['sha256'][name]:
                        report.setdefault('source_sha256',{})[name]=before
                package_checks.attach(report,boundaries,bundle.open)
                from . import mesh_export
                sidecar=mesh_export.generate(report,boundaries,bundle.open)
                if sidecar is not None:
                    bundle.writestr(mesh_export.NAME,sidecar)
                    report['sha256'][mesh_export.NAME]=hashlib.sha256(sidecar).hexdigest()
                bundle.writestr('manifest.json',json.dumps(report,indent=2))
        except Exception:
            out.close()
            path.unlink(missing_ok=True)
            raise
    return report
