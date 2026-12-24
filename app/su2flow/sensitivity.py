"""Match SU2 surface result rows to unambiguous mesh boundary coordinates."""
from pathlib import Path
import re
import numpy as np
from core.multizone_mesh import parse_su2_boundaries
from .mesh_scale import zone_feet
from .run_tables import read


def fields(data):
    return [name for name in data if name not in ('PointID','x','y','z') and
            ('PointID' in data or name=='Surface_Sensitivity' or name.startswith(('Sensitivity_','Adjoint_')))]


def match(zone,data,field):
    """SU2_DOT writes the coordinates of the mesh, SU2_CFD of a US case the same in feet."""
    try:
        return _match(zone,data,field)
    except Elsewhere:
        try:
            return _match(zone_feet(zone),data,field)
        except ValueError:
            pass
        raise


class Elsewhere(ValueError):
    pass


def _match(zone,data,field):
    from vtkmodules.vtkCommonCore import vtkPoints,vtkIdList
    from vtkmodules.vtkCommonDataModel import vtkPolyData,vtkStaticPointLocator
    from vtkmodules.util.numpy_support import numpy_to_vtk
    if field not in fields(data):
        raise ValueError('Select a surface quantity on the Y axis.')
    if not all(k in data for k in 'xyz'[:zone.ndime]) or (zone.ndime==2 and 'z' in data):
        raise ValueError('Surface and mesh dimensions differ.')
    coords=np.column_stack([data[k] for k in 'xyz'[:zone.ndime]])
    values=np.asarray(data[field],dtype=float)
    if not len(values) or not np.isfinite(values).all() or not np.isfinite(coords).all():
        raise ValueError('Expected finite coordinates and surface values.')
    if 'PointID' in data:
        ids=np.asarray(data['PointID'])
        if (not np.isfinite(ids).all() or np.any(ids<0) or np.any(ids!=np.floor(ids))
                or len(np.unique(ids))!=len(ids)):
            raise ValueError('Invalid or repeated surface point IDs.')
    boundary=sorted({i for marker in zone.markers for face in marker.cells for i in face[1:]})
    if not boundary or boundary[0]<0 or boundary[-1]>=len(zone.points):
        raise ValueError('Invalid or empty mesh boundary.')
    points=np.asarray([zone.points[i][:zone.ndime] for i in boundary])
    # The surface writer may renumber points. Never use a CSV row as a global ID.
    tol=1e-10*max(float(np.ptp(coords,axis=0).max()),1.)+32*np.spacing(np.abs(coords).max())
    if zone.ndime==2:
        coords=np.column_stack((coords,np.zeros(len(coords))))
        points=np.column_stack((points,np.zeros(len(points))))
    dataset=vtkPolyData()
    vertices=vtkPoints()
    vertices.SetData(numpy_to_vtk(points.astype(float),deep=True))
    dataset.SetPoints(vertices)
    locator=vtkStaticPointLocator()
    locator.SetDataSet(dataset)
    locator.BuildLocator()
    found=vtkIdList()
    rows={}
    indices=[]
    for i,point in enumerate(coords):
        locator.FindPointsWithinRadius(tol,point,found)
        if not found.GetNumberOfIds():
            raise Elsewhere('Surface coordinates differ from the design mesh.')
        index=found.GetId(0)
        if found.GetNumberOfIds()!=1 or boundary[index] in rows:
            raise ValueError('Ambiguous boundary coordinates. Select an unambiguous design surface.')
        rows[boundary[index]]=i
        indices.append(index)
    errors=np.linalg.norm(points[indices]-coords,axis=1)
    faces=[]
    names=[]
    counts={}
    used=set()
    for marker in zone.markers:
        nodes={i for face in marker.cells for i in face[1:]}
        if nodes and nodes.issubset(rows):
            if marker.name in counts:
                raise ValueError('Expected unique boundary names.')
            names.append(marker.name)
            counts[marker.name]=len(marker.cells)
            used.update(nodes)
            faces.extend(tuple(rows[j] for j in face[1:]) for face in marker.cells)
    if used!=set(rows) or not faces:
        raise ValueError('Expected complete boundaries for this surface.')
    report=dict(field=field,markers=names,marker_faces=counts,points=len(rows),faces=len(faces),
                minimum=float(values.min()),maximum=float(values.max()),
                max_distance=float(errors.max()),dimension=zone.ndime)
    return report,coords,faces,values


def load(root,name,field='Surface_Sensitivity'):
    data=read(root,name)
    root=Path(root).resolve(strict=True)
    folder=(root/name).parent
    if not folder.resolve().is_relative_to(root):
        raise ValueError('Select a table inside the run folder.')
    # WSL-created links inside ADJOINT_* can be unreadable on Windows.
    # Use the physical mesh of this evaluation or the staged baseline.
    locations=[folder]
    if (folder.name.startswith('ADJOINT_') or folder.name=='DIRECT') and re.fullmatch(r'DSN_\d+',folder.parent.name):
        if folder.parent.is_relative_to(root):
            locations.append(folder.parent)
    if root not in locations:
        locations.append(root)
    for location in locations:
        candidates=[]
        for path in location.glob('*.su2'):
            try:
                if (path.is_symlink() or not path.is_file() or
                        not path.resolve(strict=True).is_relative_to(root) or not path.stat().st_size):
                    continue
            except OSError:
                continue
            candidates.append(path)
        if not candidates:
            continue
        if len(candidates)!=1:
            raise ValueError('Multiple possible meshes. Select a folder with a single matching design mesh.')
        mesh=candidates[0]
        zones=parse_su2_boundaries(mesh).zones
        if len(zones)!=1:
            raise ValueError('Select a single-zone design mesh.')
        report,coords,faces,values=match(zones[0],data,field)
        report.update(mesh=mesh.relative_to(root).as_posix(),table=name)
        return report,coords,faces,values
    raise ValueError('No SU2 mesh found for the selected design.')


def select_marker(surface,marker):
    """Compact the selected faces while retaining original CSV row indices."""
    report,coords,faces,values=surface
    if marker is None:
        return (*surface,np.arange(len(coords),dtype=np.int64))
    if not isinstance(marker,str) or marker not in report['markers']:
        raise ValueError('Choose a boundary present in the selected surface table.')
    first=0
    for name,count in report['marker_faces'].items():
        if name==marker:
            break
        first+=count
    chosen=faces[first:first+count]
    indices=sorted({i for face in chosen for i in face})
    lookup={old:new for new,old in enumerate(indices)}
    cells=[tuple(lookup[i] for i in face) for face in chosen]
    subset=values[indices]
    result=dict(report,markers=[marker],points=len(indices),faces=len(cells),
                minimum=float(subset.min()),maximum=float(subset.max()))
    return result,coords[indices],cells,subset,np.asarray(indices,dtype=np.int64)

