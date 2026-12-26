"""Uniform inlet lookup in SU2 8.6 CSpeciesSolver::SetUniformInlet."""
from core.su2model import Diagnostic

INLETS, WALLS = 'MARKER_INLET_SPECIES', 'MARKER_WALL_SPECIES'
RIEMANN_INLETS = {'TOTAL_CONDITIONS_PT', 'STATIC_SUPERSONIC_INFLOW_PT',
                  'STATIC_SUPERSONIC_INFLOW_PD', 'DENSITY_VELOCITY'}


def uniform_inlets(case, scope='master'):
    """Use boundary order for the editor, preserving duplicates for validation."""
    for key in ('MARKER_INLET', 'MARKER_SUPERSONIC_INLET', 'MARKER_RIEMANN'):
        records = case.get(key, scope).value
        for record in records if isinstance(records, (tuple, list)) else ():
            if key == 'MARKER_RIEMANN' and getattr(record, 'kind', None) not in RIEMANN_INLETS:
                continue
            if getattr(record, 'marker', None):
                yield record.marker


def scalar_count(case, scope):
    """How many values SU2 takes for each boundary (CConfig.cpp 6052-6110). 0: the case does not say it yet."""
    def size(key):
        value = case.get(key, scope).value
        return len(value) if isinstance(value, (tuple, list)) else 0

    if case.get('KIND_SCALAR_MODEL', scope).value == 'FLAMELET' and size('CONTROLLING_VARIABLE_NAMES'):
        return size('CONTROLLING_VARIABLE_NAMES') + size('USER_SCALAR_NAMES')
    # The last species of a mixture is the remainder.
    mixture = {'FLUID_MIXTURE': 'MOLECULAR_WEIGHT', 'FLUID_CANTERA': 'CANTERA_SPECIES_NAMES'}.get(
        case.get('FLUID_MODEL', scope).value)
    return size('SPECIES_INIT') or (max(0, size(mixture) - 1) if mixture else 0)


def count_text(key, marker, needed, given):
    return (f"{'Wall' if key == WALLS else 'Inlet'} {marker} needs {needed} value{'s' if needed != 1 else ''}, "
            f"{given} {'is' if given == 1 else 'are'} given.")


def wrong_counts(case, scope):
    """One finding for each boundary whose number of values does not fit the model. SU2 stops there (CConfig.cpp 6063)."""
    model, needed = case.get('KIND_SCALAR_MODEL', scope).value, scalar_count(case, scope)
    if model not in ('SPECIES_TRANSPORT', 'FLAMELET') or not needed:
        return
    for key, part in ((INLETS, 'values'), (WALLS, 'species')):
        if key == INLETS and model == 'SPECIES_TRANSPORT':
            continue                                # species.input_issues names these
        records = case.get(key, scope).value
        for record in records if isinstance(records, (tuple, list)) else ():
            given = len(getattr(record, part, ()) or ())
            if given != needed:
                yield Diagnostic('error', 'species_input_invalid', count_text(key, record.marker, needed, given),
                                 key=key, scope=scope)


def missing_composition(case, scope):
    def value(key):
        return case.get(key, scope).value

    wrong = next(wrong_counts(case, scope), None)
    if wrong:
        return wrong
    if (value('KIND_SCALAR_MODEL') != 'SPECIES_TRANSPORT'
            or value('SPECIFIED_INLET_PROFILE')
            or value('SOLVER') not in ('EULER', 'NAVIER_STOKES', 'RANS',
                                       'INC_EULER', 'INC_NAVIER_STOKES', 'INC_RANS')):
        return None
    initial = value('SPECIES_INIT')
    if not isinstance(initial, (tuple, list)) or not initial:
        return None

    records = value('MARKER_INLET_SPECIES')
    supplied = {getattr(r, 'marker', None) for r in records} if isinstance(records, (tuple,list)) else set()
    missing = sorted(set(uniform_inlets(case, scope)) - supplied)
    if missing:
        count = len(initial)
        noun = 'mass fraction' if count == 1 else 'mass fractions'
        return Diagnostic('error', 'missing_inlet_species',
                          f"Add {count} {noun} in SPECIES_INIT order for each missing inlet "
                          f"({', '.join(missing)}). The solver can stop during uniform inlet setup "
                          "without a matching MARKER_INLET_SPECIES entry.",
                          key='MARKER_INLET_SPECIES', scope=scope)
    return None
