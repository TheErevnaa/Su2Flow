"""SU2 volumes for the data server process. No Qt and no window objects here.

A descriptor names one case: its mesh and the solution file of every zone and
time, each with its SHA-256. The window sends the descriptor; this module reads
the volumes in the server and returns the block tree the volume operations use:
{internalMesh, boundary{patches}}, or a block of such regions for several zones.
"""
from hashlib import sha256
from io import BytesIO, StringIO
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory

READ_ERROR = 'ReadError'
TIME_UNAVAILABLE = 'TimeUnavailable'
SUFFIXES = ('.dat', '.csv', '.vtk', '.vtu', '.cgns')
FEM_SOLVERS = ('FEM_LES', 'FEM_NAVIER_STOKES', 'FEM_EULER')

#: Memory of one read, measured with su2flow/checks/service_memory.py (Windows, Python 3, VTK 9.5) on synthetic
#: meshes of quadrilaterals, triangles, hexahedra, tetrahedra and mixed volumes, one and several zones, 10 to 40
#: numbers per point, 20 000 to 4 million points. An estimate, not a guarantee.
#: Not measured: CGNS and FEM. Their numbers cannot be counted from the file, so they keep a wide margin.
MESH_FACTOR = 12            # per byte of mesh text
MESH_ENTRY = 1100           # per point, cell and marker element, measured 460 to 1070
CELL = 9 + 8 * 8 + 8 * 4    # finished volume: a cell with up to eight corners and its means of U and p
POINT = 78                  # finished volume: coordinates, U and p, and the ends of the arrays
ANSWERS = 3.5               # the volume in the process, in shared memory and in the window, with what the reader keeps
SMALL = 4 << 20             # what any read takes
TEXT_VALUE = 118            # per number while a text solution is read, measured 105
BINARY_FACTOR = 3.4         # per byte while a binary solution is read
READ_ENTRY = 50             # per point and cell while any solution is read
TOPOLOGY = 250              # per point and cell while the cells of a Tecplot file are compared with the mesh
VORTEX = 48 << 20           # work arrays of the eigenvalues, once in the process
UNKNOWN = 8                 # numbers per byte of a file that is compressed or CGNS
CHILD_BASE = 200 << 20      # the empty process, measured 142 to 162 MB with small sources in it


class DatasetError(ValueError):
    def __init__(self, kind, message, details=None):
        super().__init__(message)
        self.kind = kind
        self.details = details or {}


def case_key(case):
    """One key for a case folder, equal in the window and in the server."""
    return os.path.normcase(str(Path(str(case)).resolve()))


def region_names(zone_ids):
    """The names su2_mesh.build gives the zones: '' for one, zone<ID> for several."""
    ids = list(zone_ids)
    return [''] if len(ids) == 1 else [f'zone{i}' for i in ids]


def same_time(a, b):
    return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)


def frame_of(descriptor, time):
    return next((f for f in descriptor.get('frames', ()) if same_time(f['time'], time)), None)


def payload(descriptor, region, time):
    """Where a result came from. An unknown unit stays None and is never guessed."""
    frame = frame_of(descriptor, time)
    zones = frame['zones'] if frame else {}
    names = [region] if region in zones else list(zones)
    known = descriptor.get('units') or {}
    return dict(zone=region or None, time=frame['time'] if frame else None,
                physical_time=bool(descriptor.get('physical_time')) and frame is not None,
                revision=descriptor['revision'], mesh_sha256=descriptor['mesh']['sha256'],
                sources={name: zones[name]['sha256'] for name in names},
                units=dict(known), coordinate_unit=descriptor.get('coordinate_unit'))


def named(items):
    from vtkmodules.vtkCommonDataModel import vtkCompositeDataSet, vtkMultiBlockDataSet
    out = vtkMultiBlockDataSet()
    for i, (name, block) in enumerate(items):
        out.SetBlock(i, block)
        out.GetMetaData(i).Set(vtkCompositeDataSet.NAME(), name)
    return out


