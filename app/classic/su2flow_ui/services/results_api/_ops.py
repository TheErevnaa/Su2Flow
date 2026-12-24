# -*- coding: utf-8 -*-
"""The frozen operation table (API_CONTRACTS §4-§13, amended by DECISIONS D-3).

Each sub-API is one class in one module owned by one package.  The table
names, per sub-API, the module that hosts it, the owner package, every op id
with the public method name(s) that implement it, and the public non-op
members the contract defines (reference-slot registries, §3 of
PACKAGE_INTERFACES).  tests/test_w4_api_guard.py (G-API-5) checks a
REGISTERED sub-API against this table: every method exists, none is a stub,
and no undeclared public method exists (an op added without an amendment
fails).  An op is changed only through an integrator-approved amendment.

D-3 (2026-10-24): monitor rename is not offered -- MON-08 is removed, so the
monitors sub-API has 12 ops and the total is 136 (contract table §13: 137).

Build CS (2026-11-13): the cell_selections sub-API adds CSL-01..15; the total is 151.
"""
from __future__ import annotations

RESULTS = 'results'
SETUP = 'setup'

OP_TABLE = {
    RESULTS: {
        'context': {
            'module': 'su2flow_ui.services.results_api.context', 'owner': 'API',
            'ops': {
                'CTX-01': ('bind', 'rebind'), 'CTX-02': ('snapshot',), 'CTX-03': ('times',),
                'CTX-04': ('resolve_time',), 'CTX-05': ('regions',), 'CTX-06': ('fields',),
                'CTX-07': ('patches',), 'CTX-08': ('cell_zones',),
                'CTX-10': ('selection',), 'CTX-11': ('refresh',),
            },
            'extra_public': (),
        },
        'reports': {
            'module': 'su2flow_ui.services.results_api.reports', 'owner': 'REP',
            'ops': {
                'REP-01': ('kinds',), 'REP-02': ('list',), 'REP-03': ('get',), 'REP-04': ('validate',),
                'REP-05': ('plan',), 'REP-06': ('create',), 'REP-07': ('set',), 'REP-08': ('rename',),
                'REP-09': ('duplicate',), 'REP-10': ('remove',), 'REP-11': ('compute',),
                'REP-12': ('export',), 'REP-13': ('fo_report_create',), 'REP-14': ('fo_report_set',),
                'REP-15': ('references',),
            },
            'extra_public': (),
        },
        'scaffolds': {
            'module': 'su2flow_ui.services.results_api.scaffolds', 'owner': 'SCF',
            'ops': {
                'SCF-01': ('kinds',), 'SCF-02': ('list',), 'SCF-03': ('get',), 'SCF-04': ('validate',),
                'SCF-05': ('construct_plane',), 'SCF-06': ('create',), 'SCF-07': ('set',),
                'SCF-08': ('rename',), 'SCF-09': ('duplicate',), 'SCF-10': ('remove',),
                'SCF-11': ('references',), 'SCF-12': ('sample',),
                'SCF-14': ('snap_point',),
            },
            'extra_public': ('register_reference_slot', 'detach_slot'),
        },
        'cell_selections': {
            'module': 'su2flow_ui.services.results_api.cell_selections', 'owner': 'CSL',
            'ops': {
                'CSL-01': ('condition_sources',), 'CSL-02': ('list',), 'CSL-03': ('get',),
                'CSL-04': ('validate',), 'CSL-05': ('create',), 'CSL-06': ('set',), 'CSL-07': ('rename',),
                'CSL-08': ('duplicate',), 'CSL-09': ('remove',), 'CSL-10': ('references',),
                'CSL-11': ('evaluate',), 'CSL-12': ('report',), 'CSL-13': ('export_cells',),
                'CSL-14': ('export_quantities',), 'CSL-15': ('describe',),
            },
            'extra_public': (),
        },
        'graphics': {
            'module': 'su2flow_ui.services.results_api.graphics', 'owner': 'GFX',
            'ops': {
                'GFX-01': ('kinds',), 'GFX-02': ('list',), 'GFX-03': ('get',), 'GFX-04': ('validate',),
                'GFX-05': ('create',), 'GFX-06': ('set',), 'GFX-07': ('rename',), 'GFX-08': ('duplicate',),
                'GFX-09': ('remove',), 'GFX-10': ('add_display_item',), 'GFX-11': ('set_display_item',),
                'GFX-12': ('remove_display_item',), 'GFX-13': ('set_time',),
                'GFX-15': ('value_range',),
                'GFX-17': ('inspect_effect',), 'GFX-18': ('render',),
                'GFX-19': ('probe',),
            },
            'extra_public': (),
        },
        'media': {
            'module': 'su2flow_ui.services.results_api.media', 'owner': 'GFX',
            'ops': {
                'MED-01': ('formats',), 'MED-02': ('list',), 'MED-03': ('get',),
                'MED-04': ('validate_screenshot',), 'MED-05': ('validate_video',),
                'MED-06': ('screenshot',), 'MED-07': ('record_video',), 'MED-08': ('rename',),
                'MED-09': ('remove',), 'MED-10': ('recipes', 'recipe'), 'MED-11': ('save_recipe',),
                'MED-12': ('apply_recipe',), 'MED-13': ('decode',),
            },
            'extra_public': (),
        },
        'expressions': {
            'module': 'su2flow_ui.services.results_api.expressions', 'owner': 'MON-EXPR',
            'ops': {
                'EXP-01': ('grammar',), 'EXP-02': ('symbols',), 'EXP-03': ('list',), 'EXP-04': ('get',),
                'EXP-05': ('validate',), 'EXP-06': ('create',), 'EXP-07': ('set',), 'EXP-08': ('rename',),
                'EXP-09': ('rename_output',), 'EXP-10': ('remove',), 'EXP-11': ('references',),
                'EXP-12': ('dependency_graph',), 'EXP-14': ('define_function',),
                'EXP-15': ('set_function',), 'EXP-16': ('remove_function',),
                'EXP-17': ('functions', 'function'),
            },
            'extra_public': ('register_reference_slot', 'detach_slot'),
        },
        'plots': {
            'module': 'su2flow_ui.services.results_api.plots', 'owner': 'PLOT',
            'ops': {
                'PLT-01': ('kinds',), 'PLT-02': ('list',), 'PLT-03': ('get',), 'PLT-04': ('validate',),
                'PLT-05': ('create',), 'PLT-06': ('set',), 'PLT-07': ('rename',), 'PLT-08': ('duplicate',),
                'PLT-09': ('remove',), 'PLT-10': ('series_options',), 'PLT-11': ('build_data',),
                'PLT-12': ('transform',), 'PLT-13': ('export_data',), 'PLT-14': ('export_image',),
                'PLT-17': ('import_curve',),
            },
            'extra_public': (),
        },
    },
}


def spec(facade: str, name: str) -> dict:
    return OP_TABLE[facade][name]


def methods(facade: str, name: str) -> tuple:
    """Every public method name the table requires of one sub-API."""
    out = []
    for names in OP_TABLE[facade][name]['ops'].values():
        out.extend(names)
    return tuple(out)
