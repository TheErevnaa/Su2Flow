"""Single-zone SU2 8.6.0 output names, independent of user-facing config text."""
from pathlib import PurePosixPath
import re


def mesh_output(case):
    """The mesh SU2_DEF writes. SU2 drops a known extension and adds .su2 (CConfig.hpp 5916-5928)."""
    name = str(case.get('MESH_OUT_FILENAME').value or 'mesh_out')
    for ending in ('.su2','.su2b','.cgns'):
        name = name.removesuffix(ending)
    return name+'.su2'


def restart_stem(name):
    # CConfig.hpp GetRestart_FileName and GetSolution_FileName, in this order.
    from .staging import portable
    stem = portable(name).removesuffix('.dat').removesuffix('.csv')
    if not stem or stem.endswith('/') or stem.rsplit('/',1)[-1] in ('.','..'):
        raise ValueError('Specify a filename before the .dat or .csv extension.')
    return portable(stem)


def restart_plan(case, warnings):
    if case.zone_scopes():
        return None
    outputs = case.get('OUTPUT_FILES').value or ()
    stem = restart_stem(case.get('RESTART_FILENAME').value or 'restart')
    extensions = []
    if 'RESTART' in outputs:
        extensions.append('.dat')
    if 'RESTART_ASCII' in outputs or 'CSV' in outputs:
        extensions.append('.csv')
    if len(extensions)>1:
        warnings.append('Load latest uses binary restarts first. Import ASCII results separately for their own output times.')
    return dict(prefix=stem,extensions=extensions)


def fixed_lift_stop(case):
    """What a stop leaves of a run with a fixed lift. SU2 saves a steady run at multiples of OUTPUT_WRT_FREQ
    (CFlowOutput.cpp 4137, default 250 in CConfig.cpp 3744-3765), and run_su2.stop_signal ends it at once."""
    outputs = list(case.get('OUTPUT_FILES').value or ())
    places = [i for i,name in enumerate(outputs) if name in ('RESTART','RESTART_ASCII','CSV')]
    steps = [int(n) for n in case.get('OUTPUT_WRT_FREQ').value or ()] if case.is_set('OUTPUT_WRT_FREQ') else []
    steps = steps or [250]
    begin = 'Fixed lift: Stop ends this run at once, because the solver does not react to a stop request here. '
    if not places:
        return begin+'No restart file is among OUTPUT_FILES, so a stopped run cannot be continued.'
    every = min(steps[min(i,len(steps)-1)] for i in places)
    if every >= int(case.get('ITER').value or 0):
        return begin+(f'The restart file is saved every {every} iterations (OUTPUT_WRT_FREQ), which this run does not reach. '
                      'A stopped run then keeps no restart file. Enter a smaller interval to keep one.')
    return begin+(f'The restart file is saved every {every} iterations (OUTPUT_WRT_FREQ). '
                  'The iterations after the last saved file are lost.')


def restart_extensions(report):
    spec=report.get('restart_output')
    if spec is None:
        return ('.dat','.csv')
    if not isinstance(spec,dict) or spec.get('prefix')!=restart_stem(report['restart']):
        raise ValueError('Invalid restart prefix in the run manifest.')
    extensions=spec.get('extensions')
    if extensions not in ([],['.dat'],['.csv'],['.dat','.csv']):
        raise ValueError('Invalid restart formats in the run manifest.')
    return extensions


def history_name(settings):
    """CConfig.hpp GetHistory_FileName for a single zone, from a Case or raw cfg values."""
    def value(key, default):
        if isinstance(settings, dict):
            return settings.get(key, default)
        return settings.get(key).value

    base = restart_stem(value('CONV_FILENAME','history') or 'history')
    if value('TIME_DOMAIN','NO') in (True,'YES') and value('RESTART_SOL','NO') in (True,'YES'):
        index = int(value('RESTART_ITER',0))
        if index < 0:
            raise ValueError('History requires a nonnegative RESTART_ITER.')
        base += f'_{index:05d}'
    return base + ('.dat' if value('TABULAR_FORMAT','CSV')=='TECPLOT' else '.csv')


