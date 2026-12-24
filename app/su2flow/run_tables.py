"""Read numeric SU2 CSV results and printed multizone summaries."""
from pathlib import Path
from collections import Counter
import csv
import os
import stat
import math
import re
import numpy as np
from core.result_data import columns

from . import zone_history, propulsion_history, equivalent_area, turbo_profiles, hicks_gradients, ffd_gradients, constraint_history
from . import inverse_pressure


def tables(root):
    if root is None:
        return []
    raw,tecplot=_discover(root)
    return [*raw,*zone_history.views(root,names_only=True),*propulsion_history.views(root),
            *equivalent_area.views(root),*tecplot,*turbo_profiles.views(root),
            *hicks_gradients.views(root,raw),*constraint_history.views(root,names_only=True),
            *inverse_pressure.offered(root)]


def _regular_entry(entry):
    # Never follow links, Windows junctions or other reparse points in run outputs.
    if entry.is_symlink():
        return False
    if os.name == "nt":
        return not entry.stat(follow_symlinks=False).st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT
    return True


def _history_dat(path, root, configured=None):
    if path.parent != root and not path.name.startswith('history'):
        from .output_names import recorded_history
        if path.relative_to(root).as_posix()!=(configured() if configured else recorded_history(root)):
            return False
    with path.open('rb') as stream:
        return stream.readline(64).strip() == b'VARIABLES = \\'


def _discover(root, *, csv=True, dat=True):
    """Share one directory walk between ordinary CSVs and Tecplot histories."""
    base = Path(root).resolve(strict=True)
    from functools import lru_cache
    from .output_names import recorded_history
    @lru_cache(maxsize=1)
    def configured():
        return recorded_history(base)
    pending = [base]
    raw, histories = [], []
    while pending:
        folder = pending.pop()
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    try:
                        if not _regular_entry(entry):
                            continue
                        if entry.is_dir(follow_symlinks=False):
                            pending.append(Path(entry.path))
                        elif entry.is_file(follow_symlinks=False):
                            filename = os.path.normcase(entry.name)
                            if csv and filename.endswith('.csv'):
                                raw.append(Path(entry.path).relative_to(base).as_posix())
                            elif dat and filename.endswith('.dat') and _history_dat(Path(entry.path),base,configured):
                                histories.append(Path(entry.path).relative_to(base).as_posix())
                    except OSError:
                        continue
        except OSError:
            if folder == base:
                raise
    return sorted(raw), sorted(histories)


def csv_tables(root):
    return [] if root is None else _discover(root,dat=False)[0]


class PositionedHistory(dict):
    """Every occurrence of a repeated history label retains its physical column."""


def tecplot_tables(root):
    return _discover(root,csv=False)[1]


def _selected_table(root, name):
    """Match the exact on-disk components without rescanning unrelated designs."""
    if root is None or not isinstance(name,str):
        return None
    parts = name.split('/')
    if any(part in ('', '.', '..') for part in parts):
        return None
    if not (os.path.normcase(name).endswith('.csv') or name.endswith('.dat')):
        return None
    base = Path(root).resolve(strict=True)
    path = base
    try:
        for i, part in enumerate(parts):
            with os.scandir(path) as entries:
                entry = next((e for e in entries if e.name == part), None)
                if entry is None or not _regular_entry(entry):
                    return None
                if i < len(parts)-1:
                    if not entry.is_dir(follow_symlinks=False):
                        return None
                elif not entry.is_file(follow_symlinks=False):
                    return None
                path = Path(entry.path)
        if path.resolve(strict=True) != path:
            return None
        if name.endswith('.dat') and not _history_dat(path,base):
            return None
        return path
    except OSError:
        return None


