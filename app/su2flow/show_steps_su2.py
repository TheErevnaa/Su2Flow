"""Show steps for the SU2 document API.

The 1.1.7 base shows its own API's operations. SU2 settings arrive through
local_api.Bridge instead, so the bridge's command object is wrapped here. The
show only opens pages and types with widget signals blocked: no pending edit,
no undo step. The operation itself stays the only writer.
"""
import asyncio
from functools import wraps
from inspect import signature

from PySide6.QtWidgets import QAbstractItemView,QApplication,QCheckBox,QLineEdit,QWidget

from . import show_steps_more as more
from .argument_types import check_steps
from .job_steps import ACTIVE

FIELD_OPS={'fields.set','fields.apply','fields.unset'}
# Never delayed: a person or program must always be able to look at or stop a run.
IMMEDIATE={'window.project.status','mesh.import.cancel','window.show_steps','run.status','run.cancel','run.console','run.force_stop',
           'run.kill','jobs.list','monitoring.divergence.get','monitoring.metrics.get','monitoring.solve.wait',
           'monitoring.watch.get','monitoring.watch.start','monitoring.watch.stop'}
CHANGES={'set','apply','show','select','add','create','remove','delete','update','open','fit','rename',
         'reorder','hide','close','load','reset','undo','redo'}
SETTLE=0.05


def field_rows(op,params):
    """(scope, key, value) of each setting an operation changes."""
    if op=='fields.apply':
        rows=params.get('fields')
        rows=[row for row in rows if isinstance(row,dict)] if isinstance(rows,list) else []
    else:
        rows=[params]
    return [(row.get('scope') or 'master',row['key'].upper(),
             '' if op=='fields.unset' else row.get('value'))
            for row in rows if isinstance(row.get('key'),str)]


def page_of(nav,key):
    """The page id of a key and the MenuItem name that opens it, or None."""
    from su2flow_ui.view.main_window.navigator_view import MenuItem
    from .desktop_native import location
    place=location(nav).get(key)
    if place is None:
        return None
    ident=place[0].id
    from .optimization_pages import menu_of
    if menu_of(ident):
        return ident,menu_of(ident)
    from .page_order import HOME
    ident=HOME.get(key,ident)
    name=ident.replace('zone_conditions','cell_zone_conditions').upper()
    for prefix in ('MENU_SETUP_','MENU_SOLUTION_'):
        if prefix+name in MenuItem.__members__:
            return ident,prefix+name
    return None


def changes(op):
    """True for an operation whose result a person can see in the window."""
    last=op.rsplit('.',1)[-1]
    words=last.split('_')
    return words[0] in CHANGES or words[-1] in ('set','apply')


def loading_reason(commands):
    """The dialog on screen can be the one of a project that is being read. Say that instead."""
    window=getattr(commands,'w',None)
    if window is None:
        return None
    from .desktop_api import project_busy
    return project_busy(window)


def parts(value):
    if isinstance(value,(list,tuple)):
        return [str(item) for item in value if not isinstance(item,(list,tuple,dict))]
    from .numeric_fields import components
    return list(components(str(value if value is not None else '')))


