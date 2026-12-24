"""Preserve saved Results groups across SU2 marker revisions."""
from dataclasses import dataclass

KEY = ('surface', 'region', 'marker')


@dataclass
class Group:
    record: object
    previous: list
    markers: list
    whole: bool
    named: str = ''
    original: str = ''


def groups():
    from su2flow_ui.base.scaffold.boundary_scaffold import BoundaryScaffold
    from su2flow_ui.base.scaffold.scaffolds_db import ScaffoldsDB
    from su2flow_ui.commands.workspace.objects_vf4 import MESH_DISPLAY_SCAFFOLD_NAME
    from su2flow_ui.coredb.boundary_db import BoundaryDB

    from su2flow_ui.base.scaffold.curve_scaffold import CurveScaffold
    from su2flow_ui.base.scaffold.derived_scaffold import DerivedScaffold
    from su2flow_ui.base.region.regions_cache import regionCache

    result = []
    owners = {r: {b.name for b in obj.boundaries} for r, obj in regionCache.regions.items()}
    for record in ScaffoldsDB().getScaffolds().values():
        if isinstance(record, CurveScaffold) and record.method == 'edge':
            names, attr = [record.patch.strip()], 'patch'
        elif isinstance(record, DerivedScaffold) and record.operation in ('wallLayer','wallOffset'):
            names, attr = list(record.param('patches') or ()), 'params'
        else:
            names, attr = [], ''
        if names:
            markers = [(r,m) for m in names for r,old in owners.items() if m in old]
            result.append(Group(record, names, markers, False, attr, getattr(record, attr)))
            continue
        if not isinstance(record, BoundaryScaffold):
            continue
        ids = list(map(str, record.boundaries))
        markers = [(BoundaryDB.getBoundaryRegion(b), BoundaryDB.getBoundaryName(b)) for b in ids]
        result.append(Group(record, ids, markers, record.name == MESH_DISPLAY_SCAFFOLD_NAME))
    return result


def choices(records, available):
    requests = []
    for group in records:
        if group.whole:
            continue
        for region, marker in group.markers:
            candidates = available.get(region, ())
            if marker not in candidates:
                if group.named:
                    # A single persisted name can be used in several zones. Replacing it
                    # must keep the saved surface evaluable in every original owner.
                    owners = [r for r, name in group.markers if name == marker]
                    candidates = set.intersection(*(set(available.get(r, ())) for r in owners))
                    candidates.difference_update(group.previous)
                requests.append(dict(surface=str(group.record.uuid), name=group.record.name,
                                     region=region, marker=marker,
                                     choices=sorted(set(candidates) - {
                                         m for r,m in group.markers if r == region})))
    return requests


def review(mesh):
    from su2flow_ui.coredb.region_db import DEFAULT_REGION_NAME
    available = {(DEFAULT_REGION_NAME if len(mesh.zones)==1 else f'zone{z.zone_id}'):
                 set(z.marker_names()) for z in mesh.zones}
    return choices(groups(), available)


def resolve(records, available, requested, mappings):
    """Compute the complete ID list for every group before touching CoreDB."""
    expected = choices(records, available)
    if expected != requested:
        raise ValueError('Saved Results groups changed. Review the replacement again.')
    if mappings is None:
        mappings = []
    if not isinstance(mappings, list):
        raise ValueError('Provide surface_markers as a list of Results boundary replacements.')
    assigned = {}
    for row in mappings:
        if (not isinstance(row, dict) or set(row) != {*KEY, 'replacement'}
                or not all(isinstance(v, str) for v in row.values())):
            raise ValueError('Each Results mapping needs surface, region, boundary and replacement strings.')
        key = tuple(row[k] for k in KEY)
        if key in assigned:
            raise ValueError('Duplicate Results boundary replacement.')
        assigned[key] = row['replacement']
    for row in expected:
        key = tuple(row[k] for k in KEY)
        if assigned.get(key) not in row['choices']:
            owner = row['region'] or 'default region'
            raise ValueError(f"Choose a replacement for {row['marker']} in Results group "
                             f"{row['name']} ({owner}), or edit that group before replacing the mesh.")
    if len(assigned) != len(expected):
        raise ValueError('Unexpected Results boundary replacement. Review the mesh again.')
    result = []
    for group in records:
        if group.named:
            rename = {}
            for r, m in group.markers:
                target = assigned.get((str(group.record.uuid), r, m))
                if target is not None and rename.setdefault(m, target) != target:
                    raise ValueError(f'Choose the same replacement for {m} across its original zones.')
            ids = [rename.get(m, m) for m in group.previous]
        elif group.whole:
            ids = [v for markers in available.values() for v in markers.values()]
        else:
            ids = [available[r][assigned.get((str(group.record.uuid), r, m), m)]
                   for r, m in group.markers]
        if not ids or len(set(ids)) != len(ids):
            raise ValueError(f'Choose distinct boundaries for Results group {group.record.name}.')
        if ids != group.previous:
            result.append((group, ids))
    return result