def positioned_history(path):
    """Decode SU2 history.dat and repeated history columns. Leave ordinary CSVs to the shared reader."""
    with Path(path).open(encoding='utf-8-sig',newline='') as stream:
        tecplot=Path(path).suffix=='.dat'
        if tecplot and stream.readline(64).strip()!='VARIABLES = \\':
            raise ValueError('Expected an SU2 TECPLOT history.')
        reader=csv.reader((line for line in stream if line.strip() and not line.lstrip().startswith('%')),
                          skipinitialspace=True)
        fields=[field.strip() for field in next(reader,[])]
        if fields and not fields[-1]:
            fields.pop()
        counts=Counter(fields)
        repeated=len(counts)!=len(fields)
        if not tecplot and (not fields or not repeated or
                not set(fields).intersection(('Inner_Iter','Outer_Iter','Time_Iter','Cur_Time'))):
            return None
        if not fields or not all(fields):
            raise ValueError('Empty history column name.')
        names=[f'{key} · column {i}' if counts[key]>1 else key
               for i,key in enumerate(fields,1)]
        # SU2 emits both rms[W] (z-velocity) and rms[w] (omega) in 3D SST.
        if len(set(names))!=len(names):
            raise ValueError('Ambiguous history labels after adding column positions.')
        rows=[]
        for row in reader:
            if len(row)==len(names)+1 and not row[-1].strip():
                row.pop()
            if len(row)!=len(names):
                raise ValueError(f'Incomplete history at row {reader.line_num}.')
            if any('_' in token for token in row):
                raise ValueError(f'Invalid history value at row {reader.line_num}.')
            rows.append([float(token) for token in row])
        if not rows:
            raise ValueError('No results found')
        values=np.asarray(rows)
        values[~np.isfinite(values)]=np.nan
        return (PositionedHistory if repeated else dict)(zip(names,values.T))


def read(root,name):
    if root is not None and name==inverse_pressure.TITLE:
        return inverse_pressure.read(root)
    if root is not None and isinstance(name,str) and name.startswith(constraint_history.PREFIX) and not name.endswith(('.csv','.dat')):
        view=constraint_history.views(root,name).get(name)
        if view is None:
            raise ValueError('The recorded constraint or project history changed. Refresh the run tables.')
        return view
    if root is not None and isinstance(name,str) and name.startswith(hicks_gradients.PREFIX) and not name.endswith('.csv'):
        return hicks_gradients.read(root,name)
    if root is not None and isinstance(name,str) and name.startswith(turbo_profiles.PREFIX) and not name.endswith('.csv'):
        data=turbo_profiles.views(root,name=name).get(name)
        if data is None:
            raise ValueError('This turbomachinery table is unavailable or incomplete. Refresh the run tables.')
        return data
    if root is not None and isinstance(name,str) and (name==equivalent_area.MATRIX or
            (name.startswith(equivalent_area.PREFIX) and name.endswith('°'))):
        data=equivalent_area.views(root,name=name).get(name)
        if data is not None:
            return data
    if root is not None and isinstance(name,str) and name.startswith(propulsion_history.PREFIXES):
        data=propulsion_history.views(root,name=name).get(name)
        if data is not None:
            return data
    if root is not None and isinstance(name,str) and name.startswith(zone_history.TITLE) and not name.endswith('.csv'):
        data=zone_history.views(root).get(name)
        if data is not None:
            return data
    path=_selected_table(root,name)
    if path is None:
        raise ValueError('Select a table listed in this run.')
    if name.endswith('.dat'):
        return positioned_history(path)
    try:
        return ffd_gradients.annotate(root, name, columns(path))
    except ValueError:
        positioned=positioned_history(path)
        if positioned is None:
            raise
        return positioned

def _zero_static_temperatures(data):
    """Match SU2 8.6 turbo histories only, before slicing the requested page."""
    if not {"Time_Iter","Outer_Iter","Inner_Iter"}.issubset(data):
        return []
    result=[]
    for key,values in data.items():
        if not re.fullmatch(r"Temperature(?:In|Out)_[1-9]\d*(?:\[\d+\])?",key):
            continue
        total=data.get("Tot"+key)
        if total is None or len(total)!=len(values):
            continue
        finite=np.isfinite(values)
        if np.any(finite & np.isfinite(total) & (total!=0)) and np.all(values[finite]==0):
            result.append(key)
    return result


