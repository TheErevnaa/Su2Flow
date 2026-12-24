# -*- coding: utf-8 -*-
"""Operations that SU2Flow runs itself.

Their code is in ``su2flow``. This module only gives their declaration: name, parameters, result
and rules, from ``declared.json``. The SU2 handlers and the catalogue read it. A call that reaches
the declaration itself is refused.
"""
from __future__ import annotations

import json
from pathlib import Path

from ..errors import NotReady
from ..operations import Operation, Param

FILE = Path(__file__).with_name('declared.json')


def _elsewhere(op_id):
    def call(**_values):
        raise NotReady(f'{op_id} runs in SU2Flow. Open a project first.', operation=op_id, reason='su2_only')
    call.__name__ = op_id.replace('.', '_')
    return call


def operations() -> list:
    """The declared operations as ``Operation`` entries."""
    out = []
    for row in json.loads(FILE.read_text(encoding='utf-8')):
        row = dict(row)
        params = tuple(Param(**{**p, 'choices': tuple(p.get('choices', ()))}) for p in row.pop('params', ()))
        for name in ('errors', 'open_reasons'):
            if name in row:
                row[name] = tuple(row[name])
        out.append(Operation(fn=_elsewhere(row['id']), params=params, **row))
    return out


def register(registry) -> None:
    registry.add_operations(operations())


__all__ = ['operations', 'register', 'FILE']
