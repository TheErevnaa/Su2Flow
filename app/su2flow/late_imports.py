"""Large libraries that load when they are first used, not when the program starts.

pandas, scipy.spatial and thermo take about a second together, and an empty window needs none of
them. Write ``from su2flow.late_imports import pd`` in place of ``import pandas as pd``.
``startup_warm`` loads them in the background once the window is open. Python's own import lock
makes a first use from two threads safe.
"""
from importlib import import_module


class _Late:
    def __init__(self, name):
        self.__dict__['_name'] = name

    def __getattr__(self, attribute):
        return getattr(import_module(self._name), attribute)

    def __setattr__(self, attribute, value):
        setattr(import_module(self._name), attribute, value)

    def __delattr__(self, attribute):
        delattr(import_module(self._name), attribute)

    def __dir__(self):
        return dir(import_module(self._name))

    def __repr__(self):
        return f'<{self._name}, loaded on first use>'


pd = _Late('pandas')


def cKDTree(*args, **kwargs):
    from scipy.spatial import cKDTree as tree
    return tree(*args, **kwargs)


def PR(*args, **kwargs):
    from thermo import PR as equation
    return equation(*args, **kwargs)
