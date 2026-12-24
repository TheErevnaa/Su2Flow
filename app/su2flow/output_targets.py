"""Bind custom outputs to the loaded SU2 zones without merging marker namespaces."""
import json
from .zone_meshes import TAG,combined,layout
from .custom_outputs import preview,read

KEY='CUSTOM_OUTPUTS'


def targets(case,scope,mesh,raw):
    if mesh is None:
        return {}
    zones=mesh.zones
    scopes=list(case.zone_scopes())
    if not scopes and len(zones)==1 and scope=='master':
        selected=zones
    else:
        if not scopes or len(scopes)!=len(zones):
            raise ValueError('Check the number of mesh zones and linked configurations.')
        if combined(raw):
            # The import already checked the payload. Compare only its binding header here.
            end=raw.find(b'\n')
            if end<0 or json.loads(raw[len(TAG):end])!=[list(pair) for pair in layout(case)]:
                raise ValueError('The zone file names or order changed. Review the loaded meshes.')
        elif any('MESH_FILENAME' in case.keys(s) and
                 case.get('MESH_FILENAME',s).value!=case.get('MESH_FILENAME').value for s in scopes):
            raise ValueError('Load the separate zone meshes to check custom output targets.')
        if scope=='master':
            selected=[z for s,z in zip(scopes,zones) if KEY not in case.keys(s)]
        else:
            selected=[zones[scopes.index(scope)]]
    if not selected:
        return {}
    dimensions={z.ndime for z in selected}
    if len(dimensions)!=1:
        raise ValueError('These zones use different dimensions. Define outputs in each zone.')
    return dict(dimension=selected[0].ndime,
                markers=set.intersection(*({m.name for m in z.markers} for z in selected)))


def check_edits(case,fields,mesh,raw):
    from .output_symbols import contexts
    changed={row.get('scope','master') for row in fields
             if row.get('key')==KEY and 'rows' in row}
    for scope in changed:
        value=case.get(KEY,scope)
        if not value.is_set:
            continue
        spec=case.table.get(KEY)
        try:
            context=targets(case,scope,mesh,raw)
            preview(spec,read(spec,value.raw),profiles=contexts(case,scope,context.get('dimension')),**context)
        except ValueError as exc:
            raise ValueError(f'{scope} custom outputs / {exc}') from exc

