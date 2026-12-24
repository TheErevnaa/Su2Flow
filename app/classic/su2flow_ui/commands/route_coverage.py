# -*- coding: utf-8 -*-
"""The controls of the window that an operation belongs to, for the view of a run step by step.

A family sub-package may hold a ``coverage.py`` with ``COVERS = {operation id: [control ids]}`` and
``NOT_COVERED = {control id: reason}``.
"""
from __future__ import annotations

import importlib
from typing import Iterable, Optional


def family_coverage(packages: Optional[Iterable[str]] = None) -> list:
    """``[(family, COVERS, NOT_COVERED)]`` of every family sub-package that has
    a ``coverage`` module, in discovery order."""
    from .registry import family_packages, has_submodule
    out = []
    for name in (family_packages() if packages is None else packages):
        if not has_submodule(name, 'coverage'):
            continue
        mod = importlib.import_module(f'su2flow_ui.commands.{name}.coverage')
        out.append((name, getattr(mod, 'COVERS', {}), getattr(mod, 'NOT_COVERED', {})))
    return out
