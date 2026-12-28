"""What desktop commands answer, for the API reference and result_schemas.

The forms were read from the code that builds each answer and compared with recorded
answers of real calls. Only keys that are always present are required. Further keys may
follow, so an answer with an additional key stays valid. Numbers are "number" where the
code can give whole and fractional values.

Notation: s text, n number, i integer, b true or false, 0 null, * anything, [x] list of x,
{key:x, optional?:x} object, *:x in an object for further free names, x|y either.
"""

import re

_TOKEN = re.compile(r"\s*([\w.]+\??|[\[\]{}:,|*])")
_BASE = {"s": "string", "n": "number", "i": "integer", "b": "boolean", "0": "null"}


def schema(text):
    """JSON schema of one form in the notation above."""
    tokens, position = [], 0
    text = text.strip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match:
            raise ValueError(f"Unknown form at {text[position:position + 20]!r}")
        tokens.append(match.group(1))
        position = match.end()

    def take(expected=None):
        token = tokens.pop(0) if tokens else None
        if token is None or expected and token != expected:
            raise ValueError(f"Expected {expected or 'a form'}, found {token!r}")
        return token

    def either():
        found = [one()]
        while tokens and tokens[0] == "|":
            take()
            found.append(one())
        if len(found) == 1:
            return found[0]
        if all(set(f) == {"type"} for f in found):
            return {"type": [f["type"] for f in found]}
        return {"anyOf": found}

    def one():
        token = take()
        if token == "*":
            return {}
        if token in _BASE:
            return {"type": _BASE[token]}
        if token == "[":
            inner = either()
            take("]")
            return {"type": "array", "items": inner} if inner else {"type": "array"}
        if token != "{":
            raise ValueError(f"Unknown form {token!r}")
        properties, required, free = {}, [], None
        while tokens and tokens[0] != "}":
            name = take()
            take(":")
            inner = either()
            if name == "*":
                free = inner or True
            else:
                properties[name.rstrip("?")] = inner
                if not name.endswith("?"):
                    required.append(name)
            if tokens[0] != "}":
                take(",")
        take("}")
        found = {"type": "object"}
        if properties:
            found.update(properties=properties, required=required)
        if free is not None:
            found["additionalProperties"] = free
        return found

    result = either()
    if tokens:
        raise ValueError(f"Unexpected {tokens[0]!r}")
    return result


_FIELD = ("{key:s, value:*, raw:s|0, source:s, is_set:b, read_only:b, diagnostics:[*], default:*, scope:s,"
          " inherited_from:s|0, applicable:b, options:[*], selection?:*}")
_OBJECTS = "[{id:s, fields:{*:*}}]"
_FORMULAS = "{rows:[*], %s:*, functions:[s], variables:{*:s}}"
_POINT = "{point:i, coordinates:[n], distance:n}"
_TRACE = ("{point:i, coordinates:[n], field:s, seconds:[n], values:[n|0], element?:i, trajectory?:[[n]],"
          " zone?:s}")
_MEASURE = "{points:[*], coordinates:[[n]], segments:[n], length:n, displacement:[n], units:s%s}"
_CELLS = "{cells:i, points:i, bounds:[n]|0}"
_SERIES = "{axis:s|0, index:[*], columns:{*:[*]}, note:s}"
_TIMES = "{seconds:[*], selected:*%s}"
_ZONE = "{points:i, cells:i, fields:[s]}"
_ZONES = "{selected:s|0, zones:{*:%s}, time?:*, moving?:b, ranges?:{*:*}, times?:*}" % _ZONE
_CHECKED = ("{zone:i, dimension:i, points:i, cells:i, markers:[s], coincident_points:i, unused_points:i,"
            " bounds:[[n]]}")
_TRANSFORMED = ("{kind:s, source:s, target:s, notice:s, configuration:[*], changed_settings:[*],"
                " checks:[%s]}" % _CHECKED)
_DATA = "{total:i, offset:i, sha256:s, data:s%s}"
_ARCHIVE = "{files:[s], size:i, sha256:s, data:s}"
_REPORT = "{id:s, name:s, kind:s, options:{*:*}, etag:s, store:s, last_value_state:s}"
_QUANTITY = ("{kind:s, headers:[s], units:[s], rows:[[*]], time:*, summary:s, lastValue:s|0, prefixRows:[*],"
             " seriesHeaders:[*], seriesUnits:[*], series:[*], notes:[s], preview:s, computedOverTime:b,"
             " cellSelection?:*, cellSelectionSeries?:*, cellSection?:*}")
