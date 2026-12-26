"""Views named by the side the eye is on, and the view controls of a flat case."""

#: (menu text, object name suffix, look along, up)
VIEWS = (('Front, from +Z', '−Z', (0, 0, -1), (0, 1, 0)), ('Back, from −Z', '+Z', (0, 0, 1), (0, 1, 0)),
         ('Left, from −X', '+X', (1, 0, 0), (0, 1, 0)), ('Right, from +X', '−X', (-1, 0, 0), (0, 1, 0)),
         ('Top, from +Y', '−Y', (0, -1, 0), (0, 0, -1)), ('Bottom, from −Y', '+Y', (0, 1, 0), (0, 0, 1)))

EDGE_ON = 'A 2D model is seen edge on from here.'
SAME = 'A flat model looks the same in both.'
PROJECTION = 'Perspective / parallel view'


def set_flat(view, axis) -> None:
    """``axis``: the direction across a flat case (0, 1, 2), None for a case with volume.

    ``view`` is the view with its buttons."""
    canvas = view.view() if hasattr(view, 'view') else None
    if canvas is not None:
        canvas._su2_flat_axis = axis
    button = getattr(getattr(view, '_ui', None), 'perspective', None)
    if button is not None:
        button.setEnabled(axis is None)
        button.setToolTip(PROJECTION if axis is None else SAME)


def projection_icon(button) -> None:
    """A box in perspective, or a box with parallel edges when that view is on."""
    from su2flow_ui.view.theming.icons import themedIcon
    button.setIcon(themedIcon('graphicsIcons/view-parallel' if button.isChecked()
                              else 'graphicsIcons/view-perspective'))


def refresh(menu, canvas) -> None:
    """Grey the directions that show a flat case edge on."""
    axis = getattr(canvas.view() if canvas is not None and hasattr(canvas, 'view') else None,
                   '_su2_flat_axis', None)
    menu.setToolTipsVisible(True)
    directions = {f'shell.view.{name}': look for _text, name, look, _up in VIEWS}
    for action in menu.actions():
        look = directions.get(action.objectName())
        if look is not None:
            edge = axis is not None and not look[axis]
            action.setEnabled(not edge)
            action.setToolTip(EDGE_ON if edge else action.text())
