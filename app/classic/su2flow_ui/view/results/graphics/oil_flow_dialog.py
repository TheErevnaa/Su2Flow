#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Oil-flow (surface-restricted) pathlines dialog.

The lines follow the SU2 skin friction vector on one viscous wall marker at the
graphic's time. ``su2flow.results_ops_oil`` traces them (:func:`buildOilFlow`).
Persisted in renderOptions ('oilflow.*').

* ``refreshOilFlow(graphic, sceneManager) -> bool`` re-traces at the
  graphic's CURRENT time when oil-flow lines are on screen (call it after a
  time change or a results invalidation); False when none are shown.
* ``hasOilFlow(sceneManager)`` / ``clearOilFlow(sceneManager)``.
"""
import logging

import qasync
from PySide6.QtWidgets import (QComboBox, QDialog, QDialogButtonBox, QFormLayout,
                               QLabel, QSpinBox, QVBoxLayout)

from widgets.progress_dialog import ProgressDialog

from su2flow_ui.base.graphic import props_xml as P
from su2flow_ui.coredb.boundary_db import BoundaryDB

logger = logging.getLogger(__name__)

OILFLOW_KEY = 'oilflow'
class OilFlowError(RuntimeError):
    """The oil-flow input could not be produced; the message says why."""


class OilFlowDialog(QDialog):
    def __init__(self, parent, graphic, sceneManager):
        super().__init__(parent)
        self.setWindowTitle(self.tr('Oil-flow (wall) pathlines'))
        self._graphic = graphic
        self._scene = sceneManager
        props = graphic.renderOptions

        layout = QVBoxLayout(self)
        layout.addWidget(QLabel(self.tr(
            'Traces wall-limited streamlines along the SU2 skin friction\n'
            'vector (Skin_Friction_Coefficient) at the time of the graphic.')))
        form = QFormLayout()
        self._patch = QComboBox()
        self._patch.setObjectName('patch')
        # Only the viscous walls of the configuration. Any other case is refused on Apply with the reason.
        from su2flow_ui.commands.results_graphics.custom import oil_flow_wall_items
        for item in oil_flow_wall_items():
            self._patch.addItem(item.label, item.data)
        current = P.getStr(props, 'oilflow.patch', '')
        for i in range(self._patch.count()):
            if str(self._patch.itemData(i)) == current:
                self._patch.setCurrentIndex(i)
        form.addRow(self.tr('Wall'), self._patch)
        self._seeds = QSpinBox(minimum=10, maximum=10000)
        self._seeds.setObjectName('seeds')
        self._seeds.setValue(P.getInt(props, 'oilflow.seeds', 200))
        form.addRow(self.tr('Seed points'), self._seeds)
        self._maxSteps = QSpinBox(minimum=100, maximum=100000)
        self._maxSteps.setObjectName('maxSteps')
        self._maxSteps.setValue(P.getInt(props, 'oilflow.maxSteps', 2000))
        form.addRow(self.tr('Max steps'), self._maxSteps)
        layout.addLayout(form)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Apply
                                   | QDialogButtonBox.StandardButton.Close)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self._apply)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    # ------------------------------------------------------------------ #
    @qasync.asyncSlot()
    async def _apply(self):
        props = self._graphic.renderOptions
        from su2flow_ui.commands.results_graphics.custom import oil_flow_refusal
        refusal = oil_flow_refusal()
        if refusal:
            progressDialog = ProgressDialog(self, self.tr('Oil-flow'), openDelay=0)
            progressDialog.abort(self.tr(refusal))
            return
        if self._patch.currentData() is None:
            # FF-0249. An empty combo has currentData() None; str() of it is
            # "None", which was stored and then built as a patch named None.
            progressDialog = ProgressDialog(self, self.tr('Oil-flow'), openDelay=0)
            progressDialog.abort(self.tr(
                'No wall is available. Select a wall to draw oil-flow lines.'))
            return
        props['oilflow.patch'] = str(self._patch.currentData())
        props['oilflow.seeds'] = str(self._seeds.value())
        props['oilflow.maxSteps'] = str(self._maxSteps.value())
        _gfx.save(self._graphic)

        progressDialog = ProgressDialog(self, self.tr('Oil-flow'), openDelay=500)
        progressDialog.setLabelText(self.tr('Tracing SU2 skin friction lines...'))
        progressDialog.open()
        try:
            polyData = await buildOilFlow(self._graphic, self._patch.currentData(),
                                          self._seeds.value(), self._maxSteps.value())
            _show(self._graphic, self._scene, polyData)
            progressDialog.finish(self.tr('Oil-flow lines drawn'))
        except Exception as exc:
            logger.exception('oil-flow failed')
            progressDialog.abort(str(exc)[:1500])


# ---------------------------------------------------------------------- #
# The API (see the module docstring)
# ---------------------------------------------------------------------- #
async def buildOilFlow(graphic, patchBcid, seeds: int, maxSteps: int):
    """The oil-flow lines on ``patchBcid`` at ``graphic.time``.

    ``su2flow.results_ops_oil.install`` puts the tracer here."""
    raise OilFlowError('Load an SU2 solution to draw oil-flow lines.')


def _show(graphic, sceneManager, polyData):
    sceneManager.removeItem(OILFLOW_KEY)
    sceneManager.addItem(OILFLOW_KEY, _OilFlowItem(polyData))
    from su2flow_ui.view.results.graphics import graphic_eye
    graphic_eye.syncScene(graphic, sceneManager)


def hasOilFlow(sceneManager) -> bool:
    return sceneManager.item(OILFLOW_KEY) is not None


def clearOilFlow(sceneManager):
    sceneManager.removeItem(OILFLOW_KEY)


async def refreshOilFlow(graphic, sceneManager) -> bool:
    """Re-trace at the graphic's current time; False when oil flow is off.

    Raises what ``buildOilFlow`` raises; the stale lines are removed first so a
    failure never leaves the previous time's lines on screen."""
    if not hasOilFlow(sceneManager):
        return False
    props = graphic.renderOptions
    sceneManager.removeItem(OILFLOW_KEY)
    polyData = await buildOilFlow(graphic, P.getStr(props, 'oilflow.patch', ''),
                                  P.getInt(props, 'oilflow.seeds', 200),
                                  P.getInt(props, 'oilflow.maxSteps', 2000))
    _show(graphic, sceneManager, polyData)
    return True


