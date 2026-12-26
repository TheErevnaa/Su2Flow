"""Derive the original Results quality measures from linear SU2 connectivity."""
import numpy as np
from core.su2_quality import measures

SHARE = 0.01    # more bad cells than this share of all cells and nothing is worked out


def left_note(count, share):
    """What a result says about the cells it could not use. ``share``: their part of the volume or area."""
    part = 'below 0.001 %' if share < 1e-5 else f'{share*100:.2g} %'
    return f"{count:,} {'cell' if count == 1 else 'cells'} left out, {part} of the volume"


def _oriented(faces, left=None):
    """Refuse the first cell that repeats an earlier one or meets another face the wrong way round.

    ``left``: cells known to be bad. A face that one of them turns the wrong way is not refused."""
    from core.mesh_faces import repeated_cells
    later,_=repeated_cells(faces.table)
    twice=int(later[0]) if len(later) else len(faces.types)
    worst=(twice,-1,None)
    for width,group in faces.groups.items():
        pairs=np.flatnonzero(group.count>1)
        first=faces.nodes(group,pairs,0)
        second=faces.nodes(group,pairs,1)
        if width==2:
            wrong=(second[:,::-1]!=first).any(axis=1)
        else:
            # The second cell must name the nodes the other way round, from any start.
            start=(second==first[:,:1]).argmax(axis=1)
            turned=second[np.arange(len(second))[:,None],(start[:,None]-np.arange(width))%width]
            wrong=(turned!=first).any(axis=1)
        if left:
            wrong&=~np.isin(group.cell[pairs,:2],list(left)).any(axis=1)
        for k in np.flatnonzero(wrong|(group.count[pairs]>2)).tolist():
            # The face is refused at its second cell, or at the third when the second fits.
            face=pairs[k]
            cell=group.cells_of(face)[1 if wrong[k] else 2]
            local=group.local[face,1] if wrong[k] else faces.place(group,face,cell)
            worst=min(worst,(cell,int(local),tuple(sorted(group.nodes[face].tolist()))),key=lambda row: row[:2])
    if worst[2]:
        raise ValueError(f'Non-manifold or inconsistently oriented face {worst[2]}.')
    if twice<len(faces.types):
        raise ValueError(f'Duplicate element at index {twice}.')


class Exterior:
    """The cell at each exterior face."""
    def __init__(self,faces):
        self.faces=faces

    def cells(self,rows):
        """The cell at each boundary face of a cell table."""
        width,found=self.faces.find(rows)
        result=np.empty(len(found),dtype=np.int64)
        for size in np.unique(width).tolist():
            here=width==size
            group=self.faces.groups.get(size)
            if group is None or (found[here]<0).any() or (group.count[found[here]]!=1).any():
                raise ValueError('A boundary face is no exterior face of the mesh. Run Mesh Check.')
            result[here]=group.cell[found[here],0]
        return result


