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


def known(window):
    """(title, series) of the charts by kind of value. Series that belong to no monitor are drawn in them."""
    shown=getattr(window,'su2_monitor_data',None)
    data=shown[1] if shown else {}
    result=[]
    for title in GROUPS:
        names=list(data.get(title,()))
        if title==GROUPS[0]:
            names+=[n for n in probes(window.su2_document.session) if n not in names]
        elif not names and title in GROUPS:
            names=[n for n in COEFFICIENTS if n.startswith('CM')==(title==GROUPS[2])]
        result.append((title,None))
        result+=[(title,n) for n in names]
    return result


def choices(window):
    """(title, series) of every chart, series None for the whole chart: one for each value of a monitor, then the rest."""
    from . import monitor_display
    session,data=window.su2_document.session,(getattr(window,'su2_monitor_data',None) or (None,{}))[1]
    drawn=monitor_display.arrange(session,data)
    planned=monitor_display.layout(session)
    result=[]
    for title in dict.fromkeys([*(chart.title for chart in planned),*(t for t in drawn if t not in GROUPS)]):
        result.append((title,None))
        result+=[(title,name) for name in drawn.get(title,())]
    taken={raw for chart in planned for raw in chart.raw}
    for title,name in known(window):
        left=[n for t,n in known(window) if t==title and n is not None and n not in taken]
        if left and (name is None or name in left):
            result.append((title,name))
    return result


def set_show(window,ident,show):
    if type(show) is not bool:
        raise ValueError('Show must be true or false.')
    from . import monitor_display
    match=[c for c in choices(window) if ident==(c[0] if c[1] is None else c[1])]
    old=[c for c in known(window) if ident==(c[0] if c[1] is None else c[1])]
    match=list(dict.fromkeys([*match,*old,*monitor_display.aliases(window.su2_document.session,old)]))
    if not match:
        raise ValueError(f'{ident!r} is not a monitor chart. Use '+', '.join(GROUPS)+
                         ', a chart title such as Forces - Drag, a monitor name or a coefficient such as CD.')
    off=hidden(window)
    before=set(off)
    for item in match:
        off.discard(item) if show else off.add(item)
    if off!=before:
        redraw(window)
    return dict(id=ident,show=show,hidden=sorted({title if name is None else name for title,name in off}))


def hides(window,title):
    return (title,None) in hidden(window)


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
        from . import monitor_display
        session=window.su2_document.session
        wanted=visible(monitor_display.arrange(session,groups),hidden(window))
        held=window._monitorDock._widget._monitors
        waiting={chart.title for chart in monitor_display.layout(session)} if getattr(
            getattr(window,'su2_job',None),'active',False) else set()
        for title,monitor in list(held.items()):
            # A chart keeps the lines it was built with, so a changed set of series needs a new one.
            if isinstance(monitor,charts.Monitor) and getattr(monitor,'su2_series',None)!=tuple(wanted.get(title,())):
                if getattr(monitor,'su2_series',None) is None and (title in wanted or title in waiting and not hides(window,title)):
                    continue            # it was opened at the start of the run and has no line yet
                del held[title]
                monitor.deleteChart()
        draw(window,index,wanted)
        for title,series in wanted.items():
            if isinstance(held.get(title),charts.Monitor):
                held[title].su2_series=tuple(series)
        monitor_display.sort(window,[*wanted,*(t for t in held if t not in wanted)])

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
    from . import plot_choice
    case=window.su2_document.session.case
    off,plots,rest=hidden(window),plot_choice.record(case),plot_choice.record_off(case)
    averages=plot_choice.record_averages(case)
    if not off and not plots and not rest and not averages:
        return display
    if not isinstance(display,dict):
        display=dict(point=display)
    if plots:
        display=dict(display,**{plot_choice.RECORD:plots})
    if rest:
        display=dict(display,**{plot_choice.OFF_RECORD:rest})
    if averages:
        display=dict(display,**{plot_choice.AVERAGE_RECORD:averages})
    return dict(display,hidden_charts=sorted([title,name or ''] for title,name in off)) if off else display


def restored(window,display):
    rows=display.get('hidden_charts',[]) if isinstance(display,dict) else []
    if not isinstance(rows,list) or not all(isinstance(r,list) and len(r)==2 and isinstance(r[0],str)
                                            and isinstance(r[1],str) for r in rows):
        raise ValueError('Invalid saved chart visibility.')
    from . import input_folder,plot_choice
    plots=plot_choice.read(display.get(plot_choice.RECORD,[]) if isinstance(display,dict) else [])
    rest=plot_choice.read_off(display.get(plot_choice.OFF_RECORD,[]) if isinstance(display,dict) else [])
    averages=plot_choice.read_averages(display.get(plot_choice.AVERAGE_RECORD,[]) if isinstance(display,dict) else [])
    input_folder.restored(window,display)
    if averages:
        setattr(window.su2_document.session.case,plot_choice.AVERAGE,averages)
    if plots:
        setattr(window.su2_document.session.case,plot_choice.NAME,plots)
    if rest:
        setattr(window.su2_document.session.case,plot_choice.OFF,rest)
    off={(title,name or None) for title,name in rows}
    if off:                         # a project of an earlier version names the charts by kind of value
        from .monitor_display import aliases
        off|=set(aliases(window.su2_document.session,off))
    window.su2_hidden_charts=off
