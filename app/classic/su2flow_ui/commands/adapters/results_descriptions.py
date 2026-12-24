# -*- coding: utf-8 -*-
"""APP_FAULTS G-S6 (step 4 S5 phase 2): one sentence per ``results.*`` operation of the Results options
API (``results_api._ops.OP_TABLE``), read from the method it calls. ``options_api.operations`` puts it
after the verb (query / edit / output); the contract id stays in the operation's ``source``."""

DESCRIPTIONS = {
    'results.cell_selections.condition_sources':
        'the cell volume, cell and point fields and expression outputs a cell-selection condition can test '
        'in a region at a time, with their units',
    'results.cell_selections.create':
        'validate a cell-selection definition and store it as a new cell selection in the project, '
        'with a generated name unless one is given',
    'results.cell_selections.describe': 'the one-line text of a cell-selection definition',
    'results.cell_selections.duplicate':
        'store a copy of a cell selection under a new id, with a generated name unless one is given',
    'results.cell_selections.evaluate':
        'a job whose result is the cells a saved or unsaved cell selection picks at one time, '
        'with counts, volumes, fraction and optionally the cell ids',
    'results.cell_selections.export_cells':
        'a job that writes the selected cells of a cell selection to a VTU file, or one file per time '
        'for all times',
    'results.cell_selections.export_quantities':
        'write a cell-selection report to a CSV file at the given precision and return its export receipt',
    'results.cell_selections.get': 'the record of one cell selection of the open project',
    'results.cell_selections.list': 'the records of every cell selection of the open project',
    'results.cell_selections.references':
        'the graphics, reports and other registered slots that refer to a cell selection',
    'results.cell_selections.remove':
        'remove a cell selection from the project, refused while it is referenced unless detached, '
        'and refused on an if_match etag conflict',
    'results.cell_selections.rename':
        'store a new name for a cell selection and tell the referring slots, refused on an if_match etag conflict',
    'results.cell_selections.report':
        'a job whose result is a per-time table of a cell selection\'s counts, volumes and the mean and '
        'integral of the chosen fields',
    'results.cell_selections.set':
        'merge a patch into a cell selection\'s definition, revalidate it and store it, '
        'refused on an if_match etag conflict',
    'results.cell_selections.validate':
        'a validation report of a cell-selection definition and its name, with the definition text; '
        'nothing is stored',
    'results.context.bind': 'a fresh API context of the case open now, refused when no case is open',
    'results.context.fields':
        'the fields of the current model and the other fields written at a time in a region, '
        'with their written state and notes',
    'results.context.markers': 'the boundary markers of a region of the open project, with their ids, names and types',
    'results.context.rebind': 'a new results API bound to the case open now, leaving this one on its old context',
    'results.context.refresh':
        'a job that rescans the case, optionally dropping every cached block first, '
        'whose result is the new case snapshot',
    'results.context.regions': 'the regions of the open project, each with its fluid or solid type and material name',
    'results.context.resolve_time': 'the written time directory a requested time resolves to in a region',
    'results.context.selection': 'the graphic shown in the viewport and its time, or nothing when no graphic is shown',
    'results.context.snapshot':
        'the case root, layout, mesh kinds, written times and whether solved results and '
        'post-processing output exist',
    'results.context.times':
        'the written times of the case with their serial or decomposed sources and whether each is generated',
    'results.expressions.create': 'validate an expression and store it as a new expression in the project',
    'results.expressions.define_function': 'validate a user function and store it as a new function in the project',
    'results.expressions.dependency_graph':
        'the dependency graph of the expressions and functions, or of the closure of given ids, '
        'with order, cycles and missing references',
    'results.expressions.evaluate':
        'a job that runs an expression\'s outputs once at a time in an isolated copy of the case, '
        'whose result is the field values',
    'results.expressions.function': 'the record of one user function of the open project',
    'results.expressions.functions': 'the records of every user function of the open project',
    'results.expressions.get': 'the record of one expression of the open project',
    'results.expressions.grammar':
        'the built-in functions, operators, constants, component rule and user function signatures '
        'an expression may use',
    'results.expressions.list': 'the records of every expression of the open project',
    'results.expressions.references':
        'the slots that refer to an expression by id or read its output field',
    'results.expressions.remove':
        'remove an expression from the project, refused while referenced unless detached, '
        'optionally purging its written outputs',
    'results.expressions.remove_function':
        'remove a user function from the project, refused while anything calls it or on an if_match etag conflict',
    'results.expressions.rename':
        'store a new name for an expression, refused on an if_match etag conflict',
    'results.expressions.rename_output':
        'store a new output field name for an expression and update the monitors that read it, '
        'refused for other consumers',
    'results.expressions.set':
        'merge a patch into an expression and store it, moving consumers of a renamed output field, '
        'refused on an if_match etag conflict',
    'results.expressions.set_function':
        'merge a patch into a user function and store it, refusing a rename while it is called by name',
    'results.expressions.symbols':
        'the symbol table an expression sees in a region at a time, with each symbol\'s kind, type, '
        'dimensions and active state',
    'results.expressions.validate':
        'a validation report of an expression text with its result type, inferred dimensions and dependencies; '
        'nothing is stored',
    'results.graphics.add_display_item':
        'store a surface as a new display item of a graphic, refused when the graphic already draws it',
    'results.graphics.create': 'validate a graphic of a kind and store it in the project as a new graphic',
    'results.graphics.duplicate':
        'store a copy of a graphic under a new id, with a generated name unless one is given',
    'results.graphics.get': 'the record of one graphic of the open project',
    'results.graphics.inspect_effect':
        'the rendered state of each display item of the graphic shown in a render context, and its scalar bar',
    'results.graphics.kinds':
        'every graphic kind with its tabs, option schema, custom kinds and whether it is available for the case',
    'results.graphics.list': 'the records of every graphic of the open project',
    'results.graphics.probe':
        'a job whose result is the value of a field in the cell containing a point at a time, '
        'with its unit',
    'results.graphics.remove':
        'remove a graphic from the project, refused while referenced unless detached from scenes and display states',
    'results.graphics.remove_display_item':
        'remove a surface\'s display item from a graphic and store the graphic',
    'results.graphics.rename': 'store a new name for a graphic, refused on an if_match etag conflict',
    'results.graphics.render':
        'render a loaded graphic in a render window, optionally at another time, and return the window size '
        'and visible actor count',
    'results.graphics.set':
        'merge a patch into a graphic\'s options and store it; the kind cannot change',
    'results.graphics.set_display_item':
        'merge a patch into a display item of a graphic and store the graphic',
    'results.graphics.set_time':
        'switch a loaded graphic to a written time in the session only, leaving its stored time unchanged',
    'results.graphics.validate':
        'a validation report of a graphic kind and its options, with preconditions as warnings; nothing is stored',
    'results.graphics.value_range':
        'a job whose result is the minimum and maximum of a graphic\'s field at its time or over all times, '
        'with the unit',
    'results.media.apply_recipe':
        'a job that re-renders an image recipe in a render context and writes the screenshot to the recipe\'s '
        'own file or a given path',
    'results.media.decode':
        'a job whose result is the decoded properties of a media file: format, size, frames, codec and hashes',
    'results.media.formats': 'the image and video formats media can be saved in, with whether each video format works',
    'results.media.get': 'the record of one media file of the case, with its decoded properties',
    'results.media.list': 'the records of every image and video in the case\'s media folder',
    'results.media.recipe': 'the image recipe saved for a media file name',
    'results.media.recipes': 'every image recipe saved for the case\'s media files',
    'results.media.record_video':
        'a job that records a video of the current view, frame by frame or one frame per time of a graphic, '
        'to a media file',
    'results.media.remove':
        'delete a media file from the case\'s media folder, refused while an image recipe refers to it',
    'results.media.rename':
        'rename a media file in the case\'s media folder and move its image recipe, '
        'refused when the new name exists',
    'results.media.save_recipe':
        'validate an image recipe for a media file and save it in the case\'s image recipe store',
    'results.media.screenshot':
        'a job that writes a screenshot of a render context to an image file in the case\'s media folder',
    'results.media.validate_screenshot':
        'a validation report of a screenshot specification with the target path and format; nothing is written',
    'results.media.validate_video':
        'a validation report of a video specification; nothing is recorded',
    'results.monitors.create': 'validate a monitor of a kind and store it in the project as a new monitor',
    'results.monitors.duplicate':
        'store a copy of a monitor under a new id and function name, with a generated name unless one is given',
    'results.monitors.get': 'the record of one monitor of the open project',
    'results.monitors.kinds':
        'every monitor kind with its option keys, report types and offered output keys',
    'results.monitors.list': 'the records of every monitor of the open project, optionally of one kind',
    'results.monitors.plan':
        'the outputs a monitor writes and whether it is emitted, '
        'refusing a fieldMinMax monitor naming an unreadable field',
    'results.monitors.read_series':
        'a job whose result is a monitor\'s postProcessing output series, optionally limited by time range, '
        'columns or a since time',
    'results.monitors.remove':
        'remove a monitor from the project, refused while a plot uses it or on an if_match etag conflict',
    'results.monitors.set':
        'merge a patch into a monitor and store it, refusing a rename or kind change and an if_match etag conflict',
    'results.monitors.set_enabled': 'store whether a monitor is enabled in the project',
    'results.monitors.set_show_chart': 'store whether a monitor shows its chart in the project',
    'results.monitors.validate': 'a validation report of a monitor kind and its options; nothing is stored',
    'results.plots.build_data':
        'a job whose result is the plot data of a saved or unsaved plot at its own times or the given times',
    'results.plots.create':
        'validate a plot of a kind and store it in the project as a new plot, '
        'with a generated name unless one is given',
    'results.plots.duplicate':
        'store a copy of a plot named \'<name> copy\', without copying its output',
    'results.plots.export_data':
        'a job that writes plot data to a CSV or text file, or a table of the first series',
    'results.plots.export_image':
        'a job that draws a saved plot or plot data and writes the figure to a PNG, SVG or PDF file',
    'results.plots.get': 'the record of one plot of the open project',
    'results.plots.import_curve':
        'a job whose result is curve points read from a CSV, text or STL file, or x/y data read from a file',
    'results.plots.kinds': 'every plot kind with its label, description, defaults and option schema',
    'results.plots.list': 'the records of every plot of the open project',
    'results.plots.remove':
        'remove a plot and the output it owns from project',
    'results.plots.rename':
        'store a new name for a plot and move its output to the new name',
    'results.plots.series_options':
        'the quantities a plot series can show at a time: written fields, their components, '
        'expression outputs and particle quantities',
    'results.plots.set':
        'merge a patch into a plot\'s options and store it, keeping its output in step, '
        'refused on an if_match etag conflict',
    'results.plots.transform':
        'plot data after window, moving-average, FFT, scale, resample, cumulative or histogram transforms',
    'results.plots.validate':
        'a validation report of a plot kind and its options, with the normalised options; nothing is stored',
    'results.reports.compute':
        'a job whose result is a saved or unsaved report computed at the latest time, one written time or all times',
    'results.reports.create':
        'validate a report of a kind and store it as a new report definition or output report',
    'results.reports.duplicate':
        'store a copy of a report under a new id, with a generated name unless one is given',
    'results.reports.export':
        'a job that writes a report result table to a file in the chosen format and precision',
    'results.reports.get': 'the record of one report of the open project',
    'results.reports.kinds': 'every report kind with its computing path, option schema and GUI owners',
    'results.reports.list':
        'the records of every report definition and output report, optionally of one kind',
    'results.reports.plan':
        'the outputs a report would run, with expected outputs, dimensions and units; '
        'nothing is written or run',
    'results.reports.references': 'the consumers of a report: the case report\'s Results summary when included',
    'results.reports.remove':
        'remove a report from the project, refused while the case report includes it unless detached',
    'results.reports.rename': 'store a new name for a report, refused on an if_match etag conflict',
    'results.reports.set':
        'merge an options patch into a report, revalidate it and store it, refused on an if_match etag conflict',
    'results.reports.validate':
        'a validation report of a report kind and its options, including the planner\'s refusals; nothing is stored',
    'results.scaffolds.construct_plane':
        'the origin and normal of a plane built by a construction method from its inputs',
    'results.scaffolds.create':
        'validate a surface of a kind and store it in the project as a new surface',
    'results.scaffolds.duplicate':
        'store a copy of a surface under a new id, with a generated name unless one is given',
    'results.scaffolds.get': 'the record of one surface of the open project',
    'results.scaffolds.kinds':
        'every surface kind with its menu label and group, parameter schema and GUI owners',
    'results.scaffolds.list':
        'the records of every surface of the open project, optionally of one kind, leaving out cell selections',
    'results.scaffolds.references': 'the graphics, reports and other registered slots that refer to a surface',
    'results.scaffolds.remove':
        'remove a surface from the project, refused while referenced unless detached, '
        'and refused on an if_match etag conflict',
    'results.scaffolds.rename':
        'store a new name for a surface and tell the referring slots, refused on an if_match etag conflict',
    'results.scaffolds.sample':
        'a job whose result is a surface\'s geometry at a time, with its points, cells, area and sampled field values',
    'results.scaffolds.set':
        'merge a parameter patch into a surface, revalidate it and store it, refused on an if_match etag conflict',
    'results.scaffolds.snap_point':
        'a job whose result is the nearest cell centre, mesh node or boundary face centre to a point',
    'results.scaffolds.validate':
        'a validation report of a surface kind and its parameters; nothing is stored',
}