from su2flow_ui.base.render.pipeline_item import DisplayItemBase  # noqa: E402


class _OilFlowItem(DisplayItemBase):
    """Static display item for traced oil-flow polydata."""

    ITEM_TYPE = 'oilflow'

    def __init__(self, polyData, name='oilflow'):
        super().__init__(name)
        self._polyData = polyData

    def _buildSource(self):
        from vtkmodules.vtkFiltersCore import vtkPassThrough
        self._pass = vtkPassThrough()
        self._pass.SetInputDataObject(self._polyData)
        return self._pass.GetOutputPort()




# --------------------------------------------------------------------------- #
# W4-GFX-L2 (Phase E): oil flow "on" is persisted and restored.
#
# ``oilflow.on`` ('true' / 'false') in the graphic's renderOptions is the user's
# choice: OilFlowDialog._apply writes 'true' (saved with the other oilflow.*
# options), ``clearOilFlow(sceneManager, graphic)`` writes 'false' and saves.
# Closing a view calls ``clearOilFlow(sceneManager)`` without the graphic: the
# lines leave the scene but the choice stays, so a reopened view redraws them.
# ``restoreOilFlowOptions`` is the seam GraphicView._restoreOilFlowSeam
# (graphic_view.py) looks up at view construction.  The module docstring's
# "it is not persisted" predates this block.
# --------------------------------------------------------------------------- #
import asyncio as _asyncio  # noqa: E402

OILFLOW_ON = 'oilflow.on'

_restoreTasks: dict = {}          # id(sceneManager) -> the pending restore task

_applyWithoutOnFlag = OilFlowDialog._apply
_applyCoroutine = OilFlowDialog._apply.__wrapped__


@qasync.asyncSlot()
async def _applyWithOnFlag(self):
    if self._patch.currentData() is not None:   # FF-0249: a refused Apply is not "on"
        self._graphic.renderOptions[OILFLOW_ON] = 'true'
    await _applyCoroutine(self)


