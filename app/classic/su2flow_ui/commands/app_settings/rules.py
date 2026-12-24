# -*- coding: utf-8 -*-
"""Rules of the family ``app_settings``: 3D view quality (Settings > 3D view quality...):
anti-aliasing, better transparency and the graphics processor preference, as plain dicts.
"""
from __future__ import annotations


def _settings():
    from su2flow_ui.coredb.app_settings import AppSettings
    return AppSettings


# --------------------------------------------------------------------------- 3D view quality

def viewport_quality() -> dict:
    from su2flow_ui.base.render import quality
    from su2flow_ui.tools import gpu_preference
    mode, transparency = None, None
    try:
        mode, transparency = _settings().getViewportQuality()
    except Exception:          # before the settings file exists: the defaults
        pass
    if mode is None:
        mode = quality.DEFAULT_ANTI_ALIASING
    if transparency is None:
        transparency = quality.DEFAULT_BETTER_TRANSPARENCY
    return {'anti_aliasing': quality.normaliseMode(mode), 'better_transparency': bool(transparency),
            'gpu': gpu_preference.preference()}


def quality_choices() -> dict:
    from su2flow_ui.base.render import gpu_select, quality
    return {'anti_aliasing': list(quality.AA_MODES), 'gpu': list(gpu_select.PREFERENCES)}


def quality_problems(values: dict) -> list:
    choices = quality_choices()
    out = []
    for key in values:
        if key not in ('anti_aliasing', 'better_transparency', 'gpu'):
            out.append((key, 'unknown_field', f'{key} is not a 3D view quality setting'))
    for key in ('anti_aliasing', 'gpu'):
        if key in values and values[key] not in choices[key]:
            out.append((key, 'not_a_choice', f'{key} must be one of {", ".join(choices[key])}'))
    if 'better_transparency' in values and not isinstance(values['better_transparency'], bool):
        out.append(('better_transparency', 'wrong_type', 'better_transparency must be true or false'))
    return out


def apply_viewport_quality(values: dict) -> int:
    """The dialog's OK: store anti-aliasing and transparency and apply them to the open views.
    The graphics processor is not here: only the dialog changes it (gpu_preference.setPreference)."""
    from su2flow_ui.base.render import quality
    mode, transparency = values['anti_aliasing'], values['better_transparency']
    _settings().setViewportQuality(mode, transparency)
    views = quality.applyToAll(mode, transparency)
    return views if isinstance(views, int) else 0