def stage(cache, requested, mappings):
    target = {name: {b.name: str(b.bcid) for b in region.boundaries}
              for name, region in cache.regions.items()}
    return resolve(groups(), target, requested, mappings)


def persist(updates, rollback=False):
    """Called in the region transaction, so name capture sees the correct IDs."""
    from su2flow_ui.coredb.coredb import CoreDB
    for group, ids in updates:
        record = group.record
        if group.named == 'patch':
            from su2flow_ui.base.scaffold.curve_scaffold import CONTAINER as container
            record.patch = group.original if rollback else ids[0]
        elif group.named == 'params':
            import json
            from su2flow_ui.base.scaffold.derived_scaffold import CONTAINER as container
            record.params = group.original if rollback else json.dumps(
                dict(json.loads(group.original), patches=ids), allow_nan=False)
        else:
            container = 'boundaries'
            record.boundaries = list(group.previous if rollback else ids)
        CoreDB().replaceElement(record.SCAFFOLDS_PATH + '/' + container + record.xpath(),
                                record.toElement())


def add_controls(dialog, layout, requests):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QComboBox, QFormLayout, QLabel, QScrollArea, QWidget
    dialog.marker_rows = []
    if not requests:
        return
    hint = QLabel('Select a replacement for each missing Results boundary. Solver settings stay separate.')
    hint.setWordWrap(True)
    layout.addWidget(hint)
    area = QScrollArea()
    area.setWidgetResizable(True)
    body = QWidget()
    form = QFormLayout(body)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    for index, row in enumerate(requests):
        owner = row['region'] or 'default region'
        title = f"{row['name']} · {owner} · {row['marker']}"
        label = QLabel(title)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        combo = QComboBox()
        combo.setObjectName(f'su2.replacement.surface.{index}')
        combo.setAccessibleName(title)
        combo.addItem('Choose boundary' if row['choices'] else 'Edit group before replacing mesh', None)
        for name in row['choices']:
            combo.addItem(name, name)
        label.setBuddy(combo)
        form.addRow(label, combo)
        dialog.marker_rows.append((row, combo))
    area.setWidget(body)
    area.setMinimumHeight(90)
    layout.addWidget(area)


def selections(dialog):
    return [dict({k: row[k] for k in KEY}, replacement=combo.currentData())
            for row, combo in dialog.marker_rows]

UNAVAILABLE = 'Untick the unavailable boundary and select its replacement before saving.'


def refresh_editors(window, updates):
    """Rebuild only the checkbox list. Leave all other unsaved inputs alone."""
    from su2flow_ui.view.results.workspace.surface_editor import SurfaceEditor
    from su2flow_ui.coredb.boundary_db import BoundaryDB
    from PySide6.QtCore import QSignalBlocker, Qt
    from PySide6.QtWidgets import QListWidgetItem

    role = Qt.ItemDataRole.UserRole
    checked = Qt.CheckState.Checked
    current = {str(item.data):item.label for item in BoundaryDB.getBoundarySelectorItems()}
    changed = {g.record.uuid: dict(zip(g.previous, ids)) for g, ids in updates if not g.whole}
    whole = {g.record.uuid for g, _ in updates if g.whole}
    for editor in window.findChildren(SurfaceEditor):
        if editor.scaffold() is None:
            continue
        mapping = changed.get(editor.scaffold().uuid, {})
        if editor.kind() in ('wallOffset','wallLayer'):
            from .desktop_wall_surfaces import refresh
            refresh(editor, mapping)
            editor._changed()
            continue
        if editor.kind() == 'curve':
            from .desktop_surface_geometry import refresh_editor
            edit = editor.edit('patch')
            with QSignalBlocker(edit):
                if edit.text().strip() in mapping:
                    edit.setText(mapping[edit.text().strip()])
                refresh_editor(editor)
            editor._changed()
            continue
        if editor.kind() != 'boundary':
            continue
        listing = editor.edit('patches')
        uid = editor.scaffold().uuid
        mapping = changed.get(uid, {})
        selected = set()
        missing = []
        for i in range(listing.count()):
            item = listing.item(i)
            if item.checkState() != checked:
                continue
            previous = item.data(role)
            target = mapping.get(previous, previous)
            if target in current and (previous != target or current[target] == item.text()):
                selected.add(target)
            elif uid not in whole:
                missing.append(item.text().removesuffix(' (unavailable)'))
        if uid in whole:
            selected = set(current)
        with QSignalBlocker(listing):
            listing.clear()
            rows = [(None, f'{n} (unavailable)') for n in missing]
            rows.extend(current.items())
            for bcid, label in rows:
                item = QListWidgetItem(label)
                item.setData(role, bcid)
                item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
                item.setCheckState(checked if bcid is None or bcid in selected else Qt.CheckState.Unchecked)
                listing.addItem(item)
            if missing:
                listing.scrollToTop()
        editor._changed()
