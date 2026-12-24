# -*- coding: utf-8 -*-
"""The number of solver processes of Parallel > Environment and its refusals."""
from __future__ import annotations


class ParallelInputError(ValueError):
    """A value the dialog refuses; ``str`` is the dialog's sentence. ``code`` is the published
    field code, ``reason`` the dialog's own word, ``extra`` the code's details."""

    def __init__(self, text: str, field: str = '', reason: str = 'invalid_value', code: str = 'schema_refused',
                 **extra):
        super().__init__(text)
        self.field = field
        self.reason = reason
        self.code = code
        self.extra = extra


def process_count(np) -> int:
    """The dialog's number of processes: 1 is serial; local MPI needs 2 or more."""
    from su2flow_ui.coredb.app_settings import coreLimitRefusal
    try:
        n = int(np)
    except (TypeError, ValueError):
        raise ParallelInputError('Enter a valid number of MPI processes.', 'np', code='not_an_integer') from None
    if isinstance(np, bool) or n < 1:
        raise ParallelInputError('Enter a valid number of MPI processes.', 'np', code='out_of_range')
    refusal = coreLimitRefusal(n)
    if refusal:
        raise ParallelInputError(refusal, 'np', code='out_of_range')
    return n
