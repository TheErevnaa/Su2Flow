"""VF3 (V-010): claims withdrawn from the results_graphics family.

``skip:...volume_panel:VolumeDialog`` is the inventory row of the dialog
class, not a control: the Volume dialog's real controls (on, shade, preset,
field, opacity, resolution) stay claimed; the row is no longer claimed and is
named in NOT_COVERED with that reason.
"""

_ROW = 'skip:su2flow_ui.view.results.graphics.volume_panel:VolumeDialog'
WITHDRAWN_ANY_ROUTE = [_ROW]
WITHOUT_ROUTE: dict = {
    _ROW: 'not a control: the inventory row of the dialog class itself, holds no value; its on, shade, '
          'preset, field, opacity and resolution controls stay claimed',
}


def apply(covers: dict, not_covered: dict) -> None:
    for route in list(covers):
        covers[route] = [i for i in covers[route] if i not in WITHDRAWN_ANY_ROUTE]
    not_covered.update(WITHOUT_ROUTE)
