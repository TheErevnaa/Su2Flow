"""Link the original scene text actors to saved SU2 report records."""
from functools import wraps
import weakref

from su2flow_ui.view.results.graphics import report_annotation as annotations

_IDS = 'su2ReportIds'
_session = None


def _window():
    from su2flow_ui.app import app
    return app.window if getattr(app.window, 'su2_document', None) is not None else None


def _project():
    from su2flow_ui.coredb import coredb
    global _session
    db = coredb.CoreDB() if coredb.loaded() else None
    if _session is None or _session() is not db:
        annotations._values.clear()
        annotations._live.clear()
        _session = weakref.ref(db) if db is not None else None
    return db


def _records():
    from su2flow_ui.base.report.report import ReportManager
    if _project() is None:
        return {}
    return {str(item.uuid):item for item in (*ReportManager.getReportDefinitions(),
                                             *ReportManager.getFunctionObjectReports())}


def _find(records, name, item):
    ids = item.get(_IDS)
    if isinstance(ids, dict) and name in ids:
        # Once bound, deleting and recreating a name must not retarget a scene.
        return records.get(str(ids[name]))
    return next((r for r in records.values() if r.name == name), None)


def _summary(record, override=None):
    if record is None:
        return annotations.NOT_COMPUTED
    from .quantity_provenance import record_options, summary
    kind, options = record_options(record)
    if override is not None and override[0] == record.name:
        options = dict(options,lastValue=override[1])
    return str(summary(_window(),kind,options,cached=True) or annotations.NOT_COMPUTED)


def _expand(item, records, override=None):
    text = str(item.get('text',''))
    def replace(match):
        name = match.group(1).strip()
        return _summary(_find(records,name,item),override)
    for name in annotations.names(text):
        if text == f'{name}: {annotations.token(name)}':
            record = _find(records,name,item)
            label = record.name if record else name
            return f'{label}: {_summary(record,override)}'
    return annotations.TOKEN_RE.sub(replace,text)


def _apply(graphic, manager, records, override=None):
    actors = getattr(manager, '_textAnnotations', {}) or {}
    count = 0
    changed = False
    for index,item in enumerate(annotations._texts(graphic)):
        actor = actors.get(f'text-{index}')
        if actor is None or not annotations.names(item.get('text','')):
            continue
        count += 1
        text = _expand(item,records,override)
        if actor.GetInput() != text:
            actor.SetInput(text)
            changed = True
    return count, changed


def refresh(override=None):
    if _window() is None or _project() is None or not annotations._live:
        return 0
    records = _records()
    changed = 0
    for key,(scene_ref,graphic_ref) in list(annotations._live.items()):
        manager, graphic = scene_ref(), graphic_ref()
        if manager is None or graphic is None:
            annotations._live.pop(key,None)
            continue
        _, updated = _apply(graphic,manager,records,override)
        if updated:
            annotations._render(manager)
            changed += 1
    return changed


def preserve(previous, items):
    """Match unchanged placements before falling back to text and original order."""
    from collections import defaultdict
    available = defaultdict(list)
    for item in previous or ():
        if isinstance(item,dict) and isinstance(item.get('text'),str):
            available[item['text']].append(item)
    pending = [item for item in items if isinstance(item,dict) and isinstance(item.get('text'),str)]
    for keys in (('corner','size','x','y'), ('corner','x','y'), ()):
        remaining = []
        for item in pending:
            matches = available[item['text']]
            for i,old in enumerate(matches):
                if all(old.get(k)==item.get(k) for k in keys):
                    ids = matches.pop(i).get(_IDS)
                    if isinstance(ids,dict):
                        item.setdefault(_IDS,dict(ids))
                    break
            else:
                remaining.append(item)
        pending = remaining
    return items


def install():
    from su2flow_ui.services.results_api import reports
    from su2flow_ui.view.results.graphics import scene_tools
    original = annotations.bind
    if getattr(original,'su2_reports',False):
        return
    previous_value = annotations.valueOf
    previous_notify = annotations.notify
    previous_add = annotations.addReportLine

    @wraps(original)
    def bind(graphic, manager):
        if _window() is None:
            return original(graphic,manager)
        if not any(annotations.names(i.get('text','')) for i in annotations._texts(graphic)):
            annotations._live.pop(id(manager),None)
            return 0
        count,_ = _apply(graphic,manager,_records())
        if count:
            annotations._live[id(manager)] = (annotations._ref(manager),annotations._ref(graphic))
        else:
            annotations._live.pop(id(manager),None)
        return count

    def value(name):
        if _window() is None:
            return previous_value(name)
        return _summary(_find(_records(),str(name).strip(),{}))

    def notify(name, value):
        if _window() is None:
            return previous_notify(name,value)
        # A pending form edit clears the displayed result before its debounced save.
        return refresh((str(name).strip(),str(value or '')))

    def add(view, name, corner='top-left', size=16):
        if _window() is None:
            return previous_add(view,name,corner,size)
        if getattr(view,'_graphic',None) is None or getattr(view,'_sceneManager',None) is None:
            return previous_add(view,name,corner,size)
        refusal = annotations.tokenRefusal(name)
        if refusal:
            return refusal
        records = _records()
        record = _find(records,name,{})
        if record is None:
            return 'Save this report before adding it to a scene.'
        data = scene_tools.annotationData(view._graphic)
        texts = [i for i in data.get('texts',[]) if isinstance(i,dict)]
        for item in texts:
            if any(_find(records,key,item) is record for key in annotations.names(item.get('text',''))):
                return f'The scene already shows {name}.'
        texts.append(dict(text=f'{name}: {annotations.token(name)}',corner=corner,size=int(size),
                          su2ReportIds={name:str(record.uuid)}))
        data['texts'] = texts
        annotations.install()
        scene_tools.setAnnotationData(view,data)
        return ''

    def after(operation):
        @wraps(operation)
        def call(*args,**kwargs):
            result = operation(*args,**kwargs)
            refresh()
            return result
        return call

    parse = scene_tools.parseAnnotationLines
    merge = scene_tools._keepUnedited

    @wraps(parse)
    def lines(text, previous=()):
        result = parse(text,previous)
        return preserve(previous,result) if _window() is not None else result

    @wraps(merge)
    def keep(old, new):
        combined = merge(old,new)
        if _window() is not None and isinstance(old,dict):
            preserve(old.get('texts'),combined.get('texts') or ())
        return combined

    scene_tools.parseAnnotationLines = lines
    scene_tools._keepUnedited = keep
    bind.su2_reports = True
    annotations.bind = bind
    annotations.notify = notify
    annotations.valueOf = value
    annotations.addReportLine = add
    reports.ReportsAPI.rename = after(reports.ReportsAPI.rename)
    reports.ReportsAPI.remove = after(reports.ReportsAPI.remove)

