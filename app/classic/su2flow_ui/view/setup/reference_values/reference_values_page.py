# -*- coding: utf-8 -*-
"""Reference Values: reference geometry and flow state.

The SU2 rows are listed in su2flow/native_pages.py and built by su2flow/desktop_native.py.
"""
from su2flow.task_page import TaskPage


class ReferenceValuesPage(TaskPage):
    TITLE = 'Reference Values'

    def build(self, layout):
        from su2flow.desktop_scaled import box
        layout.addWidget(box(self))
        super().build(layout)
