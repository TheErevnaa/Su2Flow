"""The background of a view: which of the three is in use, and setting it with or without results."""

NAMES = ('default', 'gradient', 'white-paper')


def renderer_of(canvas):
    view = getattr(canvas, '_view', None)
    if view is None and hasattr(canvas, 'view'):
        view = canvas.view()
    renderer = getattr(view, 'renderer', None)
    return renderer() if callable(renderer) else None


def _colours(name):
    """(bottom, top, gradient) of ``name`` in this theme."""
    from su2flow_ui.base.render import scene
    if name == 'default' and scene.defaultBackground is not None:
        top, bottom = (tuple(int(h.lstrip('#')[i:i + 2], 16)/255.0 for i in (0, 2, 4))
                       for h in scene.defaultBackground())
        return bottom, top, True
    preset = scene.BACKGROUND_PRESETS[name]
    return preset['color1'], preset['color2'], preset['gradient']


def state(renderer):
    return (tuple(renderer.GetBackground()), tuple(renderer.GetBackground2()),
            bool(renderer.GetGradientBackground()))


def current(renderer):
    """The name of the background in use; None for colours of the user's own."""
    bottom, top, gradient = state(renderer)

    def same(name):
        low, high, ramp = _colours(name)
        return ramp == gradient and all(abs(a - b) < 0.003 for a, b in zip(low + (high if ramp else low),
                                                                           bottom + (top if ramp else bottom)))
    chosen = getattr(renderer, '_ffBackground', None)
    order = ((chosen,) if chosen in NAMES else ()) + NAMES
    return next((name for name in order if same(name)), None)


def apply(renderer, name):
    """One of the three on a view that holds no results."""
    bottom, top, gradient = _colours(name)
    renderer._ffBackground = None if name == 'default' else name
    renderer.SetBackground(*bottom)
    renderer.SetBackground2(*top)
    renderer.SetGradientBackground(gradient)
    window = renderer.GetRenderWindow()
    if window is not None:
        window.Render()


def watch(renderer, changed):
    """Call ``changed()`` when a drawing finds other background colours, whoever set them."""
    if renderer is None or getattr(renderer, '_su2_watched', False):
        return
    seen = [state(renderer)]

    def look(*_args):
        now = state(renderer)
        if now != seen[0]:
            seen[0] = now
            try:
                changed()
            except RuntimeError:        # the page is gone
                pass
    renderer.AddObserver('StartEvent', look)
    renderer._su2_watched = True
