"""The drawing mode of the 3D view for the Results graphics, and the mesh lines over them.

The list of drawing modes belongs to the view: nothing of it is stored in a graphic. ``surface`` shows the stored look
(Edge lines, Display Mode) of every graphic. A graphic whose stored look is changed after the choice shows its own look.
"""
import logging
import weakref

from su2flow_ui.base.render import representation as R

logger = logging.getLogger(__name__)

LAYER = 'base:cell-lines'
ONLY_ARROWS = 'Only arrows or streamlines are shown. They have no drawing mode.'
_NAMES = {'DISPLAY_MODE_POINTS': 'points', 'DISPLAY_MODE_WIREFRAME': 'wireframe',
          'DISPLAY_MODE_SURFACE_EDGE': 'surface_edge', 'DISPLAY_MODE_FEATURE': 'feature'}


def attach(canvas):
    """``canvas`` (VisualReportView) passes its drawing mode on to its graphics."""
    canvas._view._graphicMode = None        # until the person chooses one, every graphic keeps its own look
    canvas._view._graphicCanvas = weakref.ref(canvas)
    canvas.renderingModeChanged.connect(canvas._drawGraphicsInMode)


def _stored(control):
    item = control._displayItem
    return bool(item.edges), bool(item.faces), R.representation(item.properties)


def choose(canvas, mode):
    canvas._view._graphicMode = _NAMES.get(getattr(mode, 'name', ''))
    for control in list(canvas._controls.values()):
        control._modeSeen = None
        control._applyDisplayMode()
    if canvas._controls:
        canvas._view.refresh()


def apply(control):
    """The chosen mode on the surface of ``control``, after its stored look."""
    mode = getattr(getattr(control, '_view', None), '_graphicMode', None)
    if mode is not None:
        stored = _stored(control)
        if getattr(control, '_modeSeen', None) is None:
            control._modeSeen = stored
        if control._modeSeen == stored:
            look = control._scaffoldActor.GetProperty()
            if mode == 'points':
                look.SetRepresentationToPoints()
                look.SetPointSize(3)
            elif mode == 'wireframe':
                look.SetRepresentationToWireframe()
            else:
                look.SetRepresentationToSurface()
                look.SetEdgeVisibility(mode == 'surface_edge')
    syncList(control)


# ---- the list itself ------------------------------------------------------- #
def _follows(canvas):
    """Something on the view has a drawing mode: the mesh, a field or the surface of a graphic."""
    from su2flow_ui.view.shell import setup_display
    from su2flow_ui.view.results.graphics import graphic_eye
    if not setup_display._APPLIED['onResults']:
        return True
    field = getattr(canvas.window(), 'su2_props', None)
    if field and field[0].GetVisibility() and canvas._view.renderer().HasViewProp(field[0]):
        return True
    shown = [graphic_eye.parts(c._displayItem) for c in canvas._controls.values()]
    return any(faces for faces, _, _ in shown) or not any(arrows or lines for _, arrows, lines in shown)


def syncList(control=None, canvas=None):
    """Grey with the reason while nothing on the view can follow a drawing mode."""
    if canvas is None:
        found = getattr(getattr(control, '_view', None), '_graphicCanvas', None)
        canvas = found() if found is not None else None
    if canvas is None or not hasattr(canvas, '_ui'):
        return
    combo, on = canvas._ui.renderingMode, _follows(canvas)
    if combo.isEnabled() != on:
        combo.setEnabled(on)
        combo.setToolTip(combo.currentText() if on else ONLY_ARROWS)


# ---- Mesh edges over a graphic --------------------------------------------- #
_syncing = False


def syncMeshLines(on, actors, opacity):
    """See ``_syncMeshLines``. A changed layer asks for the domain again, which asks for the lines again: once is enough."""
    global _syncing
    if not _syncing:
        _syncing = True
        try:
            _syncMeshLines(on, actors, opacity)
        finally:
            _syncing = False


def _syncMeshLines(on, actors, opacity):
    """The lines of the cells of the mesh surfaces ``actors``, drawn over the graphics. The mesh itself lies behind."""
    from su2flow_ui.services.results.viewport_service import ResultsViewportService
    layers = ResultsViewportService().layers
    renderer = getattr(layers, '_renderer', None)
    wanted = []
    for actor in actors if on and renderer is not None else ():
        data = actor.GetMapper().GetInput() if actor.GetMapper() is not None else None
        if data is not None and data.GetNumberOfPolys() and renderer.HasViewProp(actor):
            wanted.append((actor, data))
    shown = layers.actors(LAYER)
    if [id(data) for _, data in wanted] == [id(a.GetMapper().GetInput()) for a in shown]:
        return
    if not wanted:
        layers.remove(LAYER)
        return
    from vtkmodules.vtkRenderingCore import vtkActor, vtkPolyDataMapper
    lines = []
    for actor, data in wanted:
        mapper, line = vtkPolyDataMapper(), vtkActor()
        mapper.SetInputData(data)
        mapper.ScalarVisibilityOff()
        mapper.SetResolveCoincidentTopologyToPolygonOffset()
        mapper.SetRelativeCoincidentTopologyLineOffsetParameters(-1., -8.)
        line.SetMapper(mapper)
        line.SetObjectName('results-mesh-lines')
        line.PickableOff()
        line.UseBoundsOff()
        look = line.GetProperty()
        look.SetRepresentationToWireframe()
        look.LightingOff()
        look.SetColor(.5, .5, .5)
        look.SetOpacity(1. if getattr(actor, '_su2Sheet', False) else opacity)
        lines.append(line)
    layers.replace(LAYER, lines)