OilFlowDialog._apply = OilFlowDialog._applyWithOnFlag = _applyWithOnFlag

_clearOilFlowItem = clearOilFlow


def clearOilFlow(sceneManager, graphic=None):  # noqa: F811
    """Remove the lines (and cancel a pending restore).  With ``graphic`` it is
    the user's "off": ``oilflow.on`` = 'false' is saved."""
    task = _restoreTasks.pop(id(sceneManager), None)
    if task is not None and not task.done():
        task.cancel()
    _clearOilFlowItem(sceneManager)
    if graphic is not None:
        graphic.renderOptions[OILFLOW_ON] = 'false'
        _gfx.save(graphic)


def isOilFlowOn(graphic) -> bool:
    props = graphic.renderOptions
    return props.get(OILFLOW_ON) == 'true' and bool(P.getStr(props, 'oilflow.patch', ''))


async def drawOilFlowFromOptions(graphic, sceneManager):
    """Trace from the persisted oilflow.* options and show the lines.  The old
    lines go first, so a failure never leaves stale lines on screen."""
    props = graphic.renderOptions
    sceneManager.removeItem(OILFLOW_KEY)
    polyData = await buildOilFlow(graphic, P.getStr(props, 'oilflow.patch', ''),
                                  P.getInt(props, 'oilflow.seeds', 200),
                                  P.getInt(props, 'oilflow.maxSteps', 2000))
    _show(graphic, sceneManager, polyData)
    return polyData


def _render(sceneManager):
    """The lines come a moment after the view was drawn (RG-180)."""
    renderer = getattr(sceneManager, 'renderer', None)
    window = renderer().GetRenderWindow() if callable(renderer) else None
    if window is not None:
        window.Render()


def _restoreDone(key, sceneManager=None):
    def done(task):
        if _restoreTasks.get(key) is task:
            del _restoreTasks[key]
        if task.cancelled():
            return
        exc = task.exception()
        if exc is not None:
            logger.error('oil-flow restore failed: %s', exc)
        else:
            _render(sceneManager)
    return done


def restoreOilFlowOptions(graphic, sceneManager):
    """Redraw the oil-flow lines of a graphic whose ``oilflow.on`` is 'true'.

    Called from synchronous view construction, so the trace is scheduled on the
    running loop; returns the task (None when oil flow is off or no loop runs).
    A failure is logged and draws nothing."""
    if sceneManager is None or not isOilFlowOn(graphic):
        return None
    try:
        loop = _asyncio.get_running_loop()
    except RuntimeError:
        logger.warning('oil-flow restore: no running event loop; not redrawn')
        return None
    key = id(sceneManager)
    previous = _restoreTasks.pop(key, None)
    if previous is not None and not previous.done():
        previous.cancel()
    task = loop.create_task(drawOilFlowFromOptions(graphic, sceneManager))
    _restoreTasks[key] = task
    task.add_done_callback(_restoreDone(key, sceneManager))
    return task


def pendingRestore(sceneManager):
    """The restore task still running for ``sceneManager``, or None."""
    return _restoreTasks.get(id(sceneManager))


# S6A (S6-3): the graphic's persists go through the command layer
# (results.graphic_edit.*).
from su2flow_ui.commands.results_graphics import client as _gfx  # noqa: E402


# ==== GW.6 lane E tail block (results/12, widget decision 2026-12-07) ================================
# Appended so no register-cited line above moves.  Apply comes first and is the default button
# (Enter applies; it used to close the dialog without applying): "Apply, Close".
def _gw6ApplyFirst(self):
    from PySide6.QtWidgets import QDialogButtonBox as _Box
    from su2flow_ui.view.results.graphics.panel_layout import applyFirst
    buttons = self.findChild(_Box)
    if buttons is not None:
        applyFirst(buttons)


from su2flow_ui.view.results.graphics.panel_layout import wrapInit as _gw6WrapInit  # noqa: E402
_gw6WrapInit(OilFlowDialog, _gw6ApplyFirst)
# ==== end of the GW.6 lane E tail block ==============================================================
