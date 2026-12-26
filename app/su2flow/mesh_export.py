"""Physical-boundary sidecar required by the SU2 8.6.0 direct mesh writers."""
from io import BytesIO, TextIOWrapper

NAME = 'boundary.dat'


class ManualBoundaryCheck(ValueError):
    """The staged mesh uses a layout outside automatic sidecar verification."""


def plan(case, ranks, inputs, warnings):
    outputs = case.get('OUTPUT_FILES').value or ()
    if not any(fmt in outputs for fmt in ('MESH','MESH_BINARY')):
        return {}
    if 'MESH' in outputs:
        warnings.append('ASCII mesh export can round coordinates and change subsequent solutions. '
                        'Prefer MESH_BINARY for numerical replay.')
    if case.zone_scopes():
        from .periodic_export import zone_sidecar
        zones = case.zone_scopes()
        names = [zone_sidecar(i) for i in range(len(zones))]
        if ranks == 1 and all(name in inputs for name in names) and all(
                case.get('MESH_FORMAT', z).value == 'SU2' for z in zones):
            return dict(zone_mesh_boundaries=names)
        missing = [name for name in names if name not in inputs]
        warnings.append('Multizone mesh output requires separate boundary files of the mesh deformation run for each zone.'
                        + (f' Missing: {", ".join(missing)}.' if missing else ' Verify that they match each mesh.'))
        return {}
    ordinary = (case.get('MESH_FORMAT').value=='SU2' and ranks==1
                and not case.get('MARKER_PERIODIC').value and not case.get('MARKER_ACTDISK').value)
    if NAME in inputs:
        if ordinary:
            return dict(verify_mesh_boundary=True)
        if case.get('MARKER_PERIODIC').value:
            from .periodic_export import explicit_pairs, translation_pair
            pair = translation_pair(case, ranks)
            if pair:
                return dict(periodic_boundary_pair=list(pair))
            pairs = explicit_pairs(case, ranks)
            if pairs:
                return dict(periodic_boundary_pairs=[list(p) for p in pairs])
        warnings.append('Using the supplied boundary.dat for mesh export. Verify that it matches this mesh.')
        return {}
    if not ordinary:
        raise ValueError('MESH and MESH_BINARY need the matching boundary.dat of the mesh deformation run. Add it in Solver package for this mesh.')
    return dict(mesh_boundary=NAME)


def _records(stream):
    for line in stream:
        text=line.partition('%')[0].strip()
        if text:
            yield text


def _take(rows, key):
    name,sep,value=next(rows,'').partition('=')
    if not sep or name.strip()!=key or not value.strip():
        raise ValueError(f'Expected {key} in the boundary data.')
    return value.strip()


def encode(source, *, periodic=False):
    """Match CPhysicalGeometry.cpp for serial physical markers, preserving node order."""
    with TextIOWrapper(source,encoding='utf-8-sig') as text:
        rows=_records(text)
        dim=points=None
        for row in rows:
            key,sep,value=row.partition('=')
            if not sep:
                continue
            key=key.strip()
            if key=='NZONE' and int(value)!=1:
                if periodic:
                    raise ManualBoundaryCheck('multiple mesh zones')
                raise ValueError('Expected one mesh zone.')
            if key=='NDIME':
                dim=int(value)
                if periodic is True and dim == 3:
                    raise ManualBoundaryCheck('a 3D periodic mesh')
            if key=='NPOIN':
                points=int(value)
            if key=='NMARK':
                count=int(value)
                break
        else:
            raise ValueError('Missing NMARK for mesh export.')
        if dim not in (2,3) or not points or points<0 or count<1:
            raise ValueError('Invalid physical mesh counts.')
        output=BytesIO()
        output.write(f'NMARK= {count}\n'.encode())
        names=set()
        for _ in range(count):
            tag=_take(rows,'MARKER_TAG')
            size=int(_take(rows,'MARKER_ELEMS'))
            if periodic and tag == 'SEND_RECEIVE':
                raise ManualBoundaryCheck('SEND_RECEIVE boundaries')
            if (tag in names or tag=='SEND_RECEIVE' or len(tag.encode())>64 or size<0
                    or any(c.isspace() or not c.isprintable() for c in tag)):
                raise ValueError(f'Unsupported physical boundary for boundary.dat: {tag!r}.')
            names.add(tag)
            output.write(f'MARKER_TAG= {tag}\nMARKER_ELEMS= {size}\nSEND_TO= 0\n'.encode())
            for i in range(size):
                record=next(rows,'').split()
                if periodic and record[:1] == ['1']:
                    raise ManualBoundaryCheck('vertex communication records')
                width=({'3':2} if dim==2 else {'5':3,'9':4}).get(record[0] if record else '')
                if not width or len(record) not in (width+1,width+2):
                    raise ValueError(f'Invalid boundary element {i} on {tag}.')
                nodes=list(map(int,record[1:width+1]))
                if min(nodes)<0 or max(nodes)>=points or len(set(nodes))!=width:
                    raise ValueError(f'Invalid boundary connectivity on {tag}.')
                output.write(('\t'.join(map(str,[record[0],*nodes,i]))+'\n').encode())
        if any(row.partition('=')[0].strip() in ('MARKER_TAG','NMARK','IZONE') for row in rows):
            raise ValueError('Unexpected extra boundaries or zones in the mesh.')
        return output.getvalue()