class Shown:
    """Stands in for desktop_api.Commands inside the bridge."""
    def __init__(self,commands,bridge,controller=None):
        self._commands=commands
        self._bridge=bridge
        self._controller=controller
        self._lock=None
        self._waiting=0

    def __getattr__(self,name):
        return getattr(self._commands,name)

    @property
    def unshown(self):
        """The plain commands, for reads that run outside the Qt thread."""
        return self._commands

    def renewed(self,commands):
        return type(self)(commands,self._bridge,self._controller)

    def controller(self):
        if self._controller is not None:
            return self._controller
        from su2flow_ui.view.main_window.show_steps import controller
        return controller.active()

    def execute(self,op,**params):
        run=self._commands.execute
        if op in IMMEDIATE:
            return run(op,**params)
        control=self.controller()
        seconds=control.seconds() if control is not None else 0
        shown=seconds>0 and control.windowRule()!='skip'
        check=op=='plan.apply' and params.get('check') is True      # writes nothing, shows nothing
        kind=None if check or not shown else self._kind(op,params)
        if kind:
            if self._commands.doc.pending:
                return run(op,**params)          # the operation refuses with its own reason
            return self._in_order(lambda:kind(control,op,params))
        if self._waiting:
            return self._in_order(lambda:self._plain(op,params))
        if not shown or check:
            return run(op,**params)
        before=self._commands.session.case
        result=run(op,**params)
        if asyncio.iscoroutine(result):
            return result
        if changes(op) or self._commands.session.case is not before:
            return self._in_order(lambda:self._hold(control,seconds,result),ran=True)
        return result

    def _kind(self,op,params):
        """The show of an operation that shows more than its result, or None."""
        if op in FIELD_OPS:
            signature(self._commands.ops[op]).bind(**params)
            return self._fields
        if op=='plan.apply':
            signature(self._commands.ops[op]).bind(**params)
            try:
                check_steps(params['steps'])
            except ValueError:
                return None                      # the operation refuses it at once
            return self._plan
        if op=='boundary.type.set':
            signature(self._commands.ops[op]).bind(**params)
            return self._boundary
        return self._new_thing if more.creates(op) else None

    def _in_order(self,step,ran=False):
        """Calls that arrive during a show run after it, in the order they came."""
        if self._lock is None:
            self._lock=asyncio.Lock()
        job=ACTIVE.get()
        if job is not None and not ran:
            job.wait()                      # it can still be cancelled: nothing has run
        self._waiting+=1                    # now, not when the task starts: the next call may come first
        async def turn():
            try:
                async with self._lock:
                    return await step()
            finally:
                self._waiting-=1
        return turn()

    async def _plain(self,op,params):
        return await self._run(op,params)

    async def _hold(self,control,seconds,result):
        self._forward(control)
        await control.hold(seconds)
        return result

    def _ready(self):
        # The bridge checked this before the wait. A person can act meanwhile.
        if not getattr(self._bridge,'running',True):
            raise ValueError('The document API has stopped.')
        if QApplication.activeModalWidget() is not None:
            raise ValueError(loading_reason(self) or 'Close the active dialog first')

    @staticmethod
    def _begin():
        """From here the operation itself runs. Raises when the caller cancelled it before."""
        job=ACTIVE.get()
        if job is not None:
            job.begin()

    @staticmethod
    def _forward(control):
        if control.windowRule()=='raise':
            control.bringForward()

    async def _run(self,op,params):
        """The operation itself, after or before its show."""
        self._ready()
        self._begin()
        result=self._commands.execute(op,**params)
        return await result if asyncio.iscoroutine(result) else result

    async def _plan(self,control,op,params):
        from su2flow_ui.view.main_window.show_steps import entry
        self._ready()
        self._forward(control)
        touched=[]
        before=settings_windows()
        try:
            await more.plan(self,control,entry,params,touched)
            return await self._run(op,params)
        finally:
            for panel in touched:
                if entry._alive(panel):
                    panel.reload()
            close_new(before)

    async def _boundary(self,control,op,params):
        from su2flow_ui.view.main_window.show_steps import entry
        self._ready()
        self._forward(control)
        await more.boundary(self,control,entry,params)
        return await self._run(op,params)

    async def _new_thing(self,control,op,params):
        from su2flow_ui.view.main_window.show_steps import entry
        result=await self._run(op,params)
        await more.new_thing(self,control,entry,op,params,result)
        return result

    async def _setting(self,control,entry,row,typing,frames):
        """One setting: its box, or a card when no box of it is on screen. Returns its panel."""
        from su2flow_ui.view.main_window.show_steps import controller as base
        before=len(frames)
        try:
            panel=await self._show(control,entry,row,typing,frames)
        except Exception:                # The show must never stop the operation.
            base.logger.exception('show steps: %s was not shown',row[1])
            panel=None
        if len(frames)==before:
            scope,key,value=row
            try:
                label=self._commands.session.nav.item(key).label or more.label_of(key)
            except KeyError:
                label=more.label_of(key)
            text=more.text_of(value) if value!='' else 'back to the default'
            frames.append(more.card(more.window_of(control),[f'{label}: {text}']))
        return panel

    async def _fields(self,control,op,params):
        from su2flow_ui.view.main_window.show_steps import controller as base
        from su2flow_ui.view.main_window.show_steps import entry
        self._ready()
        self._forward(control)
        rows=field_rows(op,params)
        touched=[]
        frames=[]
        before=settings_windows()
        try:
            for index,row in enumerate(rows):
                seconds=control.seconds()
                if seconds<=0:                   # turned off meanwhile
                    break
                first=index<base.ONE_BY_ONE      # then each one still alone, but short
                found=await self._setting(control,entry,row,control.typing if first else 0.0,frames)
                if found is not None and found not in touched:
                    touched.append(found)
                await control.hold(seconds if first else min(more.FAST,seconds))
                for frame in frames:
                    entry.unflash(frame)
                frames.clear()
            return await self._run(op,params)
        finally:
            for frame in frames:
                entry.unflash(frame)
            # Accepted or refused, the boxes end on what the document holds.
            for panel in touched:
                if entry._alive(panel):
                    panel.reload()
            close_new(before)

    async def _show(self,control,entry,row,typing,frames):
        """Open the place of one setting, outline it and type the value. Returns its panel."""
        scope,key,value=row
        place=page_of(self._commands.session.nav,key)
        if place is None:
            return None
        page=control._openPage(place[1])
        if page is None:
            return None
        await control._sleep(SETTLE)
        panel,widget=find(page,scope,key)
        line=None
        if widget is None:                      # a far-field boundary has the box, the page only a line with the value
            line=widget=page.findChild(QWidget,'su2_link_'+key)
        if widget is None:
            return panel
        await control._sleep(SETTLE)
        if not entry._alive(widget):
            return panel
        if not more.on_screen(widget):
            return panel
        entry.reveal(widget)
        frame=entry.flash(widget)
        if frame is not None:
            frames.append(frame)
        if line is not None:
            return panel
        await type_value(entry,widget,value,typing,control._sleep)
        return panel


