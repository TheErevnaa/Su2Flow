# -*- coding: utf-8 -*-
"""Family ``mesh``: the Mesh menu (Scale / Translate / Rotate, Info), the checkMesh
quality dialog and the repair dialog (stream S5, work package S5-4).

``importing.py`` and ``import_ops.py``: File > Import's mesh import (part B), run
by the window. ``check_mesh.py`` parses checkMesh output (moved from the view; the old module
name is the same module object); ``rules.py`` holds the dialogs' values as plain
dicts and their rules; ``ops.py`` the operations; ``coverage.py`` which control
each route covers.
"""
from __future__ import annotations
