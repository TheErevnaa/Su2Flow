"""Units on the axes of Results > Plots, from the settings of the run that wrote the solution."""


def axis_unit(columns):
    """The unit that every plotted SU2 field shares, else ''. A field without a proven unit gives ''."""
    from su2flow_ui.app import app
    window = getattr(app, 'window', None)
    if window is None:
        return ''
    import su2_results
    from .run_units import unit_of
    if not su2_results.active(window):
        return ''
    found = set()
    for column in columns:
        name = str(column).split(' @ ')[0].removesuffix(' (magnitude)')
        if name.startswith('mag(') and name.endswith(')'):
            name = name[4:-1]
        found.add(unit_of(window, name, su2_results.region(window))[0])
    return found.pop() if len(found) == 1 else ''