def geometry(zone, left=None):
    """The face mesh of a zone. ``left``: a set that takes the bad cells. Without it one bad cell refuses."""
    from core.mesh_arrays import CellTable
    from core.mesh_faces import Faces,job,table
    from su2flow_ui.base.render.face_mesh import FaceMesh

    points, _, signed = measures(zone)
    planar = zone.ndime == 2
    if not len(signed) or left is None and (not np.isfinite(signed).all() or np.any(signed == 0)):
        raise ValueError('Empty, nonfinite or zero-measure cells. Run Mesh Check.')
    way = 1.
    if planar:     # the way most of the area runs, or the first cell when every cell has to be good
        way = np.sign(signed[0] if left is None else np.nansum(signed)) or 1.
    if left is not None:
        left.update(np.flatnonzero(~np.isfinite(signed) | (signed * way <= 0)).tolist())
    elif not planar and np.any(signed < 0):
        raise ValueError('Inverted cell. Run Mesh Check.')
    elif planar and np.any(signed * way < 0):
        raise ValueError('Inconsistent planar winding. Run Mesh Check.')
    points = points - points[0]
    count = len(points)
    if planar:
        points = np.vstack((points, points + [0., 0., 1.]))
    cells = table(zone.elements)
    if planar and way<0:      # all cells run clockwise: read them the other way round
        ends = np.repeat(cells.offsets[:-1]+cells.offsets[1:]-1,cells.sizes)
        cells = CellTable(cells.types,cells.offsets,cells.connectivity[ends-np.arange(len(ends))])
    faces = Faces(cells)
    _oriented(faces, left)
    groups = list(faces.groups.values())
    marked = [np.zeros(len(g),dtype=np.int64) for g in groups]
    for marker in zone.markers:
        width,found = faces.find(marker.cells)
        if (found<0).any():
            raise ValueError('Each exterior face must have exactly one boundary. Run Mesh Check.')
        for number,g in zip(marked,groups):
            np.add.at(number,found[width==g.width],1)
    if any(((g.count==1)!=(number==1)).any() or (number>1).any() for g,number in zip(groups,marked)):
        raise ValueError('Each exterior face must have exactly one boundary. Run Mesh Check.')
    # Faces in one list: inside first, then the exterior, each in the order of the cells.
    seq = np.concatenate([g.seq for g in groups])
    exterior = np.concatenate([g.count==1 for g in groups])
    order = np.lexsort((seq,exterior))
    cell = np.concatenate([g.cell for g in groups])[order]
    size = np.concatenate([np.full(len(g),g.width) for g in groups])[order]
    inside = int((~exterior).sum())
    place = np.empty(len(order),dtype=np.int64)
    place[order] = np.arange(len(order))
    job().checkpoint()
    if planar:
        a,b = np.concatenate([g.nodes for g in groups]).astype(np.int64)[order].T
        long = cells.sizes
        # Each cell gives two caps. The lower one runs against the cell, the upper one along it.
        caps = np.repeat(np.arange(len(long)),2*long)
        step = np.arange(len(caps))-np.repeat(2*cells.offsets[:-1],2*long)
        n = long[caps]
        upper = step>=n
        step = np.where(upper,step-n,step)
        cap_nodes = cells.connectivity[cells.offsets[caps]+np.where(upper,step,n-1-step)]+count*upper
        data = np.concatenate((np.column_stack((a,b,b+count,a+count)).ravel(),cap_nodes))
        size = np.concatenate((np.full(len(order),4),np.repeat(long,2)))
        owner = np.concatenate((cell[:,0],np.repeat(np.arange(len(long)),2)))
        offsets = np.r_[0,size.cumsum()]
    else:
        owner = cell[:,0]
        offsets = np.r_[0,size.cumsum()]
        data = np.empty(offsets[-1],dtype=np.int64)
        start = 0
        for g in groups:
            data[offsets[place[start:start+len(g)]][:,None]+np.arange(g.width)] = g.nodes
            start += len(g)
    mesh = FaceMesh()
    mesh.points = points
    mesh.nInternal = inside
    mesh.nCells = len(signed)
    mesh.nFaces = len(size)
    mesh.owner = owner
    mesh.neighbour = cell[:inside,1]
    mesh.faceSizes = size
    mesh.faceOffsets = offsets
    mesh.faceData = data
    mesh.boundary = [dict(name='markers',type='patch',startFace=inside,nFaces=len(order)-inside)]
    if planar:
        mesh.boundary.append(dict(name='caps',type='empty',startFace=len(order),nFaces=len(size)-len(order)))
    mesh._faceGeometry()
    job().checkpoint()
    mesh._cellCentres()
    job().checkpoint()
    empty = ~(mesh.cellVolumes>0) | ~np.isfinite(mesh.cellVolumes)
    closed = np.flatnonzero(~(np.linalg.norm(mesh.fA,axis=1)>0))
    if left is not None:
        left.update(np.flatnonzero(empty).tolist())
        left.update(mesh.owner[closed].tolist())
        left.update(mesh.neighbour[closed[closed<inside]].tolist())
    elif empty.any() or len(closed):
        raise ValueError('Invalid face or cell geometry. Run Mesh Check.')
    return mesh, Exterior(faces)


def compute(zone, left=None):
    """The cell fields. Cells in ``left`` and cells found bad have no value (NaN)."""
    from su2flow_ui.services.results.mesh_quality_fields import compute as original
    left = set(left or ())
    mesh, owners = geometry(zone, left)
    arrays = original(mesh)
    for name,values in arrays.items():
        if values.shape!=(mesh.nCells,):
            raise ValueError(f'Cannot compute {name} on this mesh.')
        left.update(np.flatnonzero(~np.isfinite(values)).tolist())
    if len(left)>SHARE*mesh.nCells:
        raise ValueError(f'{len(left):,} of {mesh.nCells:,} cells are flat, inverted or singular, '
                         'more than 1 %. Run Mesh Check.')
    if left:
        bad = sorted(left)
        for name in arrays:
            values = np.array(arrays[name],dtype=float)
            values[bad] = np.nan
            arrays[name] = values
    return arrays,owners



