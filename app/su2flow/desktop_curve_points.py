"""Strict curve point import and checks for the FoamFlow 1.1.7 point table."""
import csv
from functools import wraps
import re


from PySide6.QtWidgets import QFileDialog

from .desktop_surface_vectors import _valid


def _header(row):
    # Only an ordered coordinate header can be skipped. Never treat bad data
    # in the first row as an arbitrary header or infer a different axis order.
    for index, (axis, text) in enumerate(zip("xyz", row, strict=True)):
        label = re.sub(r"\s*(?:\[[^\]]+\]|\([^)]+\))$", "", text.casefold()).strip()
        label = re.sub(r"[ _-]+", "", label)
        if label not in (axis, axis + "coordinate", "coordinate" + axis, f"points:{index}"):
            return False
    return True


def _curve_rows(lines):
    """Validate one complete point per physical line, preserving numeric text."""
    points = []
    delimiter = None
    for number, line in enumerate(lines, 1):
        text = line.strip(" \r\n")
        if not text:
            continue
        first = delimiter is None
        if first:
            delimiter = next((d for d in (",", ";", "\t") if d in text), " ")
        try:
            row = next(csv.reader([text], delimiter=delimiter, skipinitialspace=True, strict=True))
        except csv.Error as exc:
            raise ValueError(f"Line {number} has invalid CSV quoting.") from exc
        if len(row) != 3:
            raise ValueError(f"Line {number} needs exactly three coordinates in X Y Z order.")
        row = [value.strip() for value in row]
        if first and _header(row):
            continue
        for axis, value in zip("XYZ", row):
            if not _valid(value):
                raise ValueError(f"Line {number} {axis} needs one finite number.")
        points.append(" ".join(row))
    if not points:
        raise ValueError("The file contains no X Y Z points.")
    return points


def _import_csv(editor, path=None):
    if path is None:
        path, _ = QFileDialog.getOpenFileName(
            editor, editor.tr("Import points"), "",
            editor.tr("CSV files (*.csv *.txt);;All files (*)"))
        if not path:
            return 0
    try:
        with open(path, newline="", encoding="utf-8-sig", errors="surrogateescape") as stream:
            points = _curve_rows(stream)
    except (OSError, ValueError) as exc:
        editor._setError(str(exc))
        return 0
    editor._setError("")
    editor.edit("pts").setText("; ".join(points))
    return len(points)


def points_problem(text):
    """The first point of a saved "x y z; x y z" list that is not three finite numbers."""
    rows = [chunk.replace(",", " ").split() for chunk in text.replace("\n", ";").split(";") if chunk.strip()]
    for number, row in enumerate(rows, 1):
        if len(row) != 3:
            return f"Point {number} needs one number in each of X, Y and Z."
        for axis, value in zip("XYZ", row):
            if not _valid(value):
                return f"Point {number} {axis} needs one finite number."
    return ""


def install():
    from su2flow_ui.view.results.workspace import surface_editor as se

    cls = se.SurfaceEditor
    draft = cls._draft
    if getattr(draft, "su2_points", False):
        return

    @wraps(draft)
    def checked(editor):
        if editor._kind == "curve" and editor.method() != "edge":
            error = points_problem(editor.edit("pts").text())
            if error:
                raise se.FormError(error)
        return draft(editor)

    checked.su2_points = True
    cls._draft = checked
    cls.importCsv = _import_csv
