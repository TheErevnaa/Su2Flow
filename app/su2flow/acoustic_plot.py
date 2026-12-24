"""Chart choices for one SU2 8.6.0 Welch result. Keep upstream column identities."""
import math

import numpy as np

FREQUENCY = "Frequency_Hz"
QUANTITIES = (
    ("_PSD_Pa2_per_Hz", "PSD", "PSD (Pa²/Hz)"),
    ("_PSD_level_dB_per_Hz", "PSD level", "PSD level (dB re ({ref} Pa)²/Hz)"),
    ("_SPL_dB", "SPL", "SPL per bin (dB re {ref} Pa)"),
)


def choices(result):
    summary = result["summary"]
    data = result["columns"]
    count = len(summary["signals"])
    frequency = np.asarray(data[FREQUENCY],dtype=float)
    step = summary["frequency_resolution_hz"]
    rate = summary["sample_rate_hz"]
    ref = summary["reference_pressure_pa"]
    if not all(math.isfinite(x) and x>0 for x in (step,rate,ref)):
        raise ValueError("Expected a positive frequency interval, sample rate and pressure reference.")
    if (frequency.ndim!=1 or len(frequency)<2 or frequency[0]!=0
            or not np.allclose(np.diff(frequency),step,atol=0,rtol=1e-6)
            or frequency[-1]>rate/2*(1+1e-9)):
        raise ValueError("Expected one uniformly spaced Welch frequency axis within the sampled band.")
    labels = list(data)
    if not count or labels[0]!=FREQUENCY or len(labels)!=1+3*count:
        raise ValueError("Incomplete SU2 pressure spectrum.")
    # SU2 normalizes signal names and adds suffixes on collisions. Use its exact output headers.
    groups = {}
    singles = {}
    prefixes = None
    for i,(suffix,label,unit) in enumerate(QUANTITIES):
        names = labels[1+i::3]
        if any(not key.endswith(suffix) or len(data[key])!=len(frequency) for key in names):
            raise ValueError("Mismatched SU2 spectral columns.")
        ids = [key[:-len(suffix)] for key in names]
        if prefixes is None:
            prefixes = ids
        if ids!=prefixes or not all(ids):
            raise ValueError("Inconsistent SU2 spectral probe identifiers.")
        axis = unit.format(ref=f"{ref:g}")
        info = dict(axis=axis, sampling=f"{rate:g} Hz · Δf {step:g} Hz")
        for key in names:
            singles[key] = dict(columns=[key],**info)
        if count>1:
            groups[f"All probes · {label}"] = dict(columns=names,**info)
    return singles,groups


def plot_series(data,choice,x):
    if len(choice["columns"])>1 and x!=FREQUENCY:
        raise ValueError("Select Frequency_Hz on X to compare probe spectra.")
    return {key:data[key] for key in choice["columns"]}


def legend_corner(series):
    """Choose a starting corner for a uniformly sampled multi-probe frequency plot."""
    values = np.asarray(list(series.values()),dtype=float)
    low,high = values.min(),values.max()
    margin = .30*(high-low)
    width = max(1,math.ceil(.4*values.shape[1]))
    left,right = values[:,:width],values[:,-width:]
    counts = {
        "top-left": np.count_nonzero(left>=high-margin),
        "top-right": np.count_nonzero(right>=high-margin),
        "bottom-left": np.count_nonzero(left<=low+margin),
        "bottom-right": np.count_nonzero(right<=low+margin),
    }
    return min(counts,key=counts.get)

