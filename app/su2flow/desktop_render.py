"""Supply the original Results scene's renderer methods on newer VTK builds."""
from functools import wraps
from weakref import ref


def compatible(renderer):
    if renderer is None:
        return renderer
    for method, target in (('AddActor2D', 'AddViewProp'), ('RemoveActor2D', 'RemoveViewProp')):
        if not hasattr(renderer, method) and hasattr(renderer, target):
            # Do not keep an OpenGL context alive through a bound-method cycle.
            def invoke(actor, obj=ref(renderer), name=target):
                return getattr(obj(), name)(actor)
            setattr(renderer, method, invoke)
    return renderer


def install():
    from su2flow_ui.base.render import scene
    from su2flow_ui.view.results.workspace import plane_manipulator
    original = scene.SceneManager.__init__
    if getattr(original, 'su2_renderer', False):
        return

    @wraps(original)
    def setup(manager, renderer, *args, **kwargs):
        original(manager, compatible(renderer), *args, **kwargs)

    setup.su2_renderer = True
    scene.SceneManager.__init__ = setup
    for module in (scene, plane_manipulator):
        factory = module.vtkRenderer
        if not hasattr(factory, 'AddActor2D') or not hasattr(factory, 'RemoveActor2D'):
            module.vtkRenderer = lambda factory=factory: compatible(factory())

