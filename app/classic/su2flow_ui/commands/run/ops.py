# -*- coding: utf-8 -*-
"""Operations of the family ``run`` that need no SU2 job: the batch parameters and batch mode.

The runs themselves are declared in ``commands/declared`` and made in ``su2flow``."""
from __future__ import annotations

from ..errors import Conflict, FieldError, NotFound, PreconditionFailed, ValidationFailed
from ..operations import Operation, Param
from . import rules

FAMILY = 'run'

_RESULT = 'object'
_PARAMETERS = {'type': 'object', 'properties': {'parameters': {
    'type': 'object', 'description': 'name -> value and the number of settings using it',
    'additionalProperties': {'type': 'object', 'properties': {
        'value': {'type': 'string'}, 'usages': {'type': 'integer'}}}}}}


def batch_mode_check() -> dict:
    allowed, text = rules.batch_mode_permission()
    return {'allowed': allowed, 'message': text.format(rules.app_name()) if text else ''}


def user_parameters_get() -> dict:
    return {'parameters': {name: {'value': str(d['value']), 'usages': int(d['usages'])}
                           for name, d in rules.user_parameters().items()}}



def user_parameters_set(values=None, remove=None) -> dict:
    """OK of the batch parameters dialog: the rules and the refusals of
    ``user_parameters_dialog.py`` (S4-6), from plain values."""
    from . import user_parameters as up
    values = {str(k): _user_parameter_value(k, v) for k, v in (values or {}).items()}
    remove = [str(n) for n in (remove or [])]
    stored = rules.user_parameters()
    for name in remove:
        if name not in stored:
            raise NotFound(f'no batch parameter {name!r}', name=name, reason='unknown_parameter')
        if int(stored[name]['usages']) > 0:
            raise PreconditionFailed(f'{name} is used by {stored[name]["usages"]} setting(s); the dialog offers '
                                     f'no remove button for it', reason='referenced', name=name,
                                     users=int(stored[name]['usages']))
    # FF-0358: a name that is not upper case is refused by up.check (reason invalid_name, with its line)
    parameters, refusal = up.check(up.rows_for(stored, values, remove))
    if refusal is not None:
        msg = up.refusal_text(refusal)
        if refusal['code'] == 'duplicate':
            # API_CONVENTIONS 4.2: a taken name is the operation code conflict
            raise Conflict(msg, field=f'values.{refusal["name"]}', reason='duplicate_name', name=refusal['name'])
        raise ValidationFailed(msg, errors=[FieldError(f'values.{refusal["name"]}',
                                                       _USER_PARAMETER_CODES[refusal['code']], msg,
                                                       reason=refusal['code'], line=refusal['line'])])
    error = up.apply(parameters, stored)
    if error:
        raise ValidationFailed(error, errors=[FieldError('values', 'schema_refused', error, reason='store_refused')])
    return user_parameters_get()


# the dialog's refusal codes -> the field-code vocabulary (the dialog's own code stays in ``reason``)
_USER_PARAMETER_CODES = {'empty_name': 'empty', 'not_a_float': 'not_a_number', 'invalid_name': 'schema_refused'}


def _user_parameter_value(name, value) -> str:
    """One value of run.user_parameters.set: a JSON number or text (the
    dialog's own check then refuses text that is not a finite number).
    A JSON number is stored as its shortest text."""
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValidationFailed(errors=[FieldError(f'values.{name}', 'wrong_type',
                                                  f'{name}: a number or the text of a number')])
    return str(value)


def batch_export(dest: str) -> dict:
    names = list(rules.user_parameters().keys())
    if not names:
        raise PreconditionFailed(rules.NO_BATCH_PARAMETER, reason='no_batch_parameters')
    df = rules.stored_batch_cases()
    rules.write_batch_table(df, names, dest)
    return {'dest': dest, 'cases': int(len(df.index)), 'format': 'xlsx' if dest.endswith('xlsx') else 'csv'}


def operations() -> list:
    return [
        Operation('run.batch_mode.check', FAMILY, batch_mode_check, (), errors=('validation_failed',), result=_RESULT, needs_case=False,
                  description='whether batch mode may be entered'),
        Operation('run.user_parameters.get', FAMILY, user_parameters_get, (), errors=('no_case', 'validation_failed'), result=_RESULT,
                  description='the batch (user) parameters: name -> value and the number of fields using it'),
        Operation('run.user_parameters.set', FAMILY, user_parameters_set, (
            Param('values', 'object', required=False, default=None, nullable=True,
                  description='name -> value (text of a float): a stored name gets the value, a new name is '
                  'added (after the stored ones, in this order)'),
            Param('remove', 'array', required=False, default=None, nullable=True,
                  description='stored names to remove (not one a setting uses); given in values too, the name '
                  'is added again with that value')),
                  result=_RESULT, result_schema=_PARAMETERS, errors=('validation_failed', 'not_found', 'precondition_failed', 'no_case', 'conflict'),
                  writes=True, transaction='layer',
                  description='OK of the batch parameters dialog: check the rows as the dialog does, set the '
                  'run-time parameters, then write the store',
                  source='view.solution.run.user_parameters_dialog.UserParametersDialog._accept'),
        Operation('run.batch.export', FAMILY, batch_export,
                  (Param('dest', 'string', kind='path_out',
                         description='the file to write; .xlsx writes Excel, any other name CSV'),),
                  result=_RESULT, errors=('precondition_failed', 'no_case', 'validation_failed'), paths_declared=True,
                  writes=True, description='export the batch table (Case Name and one column per parameter)'),
    ]