_PLOT = "{id:s, name:s, kind:s, definition_kind:s, options:{*:*}, etag:s}"
_SCENE = "{scene:s, name:s, members:[{graphic:s, visible:b, opacity:n}], camera_json:s}"
_WORKSPACE_SCENE = ("{scene:s, name:s, members:[{graphic:s, visible:b, opacity:n}], camera_saved:b%s}")
_RECIPE = ("{id:s, name:s, type:s, fps:n, scale:i, quality:i, fmt:s, step:i, camera:s, resolution:s,"
           " bitrate:i, loop:b, offscreen:b, maxFrames:i, turns:n, sweepSteps:i, graphics:[*], timeFrom:*, timeTo:*,"
           " background:s, legend:b, stamp:b, f0:i, f1:i, rendered:s}")
_NOTES = "{graphic_id:s, texts:[*], arrows:[*], etag:s}"
_SNAPSHOT = "{graphic_id:s, source:s, field:s, mode:s, time:*}"
_CONTOUR = ("{graphic_id:s, etag:s, kind:s, field:s, field_name:s, component:s|0, configured_unit:s, unit_basis:s, unit_factor:n,"
            " levels:i, node_values:b, range:{mode:s, min:s, max:s, clip:b},"
            " colors:{scheme:s, custom:b, min:s, max:s}, schemes:[s], ticks:*, opacity:n|0,"
            " explicit_levels:{*:*}, contour_mode:{*:*}}")
_FLOW = ("{graphic_id:s, etag:s, time:s|0, field:s, mode?:s, source?:s,"
         " items:[{scaffold_id:s, item_type:s, solid_color:b, vectors_on:b, streamlines_on:b,"
         " integrate_forward:b, integrate_backward:b, max_sample_points:i, properties:{*:*}, actors:{*:*},"
         " status:s}]}")
_UPLOADED = "{name:s, received:i}"
_STATUS = ("{state:s, active:b, can_stop:b, exit_code:i|0, platform:s, started:*, progress:*, optimizer:*, folder:*,"
           " mode:*, output:*, volume_output:*, available_restart:*, load_latest:*, continuation:*, discovery:[*],"
           " limits:*, wall_reports:*, boundary_check:*, console_attempt:*, transient_checkpoint:*,"
           " transient_checkpoint_problem:*, surface_output:*, heat_outputs:*, inlet_outputs:*, flow_outputs:*,"
           " moving_geometry:b, zone_outputs:*, zone_frames:*, time_reports:*, elapsed_seconds:n|0,"
           " iterations_per_second:n|0, speed_unit:s, seconds_left:n|0, speed_note:s|0}")

