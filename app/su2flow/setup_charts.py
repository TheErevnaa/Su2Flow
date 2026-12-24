"""Show or hide the SU2 monitor charts. Data stays in the run history."""
GROUPS=('Pressure probes','Force coefficients','Moment coefficients')
COEFFICIENTS=('CD','CL','CSF','CFx','CFy','CFz','CMx','CMy','CMz')


def hidden(window):
    found=getattr(window,'su2_hidden_charts',None)
    if found is None:
        found=window.su2_hidden_charts=set()
    return found


def visible(groups,off):
    """The chart groups without the hidden titles and series."""
    result={}
    for title,data in groups.items():
        series={k:v for k,v in data.items() if (title,k) not in off}
        if (title,None) not in off and series:
            result[title]=series
    return result


def probes(session):
    names=[]
    for scope in session.case.scopes():
        records=session.case.get('CUSTOM_OUTPUTS',scope).value
        for item in records if isinstance(records,(tuple,list)) else ():
            expression=str(getattr(getattr(item,'expression',''),'text',getattr(item,'expression',''))).strip()
            if getattr(item,'type',None)=='Probe' and expression=='PRESSURE':
                names.append(item.name)
    return list(dict.fromkeys(names))


def choices(window):
    """(title, series) of every chart, series None for the whole chart."""
    shown=getattr(window,'su2_monitor_data',None)
    data=shown[1] if shown else {}
    result=[]
    for title in GROUPS:
        names=list(data.get(title,()))
        if title==GROUPS[0]:
            names+=[n for n in probes(window.su2_document.session) if n not in names]
        elif not names:
            names=[n for n in COEFFICIENTS if n.startswith('CM')==(title==GROUPS[2])]
        result.append((title,None))
        result+=[(title,n) for n in names]
    return result


def set_show(window,ident,show):
    if type(show) is not bool:
        raise ValueError('Show must be true or false.')
    match=[c for c in choices(window) if ident==(c[0] if c[1] is None else c[1])]
    if not match:
        raise ValueError(f'{ident!r} is not an SU2 monitor chart. Use '+', '.join(GROUPS)+
                         ', a pressure probe name or a coefficient such as CD.')
    off=hidden(window)
    before=set(off)
    for item in match:
        off.discard(item) if show else off.add(item)
    if off!=before:
        redraw(window)
    return dict(id=ident,show=show,hidden=sorted(title if name is None else name for title,name in off))


def redraw(window):
    held=getattr(window,'su2_monitor_data',None)
    if held:
        from . import desktop_monitor_charts
        desktop_monitor_charts.update(window,*held)


def install(cls):
    """Filter the groups on their way to the original Monitor charts."""
    from . import desktop_monitor_charts as charts
    draw,clear=charts.update,charts.clear
    if getattr(draw,'su2_visibility',False):
        return

    def update(window,index,groups):
        window.su2_monitor_data=(index,groups)
        wanted=visible(groups,hidden(window))
        held=window._monitorDock._widget._monitors
        for title,monitor in list(held.items()):
            # A chart keeps the lines it was built with, so a changed set of series needs a new one.
            if isinstance(monitor,charts.Monitor) and getattr(monitor,'su2_series',None)!=tuple(wanted.get(title,())):
                del held[title]
                monitor.deleteChart()
        draw(window,index,wanted)
        for title,series in wanted.items():
            if isinstance(held.get(title),charts.Monitor):
                held[title].su2_series=tuple(series)

    def clear_all(window):
        window.__dict__.pop('su2_monitor_data',None)
        clear(window)

    update.su2_visibility=True
    charts.update,charts.clear=update,clear_all
    reset=cls._resetForReload

    def forget(window,*args,**kwargs):
        window.__dict__.pop('su2_hidden_charts',None)
        window.__dict__.pop('su2_monitor_data',None)
        return reset(window,*args,**kwargs)
    cls._resetForReload=forget


def saved(window,display):
    """Add the hidden charts and the case input folder to the display record of a project."""
    from . import input_folder
    display=input_folder.saved(window,display)
    off=hidden(window)
    if not off:
        return display
    if not isinstance(display,dict):
        display=dict(point=display)
    return dict(display,hidden_charts=sorted([title,name or ''] for title,name in off))


def restored(window,display):
    rows=display.get('hidden_charts',[]) if isinstance(display,dict) else []
    if not isinstance(rows,list) or not all(isinstance(r,list) and len(r)==2 and r[0] in GROUPS
                                            and isinstance(r[1],str) for r in rows):
        raise ValueError('Invalid saved chart visibility.')
    from . import input_folder
    input_folder.restored(window,display)
    window.su2_hidden_charts={(title,name or None) for title,name in rows}
