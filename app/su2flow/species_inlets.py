"""Uniform inlet lookup in SU2 8.6 CSpeciesSolver::SetUniformInlet."""
from core.su2model import Diagnostic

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


def missing_composition(case, scope):
    def value(key):
        return case.get(key, scope).value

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
                          f"({', '.join(missing)}). SU2 8.6.0 can stop during uniform inlet setup "
                          "without a matching MARKER_INLET_SPECIES entry.",
                          key='MARKER_INLET_SPECIES', scope=scope)
    return None
