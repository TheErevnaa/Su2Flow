"""Read verified SU2 8.6.0 native DG records, preserving the solver input."""

from core.source_store import digest_of
from pathlib import Path
import re

from core import mesh_tools
from core.multizone_mesh import MultiZoneMesh


def encoded(stream):
    """Peek up to the first volume record, rewinding the binary stream."""
    try:
        volume = False
        for line in stream:
            row = line.partition(b"%")[0].strip()
            if not row:
                continue
            if volume:
                tag = row.split()[0]
                return tag.isdigit() and int(tag) > 10000
            volume = row.partition(b"=")[0].strip().upper() == b"NELEM"
        return False
    finally:
        stream.seek(0)


def parse(raw):
    records = iter(raw.decode("ascii").splitlines())
    lines = []

    def row():
        item = next(records, "").strip()
        if not item or "%" in item:
            raise ValueError("Expected a complete native FEM record without inline comments.")
        lines.append(item + "\n")
        return item

    def section(key, pattern=r"[0-9]+"):
        match = re.fullmatch(key + r"=\s*(" + pattern + ")", row())
        if not match:
            raise ValueError("Invalid native FEM section " + key)
        return match.group(1)

    def count(key):
        value = int(section(key))
        if not 0 < value <= 2147483647:
            raise ValueError("Invalid native FEM count " + key)
        return value

    def ids():
        values = row().split()
        if not all(v.isdigit() and len(v) <= 10 for v in values):
            raise ValueError("Invalid native FEM connectivity.")
        return list(map(int, values))

    dim = count("NDIME")
    if dim not in (2, 3):
        raise ValueError("Expected 2D or 3D native FEM geometry.")
    from . import dg_curved_general

    records_in = []
    rows = []
    for index in range(count("NELEM")):
        tag, *nodes = ids()
        order, kind = divmod(tag, 10000)
        records_in.append(dg_curved_general.element(dim, index, order, kind, nodes))
        rows.append(len(lines) - 1)
    geometry = []
    for index in range(count("NPOIN")):
        point = row().split()
        if (
            len(point) != dim + 1
            or point[dim] != str(index)
            or not all(
                re.fullmatch(r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?", x) for x in point[:dim]
            )
        ):
            raise ValueError("Expected native FEM coordinates and ordered point IDs.")
        geometry.append([float(x) for x in point[:dim]])
    markers = []
    for _ in range(count("NMARK")):
        name = section("MARKER_TAG", r"[A-Za-z0-9_.-]+")
        markers.append((name, [ids() for _ in range(count("MARKER_ELEMS"))]))
    if any(line.strip() for line in records):
        raise ValueError("Unsupported trailing FEM sections.")

    if all(q == 1 for _, q, _, _ in records_in):
        from .dg_volume import NotAffine

        try:
            return _straight(raw, dim, records_in, rows, lines, markers)
        except NotAffine:
            pass  # Bilinear or trilinear cells need the general map.
    elif dim == 2 and {(kind, q) for kind, q, _, _ in records_in} == {(9, 2)}:
        degrees = {p for _, _, p, _ in records_in}
        if len(records_in) > 1 and len(degrees) == 1 and degrees <= {2, 3}:
            # Quadratic quads with uniform P2 or P3 keep their verified reader. It needs a shared edge.
            from . import dg_curved

            faces = []
            for name, group in markers:
                if any(face[0] != 103 or len(face) != 4 for face in group):
                    raise ValueError("Expected three-node quadratic FEM boundary edges.")
                faces.append((name, [tuple(face[1:]) for face in group]))
            return dg_curved.parse(raw, degrees.pop(), [list(e[3]) for e in records_in], geometry, faces)
    return dg_curved_general.parse(raw, dim, records_in, geometry, markers)


def _straight(raw, dim, elements, rows, lines, markers):
    """Affine cells keep the native mesh as the display mesh."""
    import numpy as np
    from .dg_volume import FACES, PRISM, NotAffine, basis, dofs as sample_count

    def oriented(nodes):
        if len(nodes) == 2:
            return tuple(nodes)
        start = nodes.index(min(nodes))
        return tuple(nodes[start:] + nodes[:start])

    degrees = [e[2] for e in elements]
    boundary = set()
    seen = set()
    for index, (kind, _, _, nodes) in enumerate(elements):
        nodes = list(nodes)
        facets = (
            zip(nodes, nodes[1:] + nodes[:1])
            if dim == 2
            else ([nodes[i] for i in face] for face in FACES[kind])
        )
        for facet in facets:
            key = oriented(facet)
            if key in seen:
                raise ValueError("Duplicate or inconsistently oriented FEM face.")
            seen.add(key)
            reverse = oriented(facet[::-1])
            if reverse in boundary:
                boundary.remove(reverse)
            else:
                boundary.add(key)
        if kind == 13:  # Finite-volume winding for the shared mesh checks and display.
            nodes = [nodes[i] for i in PRISM]
        lines[rows[index]] = f"{kind} " + " ".join(map(str, nodes)) + f" {index}\n"
    for _, group in markers:
        for tag, *face in group:
            width = {3: 2, 5: 3, 9: 4}.get(tag)
            if (
                width is None
                or (dim == 2) != (tag == 3)
                or len(face) != width
                or oriented(face) not in boundary
            ):
                raise ValueError("Invalid native FEM boundary face or orientation.")
            boundary.remove(oriented(face))
    if boundary:
        raise ValueError("Incomplete native FEM boundary.")
    mesh = MultiZoneMesh.parse(lines)
    reports = mesh_tools.check(mesh)
    zone = mesh.zones[0]
    if reports[0]["unused_points"] or reports[0]["coincident_points"]:
        raise ValueError("Coincident or unused native FEM points.")
    points = np.asarray(zone.points)[:, :dim]
    tol = max(np.ptp(points, axis=0).max(), 1e-12) * 1.0e-9
    for (kind, *nodes), degree in zip(zone.elements, degrees, strict=True):
        xy = points[nodes]
        if dim == 3:
            if kind == 13 and np.linalg.det(xy[1:4] - xy[0]) >= 0:
                raise ValueError("Inverted native FEM prism.")
            basis(kind, xy, tol * degree)
            continue
        u, v = xy[1] - xy[0], xy[-1] - xy[0]
        scale = np.max(np.abs([u, v]))
        if not np.isfinite(scale) or u[0] * v[1] - u[1] * v[0] <= 1.0e-12 * scale**2:
            raise ValueError("Inverted or degenerate native FEM cell.")
        if kind == 9 and np.max(np.abs(xy[2] - xy[0] - u - v)) > 1.0e-10 * scale:
            raise NotAffine("The quadrilateral is not a parallelogram.")
    unique = sorted(set(degrees))
    zone.su2_fem = dict(degree=unique[0] if len(unique) == 1 else None, geometry_degree=1,
                        dofs=sum(sample_count(e[0], e[2]) for e in elements), sha256=digest_of(raw))
    if len(unique) > 1:
        zone.su2_fem["degree_counts"] = {str(p): degrees.count(p) for p in unique}
    if len(unique) > 1 or unique == [1]:
        zone.su2_fem_degrees = tuple(degrees)
    reports[0]["native_fem"] = zone.su2_fem.copy()
    return mesh, set(zone.marker_names()), reports


def load(path):
    with Path(path).open("rb") as stream:
        if encoded(stream):
            return parse(stream.read())
    return mesh_tools.load(path)


def compatible(case):
    from .motion_inputs import moves
    return (
        not case.zone_scopes()
        and case.get("MESH_FORMAT").value == "SU2"
        and case.get("SOLVER").value in ("FEM_NAVIER_STOKES", "FEM_EULER", "FEM_LES")
        and case.get("NUM_METHOD_FEM_FLOW").value == "DG"
        and case.get("MATH_PROBLEM").value in (None, "DIRECT")
        and not case.get("DEFORM_MESH").value
        and case.get("GRID_MOVEMENT").value in (None, "NONE")
        and not moves(case)
    )


def validate(case, path, raw, metadata):
    if digest_of(raw) != metadata["sha256"] or not compatible(case):
        raise ValueError(
            "Native FEM requires its unchanged mesh and a stationary direct single-zone DG configuration."
        )
    if case.is_set("MESH_FILENAME") and Path(case.get("MESH_FILENAME").value).name != path.name:
        raise ValueError("MESH_FILENAME differs from the loaded native FEM mesh.")


def install():
    import su2_mesh
    import su2_results

    if su2_mesh.mesh_tools is not mesh_tools:
        return

    class Reader:
        def __getattr__(self, name):
            return getattr(mesh_tools, name)

        def check(self, mesh):
            reports = mesh_tools.check(mesh)
            for zone, report in zip(mesh.zones, reports, strict=True):
                if getattr(zone, "su2_fem", None):
                    report["native_fem"] = zone.su2_fem.copy()
            return reports

    reader = Reader()
    reader.load = load
    su2_mesh.mesh_tools = reader
    original_check = su2_mesh.check

    def check(window):
        reports = original_check(window)
        for report in reports or ():
            meta = report.get("native_fem", {})
            if "display_cells" in meta:
                names = {1: "linear", 2: "quadratic", 3: "cubic"}
                shape = " and ".join(names[int(q)] for q in meta.get(
                    "geometry_degree_counts", [meta["geometry_degree"]]))
                mixed = ""
                if "interpolated_elements" in meta:
                    mixed = (f"The mesh view interpolates {meta['interpolated_elements']} elements of lower "
                             f"solution degree to P{meta['display_degree']} points. "
                             "DG element fields show the written samples.")
                window.appendConsole(
                    f"SU2 {shape} FEM · {meta['native_elements']} native elements · "
                    f"{meta['native_points']} geometry nodes · "
                    f"{meta['display_cells']} display subcells. Probe IDs use display subcells. {mixed}\n"
                )
        return reports

    su2_mesh.check = check
    original = su2_results.prepare_region

    def prepare(window, path, zone, name, base, moving=False):
        if getattr(zone, "su2_fem", None):
            if (
                moving
                or Path(path).suffix.lower() != ".dat"
                or not compatible(window.su2_document.session.case)
            ):
                raise ValueError("Native FEM Results require a matching stationary DG binary restart.")
        result = original(window, path, zone, name, base, moving)
        if getattr(zone, "su2_fem", None):
            from .dg_tensor import XYZ

            data = result[0][name]["internalMesh"].dataSet
            if not data.GetFieldData().HasArray(XYZ):
                raise ValueError("Expected a native FEM restart containing all DG element samples.")
        return result

    su2_results.prepare_region = prepare
