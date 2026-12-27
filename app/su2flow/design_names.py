"""Settings that the optimization scripts of SU2 8.6.0 need as text in case.cfg.

SU2 has a default for each of them, but its Python scripts take them straight from the file and stop without
the line. References are to SU2_PY. The lines go only into the copy of a run or package, never into the project.
"""
import re

from core.su2model.package import mesh_file_name

# Key -> value that SU2 itself uses without the line (CConfig.cpp 2374-2428).
DEFAULTS={
    'MESH_FILENAME':'mesh.su2',             # SU2/io/config.py 876, state.py 261. The scripts need the full file name.
    'CONV_FILENAME':'history',              # SU2/run/direct.py 73, adjoint.py 77
    'SOLUTION_FILENAME':'solution',         # SU2/io/state.py 269, tools.py 1198
    'SOLUTION_ADJ_FILENAME':'solution_adj', # SU2/io/state.py 270, tools.py 1232
    'RESTART_FILENAME':'restart',           # SU2/run/direct.py 84, tools.py 1197
    'RESTART_ADJ_FILENAME':'restart_adj',   # SU2/run/adjoint.py 83, tools.py 1231
    'RESTART_SOL':'NO',                     # SU2/io/state.py 284
    'TABULAR_FORMAT':'CSV',                 # SU2/opt/project.py 503, eval/gradients.py
}


def complete(case,files,errors,warnings):
    """Add the missing lines to case.cfg of an optimization and name them in the review."""
    lines={key:value for key,value in DEFAULTS.items() if not case.is_set(key)}
    fmt=case.get('MESH_FORMAT').value
    zones=case.zone_scopes()
    if fmt in ('BOX','RECTANGLE'):
        errors.append('MESH_FORMAT / The optimization moves the points of a mesh file. The solver makes this mesh itself, '
                      'so there is no file. Load a mesh file.')
        return
    if zones and 'MESH_FILENAME' in lines and all('MESH_FILENAME' in case.keys(zone) for zone in zones):
        errors.append('MESH_FILENAME / The optimization scripts of SU2 deform one mesh file that holds all zones. '
                      'This case has a mesh file for each zone. Use one mesh file with all zones.')
        return
    text=files['case.cfg']
    name=mesh_file_name(case.get('MESH_FILENAME').value,fmt)
    if 'MESH_FILENAME' in lines:
        lines['MESH_FILENAME']=name
    elif name!=case.get('MESH_FILENAME').value:
        # SU2 adds the ending itself. The scripts look for a file with exactly the written name.
        text=re.sub(rb'(?im)^([ \t]*MESH_FILENAME[ \t]*=)[^\r\n]*',
                    lambda match:match[1]+b' '+name.encode('utf8'),text)
        warnings.append(f'MESH_FILENAME / The copy for this run names the mesh file in full, {name}. Your project stays as it is.')
    if lines:
        end=b'\r\n' if b'\r\n' in text else b'\n'
        if text and not text.endswith(b'\n'):
            text+=end
        text+=b''.join(f'{key}= {value}'.encode('utf8')+end for key,value in lines.items())
        warnings.append('The optimization scripts read these settings, which your project leaves out. The copy for this run gets '
                        'the default values: '+', '.join(f'{key}= {value}' for key,value in lines.items())+
                        '. Your project stays as it is.')
    files['case.cfg']=text


def first_adjoint(case,scope,files,name,extras,warnings):
    """RESTART_SOL belongs to the direct run. In an adjoint SU2 would also ask for the result of an earlier adjoint."""
    from .output_names import restart_stem
    stem=restart_stem(case.get('SOLUTION_ADJ_FILENAME',scope).value or 'solution_adj')
    if any(str(extra).startswith(stem) for extra in extras or ()):
        return                                      # a continued adjoint: its file was added
    name=name if 'RESTART_SOL' in case.keys(scope) else 'case.cfg'
    files[name]=re.sub(rb'(?im)^([ \t]*RESTART_SOL[ \t]*=)[^\r\n]*',rb'\1 NO',files[name])
    warnings.append(f'{scope} / RESTART_SOL / This setting is YES in your project, for the direct run. An adjoint would then also '
                    f'read the result of an earlier adjoint run, so the copy for this run gets NO. To continue an earlier '
                    f'adjoint, add its file {stem}… under Additional files.')
