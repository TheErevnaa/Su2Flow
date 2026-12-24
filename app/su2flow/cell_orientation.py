"""Read-only cell orientation tests from SU2 8.6.0 CPhysicalGeometry."""
import numpy as np

from core.mesh_faces import nodes_of,of_kinds,spread,steps,table

TESTS={
    5:('triangle',[(0,1,2)]),
    9:('quadrilateral',[(0,1,2),(0,2,3)]),
    10:('tetrahedron',[(0,1,2,3)]),
    12:('hexahedron',[(0,1,2,5),(0,2,3,7),(4,6,5,1),(4,7,6,3)]),
    13:('prism',[(0,2,1,3),(3,4,5,2)]),
    14:('pyramid',[(0,1,2,4),(2,3,0,4)]),
}


def audit(zone,points,reorient):
    from . import corner_quality
    corners=corner_quality.empty()
    cells=table(zone.elements)
    flip=[]
    inconsistent=[]
    flat=[]
    counts={}
    for kind,indices in of_kinds(cells):
        name,tests=TESTS[kind]
        before=len(flip)
        def check(start,stop):
            ids=indices[start:stop]
            vertices=points[nodes_of(cells,ids,int(cells.sizes[ids[0]]))]
            signs=[]
            for test in tests:
                origin=vertices[:,test[0]]
                a=vertices[:,test[1]]-origin
                b=vertices[:,test[2]]-origin
                if len(test)==3:
                    signs.append(a[:,0]*b[:,1]-a[:,1]*b[:,0])
                else:
                    c=vertices[:,test[3]]-origin
                    signs.append(np.sum(np.cross(a,b)*c,axis=1))
            signs=np.column_stack(signs)
            negative=(signs<0).sum(axis=1)
            values=corner_quality.determinants(kind,vertices) if kind in corner_quality.CORNERS else None
            return ids,signs,negative,values
        for ids,signs,negative,values in spread(check,steps(len(indices),32768),'corners of the cells'):
            if values is not None:
                corner_quality.update(corners,kind,None,ids,values)
            flip.extend(ids[negative==len(tests)].tolist())
            inconsistent.extend(ids[(negative>0)&(negative<len(tests))].tolist())
            flat.extend(ids[((signs==0)|~np.isfinite(signs)).any(axis=1)].tolist())
        counts[name]=len(flip)-before
    corners['mixed'].sort()
    corners['singular'].sort()
    return dict(flip=sorted(flip),inconsistent=sorted(inconsistent),flat=sorted(flat),corner_quality=corners,
                by_type=counts,expected_flips=len(flip) if reorient else 0)

