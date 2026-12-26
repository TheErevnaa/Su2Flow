"""Convert linear CGNS geometry to SU2 8.6.0 text."""
from core.source_store import HashedBytes,digest_of
from io import BytesIO
import math
import re
import h5py
import numpy as np

from .cgns_adf import open_tree
from .mesh_replace import parse

# CGNS ElementType_t -> SU2 VTK code, order, dimension
TYPES={3:(3,2,1),5:(5,3,2),7:(9,4,2),10:(10,4,3),12:(14,5,3),
       14:(13,6,3),17:(12,8,3)}
NOTICE=('Geometry only. The names of sections or structured boundaries become the boundary names. Review units and assign '
        'boundary conditions in SU2Flow. CGNS settings and solution fields are not imported.')


def child(parent,key):
    if not isinstance(parent.get(key,getlink=True),h5py.HardLink):
        raise ValueError(f'Missing or linked CGNS node {parent.name}/{key}.')
    return parent[key]


def groups(parent,label):
    for key in parent:
        node=child(parent,key)
        if isinstance(node,h5py.Group):
            if node.attrs.get('type')==b'LK':
                raise ValueError('Linked CGNS nodes are unsupported.')
            if node.attrs.get('label')==label:
                yield node


def one(parent,label):
    nodes=list(groups(parent,label))
    if len(nodes)!=1:
        raise ValueError(f'Expected one {label.decode()} in {parent.name}.')
    return nodes[0]


def array(group,kind='i',size=None):
    data=child(group,' data')
    if (not isinstance(data,h5py.Dataset) or data.is_virtual or data.external
            or data.dtype.kind!=kind or (size is not None and data.size!=size)):
        raise ValueError(f'Invalid or external CGNS array in {group.name}.')
    return data[()].reshape(-1)


def mixed(section,name,count,npoints,check):
    # CGNS 4 stores offsets as well as a type tag before each cell. Older
    # MIXED records have only the tags. Preserve order within each marker.
    packed=array(child(section,'ElementConnectivity'))
    offsets=(array(child(section,'ElementStartOffset'),size=count+1)
             if 'ElementStartOffset' in section else None)
    pos=0
    dim=None
    lines=[]
    for i in range(count):
        if i%4096==0:
            check()
        if offsets is not None and offsets[i]!=pos:
            raise ValueError(f'Invalid CGNS element offset in {name} at record {i+1}.')
        if pos>=len(packed):
            raise ValueError(f'Missing CGNS element in {name} at record {i+1}.')
        kind=int(packed[pos])
        if kind not in TYPES:
            raise ValueError(f'Unsupported CGNS element type {kind} in {name} at record {i+1}.')
        code,width,d=TYPES[kind]
        if dim is not None and d!=dim:
            raise ValueError(f'CGNS section {name} mixes element dimensions. Separate volume and boundary cells.')
        dim=d
        end=pos+1+width
        if end>len(packed):
            raise ValueError(f'Incomplete CGNS element in {name} at record {i+1}.')
        ids=packed[pos+1:end].tolist()
        if min(ids)<1 or max(ids)>npoints:
            raise ValueError(f'Invalid CGNS vertex index in {name} at record {i+1}.')
        lines.append(f'{code} '+' '.join(str(v-1) for v in ids)+'\n')
        pos=end
    if pos!=len(packed) or (offsets is not None and offsets[-1]!=pos):
        raise ValueError(f'Invalid CGNS connectivity length or final offset in {name}.')
    return dim,lines


def sections(zone,npoints,dimension,check,ranges=None,faces=None):
    expected=1
    ordered=[]
    for section in groups(zone,b'Elements_t'):
        first,last=map(int,array(child(section,'ElementRange'),size=2))
        ordered.append((first,last,section))
    for first,last,section in sorted(ordered,key=lambda r:r[0]):
        if first!=expected or last<first:
            raise ValueError('CGNS element ranges overlap or have gaps.')
        expected=last+1
        kind=int(array(section,size=2)[0])
        name=section.name.rsplit('/',1)[1].replace(' ','')
        if kind==20:  # MIXED
            dim,lines=mixed(section,name,last-first+1,npoints,check)
            if dim not in (dimension,dimension-1):
                raise ValueError(f'Unexpected element dimension in {name}.')
            if ranges is not None and dim==dimension:
                ranges.append((section.name.rsplit('/',1)[1],first,last))
            if faces is not None and dim<dimension:
                faces.append((name,first,last))
            yield name,dim,None,lines
            continue
        if kind not in TYPES:
            raise ValueError(f'Unsupported CGNS element type {kind} in {name}. Use linear sections.')
        code,width,dim=TYPES[kind]
        if dim not in (dimension,dimension-1):
            raise ValueError(f'Unexpected element dimension in {name}.')
        ids=array(child(section,'ElementConnectivity'),size=(last-first+1)*width)
        if ids.min()<1 or ids.max()>npoints:
            raise ValueError(f'Invalid CGNS vertex index in {name}.')
        if ranges is not None and dim==dimension:
            ranges.append((section.name.rsplit('/',1)[1],first,last))
        if faces is not None and dim<dimension:
            faces.append((name,first,last))
        yield name,dim,code,(ids.reshape(-1,width)-1)


