"""Preserve the original chart margins for single-precision SU2 data."""

from functools import wraps

import numpy as np


def install(chart):
    widget = chart.WheelPlotWidget
    if getattr(widget, '_su2_range', False):
        return
    # NumPy 2 can round away a Python float margin when adding it to float32.
    # Promote the margin alone so the plotted arrays and exports stay intact.
    chart.SIDE_MARGIN = np.float64(chart.SIDE_MARGIN)
    original = widget.__init__

    @wraps(original)
    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        # PlotWidget installs setRange on the instance. Constant series can
        # bypass SIDE_MARGIN and pass float32 endpoints to ViewBox.
        set_range = self.setRange

        @wraps(set_range)
        def ranges(*args, **kwargs):
            for key in ('xRange', 'yRange'):
                if kwargs.get(key) is not None:
                    kwargs[key] = [float(v) for v in kwargs[key]]
            return set_range(*args, **kwargs)

        self.setRange = ranges

    widget.__init__ = init
    widget._su2_range = True
