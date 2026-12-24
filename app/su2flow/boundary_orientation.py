"""Read-only SU2 8.6.0 boundary orientation audit for linear meshes."""
import numpy as np

from core.mesh_faces import nodes_of,table


def settings(case,scope='master'):
    internal=case.get('MARKER_INTERNAL',scope).value or ()
    if not isinstance(internal,(tuple,list)):
        raise ValueError('Resolve MARKER_INTERNAL before checking orientation.')
    return dict(internal_markers=tuple(internal),
                reorient=case.get('REORIENT_ELEMENTS',scope).value is not False)


def _signs(coords):
    # Last vertex is the first adjacent volume node outside the face.
    if coords.shape[1]==3:
        a=coords[:,1]-coords[:,0]
        b=coords[:,2]-coords[:,0]
        return (a[:,0]*b[:,1]-a[:,1]*b[:,0])[:,None]
    face=coords[:,:-1]
    starts=face if face.shape[1]==4 else face[:,:1]
    a=np.roll(face,-1,axis=1)[:,:starts.shape[1]]-starts
    b=np.roll(face,-2,axis=1)[:,:starts.shape[1]]-starts
    return np.sum(np.cross(a,b)*(coords[:, -1:]-starts),axis=2)


def audit(zone,points,faces,internal_markers=(),reorient=True,sizes=None):
    """``faces``: core.mesh_faces.Faces of the zone. ``sizes``: area or volume of each cell, when known."""
    from core.mesh_faces import job
    job().progress(0.,'direction of the boundary faces')
    markers=[]
    total=dict(lines=0,triangles=0,quadrilaterals=0,ambiguous=0,flat=0,unmatched=0,skipped=0)
    for number,marker in enumerate(zone.markers):
        name=getattr(marker,'name',str(number))
        row=dict(name=name,faces=len(marker.cells),flip=[],ambiguous=[],flat=[],unmatched=[],affected=[],
                 skipped=name in internal_markers)
        markers.append(row)
        if row['skipped']:
            total['skipped']+=row['faces']
            continue
        cells=table(marker.cells)
        size,found=faces.find(cells)
        matched=np.zeros(len(cells),dtype=bool)
        groups={}
        for width,group in faces.groups.items():
            index=np.flatnonzero((size==width)&(found>=0))
            index=index[group.count[found[index]]==1]
            matched[index]=True
            if len(index):
                groups[width]=np.column_stack((index,nodes_of(cells,index,width),
                                               faces.others(group,found[index],0)[:,0]))
        row['unmatched']=np.flatnonzero(~matched).tolist()
        for width,ids in sorted(groups.items(),key=lambda item: item[1][0,0]):      # the width seen first goes first
            signs=_signs(points[ids[:,1:]])
            negative=(signs<0).sum(axis=1)
            flip=negative>= (3 if width==4 else 1)
            row['flip'].extend(ids[flip,0].tolist())
            row['ambiguous'].extend(ids[negative==2,0].tolist())
            row['flat'].extend(ids[((signs==0)|~np.isfinite(signs)).any(axis=1),0].tolist())
            total[{2:'lines',3:'triangles',4:'quadrilaterals'}[width]]+=int(flip.sum())
        for key in ('ambiguous','flat','unmatched'):
            total[key]+=len(row[key])
        row['affected']=sorted(set(row['flip']+row['ambiguous']+row['flat']+row['unmatched']))
    flips=total['lines']+total['triangles']+total['quadrilaterals']
    from .face_quality import audit as face_checks
    from .mixed_cells import audit as shape_checks
    return dict(reorient=reorient,flips=flips,expected_flips=flips if reorient else 0,
                markers=markers,face_geometry=face_checks(zone,points,faces),
                cell_shapes=shape_checks(zone,points,faces,sizes),**total)
