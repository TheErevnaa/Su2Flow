# -*- coding: utf-8 -*-
"""Shim (Wave 4 REP S-MOVE): this module moved to ``su2flow_ui.services.results.report_runner``.

The old import path is an alias of the moved module (same module object),
so ``import``, ``from ... import name`` and ``monkeypatch.setattr`` on either
path act on the one implementation.
"""
import sys as _sys

import su2flow_ui.services.results.report_runner as _moved

_sys.modules[__name__] = _moved
