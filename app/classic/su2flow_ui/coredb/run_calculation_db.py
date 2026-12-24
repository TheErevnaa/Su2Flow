#!/usr/bin/env python
# -*- coding: utf-8 -*-

from enum import Enum



class TimeSteppingMethod(Enum):
    FIXED = "fixed"
    ADAPTIVE = "adaptive"


class DataWriteFormat(Enum):
    BINARY = "binary"
    ASCII = "ascii"


class RunCalculationDB:
    RUN_CALCULATION_XPATH = '/runCalculation'
    RUN_CONDITIONS_XPATH = '/runCalculation/runConditions'
    USER_TIME_XPATH = RUN_CONDITIONS_XPATH + '/userTime'

    # ── Generic user-time (time-control) registry (v46) ──────────────────────
    # controlDict `userTime` maps solver time to a user-facing time unit. This is
    # the ONLY place that enumerates the types; each maps to its per-type param
    # names. Orthogonal to dynamic mesh — any transient case may pick a user time.
    USER_TIME_TYPES = {
        'real':   (),            # seconds (default) — no userTime block emitted
        'engine': ('omega',),    # crank-angle degrees, omega [rpm]
    }

    START_TIME_XPATH = RUN_CALCULATION_XPATH + '/runConditions/startTime'

# GAP-V01-7/8/9/10/11/12/14: controlDict time controls (OpenFOAM 13 Time.C:101-131, :39-44,
# :46-55, TimeIO.C:87-99). Stored in the optional runConditions/timeControl container, so a
# project written before it existed reads the defaults, which are what the writer always wrote.
TIME_CONTROL_XPATH = RunCalculationDB.RUN_CONDITIONS_XPATH + '/timeControl'
TIME_CONTROL_DEFAULTS = {
    'startFrom': 'startTime',
    'stopAt': 'endTime',
    'writeControl': 'auto',
    'writeInterval': '',
    'timeFormat': 'general',
}
TIME_CONTROL_CHOICES = {
    'startFrom': ('startTime', 'firstTime', 'latestTime'),
    'stopAt': ('endTime', 'nextWrite'),
    'writeControl': ('auto', 'timeStep', 'runTime', 'clockTime', 'cpuTime'),
    'timeFormat': ('general', 'fixed', 'scientific'),
}