def for_display(mesh):
    """surface_fields.for_display without its Qt imports: planar vectors gain a zero Z."""
    import numpy as np
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    data = mesh.GetPointData()
    out = mesh
    for i in range(data.GetNumberOfArrays()):
        array = data.GetArray(i)
        if array is None or array.GetNumberOfComponents() != 2 or not (
                array.GetName() in ('Velocity', 'Momentum')
                or (array.GetComponentName(0), array.GetComponentName(1)) == ('X', 'Y')):
            continue
        if out is mesh:
            out = mesh.NewInstance()
            out.ShallowCopy(mesh)
        xy = vtk_to_numpy(array)
        vector = numpy_to_vtk(np.column_stack((xy, np.zeros(len(xy), dtype=xy.dtype))), deep=True)
        vector.SetName(array.GetName())
        for index, label in enumerate('XYZ'):
            vector.SetComponentName(index, label)
        out.GetPointData().AddArray(vector)
    return out


def parse_mesh(raw):
    """The mesh from its bytes. It is never written to disk here."""
    from core import mesh_tools
    from core.multizone_mesh import MultiZoneMesh
    from . import fem_mesh
    if fem_mesh.encoded(BytesIO(raw)):
        return fem_mesh.parse(raw)[0]
    text = StringIO(raw.decode('utf-8', 'replace'), newline=None)
    mesh = MultiZoneMesh.parse(text.readlines())
    mesh_tools.check(mesh)
    return mesh


def array_bytes(head, points):
    """Bytes of the point fields a VTU header names, or None when the header does not name them all."""
    if b'<AppendedData' not in head or b'<PointData' not in head or b'<Piece' not in head:
        return None
    if head.count(b'<Piece') != 1:
        return None
    text = head.split(b'<PointData', 1)[1].split(b'</PointData>', 1)[0]
    total = 0
    for tag in re.findall(rb'<DataArray[^>]*>', text):
        kind = re.search(rb'type="[A-Za-z]+(\d+)"', tag)
        parts = re.search(rb'NumberOfComponents="(\d+)"', tag)
        if kind is None:
            return None
        total += points * int(kind[1]) // 8 * (int(parts[1]) if parts else 1)
    return total


def read_volume(path, raw, zone, base, solver, moving, zone_count):
    """The dispatch of su2_results.prepare_region, using the same public readers."""
    from core import result_data
    suffix = Path(path).suffix.lower()
    if suffix not in SUFFIXES:
        raise ValueError('Expected an SU2 point CSV, restart, Tecplot ASCII, CGNS or serial VTK volume.')
    if suffix in ('.vtk', '.vtu'):
        from .volume_solution import attached
        return attached(path, base, moving=moving)
    if moving:
        raise ValueError('Moving mesh results require serial VTK or VTU volumes with connectivity.')
    if suffix == '.cgns':
        from . import cgns_volume
        if zone_count != 1:
            raise ValueError('CGNS volume solutions require a single-zone project.')
        return cgns_volume.attached(raw, base, zone, solver)
    from . import tecplot_volume
    if tecplot_volume.recognized(path, raw):
        return tecplot_volume.attached(raw, base, zone, solver)
    if solver in FEM_SOLVERS and suffix == '.dat':
        from .dg_results import attach, vertex_fields
        corners = {}
        columns = result_data.restart_columns(path)
        count = len(next(iter(columns.values())))
        if count == sum(len(e) - 1 for e in zone.elements) or count != len(zone.points):
            columns = vertex_fields(zone, columns, corners=corners)
        data = result_data.attach_fields(base, columns, zone.ndime)
        if corners:
            attach(data, corners, zone)
        return data
    return result_data.read_solution(path, base, zone.ndime)


