"""Results commands of the base that work on SU2 data unchanged, and their checks."""

PARTICLES = 'The solver writes no particle output.'


def graphic_kind(window, values):
    kind, spec = values.get('kind'), values.get('spec')
    if kind == 'dpm' or isinstance(spec, dict) and 'particles' in spec:
        raise ValueError(PARTICLES)
    if kind == 'custom' or isinstance(spec, dict) and 'custom' in spec:
        raise ValueError('Use contour, vectors, pathlines or mesh. results.graphics.custom.create makes the vortex, zone, quality and oil-flow graphics.')


# Last part of an entry key: the reason. A modal dialog would block the client.
ENTRIES = {
    'zones': 'This entry opens a dialog. Use workspace.graphic.create with a zone surface.',
    'zone': 'This entry opens a dialog. Choose the zone in the Results window.',
    'image': 'This entry waits for a dialog. Use images.export.',
    'record': 'This entry waits for a dialog. Record in the Results window.',
    'save scene': 'This entry asks for a name in a dialog. Use workspace.scene.save.',
    'save display state': 'This entry asks for a name in a dialog. Use workspace.display_state.save.',
}


def action(window, values):
    entry = str(values.get('entry'))
    reason = ENTRIES.get(entry.rsplit('.', 1)[-1].lower())
    if reason:
        raise ValueError(reason)


def routes(Route, image_values):
    """The entries for desktop_classic_api.ROUTES."""
    return {
        'results.graphic_view.oil_flow': Route('view', notes=dict(
            patch='Boundary id of a viscous wall. The lines follow Skin_Friction_Coefficient. 3D single-zone cases.',
            seeds='Seed points, 10 to 10000.', max_steps='Steps per line, 100 to 100000.')),
        'results.graphic_view.oil_flow_clear': Route('view'),
        'results.graphic_view.vortex_preset': Route('view', notes=dict(
            kind='Q, lambda2 or swirl. The last two are computed from Velocity.')),
        'results.graphic_view.editor_button': Route('view', notes=dict(
            control='A mesh quality button of the open graphic editor.')),
        'results.graphics.validate': Route('store', check=graphic_kind, notes=dict(
            kind='contour, vectors, pathlines or mesh.',
            spec='Options of the graphic, such as name, time, field, levels and range. Nothing is stored.')),
        'results.reports.references': Route('store'),
        'workspace.action_bar.trigger': Route('page', check=action),
        'workspace.images.recipe.save_new': Route('images', check=image_values),
        'workspace.mesh_display.ensure': Route('page'),
        'workspace.quantities.open_dialog': Route('quantities'),
    }
