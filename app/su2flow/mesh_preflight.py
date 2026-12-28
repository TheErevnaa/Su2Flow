"""Advisory checks on the exact mesh staged for an SU2 8.6.0 job."""
from collections import Counter
from io import TextIOWrapper

from core.multizone_mesh import MultiZoneMesh
from core.su2model.package import mesh_file_name
from . import mesh_scale, su2_reading
from .mesh_setup import assignments
from .periodic import audit, check_jump, records

REFERENCES = {'GEO_MARKER','MARKER_MONITORING','MARKER_PLOTTING','MARKER_DESIGNING',
              'MARKER_ANALYZE','MARKER_MOVING','MARKER_DEFORM_MESH'}


def snapshot(case):
    """Capture primitive values while the desktop still owns the case."""
    scopes=case.zone_scopes()
    if any(case.get('MESH_FORMAT',s).value!='SU2' for s in scopes or ['master']):
        return dict(skip='Boundary preflight requires mesh files.')
    if not scopes:
        spec=zone_spec(case,'master')
        from .fem_mesh import compatible
        if compatible(case):
            spec['native_dg']=True
        from .inlet_driver import read
        rows=read(case.document().to_text())
        if rows:
            spec['inlets']=rows
        return spec
    pairs={}
    for key in ('MARKER_ZONE_INTERFACE','MARKER_CHT_INTERFACE'):
        for scope in ['master',*scopes]:
            for pair in case.get(key,scope).value or ():
                pairs.setdefault(tuple(pair),set()).add(key)
    from .interface_checks import zone_motion
    return dict(zones={s:zone_spec(case,s) for s in scopes},
                zone_motion={s:zone_motion(case,s) for s in scopes},
                interfaces=[(left,right,sorted(keys)) for (left,right),keys in pairs.items()])


def zone_spec(case,scope):
    from .staging import portable
    references={}
    for key in sorted(REFERENCES.intersection(case.keys()+case.keys(scope))):
        names=case.get(key,scope).value
        if isinstance(names,(list,tuple)):
            references[key]=[s for s in names if isinstance(s,str) and s!='NONE']
    treatments=case.get('MARKER_WALL_FUNCTIONS',scope).value or ()
    if treatments:
        references['MARKER_WALL_FUNCTIONS']=[row.marker for row in treatments]
    disks=[(item.marker,item.partner) for item in case.get('MARKER_ACTDISK',scope).value or ()]
    conditions=assignments(case,scope)
    for marker in case.get('MARKER_CLAMPED',scope).value or ():
        if isinstance(marker,str):
            conditions[marker].append('MARKER_CLAMPED')
    for key in ('MARKER_LOAD','MARKER_DISPLACEMENT','MARKER_DAMPER'):
        for item in case.get(key,scope).value or ():
            name=getattr(item,'marker',item)
            if isinstance(name,str) and not conditions.get(name):   # a load may share its boundary with a damper
                conditions[name].append(key)
    pairs=records(case,scope)
    turning={}
    if any(any(values[3:6]) for _,_,values in pairs):
        from .periodic_sector import motion
        turning=dict(motion=motion(case,scope))
    return dict(us=mesh_scale.us(case,scope),mesh=portable(mesh_file_name(case.get('MESH_FILENAME',scope).value,'SU2')),
                assignments=dict(conditions),references=references,**turning,
                lm2015=(case.get('KIND_TRANS_MODEL',scope).value=='LM' and
                        'LM2015' in (case.get('LM_OPTIONS',scope).value or ())),
                periodic=pairs,disks=disks)


def inspect(stream, spec):
    warnings = []
    zone = None
    if spec['periodic'] or spec['disks'] or spec.get('inlets'):
        zones = MultiZoneMesh.parse(stream.readlines()).zones
        if len(zones)!=1:
            raise ValueError('Expected one mesh zone for the boundary check.')
        zone = zones[0]
        names = [m.name for m in zone.markers]
    else:
        # Avoid retaining coordinates or volume elements for a marker-only check.
        names = []
        expected = None
        for line in stream:
            key,sep,value = line.partition('%')[0].partition('=')
            if not sep:
                continue
            key = key.strip().upper()
            if key=='NZONE' and int(value)!=1:
                raise ValueError('Multizone boundary checks require zone-specific inputs.')
            if key=='NDIME' and spec.get('lm2015') and int(value)!=3:
                raise TransitionMeshError('LM2015 requires a 3D mesh. Clear LM2015 for 2D transition.')
            if key=='NMARK':
                expected = int(value)
            if key=='MARKER_TAG':
                names.append(value.strip())
        if expected!=len(names):
            raise ValueError('Missing or inconsistent NMARK and MARKER_TAG entries.')
    return check_markers(spec,names,zone)


