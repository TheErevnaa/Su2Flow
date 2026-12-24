#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Collateral fields of a loaded result.

SU2Flow calculates them from the SU2 solution: ``su2flow.desktop_volume`` installs
its own ``calculateCollateralField``. Without a solution there is nothing to calculate.
"""
from __future__ import annotations

import contextvars

#: why the last calculation did not give its fields ('' when it did)
lastRunLog = contextvars.ContextVar('lastCollateralRunLog', default='')


async def calculateCollateralField(fields: list, times: list[str] = None) -> int:
    """0 when the fields can be shown; without a solution 1, with the reason in ``lastRunLog``."""
    lastRunLog.set('Load an SU2 solution first.')
    return 1
