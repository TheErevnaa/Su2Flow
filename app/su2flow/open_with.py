"""Optional per-user Linux registration. Never write mimeapps.list."""
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from xml.etree import ElementTree as ET

APP = 'su2flow-foammesh'
MIME = 'application/x-foammesh'
EXTENSIONS = ('*.foammesh','*.foamesh')


def _quote(path):
    value = str(path)
    if any(c in value for c in '\n\r\t'):
        raise ValueError('Use an installation path without control characters.')
    for char in ('\\','"','$','`'):
        value = value.replace(char,'\\'+char)
    return '"' + value.replace('\\','\\\\').replace('%','%%') + '"'


def _types(data):
    found = {}
    dirs = os.environ.get('XDG_DATA_DIRS') or '/usr/local/share:/usr/share'
    for directory in (data, *map(Path,dirs.split(':'))):
        cache = directory/'mime/globs2'
        if not directory.is_absolute() or not cache.is_file():
            continue
        for line in cache.read_text(encoding='utf8').splitlines():
            parts = line.split(':')
            if len(parts)<3 or parts[2].lower() not in EXTENSIONS:
                continue
            mime = parts[1]
            if not re.fullmatch(r'application/[a-zA-Z0-9.+_-]+',mime) or mime in (
                    'application/octet-stream','application/zip','application/json'):
                raise ValueError('This extension already has a generic or unsupported type. Use File → Load Mesh.')
            found.setdefault(parts[2].lower(),mime)
    return found


def _xml(patterns):
    doc = ET.Element('mime-info',xmlns='http://www.freedesktop.org/standards/shared-mime-info')
    item = ET.SubElement(doc,'mime-type',type=MIME)
    ET.SubElement(item,'comment').text = 'FoamMesh handoff'
    for pattern in patterns:
        ET.SubElement(item,'glob',pattern=pattern)
    return ET.tostring(doc,encoding='utf-8',xml_declaration=True)


def register(remove=False):
    base = Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share')
    if not base.is_absolute():
        raise ValueError('Use an absolute XDG_DATA_HOME.')
    for name in ('update-mime-database','update-desktop-database'):
        if not shutil.which(name):
            raise FileNotFoundError(f'{name} is required. Install shared-mime-info and desktop-file-utils.')
    root = Path(__file__).resolve().parents[2]
    entry = root/'app/main.py'
    icon = root/'branding/SU2Flow.png'
    launcher = base/'applications'/(APP+'.desktop')
    package = base/'mime/packages'/(APP+'.xml')
    if not entry.is_file() or not icon.is_file():
        raise FileNotFoundError('Use the installed SU2Flow application.')
    owner = 'X-SU2Flow-Handler=' + str(entry).replace('\\','\\\\')
    if launcher.is_symlink() or package.is_symlink():
        raise ValueError('Refusing to replace a redirected application file.')
    if launcher.exists() and owner not in launcher.read_text(encoding='utf8').splitlines():
        raise ValueError('A different installation owns the launcher. Unregister it first.')
    if package.exists() and (not launcher.exists() or package.read_bytes() not in
            [_xml(EXTENSIONS), *(_xml([e]) for e in EXTENSIONS)]):
        raise ValueError('Unexpected MIME definition. Original file preserved.')
    prior = {p:p.read_bytes() if p.exists() else None for p in (launcher,package)}
    if remove and not launcher.exists():
        return
    if remove:
        changes = {launcher:None,package:None}
    else:
        mappings = _types(base)
        missing = [e for e in EXTENSIONS if e not in mappings]
        types = sorted({mappings.get(e,MIME) for e in EXTENSIONS})
        command = f'{_quote(sys.executable)} {_quote(entry)} %f'
        text = ('[Desktop Entry]\nType=Application\nName=SU2Flow\nTerminal=false\nStartupWMClass=SU2Flow\n'
                f'Exec={command}\nIcon={icon.as_posix().replace(chr(92),chr(92)*2)}\n'
                f'MimeType={";".join(types)};\n{owner}\n')
        changes = {launcher:text.encode(),package:prior[package] or (_xml(missing) if missing else None)}

    def refresh():
        if package.parent.exists():
            subprocess.run(['update-mime-database',str(base/'mime')],check=True)
        subprocess.run(['update-desktop-database',str(launcher.parent)],check=True)

    def write(files):
        for path,content in files.items():
            if content is None:
                path.unlink(missing_ok=True)
            else:
                path.parent.mkdir(parents=True,exist_ok=True)
                path.write_bytes(content)

    try:
        write(changes)
        refresh()
    except Exception:
        write(prior)
        refresh()
        raise
    print('Removed SU2Flow Open With registration.' if remove else f'Registered {launcher}')