_STATIC_WARNING="SU2 8.6.0 reported only zeros for some static temperatures. Verify these fields before use."
_INLET_WARNING="Sens_Vin is zero. For a velocity inlet, check the first inlet by finite differences before optimization."


def _zero_inlet_sensitivities(data):
    """A converged SU2 8.6 velocity-inlet adjoint can report zero for a nonzero derivative."""
    if not {"Time_Iter","Outer_Iter","Inner_Iter"}.issubset(data):
        return []
    affected=[]
    for key,values in data.items():
        match=re.fullmatch(r"Sens_Vin(\[\d+\])?",key)
        if not match:
            continue
        suffix=match[1] or ""
        if "Sens_Pout"+suffix not in data:
            continue
        if not any(all(k+suffix in data for k in group)
                   for group in (("Sens_Geo","Sens_Temp"),("rms[A_P]","rms[A_U]"))):
            continue
        if len(values)>1 and np.all(values==0):
            affected.append(key)
    return affected


def page(root,name,offset=0,limit=500):
    if type(offset) is not int or offset<0 or type(limit) is not int or not 1<=limit<=5000:
        raise ValueError('Use a nonnegative offset and 1 to 5000 rows.')
    data=read(root,name)
    result=dict(name=name,rows=len(next(iter(data.values()))),offset=offset,
                columns={k:[float(v) if math.isfinite(v) else None for v in a[offset:offset+limit]]
                         for k,a in data.items()})
    if isinstance(data,hicks_gradients.Profile):
        result['gradient_profile']=data.metadata
    if isinstance(data,ffd_gradients.Projection):
        result['ffd_components']=data.ffd_components[offset:offset+limit]
        result['ffd_fields']=list(ffd_gradients.preview_fields(data))
    if isinstance(data,constraint_history.History):
        result['constraint_history']=data.metadata
    if isinstance(data,inverse_pressure.Comparison):
        result['inverse_pressure']=data.metadata
    if isinstance(data,equivalent_area.Profile):
        result['equivalent_area']=dict(data.metadata,difference=[
            float(value) if math.isfinite(value) else None for value in data.difference[offset:offset+limit]])
        if data.metadata['target_status']!='matched':
            result.setdefault('warnings',[]).append(data.metadata['note'])
    if 'Cp_Diff' in data and np.any(data['Cp_Diff']==0):
        result.setdefault('warnings',[]).append(inverse_pressure.CAUTION)
    affected=_zero_static_temperatures(data)
    if affected:
        result.setdefault('warnings',[]).append(_STATIC_WARNING)
        result['zeroStaticTemperatureColumns']=affected
    inlet=_zero_inlet_sensitivities(data)
    if inlet:
        result.setdefault("warnings",[]).append(_INLET_WARNING)
        result["zeroInletSensitivityColumns"]=inlet
    return result

