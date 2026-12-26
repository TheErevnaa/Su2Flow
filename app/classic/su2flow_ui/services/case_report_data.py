#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""WP-29: read-only extraction for the case report document.

Everything here READS: the saved images and the report-definition values.  Nothing is written, no transaction is opened.

The result is a plain ``ReportDocument`` (title block + sections made of
paragraphs, tables, preformatted text and images) that the writers in
``su2flow_ui.view.results.reports.case_report`` turn into PDF, DOCX and Markdown.
Case-file reading lives here, not in the view, so the results-view facade guard
(tests/test_gfx_w3b_facade_guard.py) stays at its baseline.
"""
from __future__ import annotations

import logging
import datetime
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

# (group, [(key, title, description)]) 
RSEC = [
    ('Case', [
        ('case', 'Case and folders', 'Project, target solver, configuration files and run location.'),
    ]),
    ('Mesh', [
        ('mesh', 'Mesh and quality', 'Zone sizes, bounds, boundary counts, connectivity and available cell diagnostics.'),
    ]),
    ('Physics', [
        ('models', 'Models', 'Solver, physics and design settings by configuration file.'),
        ('materials', 'Materials', 'Fluid, solid and transport properties with available units.'),
        ('zones', 'Zone conditions', 'Zone files, coupling, motion and mesh settings.'),
        ('bc', 'Boundary conditions', 'Boundary assignments, values and interfaces.'),
        ('ref', 'Reference values', 'The specified coefficient and reference scales.'),
    ]),
    ('Numerics', [
        ('schemes', 'Discretisation', 'Convective schemes, gradients, limiters and integration settings.'),
        ('solution', 'Solvers', 'Linear systems, multigrid, convergence criteria and solver controls.'),
        ('run', 'Run controls', 'Iteration limits, time steps, output files and intervals.'),
        ('parallel', 'Parallel', 'Parallel execution settings and the process count in the current run.'),
        ('init', 'Initialisation', 'Freestream conditions, initial values and restart settings.'),
        ('fo', 'Monitors and outputs', 'Screen and history fields, monitored boundaries and custom outputs.'),
    ]),
    ('Results', [
        ('conv', 'Convergence', 'Observed job status, iteration counters and final recorded history values.'),
        ('results', 'Results summary', 'Selected snapshot, field ranges and included quantity reports.'),
        ('media', 'Images and plots', 'The images and plots ticked in Images, with captions.'),
    ]),
    ('Appendix', [
        ('dicts', 'Generated files, verbatim', 'Current case settings preview for the master and each zone.'),
    ]),
]
SECTION_KEYS = [k for _g, its in RSEC for k, _t, _d in its]
SECTION_TITLES = {k: t for _g, its in RSEC for k, t, _d in its}
SECTION_GROUP = {k: g for g, its in RSEC for k, _t, _d in its}
SETUP_ONLY = [k for k in SECTION_KEYS if SECTION_GROUP[k] not in ('Results',)]

IMAGE_EXTS = ('.png', '.jpg', '.jpeg')
@dataclass
class Table:
    headers: list
    rows: list


@dataclass
class ImageRef:
    caption: str
    path: str
    data: bytes = b''       # RG-127: a chart drawn for the report, held in memory (no file)


@dataclass
class Block:
    """One content block: kind in {'p', 'table', 'pre', 'image'}."""
    kind: str
    text: str = ''
    table: Table | None = None
    image: ImageRef | None = None


@dataclass
class ReportSection:
    key: str
    group: str
    title: str
    blocks: list = field(default_factory=list)


@dataclass
class ReportDocument:
    title: str
    subtitle: str
    notes: str
    sections: list = field(default_factory=list)

    def images(self):
        return [b.image for s in self.sections for b in s.blocks if b.kind == 'image']


# ---------------------------------------------------------------- helpers

def defaultCaseDir():
    """The open case's folder (None when no case is open)."""
    try:
        from su2flow_ui.case_io.file_system import FileSystem
        root = FileSystem.caseRoot()
        return Path(root) if root else None
    except Exception:
        return None


def _local(tag):
    return str(tag).split('}')[-1]


# Read by base.render.injectors only. Remove both together.

_TOKEN = re.compile(r'"[^"]*"|[{};]|[^\s{};"]+')


# ------------------------------------------------------------ case folders

def discoverImages(case):
    """Images the case already holds under images/ (PNG/JPEG), name order."""
    out = []
    folder = Path(case) / 'images'
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for n in names:
        if n.lower().endswith(IMAGE_EXTS):
            out.append(ImageRef(Path(n).stem, str(folder / n)))
    return out


# ---------------------------------------------------------------- the build

def build(case_dir, reader, **options):
    """Assemble a ``ReportDocument``. READ-ONLY.

    ``su2flow.desktop_case_report.install`` puts the SU2 builder here."""
    raise ValueError('Open an SU2Flow project before building a case report.')


def _results_rows(provider):
    """(headers, rows) of the report-definition values; ([], []) when unavailable."""
    if provider is None:
        try:
            from su2flow_ui.view.results.reports.quantity_compute import caseReportRows as provider
        except Exception:
            return [], []
    try:
        headers, rows = provider()
    except Exception:
        return [], []
    return list(headers or []), [[str(c) for c in r] for r in (rows or [])]


# ------------------------------------------------- output path and images (WP-E)

DEFAULT_NAME = '{case}_report_{date}'
REPORTS_FOLDER = 'reports'
_UNSAFE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')


def expandName(pattern, case_dir=None, now=None):
    """Expand ``{case}`` (the case folder's name) and ``{date}`` (YYYY-MM-DD)
    in a report file name; characters a file name cannot hold become ``_``."""
    now = now or datetime.datetime.now()
    from su2flow.report_fields import project_name      # A28: the inner folder is always "case"
    case = project_name() or (Path(case_dir).name if case_dir else 'case')
    text = (str(pattern or '').strip() or DEFAULT_NAME)
    text = text.replace('{case}', case).replace('{date}', now.strftime('%Y-%m-%d'))
    return _UNSAFE.sub('_', text).strip(' .') or 'case_report'


def defaultReportFolder(case_dir=None):
    """``<case>/reports`` (the mockup's default); the home folder with no case open."""
    return Path(case_dir) / REPORTS_FOLDER if case_dir else Path.home()


def imagesFromItems(items):
    """Turn Images-page items (``.name``/``.path``) into ``ImageRef``s.

    Returns ``(refs, unsaved)``: ``unsaved`` names the ticked items that have
    no saved image file yet (a live graphic or plot must be exported from
    Images first; the report embeds files, it does not re-render)."""
    refs, unsaved = [], []
    for it in items or ():
        name = str(getattr(it, 'name', '') or getattr(it, 'caption', '') or '')
        path = getattr(it, 'path', None)
        if path and Path(path).is_file() and str(path).lower().endswith(IMAGE_EXTS):
            refs.append(ImageRef(name or Path(path).stem, str(path)))
        else:
            unsaved.append(name or '?')
    return refs, unsaved