def settings_windows():
    """The open settings windows (Linear Solvers, Advanced, ...)."""
    from .settings_window import SettingsWindow
    return {top for top in QApplication.topLevelWidgets() if isinstance(top,SettingsWindow) and top.isVisible()}


def close_new(before):
    """Close the settings windows that a show opened. A window that was open before stays."""
    for window in settings_windows()-before:
        window.reject()


def find(page,scope,key):
    """(panel, widget) of one setting: the native position first, then the full SU2 group."""
    from .desktop_native import valid
    from su2flow_ui.view.widgets.collapsible_group import CollapsibleGroup
    name='su2_'+key
    last=None
    panels=(getattr(page,'su2_native',None),getattr(page,'su2_parameters',None))
    if isinstance(getattr(page,'groups',None),dict):        # a page of the Optimization section
        if page.document is None:
            return None,None
        from .desktop_native import location
        place=location(page.document.session.nav).get(key)
        panels=(page.groups.get(place[0].id) if place is not None else None,)
        if panels==(None,):
            if page.records is None:
                return None,None
            page.choose_scope(scope)
            return page.records,page.records.table          # the list that holds the records
    for panel in panels:
        if not valid(panel):
            continue
        last=panel
        if hasattr(panel,'setCollapsed'):
            panel.setCollapsed(False)
        index=panel.scope.findData(scope)
        if index<0:
            continue
        if index!=panel.scope.currentIndex():
            panel.scope.setCurrentIndex(index)
            panel.reload()
        widget=panel.container.findChild(QWidget,name) if panel.container is not None else None
        if widget is None and panel is getattr(page,'su2_native',None):
            from .settings_window import find as in_window
            found=in_window(page,scope,key)
            if found is not None:
                return found
        if widget is None:
            continue
        node=widget.parentWidget()
        while node is not None and node is not panel:
            if isinstance(node,CollapsibleGroup):
                node.setCollapsed(False)
            node=node.parentWidget()
        return panel,widget
    return last,None


async def type_value(entry,widget,value,typing,sleep):
    """Each value goes into its own box. Row editors and records are only outlined."""
    if isinstance(value,dict) or isinstance(widget,QAbstractItemView):
        return
    boxes=getattr(widget,'fields',None)
    if isinstance(boxes,list) and boxes and all(isinstance(box,QLineEdit) for box in boxes):
        values=parts(value)
        if len(values)==len(boxes):
            for box,text in zip(boxes,values):
                await entry.enter(box,text,typing=typing/len(boxes),sleep=sleep)
        return
    if isinstance(widget,QCheckBox):
        if isinstance(value,str):
            if value.strip().upper() not in ('YES','NO'):
                return
            value=value.strip().upper()=='YES'
        await entry.enter(widget,bool(value),typing=typing,sleep=sleep)
        return
    if isinstance(value,(list,tuple)):
        return
    if isinstance(value,bool):
        value='YES' if value else 'NO'
    await entry.enter(widget,value,typing=typing,sleep=sleep)


def install():
    """Call before the document API starts. Safe to call again."""
    from . import local_api
    original=local_api.Bridge.__init__
    if getattr(original,'_su2flow_show',False):
        return

    @wraps(original)
    def init(self,commands,root):
        original(self,commands,root)
        self.commands=Shown(commands,self)
    init._su2flow_show=True
    local_api.Bridge.__init__=init