def prepared_fields(zone, reorient):
    """Mirror supported SU2 orientation changes without editing project connectivity."""
    if zone.ndime != 3:
        return (*compute(zone), 0)
    from copy import copy
    from core.mesh_faces import nodes_of,table
    from core.mesh_arrays import CellTable
    from .cell_orientation import audit
    from .volume_layout import FLIPS

    def checked(source):
        report = audit(source, np.asarray(source.points, dtype=float), reorient)
        corners = report['corner_quality']
        bad = set(report['inconsistent']) | set(report['flat']) | set(corners['mixed']) | set(corners['singular'])
        if not bad and corners['uniformly_reversed'] != len(report['flip']):
            raise ValueError('Inconsistent or singular cell corners. Run Mesh Check.')
        return [cell for cell in report['flip'] if cell not in bad], bad

    reversed_cells, left = checked(zone)
    if not reversed_cells:
        return (*compute(zone, left), 0)
    if not reorient:
        raise ValueError('Reversed cells with REORIENT_ELEMENTS disabled. Run Mesh Check.')
    corrected = copy(zone)
    cells = table(zone.elements)
    nodes = np.array(cells.connectivity)
    turned = np.asarray(reversed_cells)
    for kind in np.unique(cells.types[turned]).tolist():
        ids = turned[cells.types[turned]==kind]
        nodes[cells.offsets[ids][:,None]+np.arange(len(FLIPS[kind]))] = nodes_of(cells,ids,len(FLIPS[kind]))[:,FLIPS[kind]]
    corrected.elements = CellTable(cells.types,cells.offsets,nodes)
    turned_again, left = checked(corrected)
    if turned_again:
        raise ValueError('Orientation check failed after correction. Run Mesh Check.')
    return (*compute(corrected, left), len(reversed_cells))


def left_of(zone, arrays):
    """(count, note) of the cells without a value, or (0, '')."""
    bad = np.isnan(next(iter(arrays.values())))
    if not bad.any():
        return 0, ''
    size = np.abs(np.nan_to_num(measures(zone)[2]))
    return int(bad.sum()), left_note(int(bad.sum()), float(size[bad].sum()/(size.sum() or 1.)))


def record(session,apply=False):
    """Request the three SU2 finite-volume quality fields in the next restart."""
    if type(apply) is not bool:
        raise ValueError('Apply must be a boolean.')
    case=session.case
    def field(key):
        return case.get(key,'master')
    if len(case.scopes())!=1 or field('SOLVER').raw not in (
            'EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS'):
        raise ValueError('Choose a single-zone finite-volume flow solver first.')
    def groups(key,default):
        values=field(key).value
        if values is None and not case.is_set(key,'master'):
            return list(default)
        if not isinstance(values,(tuple,list)) or any(not isinstance(v,str) for v in values):
            raise ValueError(f'Resolve the current {key} settings first.')
        return list(values)

    volume=groups('VOLUME_OUTPUT',('COORDINATES','SOLUTION','PRIMITIVE'))
    files=groups('OUTPUT_FILES',('RESTART','PARAVIEW','SURFACE_PARAVIEW'))
    changes={}
    if 'COMPACT' in volume and 'SOLUTION' not in volume:
        raise ValueError('COMPACT excludes the restart solution. Include SOLUTION before enabling this option.')
    if 'MESH_QUALITY' not in volume:
        volume.append('MESH_QUALITY')
        changes['VOLUME_OUTPUT']='( '+', '.join(volume)+' )'
    if not {'RESTART','RESTART_ASCII'}.intersection(files):
        if 'NONE' in files:
            raise ValueError('Enable output files before requesting a quality restart.')
        files.append('RESTART')
        changes['OUTPUT_FILES']='( '+', '.join(files)+' )'
    if field('WRT_RESTART_COMPACT').value is not False:
        changes['WRT_RESTART_COMPACT']='NO'
    previous={key:field(key).raw for key in changes}
    if apply and changes:
        session.apply_fields([dict(key=k,value=v,raw=True) for k,v in changes.items()])
    from .face_quality import ANGLE_NOTE
    return dict(previous=previous,changes=changes,angle_note=ANGLE_NOTE,fields=['Orthogonality','Aspect_Ratio','Volume_Ratio'])

