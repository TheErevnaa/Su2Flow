# -*- coding: utf-8 -*-
"""The monitoring family: following and steering a running (or finished) solve
by value, from the case files, without the window.

One module per part, each with ``operations()``; ``MODULES`` lists them, one
line per module (sub-streams add their own line).
"""
from __future__ import annotations

import importlib

MODULES = (
    'log',          # monitoring.log.read (the solver log by byte offset)
)


def register(registry) -> None:
    for name in MODULES:
        registry.add_operations(importlib.import_module(f'{__name__}.{name}').operations())
