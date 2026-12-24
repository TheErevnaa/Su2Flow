"""Draw saved plots from the loaded SU2 grid.

The Images page and the case report draw a ticked plot through
``PlotsAPI.export_image``, which reads OpenFOAM time folders. With an SU2 result
loaded the same path samples the grids in memory, like the open plot editor.
"""
from dataclasses import replace
from functools import wraps
from types import SimpleNamespace

from su2flow_ui.app import app
import su2_results


def resolutions(window, opts, time, builder):
    """The loaded frames a plot reads. A time that is not loaded is refused."""
    from .desktop_series import times
    from .series import time_key
    loaded = times(window)
    current = loaded['selected'] or '0'
    if time is None:
        mode = opts.get('times', 'current')
        if mode == 'all':
            time = 'all'
        elif mode == 'list':
            time = builder.timesFor('list', opts.get('tlist', ''), loaded['seconds'], None)
        else:
            time = current
    elif time == 'latest':
        time = loaded['seconds'][-1] if loaded['seconds'] else current
    if time == 'all':
        time = loaded['seconds']
        if not time:
            raise ValueError('Load a solution time series first.')
    if not isinstance(time, (list, tuple)):
        time = [time]
    if not time:
        raise ValueError('Choose at least one loaded solution time.')
    names = dict.fromkeys(str(time_key(t)) for t in time)
    return [SimpleNamespace(value=name, dir_name=name) for name in names]


def install(pp):
    from su2flow_ui.base.plot import plot_builder as builder
    from su2flow_ui.services.results_api import plots
    from su2flow_ui.volume_ops._case_volume import volumeOf
    from . import desktop_spatial as spatial, plot_reference
    from .plot_volume import length_unit

    cls = plots.PlotsAPI
    sample = cls._sample
    if getattr(sample, 'su2_saved', False):
        return
    resolve, volume, ask, meta, build = (cls._resolutions, cls._volume, cls._ask,
                                         cls._series_meta, cls._build)

    def ready():
        return spatial.ready(app.window)

    def refused(path, exc):
        return plots.ValidationError(errors=[plots._err(path, 'unavailable', str(exc))])

    @wraps(resolve)
    def loaded_times(self, kind, opts, time):
        if kind in ('time', 'fft') or not ready():
            return resolve(self, kind, opts, time)
        try:
            return resolutions(app.window, opts, time, builder)
        except ValueError as exc:
            raise refused('times', exc) from exc

    @wraps(volume)
    async def grid(self, ctx, resolution, opts):
        if not ready():
            return await volume(self, ctx, resolution, opts)
        return spatial.grid(app.window, resolution.dir_name, opts.get('region', ''))

    @wraps(ask)
    async def request(self, kind, params, ref, opts, patch=None):
        if not hasattr(ref, 'GetPointData'):
            return await ask(self, kind, params, ref, opts, patch=patch)
        # The grid is one zone already, so no region is left to pick.
        async with volumeOf(ref) as held:
            return await ask(self, kind, params, held, dict(opts, region=''), patch=patch)

    async def values(self, ctx, kind, opts, resolution, info):
        window, time, region = app.window, resolution.dir_name, opts.get('region', '')
        fields = [q for q, _ in plots.series_rows(opts.get('series', '')) if q]
        if kind == 'hist':
            field = fields[0] if fields else opts.get('field', '').strip()
            weight = 'measure' if opts.get('weight', 'vol') == 'vol' else 'count'
            return await spatial.behind(window, spatial.histogram, field, int(opts['bins']), weight, time, region)
        if kind == 'scatter':
            return await spatial.behind(window, spatial.scatter, opts.get('qx', ''), fields[0] if fields else '', time,
                                        region)
        if kind == 'wall':
            start = opts['start']
            if start == 'point':
                start = plots.parse_vec3('startPoint', opts['startPoint'], [])
            fields = fields or [q for q, _ in spatial.quantities(spatial.grid(window, time, region))]
            frame = await spatial.behind(window, spatial.wall, opts['patch'].strip(), fields, time, opts['xAxis'],
                                         start, opts['direction'], int(opts['normal']),
                                         plots.parse_vec3('origin', opts['origin'], []), region)
            # pandas cannot compare array attributes when several times are joined.
            info.setdefault('points', {})[time] = frame.attrs.pop('points').tolist()
            return frame
        return await sample(self, ctx, kind, opts, resolution, info)

    @wraps(sample)
    async def at(self, ctx, kind, opts, resolution, info):
        if not ready():
            return await sample(self, ctx, kind, opts, resolution, info)
        try:
            frame = await values(self, ctx, kind, opts, resolution, info)
            if opts.get('su2Reference'):
                ref = plot_reference.resolve_kind(app.window, kind, opts.get('cumulative') == 'true')
                frame = plot_reference.scaled(frame, ref)
            return frame
        except ValueError as exc:
            raise refused('series', exc) from exc

    @wraps(meta)
    def series(self, root, kind, opts, frame, found):
        # SU2 writes no dimensions with a field, so none are claimed.
        return meta(self, root, kind, opts, frame, () if ready() and kind not in ('time', 'fft') else found)

    @wraps(build)
    async def data(self, ctx, kind, name, opts, plot_id, found):
        if not ready():
            return await build(self, ctx, kind, name, opts, plot_id, found)
        used = opts
        if opts.get('ysc') == 'ref':
            if kind in ('time', 'fft'):
                raise refused('ysc', plot_reference.GUIDE)
            # _sample has applied SU2's reference. The inherited one is OpenFOAM's.
            used = dict(opts, ysc='none', su2Reference=True)
        result = await build(self, ctx, kind, name, used, plot_id, found)
        label, dims = result.x_label, result.x_dimensions
        if label.endswith(' [m]') and length_unit() != 'm':
            label, dims = f'{label[:-4]} [{length_unit()}]', None
        return replace(result, options=dict(opts), x_label=label, x_dimensions=dims)

    at.su2_saved = True
    cls._resolutions = loaded_times
    cls._volume = grid
    cls._ask = request
    cls._sample = at
    cls._series_meta = series
    cls._build = data
