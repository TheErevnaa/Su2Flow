"""Keep point-ID annotations on the selected moving solution, never on a different series."""


def remember(window, controller, ids):
    if (not getattr(window, 'su2_geometry', None)
            or getattr(window, 'su2_surface_view', None) or controller.graphic() is not None):
        return
    import su2_results
    # The native layer serializes only world coordinates and kind. This transient
    # binding dies with the individual measurement and never retains a whole mesh.
    token = window.__dict__.setdefault('_su2_motion_scope', object())
    controller.measurements._items[-1]['su2_binding'] = (token, su2_results.region(window), tuple(ids))


def refresh(window, blocks, *, same_series):
    from su2flow_ui.view.results.graphics.viewport_interaction import toolsOf
    from su2flow_ui.view.results.graphics import viewport_geometry as geo

    if not same_series:
        window._su2_motion_scope = object()
    controller = toolsOf(window.renderingView())
    if controller is None or controller.graphic() is not None:
        return
    layer = controller.measurements
    for item in list(layer._items):
        binding = item.get('su2_binding')
        if binding is None:
            continue  # Mouse clicks are world-space annotations.
        token, region, ids = binding
        if token is not window._su2_motion_scope or region not in blocks:
            for actor in item['actors']:
                layer._renderer.RemoveActor(actor)
            layer._items.remove(item)
            continue
        grid = blocks[region]['internalMesh'].dataSet
        points = [grid.GetPoint(i) for i in ids]
        if points == item['points']:
            continue
        item['points'] = points
        line, label = item['actors']
        vertices = line.GetMapper().GetInput().GetPoints()
        for i, point in enumerate(points):
            vertices.SetPoint(i, *point)
        vertices.Modified()
        kind = item['kind']
        text = geo.measurementText(kind, points)
        if kind == 'distance':
            text = text.split('  ')[0]
            anchor = tuple((a+b)/2 for a, b in zip(*points))
        else:
            anchor = points[1]
        label.SetInput(text)
        if label.IsA('vtkActor2D'):
            label.GetPositionCoordinate().SetValue(*anchor)
        else:
            label.SetPosition(*anchor)
    from .saved_views import refresh_canvas
    refresh_canvas(window, controller)

