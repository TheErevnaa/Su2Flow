"""Offline geometry diagnostics for linear SU2 cells. Coordinates are in mesh units."""
import numpy as np

# Local face indices for the SU2/VTK linear element order.
FACES={
    5:((0,1),(1,2),(2,0)),
    9:((0,1),(1,2),(2,3),(3,0)),
    10:((0,2,1),(0,1,3),(1,2,3),(2,0,3)),
    12:((0,3,2,1),(4,5,6,7),(0,1,5,4),(1,2,6,5),(2,3,7,6),(3,0,4,7)),
    # SU2 8.6.0 CPrism.hpp, with the repeated triangle node omitted.
    13:((3,4,1,0),(5,2,1,4),(2,5,3,0),(0,1,2),(5,4,3)),
    14:((0,3,2,1),(0,1,4),(1,2,4),(2,3,4),(3,0,4)),
}

def measures(zone):
    """Points, mean of the nodes and signed area or volume of every cell."""
    from core.mesh_faces import nodes_of,of_kinds,spread,steps,table
    pts=np.asarray(zone.points,dtype=float)
    if pts.shape[1]==2:
        pts=np.column_stack((pts,np.zeros(len(pts))))
    cells=table(zone.elements)
    centers=np.empty((len(cells),3))
    signed=np.empty(len(cells))
    for kind,rows in of_kinds(cells):
        width=int(cells.sizes[rows[0]])
        def measure(start,stop):
            ids=rows[start:stop]
            poly=pts[nodes_of(cells,ids,width)]
            middle=centers[ids]=poly.mean(axis=1)
            # Translate first, to avoid cancellation for far-from-origin meshes.
            poly-=middle[:,None,:]
            if zone.ndime==2:
                signed[ids]=np.cross(poly,np.roll(poly,-1,axis=1))[:,:,2].sum(axis=1)*.5
                return
            volume=np.zeros(len(poly))
            for face in FACES[kind]:
                # Triangulate a warped quad about its mean so shared faces
                # cancel even when adjacent cells start at different corners.
                if len(face)==4:
                    quad=poly[:,face]
                    area2=np.cross(quad,np.roll(quad,-1,axis=1)).sum(axis=1)
                    volume+=np.sum(quad.mean(axis=1)*area2,axis=1)/6
                else:
                    a,b,c=(poly[:,j] for j in face)
                    volume+=np.sum(a*np.cross(b,c),axis=1)/6
            signed[ids]=volume
        for _ in spread(measure,steps(len(rows))):
            pass
    return pts,centers,signed

def _markers(zone,faces,internal_markers,failed):
    """(exterior faces without a marker, marker faces the mesh does not have there, faces marked twice)."""
    from core.mesh_faces import match,nodes_of,table
    marked={width:np.zeros(len(group),dtype=np.int64) for width,group in faces.groups.items()}
    declared={width:np.zeros(len(group),dtype=bool) for width,group in faces.groups.items()}
    strays={}
    for m in zone.markers:
        cells=table(m.cells)
        width,found=faces.find(cells)
        for size in np.unique(width).tolist():
            here=(width==size)&(found>=0)
            if size in marked:
                np.add.at(marked[size],found[here],1)
                if getattr(m,'name',None) in internal_markers:
                    declared[size][found[here]]=True
            lost=np.flatnonzero((width==size)&(found<0))
            if len(lost):
                strays.setdefault(size,[]).append(nodes_of(cells,lost,size))
    unmarked=orphan=repeated=0
    for rows in strays.values():
        _,starts,count,_=match(np.concatenate(rows))
        orphan+=len(starts)
        repeated+=int((count>1).sum())
    for width,group in faces.groups.items():
        known=marked[width]>0
        valid=(group.count==1)|(declared[width]&(group.count==2))
        orphan+=int((known&~valid).sum())
        repeated+=int((marked[width]>1).sum())
        bare=(group.count==1)&~known
        unmarked+=int(bare.sum())
        failed[group.cells_at(bare|(known&((marked[width]>1)|~valid)))]=True
    return unmarked,orphan,repeated

