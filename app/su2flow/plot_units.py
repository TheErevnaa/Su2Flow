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
        found.add(unit_of(window, field_of(column), su2_results.region(window))[0])
    return found.pop() if len(found) == 1 else ''


def field_of(column):
    name = str(column).split(' @ ')[0].removesuffix(' (magnitude)')
    return name[4:-1] if name.startswith('mag(') and name.endswith(')') else name


def shown_frame(frame, kind, region=''):
    """A frame of field values of a scaled run as it is shown. Other frames and columns come back unchanged.

    Never for a history: its columns only happen to have the name of a field."""
    if frame is None or kind not in ('line', 'curve', 'wall', 'hist', 'scatter'):
        return frame
    from su2flow_ui.app import app
    from su2flow_ui.base.plot import plot_builder
    window = getattr(app, 'window', None)
    if window is None:
        return frame
    import su2_results
    from .scaled_results import is_scaled, shown
    region = region or su2_results.region(window)
    if not su2_results.active(window) or not is_scaled(window, region):
        return frame
    out, units, factors = frame.copy(), {}, {}
    out.attrs = dict(frame.attrs)
    if kind != 'hist':              # there the columns are counts and the field is along the axis
        for column in frame.columns:
            found = shown(window, field_of(column), region)
            units[column] = found.unit
            if found.factor != 1.0:
                out[column] = frame[column] * found.factor
                factors[column] = found.factor
    if kind in ('hist', 'scatter'):
        found = shown(window, field_of(frame.index.name), region)
        if found.unit:
            out.index = (out.index * found.factor).rename(f'{frame.index.name} [{found.unit}]')
    out.attrs[plot_builder.SHOWN_UNITS_ATTR] = units
    out.attrs[plot_builder.SHOWN_FACTORS_ATTR] = factors
    return out
