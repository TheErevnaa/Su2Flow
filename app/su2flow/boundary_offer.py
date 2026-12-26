"""An empty list of boundaries offers the boundaries of the mesh. Choosing one adds it."""
from .list_fields import columns

HINT = 'Choose a boundary'


def names(editor):
    """What the entry list of a ListEditor offers while it has no entry."""
    from .page_hints import MARKER_BOXES, mesh_markers
    if editor.rows:
        return []
    cells = columns(editor.session, editor.key, editor.scope, 0, ())
    if len(cells) != 1 or cells[0][0] not in MARKER_BOXES:
        return []
    return list(mesh_markers(editor.session, editor.scope))


def fill(editor):
    editor.offered = names(editor)
    if editor.offered:
        editor.choose.addItems(editor.offered)
        editor.choose.setPlaceholderText(HINT)


def picked(editor, index):
    """True when the choice was a boundary of the mesh and not an entry."""
    if not editor.offered or not 0 <= index < len(editor.offered):
        return False
    editor.rows.append((editor.offered[index],))
    editor.reset(0)
    editor.changed.emit(editor.draft())
    editor.validate()
    return True
