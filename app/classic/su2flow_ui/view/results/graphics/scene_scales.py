"""The field and the colour scale of every graphic a saved scene shows.

``look['colormap']`` holds the scale of the graphic the view was opened with, as versions up to 1.0.1 wrote it.
``look['colormaps']`` holds one entry for each shown graphic, with its field."""
from __future__ import annotations

import logging

from su2flow_ui.view.results.graphics import results_notice

logger = logging.getLogger(__name__)

KEY = 'colormaps'
OLD_SCENE = ('This scene was saved by an earlier version. It holds the colour scale of one graphic only and no field. '
             'The other graphics keep their present colours. Save the scene again to keep them all.')


def shownGraphics(view) -> list:
    """The graphic of the view and those shown with it."""
    first = getattr(view, '_graphic', None)
    others = getattr(view, '_overlayGraphics', None)
    return ([first] if first is not None else []) + list(others.values() if isinstance(others, dict) else [])


def fieldState(graphic) -> dict:
    field = getattr(graphic, 'field', None)
    category = getattr(getattr(field, 'category', None), 'value', None)
    if category is None:
        return {}
    return {'field': {'category': category, 'code': str(field.codeName), 'component': int(graphic.fieldComponent),
                      'title': graphic.fieldDisplayName, 'nodes': bool(graphic.useNodeValues),
                      'visibleOnly': bool(graphic.relevantScaffoldsOnly)}}


def capture(view) -> list:
    from su2flow_ui.view.results.graphics.scene_tools import captureColormap
    return [dict(captureColormap(graphic), **fieldState(graphic)) for graphic in shownGraphics(view)]


def _savedField(saved):
    """The field of a saved entry. ValueError when this result does not offer it."""
    from su2flow_ui.base.field import getFieldInstance
    from su2flow_ui.base.graphic.graphic_fields import graphicFields
    try:
        field = getFieldInstance(saved['category'], saved['code'])
    except Exception as exc:  # noqa: BLE001 - whatever the text holds, it names no field
        raise ValueError(str(saved.get('title') or saved.get('code'))) from exc
    if field not in graphicFields():
        raise ValueError(str(saved.get('title') or field.text))
    return field


def _putField(graphic, saved) -> bool:
    """The saved field on the graphic. True when the graphic showed another one."""
    from su2flow_ui.base.constants import VectorComponent
    field, component = _savedField(saved), VectorComponent(int(saved['component']))
    before = (graphic.field, graphic.fieldComponent, graphic.useNodeValues, graphic.relevantScaffoldsOnly)
    graphic.field, graphic.fieldComponent = field, component
    graphic.useNodeValues, graphic.relevantScaffoldsOnly = bool(saved['nodes']), bool(saved['visibleOnly'])
    graphic.fieldDisplayName = saved.get('title') or graphic.getDefaultFieldDisplayName()
    return before != (graphic.field, graphic.fieldComponent, graphic.useNodeValues, graphic.relevantScaffoldsOnly)


def apply(view, look) -> bool:
    """Every shown graphic gets its saved field and colour scale back. What cannot come back is told."""
    from su2flow_ui.view.results.graphics import scene_tools as st
    entries = look.get(KEY)
    if not isinstance(entries, list):
        done = st.applyColormapState(view, look.get('colormap'))
        if done and len(shownGraphics(view)) > 1:
            results_notice.tell(OLD_SCENE)
        return done
    shown, redraw, done = {str(g.uuid): g for g in shownGraphics(view)}, [], False
    for data in entries:
        graphic = shown.get(data.get('graphic')) if isinstance(data, dict) else None
        if graphic is None:
            continue
        try:
            changed = _putField(graphic, data['field']) if data.get('field') else False
        except (ValueError, TypeError, KeyError) as exc:
            results_notice.tell(f'{graphic.name}: the field of the scene, {exc}, is not in this result. '
                                'The graphic keeps its present field and colours.')
            continue
        st.putColormap(graphic, data)
        if changed:
            redraw.append(graphic)
        _range(graphic)
        if hasattr(view, '_updateLookupTable'):
            view._updateLookupTable(graphic)
        if graphic is not view._graphic:
            st._persist(graphic)            # the first graphic is stored once the whole look is on it
        done = True
    if redraw:
        _redraw(view, redraw)
    return done


def _range(graphic) -> None:
    if hasattr(graphic, 'getValueRange'):
        graphic.rangeMin, graphic.rangeMax = graphic.getValueRange(graphic.useNodeValues, graphic.relevantScaffoldsOnly)


def _redraw(view, graphics) -> None:
    """Draw graphics with another field. An image export waits for ``_partTasks``."""
    from su2flow_ui.core_utils import tasks
    from su2flow_ui.view.results.graphics.scene_tools import captureMembers
    hidden = set(view.__dict__.get('_sceneHidden', ()))
    members = captureMembers(view, [g.uuid for g in graphics])

    async def draw():
        for graphic, member in zip(graphics, members):
            await graphic.updatePolyMesh()          # a derived field is made when the mesh is read
            _range(graphic)
            await graphic.instanceUpdated.emit(graphic.uuid)
            if any(graphic is g for g in shownGraphics(view)):      # another scene may be open by now
                view._updateLookupTable(graphic)
                view.applyGraphicDisplayProperties(
                    graphic.uuid, visible=member.visible and graphic.uuid not in hidden, opacity=member.opacity)
    work = draw()
    try:
        task = tasks.spawn(work, owner=view, name='draw the fields of a scene')
    except RuntimeError:            # no event loop: the next draw shows the field
        work.close()
        logger.debug('no event loop to draw the fields of a scene', exc_info=True)
        return
    view._partTasks = [t for t in view.__dict__.get('_partTasks', ()) if not t.done()] + [task]
