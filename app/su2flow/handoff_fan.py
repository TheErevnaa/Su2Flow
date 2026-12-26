"""Explicit SU2 8.6.0 variable jumps on a single verified double surface."""
from math import isfinite
from .mesh_setup import assignments, tokens_for


def relations(info):
    return [r for r in info['manifest'].get('relations') or []
            if (r.get('jumpKind') or (r.get('jumpSurface') or {}).get('kind'))=='fan']


def geometry(info, zone):
    from .fan_geometry import direction
    fans=relations(info)
    if len(fans)!=1:
        raise ValueError('This form requires one verified fan pair. Review other configurations under More settings.')
    fan=fans[0]
    result=direction(zone,fan)
    names={result['inlet'],result['outlet']}
    for other in info['manifest']['relations']:
        if other is fan:
            continue
        for side in ('owner','neighbour'):
            entries=other.get(side) or []
            if isinstance(entries,dict):
                entries=[entries]
            if ((other.get('jumpSurface') or {}).get(side+'Patch') in names or
                    any(e.get('solverName') in names for e in entries)):
                raise ValueError('A fan boundary belongs to another relation.')
        if other.get('kind')=='jump' or other.get('jumpKind'):
            raise ValueError('Resolve the additional jump separately. A porous screen cannot use the fan model.')
    return result


def context(window):
    import su2_results
    if not su2_results.active(window) or not getattr(window,'su2_handoff',None):
        raise ValueError('Import a FoamMesh project with a verified fan first.')
    if getattr(window,'su2_transform',None):
        raise ValueError('Review the transformed fan direction under More settings.')
    zone=window.su2_geometry[1].zones[0]
    return geometry(window.su2_handoff,zone)


def settings(case, pair):
    if case.zone_scopes() or case.get('SOLVER').value not in ('EULER','NAVIER_STOKES','RANS'):
        raise ValueError('Select a compressible, single-zone finite-volume flow solver.')
    if case.get('AXISYMMETRIC').value or case.get('SYSTEM_MEASUREMENTS').value!='SI':
        raise ValueError('This fan form requires a 3D SI case.')
    if case.get('ACTDISK_TYPE').value!='VARIABLES_JUMP':
        raise ValueError('Review the active actuator disk model under More settings before changing it.')
    names=[pair['inlet'],pair['outlet']]
    active=assignments(case)
    if any(set(active.get(n,()))-{'MARKER_ACTDISK'} for n in names):
        raise ValueError('Resolve competing boundary conditions on the fan boundaries.')
    tokens=tokens_for(case,'MARKER_ACTDISK')
    if tokens:
        if len(tokens)!=8 or set(tokens[:2])!=set(names):
            raise ValueError('Another disk assignment exists. Edit all pairs together under More settings.')
        return dict(direction='along' if tokens[:2]==names else 'against',
                    mode=case.get('ACTDISK_JUMP').value,low=tokens[2:4],high=tokens[5:7])
    return None


def build(case,pair,direction,mode,low,high):
    settings(case,pair)
    if direction not in ('along','against'):
        raise ValueError('Choose flow along or against the exported normal.')
    if mode not in ('RATIO','DIFFERENCE'):
        raise ValueError('Choose total ratios or static differences.')
    names=[pair['inlet'],pair['outlet']]
    if direction=='against':
        names.reverse()
    row=list(names)
    old=tokens_for(case,'MARKER_ACTDISK')
    for label,values,index in (('Mach < 0.5',low,4),('Mach ≥ 0.5',high,7)):
        if not isinstance(values,list) or len(values)!=2:
            raise ValueError(label+' requires pressure and temperature.')
        for v in values:
            if type(v) not in (int,float) or abs(v)>1.7976931348623157e308 or not isfinite(v):
                raise ValueError(label+' requires two finite numbers.')
            if v<0 or (mode=='RATIO' and v==0):
                raise ValueError('Enter positive ratios or nonnegative static differences. The solver clamps negative differences.')
        row.extend(values)
        row.append(old[index] if old else 0)
    fields=[dict(key='ACTDISK_DOUBLE_SURFACE',value=True),dict(key='ACTDISK_TYPE',value='VARIABLES_JUMP'),
            dict(key='ACTDISK_JUMP',value=mode),dict(key='MARKER_ACTDISK',rows=[row])]
    return dict(inlet=names[0],outlet=names[1],fields=fields,
                units=['Pa','K'] if mode=='DIFFERENCE' else ['ratio','ratio'])


class Fan:
    def __init__(self,window):
        self.window=window

    def info(self):
        pair=context(self.window)
        return dict(pair,current=settings(self.window.su2_document.session.case,pair))

    def preview(self,direction,mode,low,high):
        return build(self.window.su2_document.session.case,context(self.window),direction,mode,low,high)

    def apply(self,direction,mode,low,high):
        if self.window.su2_job.active:
            raise ValueError('Finish the active run before changing the fan.')
        result=self.preview(direction,mode,low,high)
        self.window.su2_document.session.apply_fields(result['fields'])
        return result