def check_markers(spec,names,zone,interfaces=()):
    warnings=[]
    if spec.get('us') and zone is not None:
        zone=mesh_scale.zone_feet(zone)     # typed positions and inlet formulas use the coordinates SU2_CFD computes with
    if spec.get('lm2015') and zone is not None and zone.ndime!=3:
        raise TransitionMeshError('LM2015 requires a 3D mesh. Clear LM2015 for 2D transition.')
    present = set(names)
    assignments = spec['assignments']
    duplicate = sorted(name for name,n in Counter(names).items() if n>1)
    if duplicate:
        warnings.append('Repeated mesh boundaries · '+', '.join(duplicate))
    missing = {name:list(keys) for name,keys in assignments.items() if name not in present}
    for key,refs in spec['references'].items():
        for name in sorted(set(refs)-present):
            missing.setdefault(name,[]).append(key)
    for name,keys in sorted(missing.items()):
        warnings.append(f"Boundary {name} is absent from the staged mesh. Review {', '.join(keys)}.")
    conflicts = {name:keys for name,keys in assignments.items() if len(keys)>1}
    for name,keys in sorted(conflicts.items()):
        warnings.append(f"Multiple boundary assignments for {name} · {', '.join(keys)}")
    unassigned = sorted(present-set(assignments)-set(interfaces))
    if unassigned:
        warnings.append('No recognized primary condition for '+', '.join(unassigned)+'. Review boundary settings.')
    periodic = audit(zone,spec['periodic'])
    advisories = []
    sectors = []
    if any(any(values[3:6]) for _,_,values in spec['periodic']):
        from .periodic_sector import audit as audit_sectors
        sectors = audit_sectors(zone,spec['periodic'],spec.get('motion'))
        advisories = [f"Periodic sector {row['owner']} / {row['neighbour']} · {text} (advisory)"
                      for row in sectors for text in row['advisories']]
    if spec['periodic']:
        from .periodic import advisories as pair_advisories
        advisories.extend(f'Periodic pairs · {text} (advisory)' for text in pair_advisories(zone,spec['periodic']))
    if spec['disks'] and getattr(zone,'elements',None):
        from .interface_checks import check_disks
        advisories.extend(f"Actuator disk {row['owner']} / {row['neighbour']} · {text} (advisory)"
                          for row in check_disks(zone,spec['disks']) for text in row['advisories'])
    disks = []
    for left,right in spec['disks']:
        reason,stats = check_jump(zone,left,right)
        disks.append(dict(owner=left,neighbour=right,matched=not reason,reason=reason,**(stats or {})))
    for key,rows in [('MARKER_PERIODIC',periodic),('MARKER_ACTDISK',disks)]:
        for row in rows:
            if not row['matched']:
                warnings.append(f"{key} {row['owner']} / {row['neighbour']} · {row['reason']}")
    extra={}
    if sectors:
        extra.update(sectors=sectors)
    if sectors or advisories:
        extra.update(advisories=advisories)
    if spec.get('inlets'):
        extra['inlet_nodes_at_start']=check_inlets(zone,spec['inlets'])
    return dict(state='review' if warnings else 'checked', markers=names,**extra,
                missing=missing, conflicts=conflicts, unassigned=unassigned,
                duplicates=duplicate, periodic=periodic, actuator_disks=disks, warnings=warnings)


class TransitionMeshError(ValueError):
    pass


class InletMeshError(ValueError):
    pass


def check_inlets(zone,rows):
    from .inlet_driver import compile_rows,sample
    counts={}
    for name,binding in compile_rows(rows).items():
        matches=[m for m in zone.markers if m.name==name]
        if len(matches)!=1 or not matches[0].cells:
            raise InletMeshError(f'Expected one nonempty inlet boundary named {name}.')
        nodes={i for cell in matches[0].cells for i in cell[1:]}
        for i in sorted(nodes):
            if not 0<=i<len(zone.points):
                raise InletMeshError(f'{name} references missing node {i}.')
            coords=zone.points[i]
            try:
                sample(binding,coords[0],coords[1],coords[2] if zone.ndime==3 else 0,
                       0,zone.ndime,name)
            except ValueError as exc:
                raise InletMeshError(f'Inlet node {i} at t = 0 s / {exc}') from exc
        counts[name]=len(nodes)
    return counts


class NativeFEMError(ValueError):
    """Unsupported native mesh combinations must stop before launching SU2."""


def read_as_shown(name,open_input):
    """Warnings on marker names. A file that SU2 reads as another mesh stops the run."""
    with open_input(name) as raw:
        faults,names=su2_reading.differences(raw)
    if faults:
        raise su2_reading.refusal(name,faults)
    return su2_reading.renamed(names)


