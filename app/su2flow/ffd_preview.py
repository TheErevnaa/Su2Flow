"""The FFD box that is being edited, drawn in the view, and the corners around a boundary."""
from itertools import product

# The corners of a box in SU2 order, as positions (i, j, k) of a unit cube (CFreeFormDefBox::SetSupportCPChange).
CUBE = ((0, 0, 0), (1, 0, 0), (1, 1, 0), (0, 1, 0), (0, 0, 1), (1, 0, 1), (1, 1, 1), (0, 1, 1))
LIMIT = 4000                        # control points; a larger number is drawn without them


def outline(coords, planar):
    """(corner points, edges as pairs of corner numbers): 12 edges of a 3D box, 4 of a 2D box."""
    points = [tuple(float(c) for c in coords[3*i:3*i+3]) for i in range(4 if planar else 8)]
    edges = [(i, (i+1) % 4) for i in range(4)]
    if not planar:
        edges += [(i+4, (i+1) % 4+4) for i in range(4)]+[(i, i+4) for i in range(4)]
    return points, edges


def control_points(coords, degree, planar):
    """The control points of the box before any change: spread evenly between the corners."""
    counts = [int(n)+1 for n in degree[:2 if planar else 3]]
    if any(n < 2 for n in counts) or len(counts) < 2:
        return []
    size = 1
    for n in counts:
        size *= n
    if size > LIMIT:
        return []
    points, _ = outline(coords, planar)
    cube = CUBE[:len(points)]
    result = []
    for index in product(*(range(n) for n in counts)):
        share = [i/(n-1) for i, n in zip(index, counts)]
        point = [0.0, 0.0, 0.0]
        for corner, place in zip(points, cube):
            weight = 1.0
            for s, side in zip(share, place):
                weight *= s if side else 1-s
            point = [p+weight*c for p, c in zip(point, corner)]
        result.append(tuple(point))
    return result


def around(points, margin, planar):
    """The 24 coordinates of a box around these points, with this distance on every side."""
    if not points:
        raise ValueError('The boundary has no points.')
    if margin < 0:
        raise ValueError('The margin cannot be negative.')
    low = [min(p[d] for p in points)-margin for d in range(3)]
    high = [max(p[d] for p in points)+margin for d in range(3)]
    for d in range(2 if planar else 3):
        if high[d] <= low[d]:
            raise ValueError('The boundary is flat in one direction. Enter a margin.')
    coords = [float(high[d] if place[d] else low[d]) for place in CUBE for d in range(3)]
    if planar:
        coords = [0.0 if i >= 12 or i % 3 == 2 else c for i, c in enumerate(coords)]
    return coords


def _loaded(window):
    import su2_results
    return window is not None and su2_results.active(window)


def boundaries(window):
    """The boundary names of the loaded mesh."""
    if not _loaded(window):
        return []
    return list(dict.fromkeys(m.name for zone in window.su2_geometry[1].zones for m in zone.markers))


def boundary_points(window, name):
    if not _loaded(window):
        raise ValueError('Load the mesh first.')
    found = {}
    for block, zone in zip(window.su2_blocks, window.su2_geometry[1].zones):
        for marker in zone.markers:
            if marker.name != name:
                continue
            data = window.su2_blocks[block]['internalMesh'].dataSet
            for cell in marker.cells:
                for index in cell[1:]:
                    found[(block, index)] = data.GetPoint(index)
    if not found:
        raise ValueError(f'The mesh has no boundary {name}.')
    return list(found.values())


class Preview:
    """The actors of one box in the rendering view. show() draws anew and clear() takes all of it away."""

    def __init__(self, window):
        self.window = window
        self.actors = []

    def view(self):
        render = getattr(self.window, 'renderingView', None)
        return render() if render is not None else None

    def clear(self):
        view = self.view()
        if view is not None and self.actors:
            for actor in self.actors:
                view.removeActor(actor)
            view.refresh()
        self.actors = []

    def show(self, coords, degree, planar):
        from vtkmodules.vtkCommonCore import vtkPoints
        from vtkmodules.vtkCommonDataModel import vtkCellArray, vtkPolyData
        from vtkmodules.vtkRenderingCore import vtkActor, vtkBillboardTextActor3D, vtkPolyDataMapper
        view = self.view()
        self.clear()
        if view is None:
            return
        corners, edges = outline(coords, planar)

        def add(positions, cells, lines):
            points, array = vtkPoints(), vtkCellArray()
            for p in positions:
                points.InsertNextPoint(p)
            for ids in cells:
                array.InsertNextCell(len(ids), ids)
            data = vtkPolyData()
            data.SetPoints(points)
            (data.SetLines if lines else data.SetVerts)(array)
            mapper = vtkPolyDataMapper()
            mapper.SetInputData(data)
            actor = vtkActor()
            actor.SetMapper(mapper)
            actor.PickableOff()
            look = actor.GetProperty()
            look.SetColor(1, .55, 0)
            look.SetLineWidth(2)
            look.SetPointSize(6)
            look.LightingOff()
            self.actors.append(actor)
        add(corners, edges, True)
        lattice = control_points(coords, degree, planar)
        if lattice:
            add(lattice, [(i,) for i in range(len(lattice))], False)
        for number, point in enumerate(corners, 1):
            text = vtkBillboardTextActor3D()
            text.SetInput(str(number))
            text.SetPosition(*point)
            text.PickableOff()
            text.GetTextProperty().SetColor(1, .55, 0)
            text.GetTextProperty().SetFontSize(16)
            text.GetTextProperty().SetBold(True)
            self.actors.append(text)
        for actor in self.actors:
            view.addActor(actor)
        view.refresh()