def patch_fields(old, data, ids, moving, name):
    """The volume's point fields on one marker, by original SU2 point ID."""
    import numpy as np
    from vtkmodules.util.numpy_support import numpy_to_vtk, vtk_to_numpy
    out = old.NewInstance()
    out.CopyStructure(old)
    coords = vtk_to_numpy(data.GetPoints().GetData())[ids]
    if moving:
        from vtkmodules.vtkCommonCore import vtkPoints
        if len(ids) != old.GetNumberOfPoints():
            raise ValueError('Cannot map the moving patch ' + name)
        points = vtkPoints()
        points.SetData(numpy_to_vtk(coords, deep=True))
        out.SetPoints(points)
    elif not np.array_equal(vtk_to_numpy(old.GetPoints().GetData()), coords):
        raise ValueError('Cannot align patch ' + name + ' with the original point IDs.')
    arrays = data.GetPointData()
    for i in range(arrays.GetNumberOfArrays()):
        array = arrays.GetArray(i)
        if array is None:
            continue
        field = numpy_to_vtk(vtk_to_numpy(array)[ids], deep=True)
        field.SetName(array.GetName())
        for c in range(array.GetNumberOfComponents()):
            if array.GetComponentName(c):
                field.SetComponentName(c, array.GetComponentName(c))
        out.GetPointData().AddArray(field)
    return out