def attach(report,spec,open_input):
    if 'skip' in spec:
        result = dict(state='skipped',warnings=[spec['skip']])
    elif 'zones' in spec:
        try:
            result=inspect_zones(spec,report['sha256'],open_input)
        except (TransitionMeshError,NativeFEMError,su2_reading.MeshTextError):
            raise
        except (ValueError,IndexError,KeyError,OverflowError) as exc:
            result=dict(state='unavailable',warnings=[f'Multizone boundary check unavailable · {exc}'])
    else:
        name = spec['mesh']
        renamed = read_as_shown(name,open_input)
        with open_input(name) as raw, TextIOWrapper(raw,encoding='utf-8-sig') as stream:
            from .fem_mesh import encoded,parse
            if encoded(raw):
                if not spec.get('native_dg') or report['mode'] not in ('check','direct'):
                    raise NativeFEMError('Native FEM requires a stationary single-zone DG check or direct run.')
                mesh,_,checks=parse(raw.read())
                report['native_fem']=checks[0]['native_fem']
                if report['native_fem']['sha256']!=report['sha256'][name]:
                    raise NativeFEMError('Native FEM bytes changed after staging.')
                zone=mesh.zones[0]
                result=check_markers(spec,zone.marker_names(),zone)
            else:
                try:
                    result = inspect(stream,spec)
                except (InletMeshError,TransitionMeshError):
                    raise
                except (ValueError,IndexError,KeyError,OverflowError) as exc:
                    result = dict(state='unavailable',warnings=[f'Boundary check unavailable for {name} · {exc}'])
        if renamed:
            result.update(state='unavailable' if result['state']=='unavailable' else 'review',
                          warnings=[*renamed,*result['warnings']])
        result.update(mesh=name,sha256=report['sha256'][name])
    if report.get('multiblock') and 'skip' not in spec:
        from .multiblock import check_markers as validate_vtm
        validate_vtm(result.get('markers'))
    if report.get('zone_multiblock'):
        from .multiblock import check_markers as validate_vtm
        for zone in result.get('zones',{}).values():
            validate_vtm(zone.get('markers'))
    report['boundary_check'] = result
    report['warnings'].extend(result['warnings'])
    report['warnings'].extend(result.get('advisories',()))
    if 'equivalent_area' in report:
        from .equivalent_inputs import attach as check_equivalent_area
        check_equivalent_area(report,spec,open_input)


def inspect_zones(spec,checksums,open_input):
    groups={}
    for scope,settings in spec['zones'].items():
        groups.setdefault(settings['mesh'],[]).append(scope)
    results={}
    owners={}
    warnings=[]
    coupled={name for left,right,_ in spec['interfaces'] for name in (left,right)}
    surfaces={}
    advisories=[]
    from .interface_geometry import compare
    from .interface_checks import outward,pair as couple
    for name,scopes in groups.items():
        warnings.extend(read_as_shown(name,open_input))
        with open_input(name) as raw, TextIOWrapper(raw,encoding='utf-8-sig') as stream:
            from .fem_mesh import encoded
            if encoded(raw):
                raise NativeFEMError('Native FEM import requires a single mesh and no linked zones.')
            zones=MultiZoneMesh.parse(stream.readlines()).zones
        if len(zones)!=len(scopes):
            raise ValueError(f'{name} contains {len(zones)} zones for {len(scopes)} linked configurations.')
        if len(zones)>1 and [z.zone_id for z in zones]!=list(range(len(zones))):
            raise ValueError(f'{name} needs consecutive IZONE entries starting at 1.')
        for scope,zone in zip(scopes,zones):
            names=[marker.name for marker in zone.markers]
            for marker in set(names):
                owners.setdefault(marker,[]).append(scope)
            result=check_markers(spec['zones'][scope],names,zone,coupled)
            result.update(mesh=name,sha256=checksums[name])
            results[scope]=result
            warnings.extend(f'{scope} · {text}' for text in result['warnings'])
            advisories.extend(f'{scope} · {text}' for text in result.get('advisories',()))
            if spec['zones'][scope].get('us'):
                zone=mesh_scale.zone_feet(zone)
            for marker in coupled.intersection(names):
                try:
                    surfaces[scope,marker]=outward(zone,marker)
                except (ValueError,IndexError,KeyError) as exc:
                    surfaces[scope,marker]=str(exc)
    interfaces=[]
    for left,right,keys in spec['interfaces']:
        a,b=owners.get(left,[]),owners.get(right,[])
        valid=len(a)==len(b)==1 and a!=b
        interfaces.append(dict(owner=left,partner=right,keys=keys,owner_zones=a,
                               partner_zones=b,distinct_zones=valid))
        if not valid:
            warnings.append(f'Interface {left} / {right} requires two unique boundaries in different zones. Found {a} and {b}.')
            continue
        sides=surfaces[a[0],left],surfaces[b[0],right]
        try:
            if any(isinstance(side,str) for side in sides):
                raise ValueError(next(side for side in sides if isinstance(side,str)))
            geometry=compare(*sides)
            motions=tuple(spec.get('zone_motion',{}).get(s) for s in (a[0],b[0]))
            coupling=couple(*sides,(left,right),dict(motion=motions,moves=any(m and m['moves'] for m in motions)))
            geometry['advisories']=geometry['advisories']+coupling.pop('advisories')
            geometry['coupling']=coupling
        except ValueError as exc:
            geometry=dict(unavailable=str(exc),advisories=[f'geometry not compared: {exc}'])
        interfaces[-1]['geometry']=geometry
        advisories.extend(f'Interface {left} / {right} · {text} (advisory)' for text in geometry['advisories'])
    return dict(state='review' if warnings else 'checked',zones=results,interfaces=interfaces,
                warnings=warnings,advisories=advisories,
                limits='Boundary ownership and initial geometry only. The solver sets no limit on gaps or facet sizes. '
                       'Coupling physics is unverified.')

