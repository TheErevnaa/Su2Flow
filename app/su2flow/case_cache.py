"""Keep the last answer about a case until its text changes. The run check takes a second for a large case, and the Run
page, its list of input files and the tooltip of the start button all ask for it."""
_last = {}


def of(session, name, make):
    """make(), or its last value when the configuration has the same text. Callers must not change the value."""
    case = session.case
    text = tuple((scope, case.to_bytes(scope)) for scope in case.scopes())
    held = _last.get(name)
    if held is None or held[0] != text:
        held = _last[name] = (text, make())
    return held[1]
