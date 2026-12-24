# -*- coding: utf-8 -*-
"""Which operation each real control of the console reaches
(planning/app_api/control_coverage.json ids). Work package S6-8,
su2flow_ui/view/dock_widgets/console_dock.py.

``ConsoleView:widget:QToolButton:b`` is the one id of the three header
toggles (Fold, Follow, Wrap; ``ConsoleView._toggleButton``).
"""
from __future__ import annotations

_C = 's:su2flow_ui/view/dock_widgets/console_dock.py:ConsoleView:'
TOGGLE = _C + 'widget:QToolButton:b'
TEXT = _C + 'widget:QPlainTextEdit:_textView'

COVERS = {
    'console.state': [TEXT],
    'console.text': [TEXT],
    'console.filter.set': [_C + 'widget:QComboBox:_filterCombo'],
    'console.search.set': [_C + 'widget:QLineEdit:_searchEdit'],
    'console.find': [_C + 'widget:QToolButton:_nextButton', _C + 'widget:QToolButton:_prevButton',
                     _C + 'widget:QLineEdit:_searchEdit'],
    'console.fold.set': [TOGGLE],
    'console.follow.set': [TOGGLE],
    'console.wrap.set': [TOGGLE, _C + 'widget:QCheckBox:_lineWrap'],
    'console.jump_to_problem': [_C + 'widget:QToolButton:_warnLabel'],
    'console.load_full_log': [_C + 'action:Load full log', _C + 'widget:QToolButton:_loadFullButton'],
}

#: real controls of console_dock.py without a route (none)
NOT_COVERED: dict = {}

FILES = ('su2flow_ui/view/dock_widgets/console_dock.py',)
