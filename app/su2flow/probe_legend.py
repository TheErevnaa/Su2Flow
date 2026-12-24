"""Classic History probe labels and readable DG color scales."""

from functools import wraps
import re

# Match the complete column made from desktop_probes.save_trace and the classic
# History reader. The trailing field must agree with the generated directory.
_PROBE = re.compile(
    r"postProcessing[/\\]SU2_(?:(zone[0-9]+)_)?([A-Za-z0-9_]+)" r"_p([0-9]+)_[a-z0-9_]{8}[/\\]\2"
)


def label(column):
    match = _PROBE.fullmatch(column) if isinstance(column, str) else None
    if not match:
        return column
    zone, field, point = match.groups()
    dg = re.fullmatch(r"DG_element_(.+)_e([0-9]+)", field)
    parts = [dg[1] if dg else field, f"point {point}"]
    if dg:
        parts.append(f"element {dg[2]}")
    if zone:
        parts.append(zone)
    return ", ".join(parts)


def figure_frame(frame):
    """Give repeat recordings distinct labels without changing the underlying frame."""
    reserved = set(frame.columns)
    changes = {}
    for column in frame.columns:
        base = label(column)
        if base == column:
            continue
        name = base
        n = 1
        while name in reserved:
            n += 1
            name = f"{base} ({n})"
        changes[column] = name
        reserved.add(name)
    if not changes:
        return frame
    return frame.rename(columns=changes)


def dg_format(limits, count):
    """Avoid equal-looking labels for distinct ticks near a large baseline."""
    lo, hi = limits
    if hi <= lo or count < 2:
        return None
    ticks = {lo + (hi - lo) * (i / (count - 1)) for i in range(count)}
    for digits in range(6, 18):
        fmt = f"%.{digits}g"
        if len({fmt % v for v in ticks}) == len(ticks):
            return fmt


def _install_dg():
    import su2_results

    original = su2_results.show_field
    if getattr(original, "_su2_dg_legend", False):
        return

    @wraps(original)
    def show(window, key=None, cell=False):
        result = original(window, key, cell)
        if (
            not cell
            and isinstance(key, str)
            and key.startswith(("DG element ", "DG range ", "DG mean "))
        ):
            actor, legend = window.su2_props[:2]
            # Bias only this coplanar layer. VTK mapper-wide polygon offset
            # settings would also change unrelated views and exported scenes.
            actor.GetShaderProperty().AddVertexShaderReplacement(
                "//VTK::PositionVC::Impl",
                True,
                "//VTK::PositionVC::Impl\ngl_Position.z -= 0.00001 * gl_Position.w;\n",
                False,
            )
            fmt = dg_format(legend.GetLookupTable().GetRange(), legend.GetNumberOfLabels())
            if fmt:
                legend.SetLabelFormat(fmt)
            family, field = key.split(" ", 2)[1:]
            caption = "\n".join([f"DG {family}", *field.split("_")])
            legend.SetTitle(legend.GetTitle().replace(key, caption))
            window.renderingView().refresh()
        return result

    show._su2_dg_legend = True
    su2_results.show_field = show


def install():
    from su2flow_ui.services.results_api import _plot_frames

    _install_dg()

    original = _plot_frames.build_figure
    if getattr(original, "_su2_probe_legend", False):
        return

    @wraps(original)
    def build(data, spec):
        return original(figure_frame(data), spec)

    build._su2_probe_legend = True
    _plot_frames.build_figure = build