FORMS = {
    # settings
    "inlet.formulas": _FORMULAS % "inlets",
    "inlet.apply": _FORMULAS % "inlets",
    "thermal.formulas": _FORMULAS % "walls",
    "thermal.apply": _FORMULAS % "walls",
    "thermal.preview": "[{marker:s, key:s, value:*, unit:s}]",
    "catalogue.get": "{version:i, su2_version:s, fields:*, operations:{*:*}, objects:[s], pages:[s],"
                     " parameter_schemas?:{*:*}, result_schemas?:{*:*}, descriptions?:{*:*}}",
    "fields.get": _FIELD,
    "fields.set": _FIELD,
    "fields.unset": "0",
    "fields.apply": "i",
    "plan.apply": "i|{check:b, ok:b, steps:[{step:i, do:s|0, ok:b, error:s|0}], failed:[i], error:s|0}",
    "fields.components": "{key:s, scope:s, applicable:b, read_only:b, codec:s, editor?:s,"
                         " operation?:s, kind?:s, rows?:[*], components?:[*]}",
    "zones.list": "{*:*}",
    "zones.add": "{*:*}",
    "zones.remove": "{*:*}",
    "objects.list": _OBJECTS,
    "objects.put": _OBJECTS,
    "objects.delete": _OBJECTS,
    "config.preview": "s",
    "history.undo": "0",
    "history.redo": "0",
    "history.capacity": "{limit:i, undo:i, redo:i}",
    "changes.list": "[{sequence:i, action:s, changes:[*]}]",
    "design.targets.schema": "{version:s, kind:s, side:s, names:*, operators:*, gradient_restrictions:*,"
                             " unavailable:*, guidance:s}",
    "design.variables.schema": "{side:s, kinds:*, problem?:*}",
    "design.variables.series": "{count:i, message:s, steps:[*]}",
    "design.variables.import": "{count:i, steps:[*]}",
    "design.boxes.mesh": "[{tag:s, layout:s, degree:[i], coords:[n]}]",
    "design.boxes.around": "{coords:[n]}",
    "package.preflight": "{version:s, target:s, mode:s, ranks:*, argv:*, constraints:*, inputs:*, errors:[*],"
                         " warnings:[*], configs:[s], zone_files?:*, primal?:*}",
    "expressions.check": "{key:s, errors:[*], warnings:[*], outputs:[*]}",
    "monitors.pressure": "{changes:{*:*}, previous:{*:*}, warnings:[*]}",
    # runs
    "run.cancel": "{requested:b, reason:s|0, status:%s}" % _STATUS,
    "run.tables": "[*]",
    "run.table": "{name:s, rows:i, offset:i, columns:{*:[*]}, *:*}",
    "run.stations": "{name:s, rows:i, columns:{*:[*]}, baseline?:s}",
    "run.acoustics": "{summary:{*:*}, columns:{*:[*]}}",
    "run.fft": "{summary:{*:*}, columns:{*:[*]}}",
    "run.convergence": "{solves:[{design:*, stage:*, criteria:[*], *:*}], converged:i, limited:i,"
                       " unreported:i}",
    "run.console": "[s]",
    "run.status": _STATUS,
    "run.start": _STATUS,
    "run.continue": _STATUS,
    # mesh
    "mesh.info": "{dimension:i, cells:i, lower:[n], upper:[n], minimum:*, maximum:*, cell_sections:[{id:s, name:s}],"
                 " zone_files?:*, replacement?:*}",
    "mesh.check": "[%s]" % _CHECKED,
    "mesh.nearest_point": _POINT,
    "mesh.quality_fields": "{fields:[s], reoriented_cells:i, cells:i, dimension:i, ranges:{*:[n]}}",
    "mesh.record_quality": "{previous:{*:*}, changes:{*:*}, angle_note:s, fields:[s]}",
    "mesh.fan.preview": "{inlet:s, outlet:s, fields:*, units:[s]}",
    "mesh.fan.apply": "{inlet:s, outlet:s, fields:*, units:[s]}",
    "mesh.motion.preview": "{axis:*, origin:*, rate_rad_s:n, model:s, fields:[{key:s, value:*}], notice:s}",
    "mesh.motion.apply": "{axis:*, origin:*, rate_rad_s:n, model:s, fields:[{key:s, value:*}], notice:s}",
    "mesh.heat_source": "{dimension:i, inside:i, total:i, limitation:s|0, parameters:*, warnings:[*], enabled:b,"
                        " radiation:*}",
    "mesh.handoff": "{case_id:*, revision:*, filename:s, producer:*, regions:*, patches:*, relations:*, roles:*,"
                    " applied:*, notes:*, validation:*, transform:*, revision_review:*, unsupported:*, setup:*}",
    "mesh.measure": _MEASURE % "",
    "mesh.export": _DATA % "",
    "mesh.cgns.upload": _UPLOADED,
    "mesh.cgns.cancel": "b",
    "mesh.cgns.apply": "{name:s, source:s, target:s, zones:*, notice:s, notes:*, source_embedded:b}",
    "mesh.replace.upload": _UPLOADED,
    "mesh.replace.cancel": "b",
    "mesh.transform.apply": _TRANSFORMED,
    "mesh.transform.undo": _TRANSFORMED,
    "mesh.transform.preview": "{kind:s, points:i, ffd_controls:i, ffd_corners:i, dimension:i, zones:i,"
                              " angle_offsets:[*], source:s, target:s, notice:s, notes:[*], configuration:[*],"
                              " edits:[*]}",
    # results
    "results.fields": "[s]",
    "results.show_field": "s|0",
    "results.show_cell_field": "s|0",
    "results.times": _TIMES % "",
    "results.select_time": _TIMES % "",
    "results.load_series": _TIMES % ", moving:b",
    "results.zones": _ZONES,
    "results.select_zone": _ZONES,
    "results.load_zones": _ZONES,
    "results.load_zone_series": _ZONES,
    "results.fit_zone": "s",
    "results.relative_velocity": "{enabled:b, field:s|0, zones:[s]}",
    "results.corotating_view": "{enabled:b, zones:[s]}",
    "results.load_latest": "{fields:[s], shown:*, missing_fields:[s], note:s, selected:*, zones:{*:*}}",
    "results.probe": _TRACE,
    "results.element_samples": "{point:i, field:s, coordinates:[n], zone:s, time:*, samples:[*]}",
    "results.graphics.probe": "{point:[n], field:{name:s, component:s|0}, time:*, region:s, cell_id:i, association:s,"
                              " value:*, component_value:n|0, source:s, unit:s, dimensions:*}",
    "results.pressure_spectrum": "{point:i, coordinates:[n], pa_per_unit:n, pressure_blocks:{*:*}, reference_pa:n|0,"
                                 " frequency_hz:[n], rms_pa:[n], total_rms_pa:n, field:s, samples:i,"
                                 " sample_rate_hz:n, element?:i, zone?:s, db?:[n|0], trajectory?:[[n]],"
                                 " seconds?:[n]}",
    "results.fft": "{point:i, field:s, element:i|0, zone:s, moving:b, output:s, window:s, length_m:n|0,"
                   " velocity_m_s:n|0, x_name:s|0, x:[n], amplitude:[n], *:*}",
    "results.path": _SERIES,
    "results.wall": _SERIES,
    "results.histogram": _SERIES,
    "results.scatter": _SERIES,
    # pictures, plots and reports
    "reports.case.schema": "{sections:[{key:s, title:s, group:s, description:s}], images:[{id:s, name:s}],"
                           " formats:[s], papers:[s]}",
    "reports.case.preview": "{title:s, subtitle:s, notes:s, sections:[{*:*}]}",
    "reports.case.export": "{name:s, path:s, bytes:i, sections:i, images:i, copy?:s}",
    "reports.quantity.catalogue": "[{kind:s, label:s, supported:b, reason:s}]",
    "reports.quantity.compute": _QUANTITY,
    "reports.quantity.compute_saved": _QUANTITY,
    "reports.quantity.export": "{format:s, text:s}",
    "reports.quantity.export_saved": "{format:s, text:s}",
    "reports.quantity.list": "[%s]" % _REPORT,
    "reports.quantity.get": _REPORT,
    "reports.quantity.create": _REPORT,
    "reports.quantity.update": _REPORT,
    "reports.quantity.rename": _REPORT,
    "reports.quantity.duplicate": _REPORT,
    "reports.quantity.remove": "{removed:s}",
    "reports.quantity.show_in_scene": "{id:s, graphic:s, name:s, value:*}",
    "results.plots.list": "[%s]" % _PLOT,
    "results.plots.get": _PLOT,
    "results.experiment.import": "{plot:s, file:s, *:*}",
    "workspace.plot_editor.data": "{lines:[s], from_line:i, next_line:i, first_line:i, end_line:i, truncated:b}",
    "workspace.plot_editor.control.set": "{control:s, value:*, saved:b|0, status:s, plot:s}",
    "workspace.plot_editor.control.run": "{control:s, status:s, plotted:b, plot:s, rows:i}",
    "workspace.scene.save": _WORKSPACE_SCENE % "",
    "workspace.scene.member.set": _WORKSPACE_SCENE % "",
    "workspace.scene.add_graphic": _WORKSPACE_SCENE % ", created:b, added:b",
    "workspace.display_state.rename": "{display_state:s, name:s, graphics:[s], camera_saved:b, renamed:b}",
    "workspace.scene.delete": "{removed:s, name:s}",
    "images.gallery": "{items:[{id:s, name:s, group:s, field:*, page?:i, document?:s}], selected:[s], busy:b,"
                      " times:%s, presets:[s]}" % (_TIMES % ""),
    "images.select": "[s]",
    "images.settings": "{preset:s, values:{*:*}, schema:{*:*}, visible:[s]}",
    "images.recipe": "{*:*}",
    "images.replay": "{name:s, warnings:[*], recipe:{*:*}}",
    "images.export": "{files:[s], paths:[s], warnings:[*]}",
    "workspace.animations.new": "{id:s, recipe:%s}" % _RECIPE,
    "workspace.animations.set": "{recipe:%s}" % _RECIPE,
    "workspace.animations.rename": "{name:s}",
    "workspace.animations.delete": "{deleted:b}",
    "workspace.animations.render": "{started:b, id:s, path:s, warning:s}",
    "workspace.animations.state": "{recipes:[%s], recordings:[*], current:s|0, recording:*, form:*, frames:i,"
                                  " output:s, rendering:b, preview:b, progress:[i], warning:s, plan_note:s,"
                                  " buttons:{*:*}}" % _RECIPE,
    "results.scenes.tab_select": "{tab:s}",
    "results.scenes.scene_save": _SCENE,
    "results.scenes.duplicate": _SCENE,
    "results.scenes.view_rename": "{view:s, renamed:b}",
    "results.scenes.view_delete": "{removed:s}",
    "results.scenes.update": _SCENE,
    "results.scenes.rename": "{scene:s, name:s, renamed:b}",
    "results.scenes.apply": "{scene:%s, applied:[s], warnings:[*]}" % _SCENE,
    "results.scenes.sweep": "{axis:s, steps:i, started:b}",
    "results.scenes.annotations": _NOTES,
    "results.scenes.annotations.set": _NOTES,
    "results.scenes.repeats": "{graphic_id:s, etag:s, settings:*}",
    "results.scenes.repeats.set": "{graphic_id:s, etag:s, settings:*}",
    "results.scenes.shot": "{action:s, id?:s, name?:s, dimensions?:[i], bytes?:i}",
    "results.scenes.montage": "{action:s, tiles:i, id?:s, name?:s, dimensions?:[i], bytes?:i}",
    "results.scenes.export3d": "{format:s, id:s, name:s, path:s, kind:s, bytes:i}",
    "results.graphics.contour.select_snapshot": _SNAPSHOT,
    "results.graphics.flow.select_snapshot": _SNAPSHOT,
    "results.graphics.contour.snapshot_status": "{mode:s, source:s, eligible:b, reason:s|0, fields:[s],"
        " blocked_fields:{*:s}, panel_open:b, can_create:b, selected:s|0,"
        " graphics:[{graphic_id:s, selectable:b, reason:s|0, field?:s}]}",
    "results.units.get": "{show_scaled:b}",
    "results.units.set": "{show_scaled:b}",
    "results.graphics.contour.get": _CONTOUR,
    "results.graphics.contour.set": _CONTOUR,
    "results.graphics.contour.create": _CONTOUR,
    "results.graphics.flow.get": _FLOW,
    "results.graphics.flow.set": _FLOW,
    # surfaces, cells and the picture itself
    "results.scaffolds.snap_point": "{point:[n], target:s, index:i, distance:n, patch:s, time:*}",
    "results.scaffolds.sample": "{scaffold_id:s, kind:s, time:*, time_value:n|0, source:s, region:s, n_points:i,"
                                " n_cells:i, n_polys:i, n_lines:i, n_verts:i, points:[[n]], valid_points:i|0,"
                                " valid_mask:[b]|0, bounds:[n]|0, normals:[[n]]|0, area:n|0, length:n|0,"
                                " fields:[{field:*, association:s, values:[*], dimensions:*, unit:s}], empty:b, reason:s}",
    "results.cell_selections.evaluate": "{id:s, time:s, time_value:n|0, region:s, status:s, reason:s,"
        " selected_count:i|0, scoped_count:i|0, selected_volume:n|0, scoped_volume:n|0, fraction:n|0,"
        " fraction_percent:n|0, mesh_signature:s, notes:[s], text:s, units:{*:*}, cell_ids:[i]|0}",
    "results.cell_selections.report": "{id:s, name:s, region:s, text:s, fields:[*], rows:[*]}",
    "results.scaffolds.export": _ARCHIVE,
    "results.scaffolds.output.remove": "b",
    "results.cell_selections.export_cells": _ARCHIVE,
    "results.cell_selections.export_quantities": _ARCHIVE,
    "docks.charts.export": _DATA % ", columns:*, rows:*",
    "docks.viewer.export": _DATA % ", columns:*, rows:*",
    "workspace.tree.list": "{tree_visible:b, rows:[{category:s, key:s, parent:s|0, label:s, eye:s|0, selected:b,"
                           " hidden:b, expanded:b}]}",
    "workspace.tree.select": "{category:s, key:s}",
    "viewport.snapshot": "{name:s, path:s, dimensions:[i], bytes:i, id:s, readable:b, sha256:s, copy?:s}",
    "viewport.snapshot.read": _DATA % ", id:s, mime:s",
    "viewport.inspect": "{kind:s, index:i, coordinates:[n], fields:[{name:s, association:s, components:[n|0]}]}",
    "viewport.surface_point": "{surface:[n], point:i, coordinates:[n], distance:n, field?:s, value?:n, csv_row?:i,"
                              " source?:s, variable?:i, ijk?:[i], direction?:[n]}",
    "viewport.select_polygon": _CELLS,
    "viewport.fit": "0",
    "viewport.selection.clear": "0",
    "viewport.measure": _MEASURE % "",
    "viewport.measure.clear": "0",
    "viewport.measure_zone_points": _MEASURE % "",
    "viewport.annotate_zone_points": _MEASURE % ", label:s",
}


RESULTS = {op: schema(form) for op, form in FORMS.items()}
