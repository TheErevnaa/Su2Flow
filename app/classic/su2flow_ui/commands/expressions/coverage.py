# -*- coding: utf-8 -*-
"""Which controls of the window belong to the operations of the ``expressions`` family: the
Expressions page, its Expression dialog and the User Functions group."""
_G = 's:su2flow_ui/view/solution/expressions/function_editor.py:FunctionsGroup:widget:'
_D = 'w:auto:FunctionDialog:'
_P = 'w:page:ExpressionsPage:'
_E = 'w:auto:ExpressionDialog:'

# the Expression dialog's value widgets (the exponent boxes and their preset make the `dimensions` value)
_DIALOG_VALUES = [_E + 'name', _E + 'expression', _E + 'fieldName', _E + 'region', _E + 'presetCombo',
                  _E + 'qt_spinbox_lineedit'] + [_E + 'dimExponent_' + s for s in 'MLTΘNIJ']

COVERS = {
    'expressions.functions.list': [_G + 'QListWidget:list', _P + 'functionList'],
    'expressions.function.save': [_G + 'QPushButton:add', _G + 'QPushButton:edit', _D + "<unnamed QPushButton 'OK'>",
                                  _D + 'definition', _D + 'resultType', _D + 'resultDims', _D + 'description',
                                  _P + 'addFunction', _P + 'editFunction'],
    'expressions.function.parse': [_D + 'definition'],
    'expressions.function.remove': [_G + 'QPushButton:delete', _P + 'deleteFunction'],
    # The selection of the list also shows the usage line.
    'expressions.expressions.list': [_P + 'list'],
    'expressions.expression.usage': [_P + 'list'],
    'expressions.expression.check': list(_DIALOG_VALUES),
    'expressions.expression.add': [_P + 'add', _E + "<unnamed QPushButton 'OK'>"],
    'expressions.expression.edit': [_P + 'edit', _E + "<unnamed QPushButton 'OK'>"],
    'expressions.expression.remove': [_P + 'delete'],
}

NOT_COVERED = {
    _E + 'generatedOutputPreview_toggle': 'opens or closes the preview. It holds no value',
}

FILES = {'solution/expressions/function_editor.py', 'solution/expressions/expressions_page.py'}
