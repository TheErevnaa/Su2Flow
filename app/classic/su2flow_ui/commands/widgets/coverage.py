# -*- coding: utf-8 -*-
"""Which controls of the window belong to the operations of the ``widgets`` family.

COVERS = {operation id: [control ids]}; Show Steps reads it to find the control an operation sets.
NOT_COVERED = {control id: why no operation has it}."""

COVERS = {
    'viewport.background.colors.set': [
        'r:renderingView/frame/widget/frame_2/bg1#0',
        'r:renderingView/frame/widget/frame_2/bg2#0',
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:QPushButton:bg1',
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:QPushButton:bg2',
        's:su2flow_ui/view/widgets/colour_field.py:PalettePopup:widget:QPushButton:more',
        's:su2flow_ui/view/widgets/colour_field.py:PalettePopup:widget:QToolButton:chip',
    ],
    'viewport.rotation_center.set': [
        'r:renderingView/frame/widget/rotationCenter#0',
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:rotationCenter',
    ],
    'viewport.ruler.set': [
        'r:renderingView/frame/widget/ruler#0',
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:ruler',
    ],
    'viewport.camera.snap_axis': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:alignAxis',
        'r:renderingView/frame/widget/alignAxis#0',
    ],
    'viewport.axes.set': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:axis',
        'r:renderingView/frame/widget/axis#0',
    ],
    'viewport.cube_axes.set': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:cubeAxis',
        'r:renderingView/frame/widget/cubeAxis#0',
    ],
    'viewport.camera.fit': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:fit',
        'r:renderingView/frame/widget/fit#0',
        's:su2flow_ui/view/widgets/rendering_view.py:action:Fit to everything',
        's:su2flow_ui/view/widgets/rendering_view.py:action:Fit to the body', 'w:viewport.fitBody',
    ],
    'viewport.projection.set': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:perspective',
        'r:renderingView/frame/widget/perspective#0',
    ],
    'viewport.camera.roll': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:FlatPushButton:rotate',
        'r:renderingView/frame/widget/rotate#0',
    ],
    'results.graphic_view.rendering_mode_set': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:QComboBox:renderingMode',
    ],
    'widgets.chart.export': [
        'r:ctx.chart.generic//Export Data#0',
        'r:ctx.chart.residuals//Export Data#0',
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:file_picker:Export Chart Data',
    ],
    'docks.charts.export': [
        'r:ctx.chart.generic//Export Data#0',
        'r:ctx.chart.residuals//Export Data#0',
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:file_picker:Export Chart Data',
    ],
    'widgets.chart.axis.set': [
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Automatic range',
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Edit axis...',
    ],
    'widgets.chart.legend.set': [
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Hide legend',
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Edit legend...',
    ],
    'widgets.chart.series.set': [
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Hide curve',
    ],
    'widgets.chart.log.set': [
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Log scale',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#0',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#1',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#2',
    ],
    'widgets.chart.properties.show': [
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Properties...',
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Edit axis...',
        's:su2flow_ui/view/widgets/chart_wigdet.py:ChartWidget:action:Edit legend...',
        's:su2flow_ui/view/widgets/chart_wigdet.py:WheelPlotWidget:mouse:WheelPlotWidget.mouseDoubleClickEvent',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#0',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#1',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#2',
    ],
    'widgets.chart.zoom': [
        's:su2flow_ui/view/widgets/chart_wigdet.py:WheelPlotWidget:mouse:WheelPlotWidget.wheelEvent',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#0',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#1',
        'r:dock:regionC.residuals/dockWidgetScrollArea/WheelPlotWidget#2',
    ],
    'widgets.error_notice.copy_report': ["w:auto:ErrorNotice:<unnamed QPushButton 'Copy report'>"],
    'widgets.error_notice.open_log_folder': ["w:auto:ErrorNotice:<unnamed QPushButton 'Open log folder'>"],
    'expressions.expression.add': [
        's:su2flow_ui/view/widgets/dimension_set_widget.py:DimensionSetWidget:widget:QComboBox:_presetCombo',
        's:su2flow_ui/view/widgets/dimension_set_widget.py:DimensionSetWidget:widget:QSpinBox:spin',
    ],
    'expressions.expression.edit': [
        's:su2flow_ui/view/widgets/dimension_set_widget.py:DimensionSetWidget:widget:QComboBox:_presetCombo',
        's:su2flow_ui/view/widgets/dimension_set_widget.py:DimensionSetWidget:widget:QSpinBox:spin',
    ],
    'results.reports.definition_options_save': [
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QComboBox:region',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QPushButton:remove',
    ],
    'monitors.force.create': [
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QComboBox:region',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QPushButton:remove',
    ],
    'monitors.force.edit': [
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QComboBox:region',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/region_objects_selector.ui:RegionObjectsSelector:widget:QPushButton:remove',
    ],
    'results.graphic_edit.apply': [
        's:su2flow_ui/view/widgets/colour_field.py:PalettePopup:widget:QPushButton:more',
        's:su2flow_ui/view/widgets/colour_field.py:PalettePopup:widget:QToolButton:chip',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:remove',
    ],
    'results.surfaces.save': [
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:remove',
    ],
    'results.graphic_edit.save': [
        's:su2flow_ui/view/widgets/colour_field.py:PalettePopup:widget:QPushButton:more',
        's:su2flow_ui/view/widgets/colour_field.py:PalettePopup:widget:QToolButton:chip',
    ],
    'cell_zones.condition.set': [
        "w:auto:PolynomialDialog:<unnamed QPushButton 'OK'>",
    ],
    'models.radiation.save': [
        "w:auto:PatchPickerDialog:<unnamed QPushButton 'OK'>",
        'w:auto:PatchPickerDialog:list',
    ],
    'viewport.pick': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:RenderingWidget:view',
    ],
    'viewport.camera.set': [
        's:su2flow_ui/view/widgets/rendering_view.ui:RenderingView:widget:RenderingWidget:view',
    ],
    'results.graphic_edit.item_add': [
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:remove',
    ],
    'results.graphic_edit.item_remove': [
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:remove',
    ],
    'dynamic_mesh.model.set': [
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QLineEdit:filter',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:list',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QListWidget:selectedList',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:add',
        's:su2flow_ui/view/widgets/multi_selector_dialog.ui:MultiSelectorDialog:widget:QPushButton:remove',
    ],
}

