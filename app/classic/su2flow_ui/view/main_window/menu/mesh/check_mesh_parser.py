#!/usr/bin/env python
# -*- coding: utf-8 -*-

"""checkMesh output -> table rows, summary counts and the command line (WP-35).

The code lives in ``su2flow_ui.commands.mesh.check_mesh`` (Qt-free, used by the ``mesh``
command family). This name is the same module object, so its state (the last result,
the subscribers) and any patch applied through either name are shared.
"""

import sys

from su2flow_ui.commands.mesh import check_mesh as _check_mesh

sys.modules[__name__] = _check_mesh
