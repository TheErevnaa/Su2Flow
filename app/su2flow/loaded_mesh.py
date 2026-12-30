"""The marker and dimension checks of the generator describe the mesh loaded in the window.

The generator reads the file that MESH_FILENAME names beside the configuration. A run takes the loaded mesh, which can
be a replaced or edited one with the same name. The generator itself stays unchanged."""
from functools import wraps

from core.su2model.case import Case
from core.su2model.mesh import MarkerInfo, MeshInfo, ZoneInfo

# Set by the window: returns (file name, mesh, open case), or None without a mesh.
current = None


def of(window):
    import su2_results
    if not su2_results.active(window):
        return None
    _, mesh, path = window.su2_geometry
    return path.name, mesh, window.su2_document.session.case


def info(path, mesh):
    """The loaded mesh as the generator describes a file. SU2 drops blanks from marker names."""
    held = mesh.__dict__.get('_su2_info')
    if held is None:
        held = mesh.__dict__['_su2_info'] = tuple(
            ZoneInfo(i, z.ndime, z.nelements, z.npoints,
                     tuple(MarkerInfo(m.name.replace(' ', ''), len(m.cells)) for m in z.markers))
            for i, z in enumerate(mesh.zones))
    return MeshInfo(path, 'su2', held)


def install():
    read = Case._mesh_info
    if getattr(read, 'su2_loaded', False):
        return

    @wraps(read)
    def mesh_info(case, path):
        held = current() if current else None
        if (held is not None and path.name == held[0] and case._path == held[2]._path
                and (not case.zone_scopes() or case._multizone_mesh())):
            return info(path, held[1])
        return read(case, path)

    mesh_info.su2_loaded = True
    Case._mesh_info = mesh_info
    named = Case.mesh_dimension

    @wraps(named)
    def mesh_dimension(case, scope='master'):
        """Also when MESH_FILENAME names no file beside the case, as in a project that was opened again."""
        found = named(case, scope)
        held = current() if found is None and current else None
        if held is None or case._path != held[2]._path:
            return found
        zones, zone = held[1].zones, (case.mesh_zone(scope) or 1)-1
        return zones[zone].ndime if zone < len(zones) and zones[zone].ndime in (2, 3) else None

    Case.mesh_dimension = mesh_dimension
