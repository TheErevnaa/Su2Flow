"""Small VTK bindings used by the SU2 client. Do not patch VTK or FoamFlow."""


def cell_types(grid):
    """One VTK type per cell, in mesh order, including repeated types."""
    try:
        return grid.GetCellTypes()
    except TypeError:
        # Before VTK 9.6 the only overload takes vtkCellTypes and returns
        # distinct IDs, which cannot preserve element ordering.
        legacy = getattr(grid, 'GetCellTypesArray', None)
        if legacy is None:
            raise
        return legacy()


class _SignatureInput:
    """Supply the retained selection hash with its original read-only interface."""

    def __init__(self, grid):
        self._grid = grid

    def __getattr__(self, method):
        return getattr(self._grid, method)

    def GetCellTypesArray(self):
        return cell_types(self._grid)


def mesh_signature(grid):
    from su2flow_ui.base.selection.cell_selection_eval import meshSignature
    return meshSignature(_SignatureInput(grid))


def set_locator(probe, locator):
    """Set the interpolation locator on both sides of the VTK 9.7 rename."""
    setter = getattr(probe, 'SetCellLocator', None)
    if setter is None:
        setter = probe.SetCellLocatorPrototype
    setter(locator)

