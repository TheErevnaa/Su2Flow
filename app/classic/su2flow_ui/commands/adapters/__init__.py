# -*- coding: utf-8 -*-
"""Adapters: the layers that already exist, registered as they are.

* ``options_api`` -- the Results and Setup options API (the frozen op table);
"""
from __future__ import annotations


def register(registry) -> None:
    from . import options_api
    registry.add_operations(options_api.operations())


#: old ids, not listed (aliases.UNLISTED)
ALIASES = {'mesh.has_poly_mesh': 'mesh.has_mesh', 'results.context.patches': 'results.context.markers'}
