"""Retain the reviewed NASA-9 range alongside its actual SU2 polynomial."""
from codecs import BOM_UTF8
from hashlib import sha256
from math import isfinite
import json

from core.su2model.document import CfgDocument


PREFIX = b'% SU2Flow NASA9 v1 '
STALE = ('Saved NASA-9 review is stale or invalid. Kept the current values. '
         'Review the gas and temperature range in Materials before relying on them.')


def check_polynomial(case, scope, key, review, errors, notes):
    """Check prescribed SI temperatures before SU2 divides by the reference scale."""
    from .operating import energy
    from .inlet_driver import read

    if case.get('SYSTEM_MEASUREMENTS', scope).value != 'SI':
        errors.append(f'{key} was imported in SI units. Restore SI for incompressible flow.')
        return
    if not energy(case, scope)[0]:
        return
    # CIncNSSolver.cpp:495 and CIncEulerSolver.cpp:2713,2776. A film
    # temperature or a heat flux does not prescribe a wall temperature.
    custom = set(case.get('MARKER_PYTHON_CUSTOM', scope).value or ())
    overridden = set()
    try:
        for rule in read(case.document(scope).to_text()):
            if isinstance(rule, dict) and 'first' in rule and isinstance(rule.get('marker'), str):
                overridden.add(rule['marker'])
    except (ValueError, RecursionError):
        # The inlet validator reports malformed formula metadata.
        pass
    lo, hi = review['minimum'], review['maximum']
    for setting in ('MARKER_ISOTHERMAL', 'MARKER_INLET'):
        if setting == 'MARKER_INLET' and case.get('SPECIFIED_INLET_PROFILE', scope).value:
            continue
        for row in case.get(setting, scope).value or ():
            if row.marker in custom or (setting == 'MARKER_INLET' and row.marker in overridden):
                continue
            t = float(row.values[0])
            if not lo <= t <= hi:
                notes.append(f'{setting} {row.marker} specifies {t:g} K. The solver may extrapolate '
                             f"{key} beyond the reviewed {review['material']} range "
                             f'of {lo:g}–{hi:g} K. Review Materials.')


def _encode(values):
    return json.dumps(values, separators=(',', ':'), ensure_ascii=True, allow_nan=False).encode('ascii')


def _digest(case, scope, settings):
    # An edit detector only. No trust or permission is conferred by a comment.
    numeric = [[float(x) for x in case.get(key, scope).value]
               for key in ('CP_POLYCOEFFS', 'MOLECULAR_WEIGHT')]
    return sha256(_encode([settings, numeric])).hexdigest()


def remember(case, scope, fit, tolerance):
    settings = [fit['id'], *fit['interval'], float(tolerance)]
    write_review(case, scope, PREFIX, [*settings, _digest(case, scope, settings)])


def write_review(case, scope, prefix, values):
    """Replace only this property's versioned comment in the edited scope."""
    section = case._scope(scope)
    doc = section.document
    header = prefix + _encode(values) + doc.newline.encode()
    data = doc.to_bytes()
    bom = BOM_UTF8 if doc.has_bom else b''
    body = b''.join(line for line in data[len(bom):].splitlines(keepends=True)
                    if not line.startswith(prefix))
    updated = CfgDocument.from_bytes(bom + header + body, scope=scope)
    updated.path = doc.path
    # Use the generator's existing imported-document editing mode to keep
    # this comment and the user's comments on subsequent field edits.
    section.document = updated
    section.generated = False


def write_values(session, scope, fields, prefix=None, remember=None):
    """Write imported values and their review as one edit.

    A review of another import goes when this one replaces all its settings or changes one of its values.
    """
    from .user_materials_case import drop_replaced
    before = session.case

    def finish(draft):
        drop_replaced(before, draft, scope, {f['key'] for f in fields}, prefix)
        if remember:
            remember(draft)
    session.apply_checked_fields(fields, finish)


def review_lines(document, prefix):
    """Keep the first review visible while the generator flags the BOM separately."""
    data = document.to_bytes().removeprefix(BOM_UTF8)
    return [line[len(prefix):] for line in data.splitlines() if line.startswith(prefix)]


def saved(case, scope):
    """Return verified settings or a review note without interpreting paths."""
    from .materials import properties
    source = case.get('CP_POLYCOEFFS', scope).inherited_from or scope
    lines = review_lines(case.document(source), PREFIX)
    if not lines:
        return None, ''
    try:
        if len(lines) != 1 or len(lines[0]) > 512:
            return None, STALE
        data = json.loads(lines[0].decode('ascii'))
        if not isinstance(data, list) or len(data) != 5:
            return None, STALE
        species, lo, hi, tolerance, checksum = data
        if (not isinstance(species, str) or
                not case.get('CP_POLYCOEFFS', scope).is_set or
                not case.get('MOLECULAR_WEIGHT', scope).is_set or
                not all(type(x) in (int, float) and isfinite(x) for x in (lo, hi, tolerance)) or
                not (0 < lo < hi and 0 <= tolerance < 1) or
                _digest(case, scope, data[:4]) != checksum):
            return None, STALE
        props = properties(species)
        covered = lo
        for a, b in sorted(props['intervals']):
            if a <= covered:
                covered = max(covered, b)
        if covered < hi or tuple(map(float, case.get('MOLECULAR_WEIGHT', scope).value)) != (props['weight'],):
            return None, STALE
        return dict(material=species, minimum=lo, maximum=hi, tolerance=tolerance,
                    intervals=props['intervals']), ''
    except (ValueError, TypeError, OverflowError, KeyError, OSError, RecursionError):
        return None, STALE

