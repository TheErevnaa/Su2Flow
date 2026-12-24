"""Partitioned VTU sets (.pvtu with .vtu pieces) and serial VTU files with rank-ordered cells.

SU2 8.6.0 writes one file even in parallel. ParaView and other tools write PVTU sets.
"""
from pathlib import Path, PurePosixPath
from xml.etree import ElementTree

LIMIT = 4 << 20


def index_xml(path, kind):
    """Root of a small VTK index file. Entities and document types are refused."""
    path = Path(path)
    if path.is_symlink() or not path.is_file():
        raise ValueError(f'{path.name} is not a regular file.')
    if path.stat().st_size > LIMIT:
        raise ValueError(f'{path.name} is too large for an index file.')
    raw = path.read_bytes()
    if b'<!DOCTYPE' in raw or b'<!ENTITY' in raw or b'\x00' in raw:
        raise ValueError(f'{path.name} holds unsupported XML declarations.')
    try:
        root = ElementTree.fromstring(raw)
    except ElementTree.ParseError as exc:
        raise ValueError(f'{path.name} is not valid XML: {exc}') from None
    if root.tag != 'VTKFile' or root.get('type') != kind:
        raise ValueError(f'Expected a {kind} index in {path.name}.')
    return root


def member(index, name, suffixes):
    """A file named by an index, inside the index folder and without links."""
    text = (name or '').replace('\\', '/')
    relative = PurePosixPath(text)
    if (not text or relative.is_absolute() or ':' in text or '..' in relative.parts
            or relative.suffix.lower() not in suffixes):
        raise ValueError(f'{Path(index).name} names an unsupported file: {name!r}. '
                         'Keep its files in the same folder or a subfolder.')
    folder = Path(index).parent
    path = folder
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            raise ValueError(f'{name} is a link. Use regular files.')
    if not path.is_file():
        raise ValueError(f'{Path(index).name} is incomplete. Missing {name}.')
    if folder.resolve() not in path.resolve().parents:
        raise ValueError(f'{name} is outside the index folder.')
    return path


def pieces(path):
    root = index_xml(path, 'PUnstructuredGrid')
    grid = root.find('PUnstructuredGrid')
    names = [] if grid is None else [p.get('Source') for p in grid.findall('Piece')]
    if not names:
        raise ValueError('The PVTU file lists no pieces.')
    found = [member(path, name, ('.vtu',)) for name in names]
    if len(set(found)) != len(found):
        raise ValueError('The PVTU file lists a piece twice.')
    return found


def _names(data):
    return {data.GetArrayName(i) for i in range(data.GetNumberOfArrays())}


def combined(path):
    """All pieces in one grid, still holding duplicate and ghost records."""
    from vtkmodules.vtkFiltersCore import vtkAppendFilter
    from core.result_data import dataset
    append = vtkAppendFilter()
    append.MergePointsOff()
    fields = None
    for piece in pieces(path):
        try:
            grid = dataset(piece)
        except ValueError:
            from vtkmodules.vtkIOXML import vtkXMLUnstructuredGridReader
            reader = vtkXMLUnstructuredGridReader()
            reader.SetFileName(str(piece))
            reader.Update()
            if reader.GetErrorCode():
                raise ValueError(f'Cannot read {piece.name}.') from None
            continue    # a rank may own no part of the mesh
        found = (_names(grid.GetPointData()), _names(grid.GetCellData()))
        if fields is not None and found != fields:
            raise ValueError(f'{piece.name} holds different fields from the other pieces.')
        fields = found
        # vtkAppendFilter treats global IDs as an attribute and may drop them.
        for data in (grid.GetPointData(), grid.GetCellData()):
            data.SetActiveGlobalIds(None)
        append.AddInputData(grid)
    if fields is None:
        raise ValueError('Every PVTU piece is empty.')
    append.Update()
    return append.GetOutput()


def attached(path, base, moving=False):
    """Project-numbered solution from a .pvtu, or a .vtu/.vtk whose cells are reordered."""
    from core.result_data import dataset
    from .remap_volume import remap
    path = Path(path)
    source = combined(path) if path.suffix.lower() == '.pvtu' else dataset(path)
    if not source.IsA('vtkUnstructuredGrid'):
        raise ValueError('Expected an unstructured volume solution.')
    return remap(source, base, moving)
