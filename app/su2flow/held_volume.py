"""Find the SU2 volume behind a FoamFlow 1.1.7 graphic block.

1.1.7 gives surfaces a boundary-only copy of the block they were read from and
keeps the cells in ``su2flow_ui.volume_ops``. SU2 frames are always held by this
process, so the complete block is available without a data server request.
"""


def complete_block(block):
    """The block with its internal mesh. The argument itself when it was never held."""
    from su2flow_ui.volume_ops import client
    ref = client.refOf(block)
    if ref is None:
        return block
    if client.isRemote(ref):
        raise ValueError('SU2 volumes stay in the desktop process. Reload the SU2 result.')
    held = client.viewOf(ref).block
    if held is None:
        raise ValueError('The held SU2 volume has no region blocks.')
    return held


async def on_worker(fn, *args):
    """Run a VTK filter in the FoamFlow worker, or inline without a window loop."""
    from su2flow_core import vtk_threads
    if vtk_threads.vtkThreadLock is None:
        return fn(*args)
    return await vtk_threads.vtk_run_in_thread(fn, *args)