NOT_COVERED = {
    'skip:su2flow_ui.view.widgets.region_objects_selector:BoundariesSelector':
        'not a control: the inventory row of the selector class itself, holds no value; its region combo, filter and lists are claimed by the monitor and report operations that host it',
    's:su2flow_ui/view/widgets/flow_layout.py:Window:widget:QPushButton:Short':
        "flow_layout.py's demo Window (run only as a script, `python flow_layout.py`): never built by the app; the app uses FlowLayout itself, which has no control",
    's:su2flow_ui/view/widgets/flow_layout.py:Window:widget:QPushButton:Longer':
        "flow_layout.py's demo Window (run only as a script, `python flow_layout.py`): never built by the app; the app uses FlowLayout itself, which has no control",
    's:su2flow_ui/view/widgets/flow_layout.py:Window:widget:QPushButton:Different text':
        "flow_layout.py's demo Window (run only as a script, `python flow_layout.py`): never built by the app; the app uses FlowLayout itself, which has no control",
    's:su2flow_ui/view/widgets/flow_layout.py:Window:widget:QPushButton:More text':
        "flow_layout.py's demo Window (run only as a script, `python flow_layout.py`): never built by the app; the app uses FlowLayout itself, which has no control",
    's:su2flow_ui/view/widgets/flow_layout.py:Window:widget:QPushButton:Even longer button text':
        "flow_layout.py's demo Window (run only as a script, `python flow_layout.py`): never built by the app; the app uses FlowLayout itself, which has no control",
    's:su2flow_ui/view/widgets/collapsible_group.py:CollapsibleGroup:widget:QToolButton:_toggle':
        'folds or unfolds a group box on screen: no value, no action, nothing a command could set',
    'r:renderingView/frame/view/AspectRatioLabel#0':
        "the display-list overlay's collapse handle (widgets/aspect_ratio_label.py, in widgets/overlay_frame.py): it folds or unfolds the overlay on the canvas on screen (an animation; QSettings remembers the fold): no value, no action, nothing a command could set",
    'r:dock:regionC.mesh/dockWidgetScrollArea/resultsCanvas/frame/view/AspectRatioLabel#0':
        "the display-list overlay's collapse handle (widgets/aspect_ratio_label.py, in widgets/overlay_frame.py): it folds or unfolds the overlay on the canvas on screen (an animation; QSettings remembers the fold): no value, no action, nothing a command could set",
}
