"""Names and zones of the boundaries in the report forms, asked from the loaded mesh.

A form writes a boundary as 'boundary:<escaped name>'. The settings tree of the desktop shell does not know SU2
boundaries, so the three small lookups of the report service ask the mesh here.
"""
from functools import wraps
from urllib.parse import unquote


def name(ident):
    return unquote(str(ident).removeprefix('boundary:'))


def zone(window, ident):
    """The zone that holds the boundary. '' in a mesh with one zone and for a name the mesh does not have."""
    blocks = getattr(window, 'su2_blocks', None) or {}
    if len(blocks) < 2:
        return ''
    return next((region for region, parts in blocks.items() if name(ident) in parts['boundary']), '')


def install(qc, app):
    def bind(key, answer):
        inherited = getattr(qc, key)

        @wraps(inherited)
        def lookup(ident):
            window = app.window
            return answer(window, ident) if getattr(window, 'su2_document', None) is not None else inherited(ident)
        setattr(qc, key, lookup)
    bind('boundaryName', lambda window, ident: name(ident))
    bind('boundaryText', lambda window, ident: name(ident))
    bind('boundaryRegion', zone)
