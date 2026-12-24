"""Adapter to the unmodified LGPL SU2 8.6.0 SU2_PY/aeroacoustics.py."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import csv
import math
import re
import numpy as np
from .pressure_blocks import pressure_blocks
from .upstream86 import aeroacoustics as su2
from .run_tables import _selected_table, read, positioned_history
from . import equivalent_area, propulsion_history, zone_history, turbo_profiles


_STEP_KEYS = {'Time_Iter', 'Inner_Iter', 'Outer_Iter', 'Cur_Time'}


def physical_rows(data):
    """Return the last recorded index per physical step, never infer convergence."""
    if not _STEP_KEYS.issubset(data):
        return None
    steps, inner, outer, seconds = (np.asarray(data[key]) for key in
                                    ('Time_Iter', 'Inner_Iter', 'Outer_Iter', 'Cur_Time'))
    same = np.diff(steps) == 0
    if not same.any():
        return None
    if not (np.diff(steps) > 0).any():
        raise ValueError('One physical step cannot provide a spectrum. Record multiple physical steps.')
    if any(not np.isfinite(a).all() or np.any(a < 0) or np.any(a != np.floor(a))
           for a in (steps, inner, outer)):
        raise ValueError('Expected finite nonnegative integer iteration counters.')
    if np.any(np.diff(steps) < 0) or np.any(np.diff(outer) != 0) or np.any(np.diff(inner)[same] <= 0):
        raise ValueError('Expected ordered physical steps, one outer iteration and increasing inner iterations.')
    if not np.isfinite(seconds).all() or np.any(np.diff(seconds)[same] != 0):
        raise ValueError('Each physical step needs one consistent Cur_Time in seconds.')
    indices = np.flatnonzero(np.r_[~same, True])
    su2.sampling_rate(seconds[indices])
    return indices


def source_path(root, name):
    path = _selected_table(root, name)
    if path is not None:
        return path
    if name.startswith(propulsion_history.PREFIXES):
        return propulsion_history.source_path(root, name)
    if name.startswith(zone_history.TITLE):
        return (Path(root) / "console.log").resolve()
    raise ValueError('Select a pressure history from this run.')


_COUNTERS = {'Time_Iter', 'Outer_Iter', 'Inner_Iter', 'Iteration', 'Iter', 'Time_Step'}
_NONPRESSURE_FIELDS = {'DENSITY', 'TEMPERATURE', 'MACH', 'VELOCITY-X', 'VELOCITY-Y', 'VELOCITY-Z',
                       'VELOCITY_X', 'VELOCITY_Y', 'VELOCITY_Z', 'ENTHALPY', 'ENERGY'}
_NONPRESSURE = set(('CL CD CSF CEff CMx CMy CMz CFx CFy CFz AoA RefForce Nonphysical_Points '
                    'LIFT DRAG SIDEFORCE EFFICIENCY FORCE_X FORCE_Y FORCE_Z MOMENT_X MOMENT_Y MOMENT_Z '
                    'Avg_Massflow Avg_Temp Avg_TotalTemp Avg_Mach Avg_Velocity CFL_Number CFL_Min '
                    'CFL_Max CFL_Avg Wall_Time CPU_Time Linear_Iterations').split())


def _probe_roles(root, name):
    """Honor custom probe aliases in the configured SU2 history only."""
    if root is None:
        return {}, False
    from .acoustic_units import _bytes, history_location
    try:
        folder, name = history_location(root, name)
        text = _bytes(folder / 'case.cfg').decode('utf-8-sig')
    except (OSError, ValueError):
        return {}, False
    cfg = {}
    for line in text.splitlines():
        key, sep, value = line.partition('%')[0].partition('=')
        if sep:
            cfg[key.strip()] = value.strip()
    from .output_names import history_name
    try:
        if name != history_name(cfg):
            return {}, False
    except ValueError:
        return {}, False
    roles = {}
    for item in cfg.get('CUSTOM_OUTPUTS', '').strip("'").split(';'):
        alias, sep, expression = item.partition(':')
        if sep:
            probe = re.fullmatch(r'\s*Probe\s*\{\s*([\w-]+)\s*\}\s*\[.*\]\s*', expression)
            # Keep derived quantities selectable. Their units require user review.
            roles[alias.strip()] = not probe or probe[1] not in _NONPRESSURE_FIELDS
    return roles, cfg.get('TIME_DOMAIN') == 'NO'


def validate_sample_rate(data, sample_rate, *, clocks=('Cur_Time',), skip_samples=0):
    '''Check a manual rate against a recorded clock after selecting physical rows.'''
    if sample_rate is None:
        return
    available = [key for key in clocks if key in data]
    if 'Cur_Time' in available:
        available = ['Cur_Time']
    if len(available) > 1:
        raise ValueError('Multiple recorded clocks. Choose the time column in seconds.')
    if available:
        measured = su2.sampling_rate(np.asarray(data[available[0]])[skip_samples:])
        if not math.isclose(sample_rate, measured, rel_tol=1.e-5):
            raise ValueError(f'Sample rate conflicts with the physical steps ({measured:g} Hz).')


def _clock_label(key):
    base = key.split(' · column ')[0].strip().casefold()
    return base in ('cur_time', 't', 'time', 'time_s', 'time[s]', 'time [s]', 'time (s)',
                    'seconds', 'timestamp', 'physicaltime', 'physical_time', 'physical time')


def _history_columns(name, data, root):
    if 'EVALUATION' in data and (Path(name).stem == 'history_project' or
                                 {'DRAG', 'LIFT', 'Inner_Iter'} & data.keys()):
        return [], [], 'Design evaluations are not physical time samples. Choose a transient pressure history.'
    if {'VARIABLE', 'GRADIENT'} <= data.keys() or 'Frequency_Hz' in data:
        return [], [], 'Choose a pressure time history instead of a gradient or spectrum.'
    roles, steady = _probe_roles(root, name)
    counters = _COUNTERS.intersection(data)
    if steady or (counters.intersection(('Inner_Iter','Outer_Iter')) and
                  'Cur_Time' not in data and 'Time_Iter' not in data):
        return [], [], 'Solver iterations are not physical time. Record one sample per physical time step.'
    repeated = False
    try:
        if _STEP_KEYS.issubset(data):
            repeated = physical_rows(data) is not None
        if not repeated and counters:
            for key in ('Time_Iter', 'Cur_Time'):
                if key in data:
                    su2.sampling_rate(np.asarray(data[key]))
    except ValueError as exc:
        return [], [], f'Record one sample per uniformly spaced physical time step. {exc}'
    signals, axes = [], []
    for key in data:
        base = key.split(' · column ')[0]
        if base in _COUNTERS or base == 'EVALUATION':
            continue
        if base == 'Cur_Time':
            axes.append(key)
            continue
        known = (base.split('(')[0] in _NONPRESSURE or base.upper() in _NONPRESSURE_FIELDS or
                 base.startswith(('rms[', 'max[', 'bgs[', 'RMS_', 'MAX_', 'BGS_')))
        if not roles.get(base, not known):
            continue
        if base in roles or not _clock_label(key):
            signals.append(key)
        if not counters or ('Cur_Time' not in data and not repeated):
            axes.append(key)
    if not signals:
        return [], [], 'No pressure signals in this table. Select a pressure history or use FFT for scalar data.'
    return signals, axes, ''


def history_options(name, data, root=None):
    """Return pressure choices, time choices and the reason for an unavailable action."""
    if name.lower().endswith(('.csv','.dat')) and not name.startswith(propulsion_history.PREFIXES):
        return _history_columns(name, data, root)
    if _STEP_KEYS.issubset(data):
        try:
            if physical_rows(data) is not None:
                return _history_columns(name, data, root)
        except ValueError as exc:
            return [], [], str(exc)
    if name == equivalent_area.MATRIX or name.startswith(equivalent_area.PREFIX):
        return [], [], 'Equivalent-area stations are spatial samples. Select a pressure time history for acoustics.'
    if name.startswith(turbo_profiles.PREFIX):
        return [], [], turbo_profiles.SPATIAL
    signals = [key for key in data if key.startswith(('Avg_Press(', 'Avg_TotalPress(',
                                                       'Avg_Press[', 'Avg_TotalPress['))
               or key in ('Avg_Press', 'Avg_TotalPress')]
    if not signals:
        return [], [], 'This table has no identifiable pressure history. Select a pressure CSV instead.'
    axis = 'Cur_Time' if 'Cur_Time' in data else 'Time_Iter'
    if axis not in data:
        return [], [], 'Solver iterations do not provide physical time. Select a transient pressure history.'
    try:
        su2.sampling_rate(data[axis])
    except ValueError:
        return [], [], 'Record one sample per uniformly spaced physical time step for pressure spectra.'
    return signals, (['Cur_Time'] if axis == 'Cur_Time' else []), ''


def analyze(root, name, pressure, time=None, sample_rate=None, pressure_scale=None,
            reference_pressure=20e-6, skip_samples=0, segment_length=None,
            overlap=0.5, window='hann', detrend='mean', last_per_step=False, custom_pressure_units=False):
    if not isinstance(name, str) or root is None:
        raise ValueError('Select a CSV history from this run.')
    if type(last_per_step) is not bool:
        raise ValueError('last_per_step must be a boolean.')
    if time is not None and (not isinstance(time,str) or not time.strip()):
        raise ValueError('Choose a time column.')
    path = _selected_table(root, name)
    if path is not None:
        # Tecplot always needs decoding. Plain CSV uses the SU2 reader unless
        # repeated column names require position labels.
        data = positioned_history(path)
        if data is None:
            if path.suffix.lower() != '.csv':
                raise ValueError('Select an SU2 TECPLOT history.')
            data = su2.read_history(path)
    else:
        data = read(root, name)
    indices = physical_rows(data)
    if last_per_step and indices is None:
        raise ValueError('Last-row extraction needs repeated SU2 steps with Cur_Time and iteration counters.')
    if indices is not None and not last_per_step:
        raise ValueError('Repeated inner iterations. Select the last recorded row per physical step (last_per_step=true).')
    signals, axes, reason = history_options(name, data, root)
    if reason:
        raise ValueError(reason)
    if not isinstance(pressure, list) or not pressure or not all(isinstance(p, str) and p for p in pressure):
        raise ValueError('Choose at least one pressure column.')
    from .acoustic_units import resolve
    units = resolve(root,name,pressure,pressure_scale,custom_pressure_units)
    pressure_scale = units['pa_per_unit']
    if time is not None and sample_rate is not None:
        raise ValueError('Choose physical time or a sample rate.')
    if any(su2.resolve_column(data, p) not in signals for p in pressure):
        raise ValueError('Choose a reported pressure signal from this table.')
    if sample_rate is None and (not axes or su2.resolve_column(data, time or 'Cur_Time') not in axes):
        raise ValueError('Use Cur_Time in seconds or set a sample rate in Hz. Iteration numbers are not seconds.')
    if type(skip_samples) is not int or (segment_length is not None and type(segment_length) is not int):
        raise ValueError('Sample counts must be integers.')
    for value in (pressure_scale, reference_pressure, overlap, sample_rate if sample_rate is not None else 1):
        if type(value) not in (int, float) or not math.isfinite(value):
            raise ValueError('Use finite numeric settings.')
    if sample_rate is None and (time or 'Cur_Time').casefold() in {p.casefold() for p in pressure}:
        raise ValueError('Time cannot also be a pressure signal.')
    selection = None
    if indices is not None:
        raw_count = len(data['Cur_Time'])
        data = {key: np.asarray(values)[indices] for key, values in data.items()}
        selection = dict(method='last_recorded_per_step', source_rows=raw_count,
                         physical_steps=len(indices), first_time_s=float(data['Cur_Time'][0]),
                         last_time_s=float(data['Cur_Time'][-1]))
    # The upstream explicit-rate path bypasses the recorded-time check.
    clocks = [key for key in axes if key not in signals and _clock_label(key)]
    validate_sample_rate(data, sample_rate,
                         clocks=clocks, skip_samples=skip_samples)
    with TemporaryDirectory() as folder:
        output = Path(folder) / 'spectrum.csv'
        # Use one snapshot for both computations, even as a running solver
        # appends rows. Only send the requested probes and clock to SU2.
        names = [su2.resolve_column(data, p) for p in pressure]
        if sample_rate is None:
            names.append(su2.resolve_column(data, time or 'Cur_Time'))
        source = Path(folder) / 'history.csv'
        # A selected probe can start with a comment character and become
        # the first column here. Quote headers in the private snapshot.
        with source.open('w', newline='', encoding='utf8') as stream:
            keys = list(dict.fromkeys(names))
            csv.writer(stream, quoting=csv.QUOTE_ALL).writerow(keys)
            csv.writer(stream).writerows(zip(*(data[key] for key in keys), strict=True))
        summary = su2.analyze(SimpleNamespace(
            input=source, pressure=pressure, time=time or 'Cur_Time',
            sample_rate=sample_rate, pressure_scale=pressure_scale,
            reference_pressure=reference_pressure, skip_samples=skip_samples,
            segment_length=segment_length, overlap=overlap, window=window,
            detrend=detrend, output=output, summary=None))
        summary['input'] = name
        # SU2 8.6 labels the last rFFT bin as Nyquist. Odd segments end
        # half a frequency interval below the sampling limit.
        summary['highest_bin_hz'] = summary['nyquist_frequency_hz']
        summary['nyquist_frequency_hz'] = summary['sample_rate_hz'] / 2
        summary['pressure_units'] = units
        summary['pressure_blocks'] = {
            key: pressure_blocks(data[key][skip_samples:], pressure_scale)
            for key in summary['signals']
        }
        if selection is not None:
            summary['selection'] = selection
        data = su2.read_history(output)
    if not all(math.isfinite(v) for values in data.values() for v in values):
        raise ValueError('Non-finite acoustic output. Check units and pressure reference.')
    return dict(summary=summary, columns={key:values.tolist() for key,values in data.items()})


def export(path, columns):
    with Path(path).open('w', newline='', encoding='utf8') as stream:
        writer = csv.writer(stream)
        writer.writerow(columns)
        writer.writerows(zip(*columns.values(), strict=True))

