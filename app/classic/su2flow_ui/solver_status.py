#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The state of a run, as the Run page, the batch list and the case manager show it."""
from enum import Enum, auto


class SolverStatus(Enum):
    NONE = 0
    WAITING = auto()
    RUNNING = auto()
    ENDED = auto()
    ERROR = auto()