def summary(data):
    rows=len(next(iter(data.values())))
    if isinstance(data,constraint_history.History):
        return data.summary()
    if isinstance(data,inverse_pressure.Comparison):
        info=data.metadata
        return (f"{info['marker']} · {rows} points · Target minus computed Cp · "
                f"Sum of contributions {info['reconstructed']:.10g} · Final Cp_Diff {info['reported']:.10g}")
    if isinstance(data,hicks_gradients.Profile):
        info=data.metadata
        return (f"{info['marker']} · {info['side']} · {rows} bump{'s' if rows!=1 else ''} · xk from DV_PARAM · "
                f"Raw {info['objective']} gradient · VARIABLE starts at 0")
    if isinstance(data,turbo_profiles.Profile):
        note=f'{rows} rows · {len(data)} columns · SU2 spanwise output'
        if 'Temperature[K]' in data and np.all(data['Temperature[K]']==0):
            note+=' · SU2 reported only zeros for static temperature. Verify that field before use.'
        return note
    affected=_zero_static_temperatures(data)
    warning=' · '+_STATIC_WARNING+' '+', '.join(affected) if affected else ''
    if 'Cp_Diff' in data and np.any(data['Cp_Diff']==0):
        warning+=' · '+inverse_pressure.CAUTION
    inlet=_zero_inlet_sensitivities(data)
    if inlet:
        warning+=' · '+_INLET_WARNING
        if inlet!=['Sens_Vin']:
            warning+=' '+', '.join(inlet)
    if isinstance(data,PositionedHistory):
        return f'{rows} rows · {len(data)} columns · Repeated labels show the original column number, starting at 1.'+warning
    if equivalent_area.PRESSURE in data:
        note=f'{rows} stations · Cp uses freestream pressure. SU2 uses a zero target if TargetEA.dat is absent.'
        if isinstance(data,equivalent_area.Profile):
            note+=' '+data.metadata['note']+' Differences are raw, before objective filtering.'
        return note
    if 'GRADIENT' in data and 'VARIABLE' in data:
        grad=data['GRADIENT']
        if not np.isfinite(grad).all():
            return f'{rows} variables · nonfinite gradient values'
        peak=int(np.argmax(np.abs(grad)))
        largest=data['VARIABLE'][peak]
        if isinstance(data,ffd_gradients.Projection):
            count=len({entry['design_variable'] for entry in data.ffd_components})
            label=data.ffd_components[peak]['label']
            return (f"{count} DV{'s' if count!=1 else ''} · {rows} component{'s' if rows!=1 else ''} · "
                    f"gradient norm {np.linalg.norm(grad):.8g} · largest magnitude {label} (ID {largest:g})")
        return f'{rows} variables · gradient norm {np.linalg.norm(grad):.8g} · largest absolute component at variable {largest:g}'
    if 'Report' in data and any(k.startswith('Net Thrust (') for k in data):
        return f"{rows} propulsion report{'s' if rows!=1 else ''} · {len(data)-1} values per report · solver units"
    return f"{rows} row{'s' if rows!=1 else ''} · {len(data)} numeric column{'s' if len(data)!=1 else ''}"+warning


def evaluation_ids(data):
    values=data.get('EVALUATION')
    if values is None or not len(values):
        raise ValueError('Select a project history with EVALUATION values.')
    if any(not math.isfinite(v) or v<1 or int(v)!=v for v in values):
        raise ValueError('Evaluation IDs must be positive integers.')
    ids=list(map(int,values))
    if len(set(ids))!=len(ids):
        raise ValueError('Duplicate evaluation IDs prevent a unique comparison.')
    return ids


def compare(data,baseline=None,target=None,constraints=()):
    """Compare reported values without assuming an objective direction or convergence."""
    ids=evaluation_ids(data)
    baseline=ids[0] if baseline is None else baseline
    target=ids[-1] if target is None else target
    if any(type(v) is not int or v not in ids for v in (baseline,target)):
        raise ValueError('Choose evaluation IDs listed in this project history.')
    a,b=ids.index(baseline),ids.index(target)
    def finite(x):
        return float(x) if math.isfinite(x) else None
    rows=[]
    for field,values in data.items():
        if field=='EVALUATION':
            continue
        before,after=finite(values[a]),finite(values[b])
        delta=finite(after-before) if before is not None and after is not None else None
        percent=finite(delta/abs(before)*100) if before and delta is not None else None
        rows.append(dict(field=field,baseline=before,target=after,change=delta,percent=percent))
    checks=[]
    for constraint in constraints:
        field=constraint['field']
        op=constraint['op']
        bound=constraint['bound']
        value=finite(data[field][b]) if field in data else None
        matched=None
        if value is not None:
            matched={'>':value>bound,'<':value<bound,'=':value==bound,
                     '>=':value>=bound,'<=':value<=bound,'==':value==bound}.get(op)
        check=dict(field=field,op=op,bound=bound,value=value,met=matched)
        if field not in data:
            check['unavailable']='missing_column'
        elif value is None:
            check['unavailable']='nonfinite'
        if 'slsqp' in constraint:
            meta=constraint['slsqp']
            signed=None
            if value is not None:
                raw=bound-value if op=='<' else value-bound
                signed=finite(raw*meta['multiplier'])
            check['slsqp']=dict(meta,kind='residual' if op=='=' else 'margin',signed=signed)
        checks.append(check)
    return dict(evaluations=ids,baseline=baseline,target=target,rows=rows,constraints=checks)