def output_path(folder, name):
    """Accept ordinary files in real subdirectories of this run only."""
    from .staging import portable
    root = folder.resolve()
    path = root / portable(name)
    if path.is_symlink() or path.resolve()!=path or not path.is_file():
        raise ValueError(f'Missing or redirected output {name}.')
    return path


_FORMATS = {'PARAVIEW':'.vtu','PARAVIEW_ASCII':'.vtk','PARAVIEW_LEGACY':'.vtk',
            'TECPLOT_ASCII':'.dat','TECPLOT':'.szplt','CGNS':'.cgns','CSV':'.csv',
            'MESH':'.su2','MESH_BINARY':'.su2b','STL_ASCII':'.stl','PARAVIEW_MULTIBLOCK':'.vtm'}


def _valid_index(token, transient, start, stop):
    value = int(token)
    return token==format(value,'05d' if transient else '06d') and start<=value<stop


def destinations(case, files, inputs, warnings):
    """Plan direct outputs separately from eligibility for Load latest."""
    from .staging import portable
    restart = restart_plan(case,warnings)
    if restart is None:
        return {}
    history = history_name(case)
    transient = case.get('TIME_DOMAIN').value
    prefixes = {'RESTART_FILENAME': restart['prefix']} if restart['extensions'] else {}
    writers = {}
    occupied = {'manifest.json','run_su2.py','console.log','cancel.request','run-status.json'}
    occupied.update(name.casefold() for name in (*files,*inputs))
    parents = {parent.as_posix() for name in occupied for parent in PurePosixPath(name).parents}
    for fmt in case.get('OUTPUT_FILES').value or ():
        if fmt in ('CSV','RESTART_ASCII','RESTART'):
            key = 'RESTART_FILENAME'
            ext = '.dat' if fmt=='RESTART' else '.csv'
        else:
            surface = fmt.startswith('SURFACE_') or fmt=='STL_ASCII'
            key = 'SURFACE_FILENAME' if surface else 'VOLUME_FILENAME'
            ext = _FORMATS.get(fmt.removeprefix('SURFACE_'))
            if not ext:
                continue
            prefixes[key] = portable(case.get(key).value or ('surface' if surface else 'vol_solution'))
        base = prefixes[key].casefold()
        dest = (base,ext)
        if dest in writers:
            other,prev = writers[dest]
            if prev==fmt or {prev,fmt}=={'CSV','RESTART_ASCII'}:
                warnings.append(f'{prev} and {fmt} share {key}. Matching steps write the same file twice.')
                continue
            raise ValueError(f'{other} ({prev}) and {key} ({fmt}) would write the same {ext} file. '
                             'Choose distinct prefixes or one encoding per output.')
        writers[dest] = (key,fmt)
        parents.update(parent.as_posix() for parent in PurePosixPath(base).parents)
    parents.update(parent.as_posix() for parent in PurePosixPath(history.casefold()).parents)
    for key, name in [('CONV_FILENAME',history),*prefixes.items()]:
        for parent in PurePosixPath(name.casefold()).parents:
            if parent.as_posix() in occupied:
                raise ValueError(f'{key} directory conflicts with a staged file: {parent}')
    if history.casefold() in parents or any(x==history.casefold() or x.startswith(history.casefold()+'/') for x in occupied):
        raise ValueError(f'CONV_FILENAME could overwrite a staged file or folder: {history}')
    # Reserve the possible iteration range. Convergence can create a final
    # snapshot between scheduled writes, so divisibility alone is insufficient.
    start = int(case.get('RESTART_ITER').value) if transient and case.get('RESTART_SOL').value else 0
    stop = int(case.get('TIME_ITER' if transient else 'ITER').value or 0)
    principal = {base+ext:fmt for (base,ext),(_,fmt) in writers.items()} if not transient else {}
    for (base,ext),(key,fmt) in writers.items():
        overwrite = 'WRT_'+key.split('_')[0]+'_OVERWRITE'
        backups = not transient and case.get(overwrite).value is False
        index = r'_([0-9]{5,})' if transient else (r'(?:_([0-9]{6,}))?' if backups else '')
        prefix = re.escape(base)+index
        pattern = re.compile(prefix+re.escape(ext))
        candidates = occupied | parents | {history.casefold()}
        if backups:
            candidates.update(principal.keys()-{base+ext})
        for name in candidates:
            match = pattern.fullmatch(name)
            if not match:
                continue
            if index and match[1] and not _valid_index(match[1],transient,start,stop):
                continue
            if name==history.casefold():
                raise ValueError(f'CONV_FILENAME and {key} ({fmt}) would write the same {ext} file. Choose different prefixes.')
            if backups and match[1] and name in principal:
                raise ValueError(f'{overwrite}=NO can overwrite {principal[name]} with {fmt} at {name}.')
            if (key=='RESTART_FILENAME' and not transient and case.get('RESTART_SOL').value and name==base+ext
                    and base==restart_stem(case.get('SOLUTION_FILENAME').value or 'solution').casefold()):
                warnings.append('SOLUTION_FILENAME and RESTART_FILENAME are the same. The solver reads the copy in the run '
                                'folder and then replaces it. Your own file stays unchanged.')
                continue
            raise ValueError(f'{key} ({fmt}) could overwrite staged input or directory {name}.')
        if fmt=='PARAVIEW_MULTIBLOCK':
            from .multiblock import check_label
            for part in PurePosixPath(prefixes[key]).parts:
                check_label(part)
            # SU2 constructs one directory per snapshot and stores the internal
            # grid and all boundary datasets under its zone_0 subdirectory.
            reserved = re.compile(prefix+r'(?:/zone_0(?:/.*)?)?')
            nested = {p.casefold() for p in prefixes.values() if '/' in p and '/zone_0/' in p.casefold()}
            for name in occupied | {history.casefold()} | set(principal) | nested:
                match = reserved.fullmatch(name)
                if match and (not index or not match[1] or _valid_index(match[1],transient,start,stop)):
                    raise ValueError(f'PARAVIEW_MULTIBLOCK needs its own volume directory. Move the conflicting output or input {name}.')
            if backups:
                warnings.append('With WRT_VOLUME_OVERWRITE=NO, a multiblock index can reference both the final grid and an iteration copy. Select the numbered Internal.vtu for a single iteration.')
            if '/' in base:
                warnings.append('Nested PARAVIEW_MULTIBLOCK references are relative to the run folder. Check the paths in your VTM reader.')
    return dict(restart_output=restart, history_output=history, time_domain=bool(transient),
                **({'multiblock':True} if 'PARAVIEW_MULTIBLOCK' in (case.get('OUTPUT_FILES').value or ()) else {}),
                output_parents=sorted({name for name in [history,*prefixes.values()] if '/' in name}))


def recorded_history(folder):
    """Identify the exact history named by a verified direct-run configuration."""
    from hashlib import sha256
    import json
    try:
        manifest = output_path(folder,'manifest.json')
        cfg = output_path(folder,'case.cfg')
        if manifest.stat().st_size > 4194304 or cfg.stat().st_size > 8388608:
            return None
        data = json.loads(manifest.read_text(encoding='utf8'))
        raw = cfg.read_bytes()
        if (data['mode']!='direct' or data['version']!='8.6.0'
                or data['sha256']['case.cfg']!=sha256(raw).hexdigest()):
            return None
        values = {}
        for line in raw.decode('utf-8-sig').splitlines():
            key,sep,value = line.partition('%')[0].partition('=')
            if sep:
                if key.strip() in values or key.strip()=='CONFIG_LIST':
                    return None
                values[key.strip()] = value.strip()
        name = history_name(values)
        if data.get('history_output',name)!=name:
            return None
        return name
    except (ValueError,KeyError,TypeError,OSError,RecursionError):
        return None
