r"""Codec family 14 (plan §4.3): file lists (``CONFIG_LIST``).

Typed value: a ``tuple`` of file names (``str``, exact; relative paths
with ``/`` are allowed). ``NONE`` decodes to the empty tuple, as in
``COptionStringList``, but the empty list is never written: a multizone
master file without zone files is useless, and SU2's Python reader
(which strips the parentheses and splits on commas) would read ``NONE``
as a file name.

``MULTIPOINT_MESH_FILENAME`` (Python-only, value type ``python``) is read
as SU2's scripts read it (SU2/io/state.py): every ``(`` and ``)`` is
dropped, the text is split on ``,`` and each name is stripped; ``NONE``
is then a file name, not the empty list.

A name may not contain a space, a delimiter, ``;``, ``%``, ``=``, ``\``
or a quote.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from .marker_list import StringListCodec


class FileListCodec(StringListCodec):
    family = "file_list"
    what = "file name"
    empty_text = None

    def decode(self, value_text: str, spec: Any) -> tuple:
        if spec.value_type == "python":
            text = value_text.replace("(", "").replace(")", "")
            return tuple(part.strip() for part in text.split(",") if part.strip())
        return super().decode(value_text, spec)


CODEC = FileListCodec()

__all__ = ["CODEC", "FileListCodec"]