def design_bounds(root):
    import json
    manifest=Path(root)/'manifest.json'
    if manifest.is_symlink() or not manifest.is_file():
        return []
    try:
        data=json.loads(manifest.read_text(encoding='utf-8-sig'))
        if not isinstance(data,dict) or data.get('mode')!='optimization':
            return []
        bounds=data.get('constraints')
        if not isinstance(bounds,list):
            return []
        result=[]
        for index,c in enumerate(bounds,1):
            if not (isinstance(c,dict) and isinstance(c.get('field'),str)
                    and isinstance(c.get('op'),str) and type(c.get('bound')) in (int,float)
                    and math.isfinite(c['bound'])):
                continue
            check=dict(field=c['field'],op=c['op'],bound=c['bound'])
            record=constraint_history._record(c)
            if record and data.get('version')=='8.6.0' and not data.get('errors'):
                scale=constraint_history._scale(data,index,record)
                if scale is not None:
                    check['slsqp']=dict(multiplier=scale,active=scale!=0,
                                        effective_op=data['targets']['constraints'][index-1]['effective_op'])
            result.append(check)
        return result
    except (OSError,ValueError,OverflowError):
        return []


def comparison(root,baseline=None,target=None):
    report=compare(read(root,'history_project.csv'),baseline,target,design_bounds(root))
    return comparison_context(root,report)


def comparison_context(root,report):
    from . import design_values
    report['optimizer']=termination(root)
    report['solver_status']=solver_status(root)
    report['design_variables']=design_values.comparison(root,report)
    return report


def solver_status(root):
    """Run-wide observations only. Individual criteria belong to run.convergence."""
    import json
    unknown=dict(state='unknown',limit_reached=None,
                 message='Solver status unavailable. Check Solver convergence.')
    path=Path(root)/'run-status.json'
    try:
        if path.is_symlink() or not path.is_file():
            return unknown
        with path.open('rb') as stream:
            payload=stream.read(1024*1024+1)
        if len(payload)>1024*1024:
            return unknown
        data=json.loads(payload)
    except (OSError,ValueError,RecursionError):
        return unknown
    if not isinstance(data,dict) or data.get('versions')!=['8.6.0']:
        return unknown
    limits=data.get('limits')
    if (not isinstance(limits,list) or any(x not in ('solver','optimizer') for x in limits)
            or type(data.get('exit_code')) is not int or type(data.get('cancelled')) is not bool):
        return unknown
    state='cancelled' if data['cancelled'] else 'failed' if data['exit_code'] else 'completed'
    reached='solver' in limits
    status=dict(state=state,limit_reached=reached)
    counts=data.get('solver_reports')
    if (isinstance(counts,dict) and all(type(counts.get(k)) is int and 0<=counts[k]<=10**9
                                       for k in ('converged','limited'))
            and bool(counts['limited'])==reached):
        status['reports']={k:counts[k] for k in ('converged','limited')}
        detail=f"Solver reports · {counts['converged']} converged · {counts['limited']} reached a limit."
    elif reached:
        detail='Solver limit reached in this run. Check Solver convergence.'
    else:
        detail='No solver limit recorded. Check Solver convergence for individual solves.'
    status['message']=('' if state=='completed' else f'Run {state}. ')+detail
    return status


def termination(root):
    from .run_su2 import optimizer_summary
    return optimizer_summary(root)


def termination_note(summary):
    parts=[summary.get('termination','')]
    if 'function_value' in summary:
        parts.append(f"Final optimizer value (scaled) {summary['function_value']:.12g}")
    for key in ('iterations','function_evaluations','gradient_evaluations'):
        if key in summary:
            parts.append(f"{summary[key]} {key.replace('_',' ')}")
    return ' · '.join(filter(None,parts))


