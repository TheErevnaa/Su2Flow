#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The unit stands beside the name of a value; the box holds only the number."""


def with_unit(text, unit):
    """``text`` with ``unit`` in brackets behind it (once)."""
    unit = (unit or '').strip()
    if not unit or f'({unit}' in text:
        return text
    return f'{text} ({unit})'
