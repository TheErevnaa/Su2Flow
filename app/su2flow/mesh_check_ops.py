"""Read-only geometry commands for multizone meshes, coupled surfaces and periodic pairs."""


def _context(window):
    from su2_results import active
    from .interface_checks import snapshot
    if not active(window):
        raise ValueError('Load an SU2 mesh in this project first.')
    if window.su2_document.pending:
        raise ValueError('Apply or revert pending desktop edits first.')
    return list(window.su2_blocks), list(window.su2_geometry[1].zones), snapshot(window.su2_document.session.case)


def _scopes(spec, count):
    from .interface_checks import scope_of
    return [scope_of(spec, i, count) for i in range(count)]


def zone_quality(names, zones, spec, non_orth=70., skew=4., settings=None):
    """The checks of mesh.quality for every zone, without the long face and cell lists."""
    from .face_quality import diagnostics
    if any(type(v) not in (int, float) for v in (non_orth, skew)):
        raise ValueError('Enter numbers for both thresholds.')
    rows = []
    for name, zone, scope in zip(names, zones, _scopes(spec, len(zones))):
        own = dict((settings or {}).get(scope) or {}, periodic=spec['periodic'].get(scope, ()), us=spec.get('us', {}).get(scope, False))
        d = diagnostics(zone, non_orth, skew, **own)
        row = {k: d[k] for k in ('cells', 'faces', 'points', 'patches', 'dimension', 'missing', 'orphan', 'repeated',
                                 'nonmanifold', 'duplicate_cells', 'nonpositive', 'reversed_winding', 'degenerate',
                                 'minimum', 'maximum', 'max_nonorthogonal', 'max_skew')}
        row.update(region=name, scope=scope, flagged_cells=len(d['flagged_cells']),
                   reversed_cells=len(d['orientation']['cells']['flip']),
                   reversed_boundary_faces=d['orientation']['flips'],
                   periodic_unmatched=sum(not p['matched'] for p in d['periodic']))
        rows.append(row)
    return dict(zones=rows, linked=all(r['scope'] for r in rows))


def periodic(names, zones, spec):
    from .periodic import advisories, audit
    from .interface_checks import computed
    from .periodic_sector import audit as sectors
    rows = []
    for name, zone, scope in zip(names, computed(zones, spec), _scopes(spec, len(zones))):
        pairs = spec['periodic'].get(scope, ())
        motion = spec['motion'].get(scope)
        rows.append(dict(region=name, scope=scope, pairs=audit(zone, pairs),
                         sectors=sectors(zone, pairs, motion), advisories=advisories(zone, pairs)))
    return dict(zones=rows)


def coupled(names, zones, spec):
    from .interface_checks import check_disks, check_interfaces, computed
    zones, scopes = computed(zones, spec), _scopes(spec, len(zones))
    return dict(interfaces=check_interfaces(zones, spec),
                actuator_disks=[dict(region=name, pairs=check_disks(zone, spec['disks'].get(scope, ())))
                                for name, zone, scope in zip(names, zones, scopes)],
                limits='Initial geometry only. SU2 8.6.0 sets no limit on gaps or face sizes.')


def commands(window):
    async def run(fn, *extra):
        from .volume_service import beside
        names, zones, spec = _context(window)
        source = window.su2_geometry
        found = await beside(fn, names, zones, spec, *extra)
        if window.su2_geometry is not source:
            raise ValueError('The mesh changed. Repeat the check.')
        return found

    async def quality_zones(non_orth=70., skew=4.):
        from .desktop_orientation import settings
        case = window.su2_document.session.case
        own = {scope: settings(case, scope) for scope in case.zone_scopes() or ['master']}
        return await run(zone_quality, non_orth, skew, own)

    async def interfaces():
        return await run(coupled)

    async def pairs():
        return await run(periodic)

    rows = lambda: dict(type='array', items=dict(type='object'))

    def describe(fn, text, properties, **arguments):
        fn._su2_contract = arguments
        fn._su2_result = dict(type='object', description=text, properties=properties)
        return fn
    return {
        'mesh.quality_zones': describe(
            quality_zones, 'One summary per mesh zone. scope is null when no configuration is linked to the zone.',
            dict(zones=rows(), linked=dict(type='boolean')),
            non_orth=dict(type='number', nullable=False, description='Internal face angle threshold in degrees, 1 to 180.'),
            skew=dict(type='number', nullable=False, description='Skewness threshold, 0.1 to 100.')),
        'mesh.interfaces': describe(
            interfaces, 'Geometry of every zone interface and actuator disk in the configuration. Advisory.',
            dict(interfaces=rows(), actuator_disks=rows(), limits=dict(type='string'))),
        'mesh.periodic': describe(
            pairs, 'Match, sector and scale checks of every MARKER_PERIODIC pair in each zone.', dict(zones=rows())),
    }
