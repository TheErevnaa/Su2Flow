"""Finite-history diagnostics independent of Welch segments and detrending."""
import math

import numpy as np


def pressure_blocks(values, scale):
    """Equal nonoverlapping intervals indexed from the first retained sample."""
    count = min(4, len(values) // 2)
    if count < 2:
        return []
    width = len(values) // count
    blocks = []
    for start in range(0, width * count, width):
        stop = start + width
        with np.errstate(over='ignore', invalid='ignore'):
            x = np.asarray(values[start:stop], dtype=float) * scale
            # Subtract the baseline before averaging. Rounding an absolute
            # mean to the nearest representable pressure can invent noise.
            delta = x - x[0]
            offset = delta.mean()
            mean = float(x[0] + offset)
            delta -= offset
            peak = float(np.max(np.abs(delta)))
            rms = peak * float(np.sqrt(np.mean((delta / peak) ** 2))) if peak else 0.0
        if not math.isfinite(mean) or not math.isfinite(rms):
            raise ValueError('Pressure block statistics are outside the numeric range.')
        blocks.append(dict(start=start, stop=stop, mean_pa=mean, fluctuation_rms_pa=rms))
    return blocks


def block_notes(summary):
    """Short visible comparison and the complete hover text for the existing label."""
    channels = summary.get('pressure_blocks')
    if not channels:
        return '', ''
    first = next(iter(channels.values()))
    if not first:
        return 'Block comparison needs at least four samples', ''
    width = first[0]['stop']
    tail = summary['samples'] - first[-1]['stop']
    note = [f'Fluctuation RMS in Pa ({width} samples per block)']
    details = ['Retained samples numbered from 1. Each block uses its own mean.']
    for name, blocks in channels.items():
        levels = ' → '.join(f"{row['fluctuation_rms_pa']:.4g}" for row in blocks)
        note.append(f'{name}  {levels}')
        for row in blocks:
            details.append(f"{name}  {row['start'] + 1}–{row['stop']}  "
                           f"mean {row['mean_pa']:.9g} Pa, RMS {row['fluctuation_rms_pa']:.6g} Pa")
    if tail:
        note.append(f'Last {tail} sample(s) excluded from block comparison only')
    note.append('These blocks cannot establish stationarity or far-field sound.')
    return ' · '.join(note), '\n'.join(details)