def station_candidate(data):
    if not data or {'DESIGN_VARIABLE','VARIABLE','EVALUATION'}.intersection(data):
        return False
    return all(len(v)==1 for v in data.values()) and any(re.fullmatch(r'STATION[1-9][0-9]*_.+',k) for k in data)


def station_profile(root,name,baseline=None):
    """Reshape one SU2_GEO evaluation without inferring coordinates from station IDs."""
    data=read(root,name)
    if not station_candidate(data):
        raise ValueError('Choose a single SU2 geometry evaluation.')
    metrics={}
    ids=set()
    for field,values in data.items():
        found=re.fullmatch(r'STATION([1-9][0-9]*)_(.+)',field)
        if found:
            number=int(found[1])
            ids.add(number)
            value=float(values[0])
            metrics.setdefault(found[2],{})[number]=value if math.isfinite(value) else None
    if not metrics or {'STATION','LOCATION'}.intersection(metrics):
        raise ValueError('Expected unambiguous SU2 geometry station quantities.')
    ids=sorted(ids)
    result={'STATION':ids}
    config=(Path(root)/name).parent/'config_GEO.cfg'
    if config.is_file() and not config.is_symlink() and config.resolve().is_relative_to(Path(root).resolve()):
        with config.open(encoding='utf-8-sig',errors='replace') as f:
            lines=[line.partition('%')[0].strip() for line in f]
        specs=[line.split('=',1)[1] for line in lines if re.match(r'^GEO_LOCATION_STATIONS\s*=',line)]
        if len(specs)==1:
            try:
                positions=[float(v) for v in specs[0].strip(' ()').split(',')]
            except ValueError:
                positions=[]
            if len(positions)==len(ids) and ids==list(range(1,len(ids)+1)) and all(map(math.isfinite,positions)):
                result['LOCATION']=positions
    for quantity,samples in metrics.items():
        result[quantity]=[samples.get(i) for i in ids]
    report=dict(name=name,rows=len(ids),columns=result)
    if baseline is None:
        return report
    if baseline==name:
        raise ValueError('Choose a different baseline geometry evaluation.')
    previous=station_profile(root,baseline)['columns']
    locations=result.get('LOCATION')
    if (not locations or locations!=previous.get('LOCATION') or len(set(locations))!=len(ids)
            or set(result)!=set(previous)):
        raise ValueError('Station comparison requires matching quantities and unique, identical locations.')
    if _geometry_settings(root,name)!=_geometry_settings(root,baseline):
        raise ValueError('Station geometry, boundaries or measurement settings differ between designs.')
    for key in tuple(result):
        if key in ('LOCATION','STATION'):
            continue
        if 'BASE_'+key in result or 'DELTA_'+key in result:
            raise ValueError('Ambiguous station metric names.')
        result['BASE_'+key]=previous[key]
        change=[]
        for a,b in zip(previous[key],result[key],strict=True):
            delta=b-a if a is not None and b is not None else None
            change.append(delta if delta is not None and math.isfinite(delta) else None)
        result['DELTA_'+key]=change
    report['baseline']=baseline
    return report


def _geometry_settings(root,name):
    config=(Path(root)/name).parent/'config_GEO.cfg'
    keys={'GEO_DESCRIPTION','GEO_MARKER','SYSTEM_MEASUREMENTS','REF_DIMENSIONALIZATION',
          'GEO_ORIENTATION','GEO_BOUNDS','GEO_WATERLINE_LOCATION','GEO_STATIONS'}
    settings={}
    if config.is_symlink() or not config.resolve().is_relative_to(Path(root).resolve()):
        raise ValueError('Choose a local geometry configuration.')
    with config.open(encoding='utf-8-sig') as stream:
        for line in stream:
            key,sep,value=line.partition('%')[0].partition('=')
            key=key.strip()
            if sep and key in keys:
                if key in settings:
                    raise ValueError('Duplicate geometry setting '+key)
                settings[key]=value.strip()
    return settings

