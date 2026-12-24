"""Register a per-user optional desktop handler. Never set the default application."""
from pathlib import Path
import sys

def register():
    import winreg
    base='Software\\Classes\\'
    prog='SU2Flow.FoamMesh'
    exe=Path(sys.executable).with_name('pythonw.exe')
    main=Path(__file__).resolve().with_name('main.py')
    program=main.parents[1]/'SU2Flow.exe'     # the self-contained Windows package
    if program.is_file():
        command=f'"{program}" "%1"'
    elif not exe.is_file() or not main.is_file():
        raise FileNotFoundError('Select the Python environment used to run SU2Flow.')
    else:
        command=f'"{exe}" "{main}" "%1"'
    def write(key,name,kind,data):
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER,base+key) as handle:
            winreg.SetValueEx(handle,name,0,kind,data)
            assert winreg.QueryValueEx(handle,name)[0]in (data,None) if kind==winreg.REG_NONE else winreg.QueryValueEx(handle,name)[0]==data
    write(prog,'',winreg.REG_SZ,'SU2Flow')
    write(prog+r'\Application','ApplicationName',winreg.REG_SZ,'SU2Flow')
    write(prog+r'\shell\open\command','',winreg.REG_SZ,command)
    for ext in ('.foammesh','.foamesh'):
        write(ext+r'\OpenWithProgids',prog,winreg.REG_NONE,b'')
    print('Verified SU2Flow OpenWithProgids for .foammesh and .foamesh')

if __name__=='__main__':
    import argparse
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--remove',action='store_true',help='Remove this Linux installation from Open With')
    args=parser.parse_args()
    if sys.platform.startswith('linux'):
        from su2flow.open_with import register as linux_register
        linux_register(args.remove)
    elif sys.platform=='win32' and not args.remove:
        register()
    else:
        parser.error('Use Windows for registration or Linux for registration and removal.')
