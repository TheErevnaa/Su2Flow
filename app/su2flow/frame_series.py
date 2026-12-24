"""Build the frame index of an SU2 time series. Uses no widgets.

Sources are staged as private digest-checked files. The decode context is frozen
at import, so a frame that was evicted reads back exactly as it first did.
"""
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import weakref

from core import frame_cache, source_store
import su2_results as results
from . import mesh_scale, tecplot_volume
from .series import timeline


class DecodeContext:
    """What ``prepare_region`` reads from the window, detached from later edits."""
    su2_is_series = True
    su2_quality_cache = None    # attached by the store after the schema check

    def __init__(self, window):
        self.su2_geometry = window.su2_geometry
        self.su2_relative = getattr(window, 'su2_relative', False)
        self.su2_corotating = getattr(window, 'su2_corotating', False)
        self.su2_held = getattr(window, 'su2_held', False)
        self.su2_solution = SimpleNamespace(moving=getattr(getattr(window, 'su2_solution', None), 'moving', False))
        self.su2_blocks = {name: dict(block, internalMesh=None, boundary={
            key: SimpleNamespace(dataSet=_structure(actor.dataSet)) for key, actor in block['boundary'].items()})
            for name, block in window.su2_blocks.items()}
        self.su2_document = None
        document = getattr(window, 'su2_document', None)
        if document is not None:
            case = document.session.case
            self.su2_document = SimpleNamespace(session=SimpleNamespace(
                case=deepcopy(case, {id(case.table): case.table})))
        self.messages = {}

    def appendConsole(self, text):
        self.messages[text] = None


def _structure(data):
    copy = data.NewInstance()
    copy.CopyStructure(data)
    return copy


def stage(rows, cancelled=None):
    """[(time, [(region, StoredBytes)])] from ordered [(time, {region: path})]."""
    staged = []
    for time, paths in rows:
        entries = []
        for region, path in paths.items():
            if Path(path).suffix.lower() not in ('.dat', '.csv', '.vtk', '.vtu', '.cgns'):
                raise ValueError('Expected an SU2 point CSV, restart, Tecplot ASCII, CGNS or serial VTK volume.')
            try:
                entries.append((region, source_store.stage(path, cancelled)))
            except source_store.SourceChanged:
                raise ValueError('Solution changed during import') from None
        staged.append((time, entries))
    return staged


def _quality(window):
    window = weakref.ref(window)

    def finish(blocks):
        cache = getattr(window(), 'su2_quality_cache', None)
        if cache:
            from .desktop_quality_fields import attach
            attach(blocks, cache)
    return finish


def build(window, staged, bases, *, moving=False, structural_zones=(), selected=None, budget=None):
    """A FrameStore whose first, selected and unusual frames are already verified."""
    context = DecodeContext(window)
    zones = dict(zip(bases, window.su2_geometry[1].zones, strict=True))
    sources = dict(staged)

    def load(key):
        blocks = {}
        for region, raw in sources[key]:
            try:
                raw.verify()
                found, _ = results.prepare_region(context, raw.path, zones[region], region, bases[region], moving=moving)
                if zones[region].zone_id in structural_zones:
                    from .zone_multiblock import check_displacement
                    volume = found[region]['internalMesh'].dataSet
                    check_displacement(mesh_scale.matching(bases[region], volume), volume)
            except (ValueError, OSError) as exc:
                if len(bases) == 1:
                    raise
                raise ValueError(f'{region} · {raw.name} · {exc}') from exc
            blocks.update(found)
        return blocks

    shared = set().union(*(frame_cache.addresses(base) for base in bases.values()))
    document = context.su2_document
    if document is not None and any(mesh_scale.zone_us(document.session.case, zone) for zone in zones.values()):
        shared |= set().union(*(frame_cache.addresses(mesh_scale.feet(base)) for base in bases.values()))
    if not moving:
        for block in context.su2_blocks.values():
            for actor in block['boundary'].values():
                shared |= frame_cache.addresses(actor.dataSet)
    store = frame_cache.FrameStore(
        sources, load, bases, moving=moving, shared=shared, finish=_quality(window), budget=budget,
        structural=[name for name, zone in zones.items() if zone.zone_id in structural_zones],
        sources={key: [dict(region=region, name=raw.name, digest=raw.digest, bytes=len(raw))
                       for region, raw in entries] for key, entries in staged})
    first = next(iter(sources))
    headers = {key: tuple(frame_cache.signature(raw.path, raw) for _, raw in entries) for key, entries in staged}
    for key, header in headers.items():
        if key in (first, selected) or None in header or header != headers[first]:
            store.blocks(key)
    from .desktop_rotating import check_series
    check_series(context, store)
    for text in context.messages:
        window.appendConsole(text)
    return store


def note(store):
    """Console line that never presents an unread frame as checked."""
    states = list(store.states().values())
    waiting = states.count('indexed')
    text = f'SU2 time series · {len(states)} frames load on demand · cache {store.budget / 1024 ** 2:.0f} MB'
    if waiting:
        text += f' · {waiting} frames indexed from their headers and not verified yet'
    return text + '\n'