def diagnostics(zone,non_orth=70.,skew=4.,*,internal_markers=(),reorient=True,periodic=()):
    if not (1<=non_orth<=180 and .1<=skew<=100):
        raise ValueError('Invalid quality thresholds')
    from core.mesh_faces import Faces,job,repeated_cells,spread,steps
    points,centers,signed=measures(zone)
    if not len(centers):
        raise ValueError('No cells in the selected zone.')
    faces=Faces(zone.elements)
    # A consistently clockwise planar mesh can be valid. Report its winding
    # separately from zero area and local changes of orientation.
    measure=np.abs(signed) if zone.ndime==2 else signed
    flipped=np.zeros(len(signed),dtype=bool)
    if zone.ndime==2:
        majority=1 if np.sum(signed>0)>=np.sum(signed<0) else -1
        flipped=signed*majority<0
    failed=(measure<=0)|flipped
    job().progress(0.,'cells and markers')
    duplicates=np.unique(np.concatenate(repeated_cells(zone.elements)))
    failed[duplicates]=True
    manifold=0
    for group in faces.groups.values():
        crowded=group.count>2
        manifold+=int(crowded.sum())
        failed[group.cells_at(crowded)]=True
    unmarked,orphan,repeated=_markers(zone,faces,internal_markers,failed)
    stats=dict(max_nonorthogonal=None,max_skew=None,nonorthogonal=0,skewed=0,degenerate=0)
    for width,group in faces.groups.items():
        rows=np.flatnonzero(group.count==2)
        def angles(start,stop):
            part=rows[start:stop]
            pair=group.cell[part]
            vertices=points[group.nodes[part]]
            mid=vertices.mean(axis=1)
            if width==2:
                edge=vertices[:,1]-vertices[:,0]
                normal=np.column_stack((edge[:,1],-edge[:,0],np.zeros(len(edge))))
            else:
                rel=vertices-mid[:,None,:]
                normal=np.cross(rel,np.roll(rel,-1,axis=1)).sum(axis=1)
            a,b=centers[pair[:,0]],centers[pair[:,1]]
            delta=b-a
            distance=np.linalg.norm(delta,axis=1)
            dot=np.sum(delta*normal,axis=1)
            scale=distance*np.linalg.norm(normal,axis=1)
            valid=(scale>0)&(np.abs(dot)>1e-14*scale)
            # Use the acute angle. Skew is distance to the centre-line intersection
            # on the face plane divided by the distance between cell centres.
            with np.errstate(divide='ignore',invalid='ignore'):
                angle=np.degrees(np.arccos(np.clip(np.abs(dot)/scale,0,1)))
                fraction=np.sum((mid-a)*normal,axis=1)/dot
                offset=np.linalg.norm(mid-a-fraction[:,None]*delta,axis=1)/distance
            return pair,valid,angle,offset
        for pair,valid,angle,offset in spread(angles,steps(len(rows)),'angle and skewness of the internal faces'):
            for values,name,limit,label in ((angle,'max_nonorthogonal',non_orth,'nonorthogonal'),
                                            (offset,'max_skew',skew,'skewed')):
                if valid.any():
                    stats[name]=max(stats[name] or 0.,float(values[valid].max()))
                bad=valid&(values>limit)
                stats[label]+=int(bad.sum())
                failed[pair[bad]]=True
            stats['degenerate']+=int((~valid).sum())
            failed[pair[~valid]]=True
    from su2flow.boundary_orientation import audit
    orientation=audit(zone,points,faces,internal_markers,reorient,sizes=np.abs(signed))
    from su2flow.cell_orientation import audit as audit_cells
    cells=orientation['cells']=audit_cells(zone,points,reorient)
    failed[cells['inconsistent']]=True
    failed[cells['flat']]=True
    from su2flow.periodic import audit as check_pairs
    return dict(periodic=check_pairs(zone,periodic),orientation=orientation,zone=zone.zone_id,cells=len(centers),faces=len(faces),points=len(points),
                patches=len(zone.markers),dimension=zone.ndime,minimum=float(measure.min()),
                maximum=float(measure.max()),nonpositive=int((measure<=0).sum()),
                reversed_winding=int(flipped.sum()),
                duplicate_cells=len(duplicates),nonmanifold=manifold,missing=unmarked,orphan=orphan,repeated=repeated,
                flagged_cells=np.flatnonzero(failed).tolist(),**stats)
