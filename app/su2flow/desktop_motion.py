"""Keep Setup's visible boundaries registered to the displayed solution geometry."""


def _rescaled(model, blocks):
    """12 or 1/12 when a result in another length unit replaces the shown mesh (mesh_scale), else None."""
    from su2flow_ui.coredb.coredb import CoreDB
    from .mesh_scale import INCHES, in_feet
    for region, block in blocks.items():
        for bcid, name, _ in CoreDB().getBoundaryConditions(region):
            shown = model.actorInfo(bcid)
            if shown is None or name not in block['boundary']:
                continue
            old, new = shown.dataSet, block['boundary'][name].dataSet
            return 1/INCHES if in_feet(old, new) else INCHES if in_feet(new, old) else None
    return None


def bind_patches(window, blocks, moving, *, same_series=False):
    from su2flow_ui.app import app
    from su2flow_ui.coredb.coredb import CoreDB

    model = app.meshModel()
    scale = None if model is None else _rescaled(model, blocks)
    if model is None or not (moving or scale or getattr(model, '_su2_moving', False)):
        return
    from .motion_rulers import refresh
    refresh(window, blocks, same_series=same_series)
    if not same_series:
        from .desktop_selection import follow_frame
        follow_frame(window)
    db = CoreDB()
    view = window.renderingView()
    renderer = view.view().renderer()
    feature = model._featureMode
    swaps = []
    # Use each frame's own ActorInfo. In particular, the reopened project's
    # model can share a patch with a saved frame. Never overwrite its points.
    for region, block in blocks.items():
        for bcid, name, _ in db.getBoundaryConditions(region):
            current = model.actorInfo(bcid)
            target = block['boundary'][name]
            if current is None or current is target:
                continue
            if feature:
                target.ensureFeature()
            old_actor, new_actor = current.actor(feature), target.actor(feature)
            target.visibility = current.visibility
            new_actor.GetProperty().DeepCopy(old_actor.GetProperty())
            new_actor.SetVisibility(old_actor.GetVisibility())
            new_actor.SetPickable(old_actor.GetPickable())
            swaps.append((bcid, target, old_actor, new_actor, renderer.HasViewProp(old_actor)))
    for bcid, target, old_actor, new_actor, mounted in swaps:
        if mounted:
            view.removeActor(old_actor)
        model.setActorInfo(bcid, target)
        if mounted:
            view.addActor(new_actor)
    from .flat_sheets import follow
    follow(model, blocks, view)
    if swaps:
        model._bounds = None
    if scale:
        volumes = {region: block['internalMesh'] for region, block in blocks.items()}
        model._internalMeshInfos.update(volumes)
        if app.internalMeshActorsLoaded():
            app._internalMeshActors.update(volumes)
        camera = renderer.GetActiveCamera()
        camera.SetPosition(*(scale*v for v in camera.GetPosition()))
        camera.SetFocalPoint(*(scale*v for v in camera.GetFocalPoint()))
        camera.SetParallelScale(scale*camera.GetParallelScale())
        renderer.ResetCameraClippingRange()
        from .mesh_scale import show_unit
        show_unit(window)
    model._su2_moving = moving
    return bool(swaps)


def install(results):
    # Static single-zone imports use the inherited load_snapshot path.
    original = results.load_snapshot

    def load_snapshot(window, path, restore=False, **options):
        data = original(window, path, restore=restore, **options)
        if not restore and bind_patches(window, window.su2_blocks, False):
            window.renderingView().refresh()
        return data

    results.load_snapshot = load_snapshot