class Dataset:
    """One registered case. The parsed mesh stays warm until the case is released."""

    def __init__(self, descriptor, blobs):
        self.descriptor = descriptor
        self.blobs = blobs
        self.meshRead = False
        self._mesh = None
        self._base = {}
        self._patches = {}

    # sources
    def raw(self, source):
        if 'blob' in source:
            data = self.blobs.get(source['blob'])
            if data is None:
                raise DatasetError(READ_ERROR, 'The SU2 source data is not in the data server.')
            return data             # its digest was checked when it arrived
        data = Path(source['path']).read_bytes()
        if sha256(data).hexdigest() != source['sha256']:
            raise DatasetError(READ_ERROR, f"{Path(source['path']).name} changed on disk. Load it again.")
        return data

    def size(self, source):
        if 'blob' in source:
            return len(self.blobs.get(source['blob'], b''))
        try:
            return Path(source['path']).stat().st_size
        except OSError:
            return 0

    # times
    def times(self):
        return [float(f['time']) for f in self.descriptor.get('frames', ())] or [0.]

    def has_time(self, value):
        return any(same_time(t, value) for t in self.times())

    def frame_sources(self, value):
        frame = frame_of(self.descriptor, value)
        return list(frame['zones'].values()) if frame else []

    # mesh
    def mesh(self):
        if self._mesh is None:
            self._mesh = parse_mesh(self.raw(self.descriptor['mesh']))
            self.meshRead = True
        return self._mesh

    def zones(self):
        zones = self.mesh().zones
        return list(zip(region_names(z.zone_id for z in zones), zones))

    def scaled(self, name, grid):
        """The grid as the window shows it: in feet for the results of a US case."""
        if name not in self.descriptor.get('feet', ()):
            return grid
        from .mesh_scale import feet
        return feet(grid)

    def base(self, name, zone):
        from core import mesh_tools
        if name not in self._base:
            self._base[name] = self.scaled(name, mesh_tools.grid(self.mesh(), zone.zone_id))
        return self._base[name]

    def patches(self, name, zone):
        from core import mesh_tools
        from vtkmodules.vtkFiltersGeometry import vtkGeometryFilter
        if name not in self._patches:
            out = {}
            for marker in zone.markers:
                surface = vtkGeometryFilter()
                surface.SetInputData(mesh_tools.grid(self.mesh(), zone.zone_id, marker.name))
                surface.Update()
                out[marker.name] = self.scaled(name, surface.GetOutput())
            self._patches[name] = out
        return self._patches[name]

    # block trees
    @staticmethod
    def tree(regions):
        return regions[0][1] if len(regions) == 1 else named(regions)

    def mesh_tree(self, internal_only=False):
        regions = []
        for name, zone in self.zones():
            parts = [('internalMesh', self.base(name, zone))]
            if not internal_only:
                parts.append(('boundary', named(self.patches(name, zone).items())))
            regions.append((name, named(parts)))
        return self.tree(regions)

    def boundary_tree(self, wanted=None):
        """Always one block per region, as DataServerClient.readBoundary expects."""
        zones = self.zones()
        known = [name for name, _ in zones]
        wanted = list(wanted or known)
        if missing := [name for name in wanted if name not in known]:
            raise DatasetError('Unsupported', f'Unknown SU2 region {missing[0]!r}.')
        return named([(name, named(self.patches(name, zone).items()))
                      for name, zone in zones if name in wanted])

    def volume_tree(self, value):
        frame = frame_of(self.descriptor, value)
        if frame is None:
            if self.descriptor.get('frames') or not self.has_time(value):
                raise DatasetError(TIME_UNAVAILABLE, f'No SU2 data for {value}.')
            return self.mesh_tree()
        zones = self.zones()
        if set(frame['zones']) != {name for name, _ in zones}:
            raise DatasetError(READ_ERROR, 'Provide one solution per mesh zone.')
        moving = bool(self.descriptor.get('moving'))
        solver = self.descriptor.get('solver')
        rules = self.descriptor.get('rules') or {}
        view = self.descriptor.get('view') or {}
        from . import rotating_frame
        common = rotating_frame.CommonFrame()
        volumes = {}
        regions = []
        for name, zone in zones:
            if name in self.descriptor.get('feet', ()):
                from .mesh_scale import zone_feet
                zone = zone_feet(zone)
            source = frame['zones'][name]
            raw = self.raw(source)
            base = self.base(name, zone)
            if 'blob' in source:
                # The path-based readers need a file, as desktop_project.restore does.
                with TemporaryDirectory(prefix='su2flow_') as folder:
                    path = Path(folder) / ('solution' + source['suffix'])
                    path.write_bytes(raw)
                    data = read_volume(path, raw, zone, base, solver, moving, len(zones))
            else:
                path = Path(source['path'])
                data = read_volume(path, raw, zone, base, solver, moving, len(zones))
                if sha256(path.read_bytes()).hexdigest() != source['sha256']:
                    raise DatasetError(READ_ERROR, 'Solution changed during import')
            if name in rules.get('structural', ()):
                from .zone_multiblock import check_displacement
                check_displacement(base, data)
            if view.get('relative') and data.GetPointData().HasArray('Grid_Velocity'):
                data = rotating_frame.relative(data, view.get('rate'))[0]
            if view.get('corotating'):
                data = common.view(data, base, moving)
            volumes[name] = data
            patches = []
            for marker in zone.markers:
                ids = sorted({n for cell in marker.cells for n in cell[1:]})
                patch = patch_fields(self.patches(name, zone)[marker.name], data, ids, moving, marker.name)
                patches.append((marker.name, for_display(patch)))
            regions.append((name, named([('internalMesh', for_display(data)), ('boundary', named(patches))])))
        if rules.get('schema') is not None:
            from core.frame_cache import schema
            if schema(volumes) != rules['schema']:
                raise DatasetError(READ_ERROR, 'Solution fields differ from the first frame.')
        from .prepared_volume import prepare
        dimension = max(zone.ndime for _, zone in zones)
        return prepare(self.tree(regions), dimension, bool(self.descriptor.get('q')),
                       tuple(self.descriptor.get('cells') or ()), bool(self.descriptor.get('vortex')))

    def id_ranges(self):
        """[start, end) of every zone in the merged cell and point numbering."""
        if self._mesh is None:
            return None
        out, cells, points = {}, 0, 0
        for name, zone in self.zones():
            nc, np_ = len(zone.elements), len(zone.points)
            out[name] = dict(cells=[cells, cells + nc], points=[points, points + np_])
            cells, points = cells + nc, points + np_
        return out

    # memory
    def counts(self):
        if self.descriptor.get('counts'):
            return tuple(self.descriptor['counts'])
        if self._mesh is not None:
            return (sum(len(z.elements) for z in self._mesh.zones), sum(len(z.points) for z in self._mesh.zones))
        raw = self.raw(self.descriptor['mesh'])
        return tuple(sum(int(n) for n in re.findall(rb'(?mi)^[ \t]*' + key + rb'[ \t]*=[ \t]*(\d+)', raw))
                     for key in (b'NELEM', b'NPOIN'))

    def surface(self):
        """Marker elements. Each patch carries its own copy of the fields."""
        if self._mesh is not None:
            return sum(len(m.cells) for z in self._mesh.zones for m in z.markers)
        given = self.descriptor.get('surface')
        if given is not None:
            return int(given)
        raw = self.raw(self.descriptor['mesh'])
        return sum(int(n) for n in re.findall(rb'(?mi)^[ \t]*MARKER_ELEMS[ \t]*=[ \t]*(\d+)', raw))

    def estimate(self, value=None):
        """The keys memory_check.verdict reads. Only what is not yet in memory counts."""
        cells, points = self.counts()
        side = self.surface()
        entries = cells + points + side
        mesh = 0 if self.meshRead else max(MESH_FACTOR * self.size(self.descriptor['mesh']), MESH_ENTRY * entries)
        costs = [self.solution_cost(s, points) for s in (self.frame_sources(value) if value is not None else ())]
        read = max((c[0] for c in costs), default=0) + READ_ENTRY * entries
        data = sum(c[1] for c in costs)
        more = 8 * bool(self.descriptor.get('q')) + 24 * bool(self.descriptor.get('vortex'))
        means = 8 * max((c[2] for c in costs), default=0) + 24 * len(self.descriptor.get('cells') or ())
        # A patch of n elements has at most about 1.2 n points of its own.
        there = points + 1.2 * side
        answer = (cells + side) * (CELL + more + means) + there * (POINT + more + data / max(points, 1))
        # The zones are read one after the other. The finished ones stay.
        read += answer if len(costs) > 1 else 0
        peak = int(mesh + max(read, ANSWERS * answer) + SMALL + VORTEX * bool(self.descriptor.get('vortex')))
        return dict(cells=cells, points=points, polyhedra=0, peakBytes=peak, commitBytes=peak, meshBytes=mesh)

    def head(self, source, size=65536, start=0):
        if 'blob' in source:
            return bytes(self.blobs.get(source['blob'], b'')[start:start + size])
        try:
            with open(source['path'], 'rb') as stream:
                stream.seek(start)
                return stream.read(size)
        except OSError:
            return b''

    def text_values(self, source, size):
        """About how many numbers a text file holds, from 32 samples spread over it."""
        parts = [self.head(source, 8192, start) for start in range(0, max(size, 1), max(size // 32, 8192))]
        words = sum(len(re.findall(rb'[^\s,;]+', part)) for part in parts)
        return int(1.05 * size * words / max(sum(map(len, parts)), 1)) + 1

    def solution_cost(self, source, points):
        """(bytes while the file is read, bytes of its numbers, scalars that get cell means)."""
        from .prepared_volume import SAME
        size, suffix, head = self.size(source), source.get('suffix'), self.head(source)
        means = sum(name.encode() in head for name in SAME.values())
        if suffix == '.dat' and b'VARIABLES' in head[:4096].upper():
            values = 8 * self.text_values(source, size)
            return size + BINARY_FACTOR * values + TOPOLOGY * sum(self.counts()), values, means
        if suffix == '.csv':
            values = self.text_values(source, size)
            return size + TEXT_VALUE * values, 8 * values, means
        if suffix == '.cgns':
            return 4 * UNKNOWN * size, UNKNOWN * size, len(SAME)
        if suffix in ('.vtk', '.vtu'):
            data = array_bytes(head, points)
            # VTK names a compressor in ASCII files too, which are never compressed.
            if data is None and (b'ASCII' in head[:1024].upper() or b'format="ascii"' in head):
                data = 8 * self.text_values(source, size)
            if data is None and b'compressor=' in head[:4096]:
                return 4 * UNKNOWN * size, UNKNOWN * size, len(SAME)
            data = size if data is None else data
            return size + BINARY_FACTOR * data, data, means
        return BINARY_FACTOR * size, size, means

    def total_need(self):
        """Free memory to have before the process gets this case: the process, its sources and the largest read."""
        blobs = sum(map(len, self.blobs.values()))
        times = self.times() if self.descriptor.get('frames') else [None]
        largest = max(times, key=lambda t: sum(self.size(s) for s in self.frame_sources(t))) if times[0] is not None else None
        # The sources exist twice while they travel through the pipe, then once in the process.
        return CHILD_BASE + 2 * blobs + self.estimate(largest)['peakBytes']
