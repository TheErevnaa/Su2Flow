"""Transport-neutral diagnostics for the pinned generator and client commands."""
from dataclasses import asdict, is_dataclass


def diagnostics(exc, params=None):
    params = params or {}
    key = params.get('key')
    scope = params.get('scope')
    context = exc
    code = 'command_error'
    # Batch operations add context with raise ... from ... . Keep the original
    # generator codes, line numbers and scopes even through those wrappers.
    visited = set()
    while context is not None and id(context) not in visited:
        visited.add(id(context))
        key = getattr(context, 'key', None) or key
        scope = getattr(context, 'scope', None) or scope
        issue_code = getattr(context, 'code', None)
        if isinstance(issue_code, str):
            code = issue_code
        issues = getattr(context, 'diagnostics', None)
        if issues:
            result = []
            for issue in issues:
                if is_dataclass(issue):
                    row = asdict(issue)
                elif isinstance(issue, dict):
                    row = dict(issue)
                else:
                    row = dict(message=str(issue), severity='error')
                row.setdefault('code', code)
                row.setdefault('line', None)
                row['key'] = row.get('key') or key
                row['scope'] = row.get('scope') or scope
                result.append(row)
            return result
        context = context.__cause__
    return [dict(severity='error', code=code, message=str(exc) or type(exc).__name__,
                 key=key, scope=scope, line=None)]
