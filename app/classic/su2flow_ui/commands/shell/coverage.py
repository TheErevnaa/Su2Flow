# -*- coding: utf-8 -*-
"""Which controls of the window the shell family's operations (and the
operations of the families it shares the window with) route: the work package
S6-9 rows claimed by S6Bc (``coverage_s6bc``)."""
from __future__ import annotations

COVERS: dict = {}
NOT_COVERED: dict = {}

from . import coverage_s6bc as _s6bc  # noqa: E402
_s6bc.join(COVERS, NOT_COVERED)

__all__ = ['COVERS', 'NOT_COVERED']