def _verify_layouts(report, spec, open_input):
    """Periodic layouts beyond one planar translation, and one sidecar per zone."""
    from .periodic_export import compare
    if report.get('periodic_boundary_pairs'):
        names = [name for pair in report['periodic_boundary_pairs'] for name in pair]
        jobs = [('', spec.get('mesh'), NAME, names)]
    else:
        zones = spec.get('zones', {})
        meshes = [z['mesh'] for z in zones.values()]
        jobs = [(f'{scope} · ', z['mesh'] if meshes.count(z['mesh']) == 1 else None, name,
                 [m for left, right, _ in z['periodic'] for m in (left, right)])
                for (scope, z), name in zip(zones.items(), report['zone_mesh_boundaries'])]
        if len(jobs) != len(report['zone_mesh_boundaries']):
            jobs = [('', None, 'boundary files', [])]
    done = []
    for label, mesh, name, markers in jobs:
        try:
            if report.get('native_fem') or mesh is None:
                raise ManualBoundaryCheck('a high-order mesh' if report.get('native_fem') else
                                          'several zones in one mesh file')
            compare(mesh, name, markers, open_input)
            done.append(name)
        except ManualBoundaryCheck as exc:
            report['warnings'].append(f'{label}Check the supplied {name} manually for {exc}.')
    if done:
        report['boundary_records_verified'] = done


def generate(report, spec, open_input):
    if report.get('periodic_boundary_pairs') or report.get('zone_mesh_boundaries'):
        _verify_layouts(report, spec, open_input)
        return None
    if report.get('periodic_boundary_pair'):
        from .periodic_export import verify
        try:
            verify(report['periodic_boundary_pair'], spec, open_input, native_fem=report.get('native_fem'))
        except ManualBoundaryCheck as exc:
            report['warnings'].append(
                f'Check the supplied boundary.dat manually for {exc}. '
                'Automatic periodic checks cover only serial 2D physical line boundaries.')
        else:
            report['periodic_boundary_records_verified'] = True
        return None
    verify = report.get('verify_mesh_boundary')
    if not verify and report.get('mesh_boundary')!=NAME:
        return None
    if verify and report.get('native_fem'):
        report['warnings'].append('Check boundary.dat manually for this finite element mesh.')
        return None
    if report.get('native_fem') or 'mesh' not in spec:
        raise ValueError('Supply the boundary.dat of a mesh deformation run for this mesh.')
    with open_input(spec['mesh']) as stream:
        expected = encode(stream)
    if not verify:
        return expected
    # Compare with serial SU2_DEF output, allowing CRLF without rewriting the input.
    with open_input(NAME) as stream:
        limit = len(expected) + expected.count(b'\n')
        supplied = stream.read(limit + 1)
    if len(supplied)>limit or supplied.replace(b'\r\n',b'\n')!=expected:
        raise ValueError('boundary.dat does not match the records of the mesh deformation run for the staged mesh. '
                         'Regenerate it with the mesh deformation run or omit it to generate the records automatically.')
    return None
