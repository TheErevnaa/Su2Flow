"""Serial periodic record check for supplied SU2_DEF sidecars. No geometry or BC inference."""
from io import BytesIO
from math import isfinite

from .mesh_export import NAME, ManualBoundaryCheck, encode


def translation_pair(case, ranks):
    """Return only an explicitly configured serial, single-zone planar translation."""
    if (ranks != 1 or case.zone_scopes() or case.get('MESH_FORMAT').value != 'SU2'
            or case.get('MARKER_ACTDISK').value):
        return None
    records = case.get('MARKER_PERIODIC').value or ()
    if len(records) != 1:
        return None
    record = records[0]
    if not record.marker or not record.partner or record.marker == record.partner:
        return None
    try:
        values = tuple(map(float, record.values))
    except (ValueError, TypeError, OverflowError):
        return None
    # SU2 stores the rotation centre, three angles, then the translation.
    if (len(values) != 9 or not all(map(isfinite, values)) or any(values[3:6])
            or values[8] or not any(values[6:8])):
        return None
    return record.marker, record.partner


def explicit_pairs(case, ranks):
    """Every pair of a serial single-zone case, for 2D or 3D, translation or rotation."""
    if (ranks != 1 or case.zone_scopes() or case.get('MESH_FORMAT').value != 'SU2'
            or case.get('MARKER_ACTDISK').value):
        return None
    pairs = []
    for record in case.get('MARKER_PERIODIC').value or ():
        try:
            values = tuple(map(float, record.values))
        except (ValueError, TypeError, OverflowError):
            return None
        if (not record.marker or not record.partner or record.marker == record.partner
                or len(values) != 9 or not all(map(isfinite, values)) or not any(values[3:9])):
            return None
        pairs.append((record.marker, record.partner))
    names = [name for pair in pairs for name in pair]
    return pairs if pairs and len(set(names)) == len(names) else None


def compare(mesh_name, sidecar_name, names, open_input):
    """Compare one supplied sidecar with the records SU2_DEF writes for a one-zone mesh.

    SU2 8.6.0 writes periodic markers like every other marker, in 2D and in 3D, so the
    layout does not depend on the transform or on the number of pairs.
    """
    with open_input(mesh_name) as mesh:
        expected = BytesIO(encode(mesh, periodic='any'))
    markers = set()
    with open_input(sidecar_name) as sidecar:
        for line in expected:
            if line.startswith(b'MARKER_TAG= '):
                markers.add(line[len(b'MARKER_TAG= '):-1].decode('utf8'))
            elif line == b'MARKER_ELEMS= 0\n':
                raise ValueError(f'Empty physical boundary in {mesh_name}.')
            supplied = sidecar.readline(len(line) + 1)
            if supplied != line and supplied != line[:-1] + b'\r\n':
                raise ValueError(f'{sidecar_name} does not match {mesh_name}. Regenerate it using the mesh deformation run.')
        if sidecar.read(1):
            raise ValueError(f'Unexpected extra data in {sidecar_name}.')
    absent = sorted(set(names) - markers)
    if absent:
        raise ValueError(f'Configured periodic boundaries are missing from {mesh_name}: {", ".join(absent)}.')


def zone_sidecar(index):
    """CConfig::GetMultizone_FileName applied to boundary.dat."""
    return f'boundary_{index}.dat'


def verify(pair, spec, open_input, *, native_fem):
    """Check the staged pair and all serial marker records, never rewriting the input.

    Call only with a pair from translation_pair and an explicit boundary.dat.
    A match cannot certify the translation, point coordinates or solver settings.
    """
    if native_fem:
        raise ManualBoundaryCheck('a high-order mesh')
    if 'mesh' not in spec:
        raise ManualBoundaryCheck('an unsupported mesh layout')
    if (not pair or len(pair) != 2
            or not all(pair) or pair[0] == pair[1]):
        raise ValueError('Expected one explicit periodic pair in a serial 2D mesh.')
    with open_input(spec['mesh']) as mesh:
        # Inspect NDIME during encoding, before consuming a 3D mesh's elements.
        expected = BytesIO(encode(mesh, periodic=True))
    with open_input(NAME) as sidecar:
        markers = set()
        for line in expected:
            if line.startswith(b'MARKER_TAG= '):
                markers.add(line[len(b'MARKER_TAG= '):-1].decode('utf8'))
            elif line == b'MARKER_ELEMS= 0\n':
                raise ValueError('Empty physical boundary in the periodic mesh.')
            # Bound the read even for a supplied file with no newline.
            supplied = sidecar.readline(len(line) + 1)
            if supplied != line and supplied != line[:-1] + b'\r\n':
                raise ValueError('boundary.dat does not match the staged periodic mesh. '
                                 'Regenerate it using the mesh deformation run for this mesh.')
        if sidecar.read(1):
            raise ValueError('Unexpected extra data in boundary.dat for the periodic mesh.')
    if not set(pair).issubset(markers):
        raise ValueError('Both configured periodic boundaries must exist in the staged mesh.')