def structured_sections(zone,shape,check,connected=()):
    """Enumerate each I-fastest CGNS cell and each named exterior face once."""
    dim=len(shape)
    if any(groups(zone,b'Elements_t')) or any(groups(zone,b'Rind_t')):
        raise ValueError('Unexpected element or rind records on a structured grid.')
    grid=np.arange(np.prod(shape),dtype=np.int64).reshape(shape[::-1])
    def cells(indices):
        # Local node order follows VTK_QUAD / VTK_HEXAHEDRON.
        vertices=[indices[..., :-1,:-1],indices[..., :-1,1:],
                  indices[..., 1:,1:],indices[..., 1:,:-1]]
        if dim==3:
            vertices=[v[layer] for layer in (slice(None,-1),slice(1,None)) for v in vertices]
        return np.stack(vertices,axis=-1).reshape(-1,2**dim)
    yield 'volume',dim,9 if dim==2 else 12,cells(grid)
    check()
    # Sides are indexed by I-, I+, J-, J+, K-, K+. Face normals point
    # toward the adjacent cell for SU2's signed boundary orientation check.
    corners=(((3,0),(1,2),(0,1),(2,3)) if dim==2 else
             ((0,3,7,4),(1,5,6,2),(0,4,5,1),(3,2,6,7),(0,1,2,3),(4,7,6,5)))
    coverage={}
    for side in range(2*dim):
        coverage[side]=np.zeros(tuple(n-1 for a,n in enumerate(shape) if a!=side//2)[::-1],bool)
    offsets=np.array([0,1,shape[0]+1,shape[0]])
    if dim==3:
        offsets=np.concatenate([offsets,offsets+shape[0]*shape[1]])
    conditions=[] if connected and not any(groups(zone,b'ZoneBC_t')) else list(groups(one(zone,b'ZoneBC_t'),b'BC_t'))
    from .cgns_conditions import structured_face
    patches=[(bc.name.rsplit('/',1)[1].replace(' ',''),*structured_face(bc,shape)) for bc in conditions]
    for name,region in connected:
        from .cgns_conditions import vertex_face
        patches.append((name,*vertex_face(name,region,shape)))
    for name,axis,side,slices in patches:
        check()
        covered=coverage[side][slices]
        if covered.any():
            raise ValueError(f'Overlapping structured boundary at {name}.')
        covered[:]=True
        # Lower vertex of each neighbouring interior cell.
        where=list(slices)
        where.insert(dim-1-axis,shape[axis]-2 if side%2 else 0)
        anchors=grid[tuple(where)].reshape(-1,1)
        ids=anchors+offsets[list(corners[side])]
        yield name,dim-1,3 if dim==2 else 9,ids
    for side,covered in coverage.items():
        if not covered.all():
            label='IJK'[side//2]+'-+'[side%2]
            raise ValueError(f'Missing {int((~covered).sum())} boundary faces on structured side {label}.')


def zone_type(zone,dim,physical):
    kind=array(one(zone,b'ZoneType_t')).tobytes()
    if dim not in (2,3) or physical not in (dim,3) or kind not in (b'Unstructured',b'Structured'):
        raise ValueError('Expected one structured or unstructured Cartesian 2D or 3D CGNS zone.')
    return kind


def read_zone(zone,dim,physical,check,ranges=None,notes=None,split_conditions=True,connected=()):
    """Points, volume cells and named boundary faces of one zone, with local vertex IDs.

    connected holds (name, PointRange node) pairs for structured block interfaces."""
    kind=zone_type(zone,dim,physical)
    shape=None
    if kind==b'Structured':
        if child(zone,' data').shape!=(3,dim):
            raise ValueError('Expected structured vertex, cell and boundary dimensions.')
        size=array(zone,size=3*dim).reshape(3,dim)
        shape=tuple(map(int,size[0]))
        if min(shape)<2 or (size[1]!=size[0]-1).any() or size[2].any():
            raise ValueError('Invalid structured CGNS dimensions.')
        count=math.prod(shape)
        cells=math.prod(n-1 for n in shape)
    else:
        count,cells,_=map(int,array(zone,size=3))
    if min(count,cells)<1:
        raise ValueError('The CGNS zone is empty.')
    coords=one(zone,b'GridCoordinates_t')
    # A flat grid can be stored with three coordinates. SU2 reads the first two; a grid outside z = constant is refused.
    axes=['Coordinate'+a for a in 'XYZ'[:physical]]
    if {v.name.rsplit('/',1)[1] for v in groups(coords,b'DataArray_t')}!=set(axes):
        raise ValueError('Expected only Cartesian coordinate arrays matching the zone dimension.')
    check()
    if shape and (any(groups(coords,b'Rind_t')) or
                  any(child(child(coords,a),' data').shape!=shape[::-1] for a in axes)):
        raise ValueError('Structured Cartesian coordinates must match the grid without rind layers.')
    points=np.column_stack([array(child(coords,a),'f',count) for a in axes])
    if physical>dim:
        if np.ptp(points[:,2])>1e-12*max(1.,np.ptp(points[:,:2],axis=0).max()):
            raise ValueError('This surface grid is not flat in z. The solver needs a 2D grid in the x-y plane.')
        if notes is not None:
            notes.append(f'Z is {points[0,2]:g} at every point and was left out of the 2D mesh')
        points=points[:,:2]
    interior=[]
    boundaries={}
    faces=[]
    records=(structured_sections(zone,shape,check,connected) if shape
             else sections(zone,count,dim,check,ranges,faces))
    for name,d,code,ids in records:
        check()
        if d==dim:
            interior.append((code,ids))
        else:
            marker_name(name,boundaries)
            boundaries[name]=(code,ids)
    if sum(len(ids) for _,ids in interior)!=cells:
        raise ValueError('Expected matching CGNS volume counts and explicit boundary element sections.')
    if not shape:
        from .cgns_conditions import apply
        boundaries=apply(zone,dim,boundaries,faces,notes,split_conditions,count)
    return kind,points,interior,boundaries


def marker_name(name,existing=()):
    if not re.fullmatch(r'[a-zA-Z0-9_.+-]+',name) or name in existing or name=='NONE':
        raise ValueError(f'Invalid or duplicate boundary {name}.')
    return name


def convert(data,cancelled=None,*,with_sections=False,split_conditions=True):
    ranges=[] if with_sections else None
    notes=[]
    def check():
        if cancelled is not None and cancelled.is_set():
            raise ValueError('CGNS conversion cancelled.')
    def write_cells(code,ids):
        if code is None:
            for i in range(0,len(ids),8192):
                check()
                out.write(''.join(ids[i:i+8192]).encode('ascii'))
        else:
            write(ids,f'{code} '+' '.join(['%d']*ids.shape[1]))
    def write(rows,fmt):
        for i in range(0,len(rows),8192):
            check()
            np.savetxt(out,rows[i:i+8192],fmt=fmt)
    check()
    with open_tree(data) as f:
        base=one(f,b'CGNSBase_t')
        dim,physical=map(int,array(base,size=2))
        zone=one(base,b'Zone_t')
        if any(groups(zone,b'ZoneGridConnectivity_t')):
            zone_type(zone,dim,physical)
            raise ValueError('Convert grid connectivity and periodic interfaces explicitly first.')
        kind,points,interior,boundaries=read_zone(zone,dim,physical,check,ranges,notes,split_conditions)
        cells=sum(len(ids) for _,ids in interior)
        count=len(points)
        if not boundaries:
            raise ValueError('Expected matching CGNS volume counts and explicit boundary element sections.')
    out=BytesIO()
    def line(s):
        out.write((s+'\n').encode('ascii'))
    line('% SU2Flow CGNS source SHA256 '+digest_of(data))
    line(f'NDIME= {dim}')
    line(f'NELEM= {cells}')
    for code,ids in interior:
        write_cells(code,ids)
    line(f'NPOIN= {count}')
    write(points,'%.17g')
    line(f'NMARK= {len(boundaries)}')
    for name,(code,ids) in boundaries.items():
        line('MARKER_TAG= '+name)
        line(f'MARKER_ELEMS= {len(ids)}')
        write_cells(code,ids)
    raw=HashedBytes(out.getvalue())
    check()
    mesh,reports=parse(raw)
    check()
    reports[0]['cgns_zone_type']=kind.decode('ascii')
    if notes:
        reports[0]['cgns_conditions']=notes
    if with_sections:
        from .cgns_sections import _bind
        return raw,mesh,reports,_bind(data,raw,ranges,cells)
    return raw,mesh,reports

