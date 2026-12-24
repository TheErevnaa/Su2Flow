"""Names of exported files."""
from pathlib import Path

#: The endings a file dialog or an exporter of this program gives a file.
KNOWN = frozenset((
    '.png', '.jpg', '.jpeg', '.tif', '.tiff', '.bmp', '.webp', '.svg', '.pdf', '.eps', '.ps',
    '.mp4', '.gif', '.webm', '.avi', '.zip', '.csv', '.txt', '.tsv', '.md', '.html', '.json',
    '.vtk', '.vtp', '.vtu', '.vti', '.vts', '.stl', '.case', '.gltf', '.glb', '.x3d', '.wrl', '.vrml'))


def withEnding(path, ending: str) -> Path:
    """``path`` with ``ending``. Only a known ending is replaced: "run.v1.2" becomes "run.v1.2.png"."""
    path = Path(path)
    stem = path.stem if path.suffix.lower() in KNOWN else path.name
    return path.with_name(stem + ending) if stem else path
