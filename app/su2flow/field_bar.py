"""The colour bar of the quick field view: digits that differ, beside the model, readable on the background."""


def place(renderer, bar, model) -> None:
    """At the right side of the free part; a plate behind it only when it lies on the model."""
    from su2flow_ui.view.results.graphics import legend_layout, legends_on_view

    width, height = bar.GetWidth(), 0.52
    x, y, width, height = legend_layout.uprightSlot(legend_layout.clearFractions(), width, height)
    if (x, y) != tuple(bar.GetPosition()) or height != bar.GetHeight():
        bar.SetPosition(x, y)
        bar.SetHeight(height)
    background = renderer.GetBackground()
    colour = legend_layout.textColourFor(background)
    if colour is not None:
        for text in (bar.GetTitleTextProperty(), bar.GetLabelTextProperty()):
            text.SetColor(*colour)
            text.SetBackgroundColor(*background)
            box = legends_on_view.modelBox(model) if model is not None else None
            on = box is not None and legends_on_view._covered([(x, y, width, height)], 0.0, box) > 0
            text.SetBackgroundOpacity(0.75 if on else 0.0)


def dress(view, bar, actor) -> None:
    """Number the bar by the one rule of the Results legends and keep its place while the panels move."""
    from types import SimpleNamespace
    import weakref
    from su2flow_ui.base.render import label_format

    label_format.dress(bar, label_format.DEFAULT_FORMAT)
    renderer = getattr(view, 'renderer', None)
    if not callable(renderer):
        return
    renderer = renderer()
    known = weakref.ref(bar)
    previous = getattr(view, '_su2_bar_observer', None)
    if previous is not None:
        renderer.RemoveObserver(previous)

    def before_render(*_args):
        if known() is not None and actor.GetVisibility():
            place(renderer, known(), SimpleNamespace(_view=view))

    view._su2_bar_observer = renderer.AddObserver('StartEvent', before_render)
    place(renderer, bar, None)
