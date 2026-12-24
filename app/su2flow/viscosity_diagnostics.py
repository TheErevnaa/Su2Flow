"""Identify the affected config without duplicating the generator's fluid rules."""

from dataclasses import replace


# The generator compares design variables with FFD_DEFINITION and FFD_DEGREE even when SU2 takes the boxes
# from the mesh. value_ranges and the run review use the boxes of the run instead.
REPLACED = ('dv_ffd_index', 'dv_ffd_tag_unknown')


def scoped_diagnostics(case):
    """Keep the generator's order and inheritance handling for every scope."""
    result = []
    for scope in ('master', *case.zone_scopes()):
        for issue in case.validate(scope):
            if issue.code in REPLACED:
                continue
            if issue.code == 'inc_sutherland_fluid' and issue.scope == 'cross_key':
                issue = replace(issue, scope=scope)
            result.append(issue)
    return result
