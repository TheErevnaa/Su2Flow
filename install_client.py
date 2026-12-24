"""Install this source distribution in a local virtual environment."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import venv

ROOT = Path(__file__).resolve().parent
TESTED = (3,11)


def check_python():
    if sys.version_info < TESTED or sys.maxsize < 2**32:
        raise SystemExit('Use 64-bit Python 3.11.')
    if sys.version_info[:2] != TESTED:
        print(f'SU2Flow is tested with Python 3.11. This is {sys.version_info[0]}.{sys.version_info[1]}, '
              'and some packages may have no build for it.', flush=True)


def verify(root=ROOT):
    records = json.loads((root/'SHA256.json').read_text(encoding='utf8'))
    if not records:
        raise ValueError("Empty package inventory")
    mismatches = []
    for name, digest in records.items():
        target = (root/name).resolve()
        if not target.is_relative_to(root) or not target.is_file() or hashlib.sha256(target.read_bytes()).hexdigest()!=digest:
            mismatches.append(name)
    if mismatches:
        raise ValueError(f"Missing or changed package files: {mismatches[:8]}")
    print(f"Matched {len(records)} packaged files", flush=True)


def launcher(root, env):
    """Create only a local launcher. No registry, Start menu or desktop edits."""
    if sys.platform=='win32':
        command = """
$ErrorActionPreference = 'Stop'
$root = (Get-Location).Path
$path = Join-Path $root 'SU2Flow.lnk'
$shortcut = (New-Object -ComObject WScript.Shell).CreateShortcut($path)
$shortcut.TargetPath = Join-Path $root '.venv/Scripts/pythonw.exe'
$shortcut.Arguments = '"'+(Join-Path $root 'app/main.py')+'"'
$shortcut.WorkingDirectory = $root
$shortcut.IconLocation = (Join-Path $root 'branding/SU2Flow.ico')+',0'
$shortcut.Description = 'SU2Flow desktop'
$shortcut.Save()
"""
        subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',command],
                       cwd=root,check=True)
    else:
        def quoted(path):
            text = str(path).replace('%','%%')
            for char in ('\\','"','`','$'):
                text = text.replace(char, '\\'+char)
            return '"' + text.replace('\\','\\\\') + '"'
        path = root/'SU2Flow.desktop'
        # X11 desktops match the window to this entry by its class, the Qt application name.
        path.write_text('[Desktop Entry]\nType=Application\nName=SU2Flow\nComment=Desktop for SU2 8.6.0\n'
                        'Terminal=false\nCategories=Science;Engineering;\nStartupWMClass=SU2Flow\n'
                        f'Exec={quoted(env/"bin/python")} {quoted(root/"app/main.py")} %f\n'
                        f'Icon={root/"branding/SU2Flow.png"}\n',encoding='utf8',newline='\n')
        path.chmod(0o755)
        (root/'SU2Flow.sh').chmod(0o755)  # some unpackers drop the flag


OFFER = '''
Add SU2Flow to the "Open with" list of FoamMesh files (.foammesh and .foamesh)?
The button Open in SU2Flow in FoamMesh then finds this copy of SU2Flow.
SU2Flow does not become the default program for these files. The entry is for your user account only.
'''


def open_with(answer, python, root=ROOT):
    """Register only after a clear yes. answer is True, False or None (ask when somebody can answer)."""
    command = [str(python), str(root/'app/register_open_with.py')]
    if answer is None and sys.stdin is not None and sys.stdin.isatty():
        try:
            answer = input(OFFER+'Type y for yes. Enter means no: ').strip().lower() in ('y','yes')
        except EOFError:
            answer = False
    if not answer:
        print('SU2Flow was not added to the "Open with" list of FoamMesh files. To add it later, run:\n    '
              +subprocess.list2cmdline(command), flush=True)
        return False
    if subprocess.run(command).returncode:
        print('SU2Flow is installed, but it could not be added to the "Open with" list. See the message above. '
              'To try again, run:\n    '+subprocess.list2cmdline(command), flush=True)
        return False
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    offer = parser.add_mutually_exclusive_group()
    offer.add_argument('--open-with',action='store_const',const=True,
                       help='Add SU2Flow to the "Open with" list of FoamMesh files without asking')
    offer.add_argument('--no-open-with',dest='open_with',action='store_const',const=False,
                       help='Do not add it and do not ask')
    parser.add_argument('--verify-files',action='store_true',help='Only check package file hashes')
    args = parser.parse_args()
    verify()
    if args.verify_files:
        return
    check_python()
    env = ROOT/'.venv'
    if not env.exists():
        try:
            venv.create(env, with_pip=True)
        except (OSError,subprocess.CalledProcessError) as exc:
            raise SystemExit(f'Cannot create {env}. On Debian and Ubuntu install python3.11-venv, delete that '
                             f'folder and run setup again. {exc}') from exc
    python = env/('Scripts/python.exe' if sys.platform=='win32' else 'bin/python')
    if not (env/'pyvenv.cfg').is_file() or not python.is_file():
        raise RuntimeError("Cannot find the package virtual environment. Extract to a fresh folder.")
    subprocess.run([python, '-m', 'pip', 'install', '-r', ROOT/'app/requirements.txt'], check=True)
    subprocess.run([python, '-m', 'pip', 'check'], check=True)
    subprocess.run([python, ROOT/'app/main.py', '--check-install'], check=True)
    launcher(ROOT, env)
    open_with(args.open_with, python)


if __name__=='__main__':
    main()
