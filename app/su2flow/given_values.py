"""How the user gave a value, kept beside the numbers that SU2 reads.

SU2 stores a velocity as components and turbulence as intensity and ratio. The form may ask for a direction in degrees
or a hydraulic diameter. One comment line of the case keeps that input, so the form shows it again after save and open.
The numbers of SU2 stay the truth: a line whose ``result`` no longer agrees with the case is ignored, never applied.
"""
import json

PREFIX = '% SU2Flow.given.v1 '
FIELDS = {'marker', 'topic', 'inputs', 'result'}


def lines(case, scope):
    """[(text of the line, row)] of all sound lines."""
    found = []
    for line in case.document(scope).to_text().splitlines():
        if not line.startswith(PREFIX):
            continue
        try:
            row = json.loads(line[len(PREFIX):])
        except ValueError:
            continue
        if isinstance(row, dict) and set(row) == FIELDS and isinstance(row['inputs'], dict) and isinstance(row['result'], list):
            found.append((line, row))
    return found


def same(one, two):
    """Whether two lists hold the same numbers or words. '1e5' and '100000' are one number."""
    if len(one) != len(two):
        return False
    for a, b in zip(one, two):
        try:
            if float(a) != float(b):
                return False
        except (TypeError, ValueError):
            if str(a) != str(b):
                return False
    return True


def read(case, scope, marker, topic, result):
    """The inputs of a topic, or None. ``result`` are the numbers that the case holds now, in the order of keep()."""
    for _, row in lines(case, scope):
        if row['marker'] == marker and row['topic'] == topic:
            return row['inputs'] if same(row['result'], [str(getattr(v, 'text', v)) for v in result]) else None
    return None


def _write(case, scope, drop, add=()):
    from core.su2model.document import _Block, _PLine
    doc = case.document(scope)
    drop = set(drop)
    if not drop and not add:
        return
    for block in doc._blocks:
        block.plines = [p for p in block.plines if p.text().rstrip('\r\n') not in drop]
    doc._blocks = [_Block([_PLine(text, doc.newline, dirty=True)]) for text in add]+[b for b in doc._blocks if b.plines]
    doc._modified = True
    doc._restructure()
    # A new case is written afresh at each edit, without comments. This mode of opened files keeps them.
    case._scope(scope).generated = False


def keep(case, scope, marker, topic, inputs, result):
    """Remember the inputs of a topic inside a transaction. ``inputs`` None forgets them. ``marker`` '' is the whole zone."""
    old = [(line, row) for line, row in lines(case, scope) if row['marker'] == marker and row['topic'] == topic]
    new = []
    if inputs is not None:
        row = dict(marker=marker, topic=topic, inputs=inputs, result=[str(getattr(v, 'text', v)) for v in result])
        new = [PREFIX+json.dumps(row, ensure_ascii=True, separators=(',', ':'))]
    if [line for line, _ in old] != new:
        _write(case, scope, [line for line, _ in old], new)


def follow(before, after):
    """A boundary with another condition now has other values, so nothing is known of how they were given."""
    for scope in after.scopes():
        rows = lines(after, scope)
        if not rows:
            continue
        old, now = ({o.id: o.fields()['kind'] for o in case.objects('Boundary', scope)} if scope in case.scopes() else {}
                    for case in (before, after))
        gone = [line for line, row in rows if row['marker'] and old.get(row['marker']) != now.get(row['marker'])]
        _write(after, scope, gone)


def forget(case, scope, marker, topics=None):
    """Drop what is known of a marker, all of it or only some topics."""
    _write(case, scope, [line for line, row in lines(case, scope)
                         if row['marker'] == marker and (topics is None or row['topic'] in topics)])
