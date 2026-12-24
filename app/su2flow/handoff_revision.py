"""Immutable FoamMesh revisions selected by the saved project snapshot."""
from hashlib import sha256
import json
import re


STAMPS = ('exportedAt', 'checkedAt', 'producer', 'version', 'application', 'source', 'reason')


def content(document):
    """The description without what each press in FoamMesh writes anew: times and versions."""
    def bare(block, *names):
        return {k: v for k, v in (block or {}).items() if k not in names}
    manifest = bare(document['manifest'], 'producer')
    if isinstance(manifest.get('meshDetails'), dict):
        details = manifest['meshDetails'] = dict(manifest['meshDetails'])
        if isinstance(details.get('checkMesh'), dict):
            details['checkMesh'] = bare(details['checkMesh'], *STAMPS)
    return manifest, bare(document['provenance'], *STAMPS), bare(document.get('quality'), *STAMPS)


def same_revision(previous, incoming):
    """FoamMesh makes the revision from the mesh file alone. A new role on the same mesh keeps it."""
    if previous['provenance']['caseId'] != incoming['provenance']['caseId']:
        raise ValueError('This mesh belongs to another FoamMesh case. Open it in a new project.')
    old, new = previous['manifest']['mesh'], incoming['manifest']['mesh']
    if old['revision'] != new['revision']:
        return False
    if old.get('files') != new.get('files'):
        raise ValueError('FoamMesh reused this revision for a changed mesh. Make the mesh again in FoamMesh, '
                         'then press Open in SU2Flow.')
    return content(previous) == content(incoming)


def withdrawn_values(previous, incoming, case):
    """Only auto-filled reference data may expire when the source stops carrying it."""
    imported = previous.get('written', {})
    reference = ('REF_AREA', 'REF_LENGTH', 'REF_ORIGIN_MOMENT_X',
                 'REF_ORIGIN_MOMENT_Y', 'REF_ORIGIN_MOMENT_Z', 'AOA', 'SIDESLIP_ANGLE')
    return [key for key in reference if key in imported and key not in incoming
            and case.is_set(key, 'master') and case.get(key, 'master').raw == imported[key]]


def file_hash(path):
    digest = sha256()
    with path.open('rb') as source:
        for block in iter(lambda: source.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def stage(folder, info):
    """Bind the original encrypted export to this exact reviewed summary."""
    payload = dict(info, source_sha256=file_hash(folder / 'source.foammesh'))
    raw = json.dumps(payload, ensure_ascii=False, sort_keys=True, indent=2).encode('utf8')
    (folder / 'handoff-summary.json').write_bytes(raw)
    return sha256(raw).hexdigest()


def read_summary(base, digest, mesh_hash=None, *, required=False):
    if not isinstance(digest, str) or not re.fullmatch('[0-9a-f]{64}', digest):
        raise ValueError('Invalid handoff source digest.')
    folder = base / digest
    meta = folder / 'handoff-summary.json'
    if folder.is_symlink() or folder.resolve().parent != base.resolve() or meta.is_symlink():
        raise ValueError('Invalid handoff source location.')
    if not meta.is_file():
        if required:
            raise ValueError('Missing saved FoamMesh revision. Restore its SU2Inputs folder.')
        return None
    raw = meta.read_bytes()
    if required and sha256(raw).hexdigest() != digest:
        raise ValueError('Saved FoamMesh revision summary checksum mismatch.')
    stored = json.loads(raw)
    name = stored['filename']
    if not re.fullmatch(r'[A-Za-z0-9_.+-]+\.su2', name, re.I):
        raise ValueError('Invalid handoff mesh filename.')
    expected = stored['manifest']['mesh']['files'][name]['sha256']
    if required:
        for path, checksum in ((folder / name, expected),
                               (folder / 'source.foammesh', stored.pop('source_sha256'))):
            if path.is_symlink() or not path.is_file() or file_hash(path) != checksum:
                raise ValueError('Saved FoamMesh revision file mismatch: ' + path.name)
        stored['_revision_digest'] = digest
    elif digest != expected:
        raise ValueError('Saved handoff does not match its mesh folder.')
    if mesh_hash is not None and mesh_hash != expected:
        raise ValueError('Saved FoamMesh revision does not match the embedded mesh.')
    return stored
