"""Marks that a tool draws into the 3D view: handles, selection frame, probe mark, hints. A picture leaves them out."""

_MARK = '_su2ToolMark'


def mark(prop):
    setattr(prop, _MARK, True)
    return prop


def isMark(prop) -> bool:
    return bool(getattr(prop, _MARK, False))