# T6-B (2026-11-21): a sentence for each parameter the source does not describe. 8e6dfad0 dropped the
# 'annotation: <type>' text as a description (the type is the parameter's type); a parameter whose method
# docstring does not name it was left with none (SHP2 / API_CONVENTIONS.md 10). Each sentence states what
# the method does with the value. By parameter name for every operation, then per operation (wins).
_IF_MATCH = 'the etag read before (null: no check); a different current etag is refused as a conflict'
_REGION = "a region of the open project ('': the region of a single-region case)"
PARAM_DESCRIPTIONS_BY_NAME = {
    'if_match': _IF_MATCH,
    'region': _REGION,
}
PARAM_DESCRIPTIONS = {
    'results.context.fields': {'association': "where the fields are stored: 'cell' (the only association offered)"},
    'results.graphics.add_display_item': {
        'item_spec': 'the display item settings to start from (null: the defaults of the surface)'},
    'results.graphics.create': {
        'kind': 'the graphic kind (results.graphics.kinds)',
        'spec': 'the graphic settings of that kind (a name in it names the graphic)'},
    'results.graphics.duplicate': {'name': 'the name of the copy (null: the next free name of the kind)'},
    'results.graphics.remove': {
        'policy': "'refuse': refused while anything refers to the graphic; 'detach': the referring slots "
                  "let go of it (an image recipe cannot be detached)"},
    'results.graphics.set': {'patch': 'the graphic settings to change (the kind cannot change)'},
    'results.graphics.rename': {'name': 'the new name of the graphic'},
    'results.graphics.set_display_item': {'patch': 'the display item settings to change'},
    'results.graphics.value_range': {
        'mode': "'current': the range at the time of the graphic; 'all_times': over every written time"},
    'results.media.apply_recipe': {
        'name': 'the saved image recipe to render (results.media.recipes)',
        'overwrite': 'replace an existing file at the target path'},
    'results.media.record_video': {'spec': 'the video settings (results.media.validate_video checks them)'},
    'results.media.remove': {'policy': "'refuse' only: a media file is removed only when nothing refers to it"},
    'results.media.rename': {'name': 'the new file name of the media file'},
    'results.media.screenshot': {'spec': 'the picture settings (results.media.validate_screenshot checks them)'},
    'results.plots.export_data': {'fmt': "'csv', 'txt' or 'profile' (a table of the first series)"},
    'results.plots.export_image': {'fmt': "'png', 'svg' or 'pdf' (null: from the extension of the path)"},
    'results.plots.import_curve': {'mode': "'points': the points of the file; 'xy': a two-column x y file"},
    'results.reports.duplicate': {'name': 'the name of the copy (null: the next free name)'},
    'results.reports.export': {
        'fmt': "'csv', 'md' or 'txt'",
        'precision': 'digits written per value (0 to 17)',
        'header': 'write the column header line',
        'over_time': 'write the series over time (a result computed for all times)'},
    'results.reports.plan': {
        'kind': 'the report kind (results.reports.kinds)',
        'options': 'the report settings of that kind'},
    'results.reports.remove': {
        'policy': "'refuse': refused while anything refers to the report; 'detach': the referring slots let go"},
    'results.reports.rename': {'name': 'the new name of the report'},
    'results.scaffolds.duplicate': {'name': 'the name of the copy (null: the next free name)'},
    'results.scaffolds.remove': {
        'policy': "'refuse': refused while anything refers to the surface; 'detach': the referring slots let go"},
    'results.scaffolds.rename': {'name': 'the new name of the surface'},
    'results.scaffolds.set': {'params_patch': 'the surface settings to change'},
    'results.scaffolds.snap_point': {'target': "'cell_centre', 'node' or 'patch_face': what the point snaps to"},
    'results.scaffolds.validate': {
        'kind': 'the surface kind (results.scaffolds.kinds)',
        'params': 'the surface settings of that kind',
        'name': 'the name to check (null: no name check)'},
}


def param_description(op_id: str, name: str) -> str:
    """The sentence for parameter *name* of *op_id* ('' when this table has none)."""
    return PARAM_DESCRIPTIONS.get(op_id, {}).get(name) or PARAM_DESCRIPTIONS_BY_NAME.get(name, '')


__all__ = ['DESCRIPTIONS', 'PARAM_DESCRIPTIONS', 'PARAM_DESCRIPTIONS_BY_NAME', 'param_description']
