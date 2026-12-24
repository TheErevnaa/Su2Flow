"""Operations, argument contracts and result schemas for solution_properties."""

PREFIX = 'materials.solution.'
READ_ONLY = tuple(PREFIX+name for name in ('list', 'preview', 'review'))
_TEXT, _NUMBER = {'type': 'string'}, {'type': 'number'}
_FRACTION = {'type': ['number', 'null'], 'description': 'Listed fraction, relative humidity from 0 to 1, or null.'}


def _object(**properties):
    return dict(type='object', properties=properties)


def _list(item):
    return dict(type='array', items=item)


_PREVIEW = _object(material=_TEXT, composition=_FRACTION, basis={'type': ['string', 'null']}, pressure={'type': 'integer'},
                   model=_TEXT, interval=_list(_NUMBER), temperature=_NUMBER, source=_TEXT,
                   fields=_list(_object(key=_TEXT, value={'type': ['number', 'array']}, unit=_TEXT)),
                   errors=dict(type='object', additionalProperties=_object(error=_NUMBER, worst=_NUMBER)),
                   max_error=_NUMBER, curve=dict(type='object', additionalProperties=_list(_list(_NUMBER))), notes=_list(_TEXT))
RESULTS = {
    PREFIX+'list': _list(_object(material=_TEXT, name=_TEXT, category=_TEXT, basis={'type': ['string', 'null']}, source=_TEXT,
                                 entries=_list(_object(composition=_FRACTION, pressure={'type': 'integer'},
                                                       interval=_list(_NUMBER))))),
    PREFIX+'preview': _PREVIEW, PREFIX+'apply': _PREVIEW,
    PREFIX+'review': _object(reviews=_list({'type': 'object'}), note=_TEXT, models=_list(_TEXT)),
}


def operations(session):
    from . import solution_properties as solution

    def preview(material, pressure, model, minimum, maximum, temperature, composition=None):
        return solution.preview(material, composition, pressure, model, minimum, maximum, temperature)

    def apply(material, pressure, model, minimum, maximum, tolerance, composition=None, scope='master', confirm=False):
        return solution.apply(session, material, composition, pressure, model, minimum, maximum, tolerance, scope, confirm)

    def review(scope='master'):
        reviews, note = solution.saved(session.case, scope)
        return dict(reviews=reviews, note=note, models=solution.available(session, scope))

    return {PREFIX+'list': solution.catalogue, PREFIX+'preview': preview,
            PREFIX+'apply': apply, PREFIX+'review': review}


def describe(op, params):
    from .solution_properties import FIELDS
    result = {}

    def add(name, kind, description, *, nullable=False, **extra):
        if name in params:
            result[name] = dict(type=kind, nullable=nullable, description=description, **extra)

    positive = {'exclusiveMinimum': 0}
    add('query', 'string', 'Case-insensitive library search.')
    add('scope', 'string', 'Existing configuration scope, such as master.')
    add('material', 'string', f'Material ID from {PREFIX}list.')
    add('composition', 'number', 'A fraction listed for the solution, on its stated mass or volume basis. For HumidAir, relative '
        'humidity at the reference temperature. Null for a fluid of fixed composition.', nullable=True,
        schema={'minimum': 0, 'maximum': 1})
    add('pressure', 'integer', 'Exact library pressure in Pa.', schema=positive)
    add('model', 'string', 'SU2 model that receives the values.', choices=list(FIELDS), nullable=op == PREFIX+'list')
    for key, end in (('minimum', 'Lower'), ('maximum', 'Upper')):
        add(key, 'number', f'{end} temperature in K. Stay within the source data.', schema=positive)
    add('temperature', 'number', 'Temperature in K at which the values match the library.', schema=positive)
    add('tolerance', 'number', 'Maximum relative error as a fraction.', schema={'minimum': 0, 'exclusiveMaximum': 1})
    add('confirm', 'boolean', 'Set true after reviewing the transfer to apply it.')
    return result
