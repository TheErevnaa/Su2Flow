"""Hold the volume of an SU2 graphic the way FoamFlow 1.1.7 does.

FoamFlow 1.1.7 gives a graphic a handle (``VolumeRef``) instead of the internal mesh and a
boundary-only copy of its blocks. The cells stay in ``su2flow_ui.volume_ops``. SU2 volumes
are always held in this process.
"""


async def graphic_mesh(time, region, poly, inner, data_sets):
    """The ``GraphicMesh`` of an SU2 block, with its volume held and tagged."""
    from su2flow_ui import volume_ops
    from su2flow_ui.base.graphic import graphic as g
    from su2flow_ui.volume_ops.rules import withPointFields

    data = {uid: await withPointFields(surface) for uid, surface in data_sets.items()}
    # An empty case keeps this out of the case-time data server.
    ref = await volume_ops.holdAsync("", time, poly, inner, region=region or "")
    if volume_ops.client.ENFORCE:
        inner, poly = ref, g.boundaryOnly(poly)
        volume_ops.client.tagBlock(poly, ref)
    return g.GraphicMesh(time=time, polyMesh=poly, internalMesh=inner,
                         dataSets=data, volumeRef=ref)


def point_fields(source):
    """Point arrays of a data set, or of a displayed graphic's volume: name to components."""
    from su2flow_ui.volume_ops import VolumeRef, client

    mesh = getattr(source, "internalMesh", source) if not isinstance(source, VolumeRef) else source
    if mesh is None:
        return {}
    if isinstance(mesh, VolumeRef):
        if not client.isLocal(mesh):
            return dict(mesh.meta.pointFields)
        mesh = client.viewOf(mesh).internal()
    data = mesh.GetPointData()
    arrays = (data.GetArray(i) for i in range(data.GetNumberOfArrays()))
    return {a.GetName(): a.GetNumberOfComponents() for a in arrays if a is not None and a.GetName()}
