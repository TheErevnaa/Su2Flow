"""Read what SU2Flow saved before its packages and names were changed. Nothing old is written or deleted.

Every old name that is still read stands here. The one exception is OLD_MESH_DISPLAY_SCAFFOLD_NAME in graphic_kind.py.
"""
import os
import re

OLD_NAMESPACE = b'https://foamflow.org'
NAMESPACE = b'urn:su2flow:project'
OLD_SCENE_KEY = 'foamflowScene'                      # in the camera JSON of a saved scene
OLD_DESIGN_RECORD = 'foamflowDesignRecord'           # HDF5 attribute of the batch table
OLD_MATERIAL_NOTE = ' by OpenFOAM'               # in a note of a copied library entry
OLD_MATERIAL_SPEC = 'foamflow.user_material_spec/1'  # "format" of a material specification kept by a script

# A comment, CDATA or instruction is passed over whole, so only real tags are looked at.
_PIECE = re.compile(rb'''<!--.*?-->|<!\[CDATA\[.*?\]\]>|<\?.*?\?>|<[A-Za-z_](?:[^<>"']|"[^"]*"|'[^']*')*>''', re.S)
_ATTRIBUTE = re.compile(rb'''([^\s=<>"']+)(\s*=\s*)(["'])(.*?)\3''', re.S)


def adopt_environment(environ=None):
    """A FOAMFLOW_ variable counts as the SU2FLOW_ variable while the new one is not set."""
    environ = os.environ if environ is None else environ
    for name in [n for n in environ if n.upper().startswith('FOAMFLOW_')]:
        environ.setdefault('SU2FLOW_'+name[9:], environ[name])


def project_xml(text):
    """The saved configuration in the present namespace. Accepts bytes or text.

    Only namespace declarations change. Names, notes and paths the user typed stay byte for byte."""
    data = text.encode('utf-8') if isinstance(text, str) else bytes(text)
    if OLD_NAMESPACE not in data:
        return data

    def attribute(m):
        name, sign, quote, value = m.groups()
        ours = value == OLD_NAMESPACE and (name == b'xmlns' or name.startswith(b'xmlns:'))
        return name+sign+quote+(NAMESPACE if ours else value)+quote

    def piece(m):
        tag = m.group()
        return tag if OLD_NAMESPACE not in tag or tag[:2] in (b'<!', b'<?') else _ATTRIBUTE.sub(attribute, tag)
    return _PIECE.sub(piece, data)


def adopt_window_settings(make=None):
    """Copy dialog sizes and Results choices once. The old store can belong to FoamFlow, so it stays."""
    if make is None:
        from PySide6.QtCore import QSettings as make
    new = make('SU2Flow', 'SU2Flow')
    if new.value('adopted_older_settings') is not None:
        return 0
    old, copied = make('FOAMFlow', 'FOAMFlow'), 0
    for key in old.allKeys():
        if key.startswith(('dialog_geometry', 'results')) and not new.contains(key):
            new.setValue(key, old.value(key))
            copied += 1
    new.setValue('adopted_older_settings', 1)
    return copied
