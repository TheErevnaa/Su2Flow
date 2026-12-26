"""Gallery pictures of an SU2 field on the mesh look like the Results graphics, and show what their name says."""


def scheme():
    from su2flow_ui.base.graphic.color_scheme import DEFAULT_COLORMAP
    return DEFAULT_COLORMAP


def colours(table, name=None):
    """Give the colour table the map ``name``; 'SU2' is the rainbow of the pictures saved before."""
    if name == 'SU2':
        table.SetHueRange(.667, 0)
        table.ForceBuild()
        return
    from su2flow_ui.base.graphic.color_scheme import ColormapScheme, getColorTable
    rgb = getColorTable(ColormapScheme[name] if name else scheme(), 256)
    for i in range(256):
        table.SetTableValue(i, *rgb[3*i:3*i+3], 1.)


def dress(window):
    """The colour map, the fonts and the text colour of a Results legend."""
    from su2flow_ui.view.results.graphics.graphic_view import _legendFonts
    from su2flow_ui.view.results.graphics.legend_layout import textColourFor
    actor, bar = window.su2_props[:2]
    colours(actor.GetMapper().GetLookupTable())
    _legendFonts(bar)
    renderer = window.renderingView()._view.renderer()
    colour = textColourFor(renderer.GetBackground())
    for text in (bar.GetTitleTextProperty(), bar.GetLabelTextProperty()):
        text.SetBackgroundOpacity(0.)
        if colour is not None:
            text.SetColor(*colour)


def require(window, provider, item):
    """Refuse a graphic whose field is not in the loaded result: the picture would show another one, or none."""
    from .result_fields import missing
    from su2flow_ui.base.graphic.graphic_kind import kindOf
    resolve = getattr(provider._workspace, '_resolveGraphic', None)
    if resolve is None:
        return
    scene = getattr(item.ref, 'payload', None)
    if hasattr(scene, 'members'):
        uids = [m.graphicUuid for m in scene.members if m.visible]
    else:
        uids = [getattr(item.ref, 'owner_uid', None)]
    for graphic in map(resolve, filter(None, uids)):
        if graphic is None:
            continue
        wanted = [getattr(graphic, 'field', None)]
        if kindOf(graphic) in ('vectors', 'pathlines'):
            wanted.append(getattr(graphic, 'vectorField', None))
        for field in wanted:
            why = missing(window, field, getattr(graphic, 'region', '') or '')
            if why:
                raise ValueError(f'"{graphic.name}" shows {field.text}. {why}')
