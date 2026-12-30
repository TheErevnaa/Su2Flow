"""Show steps of calls that carry more than settings: a plan, a new object, a boundary condition.

As in show_steps_su2, a show only opens pages, outlines, types with signals blocked and puts a small
card on the window. The operation stays the only writer.
"""
import asyncio
import re

from PySide6.QtCore import QPoint,Qt
from PySide6.QtWidgets import QLabel,QWidget

FAST=0.3                        # seconds for each step after the first ten, never above the person's own
NOT_SHOWN={'scope','confirm','if_match','id','raw','redo','check'}
CARD_STYLE=('QLabel#showSteps\\.card { border: 2px solid #f59e0b; border-radius: 3px; '
            'background: palette(window); color: palette(window-text); padding: 6px 10px; }')
TYPE_PAGES=dict(Boundary='MENU_SETUP_BOUNDARY_CONDITIONS',Material='MENU_SETUP_MATERIALS',
                Output='MENU_SOLUTION_MONITORS',FFDBox='MENU_OPTIMIZATION_FFD_BOXES',
                DesignVariable='MENU_OPTIMIZATION_DESIGN_VARIABLES',Objective='MENU_OPTIMIZATION_OBJECTIVES',
                Constraint='MENU_OPTIMIZATION_CONSTRAINTS')
ZONE_PAGE='MENU_SETUP_CELL_ZONE_CONDITIONS'
# New things of these operations have their page here.
PAGES=(('zones.',ZONE_PAGE),('materials.','MENU_SETUP_MATERIALS'),('monitors.','MENU_SOLUTION_MONITORS'),
       ('results.monitors.','MENU_SOLUTION_MONITORS'),('expressions.','MENU_SOLUTION_EXPRESSIONS'),
       ('results.expressions.','MENU_SOLUTION_EXPRESSIONS'),('dynamic_mesh.','MENU_SETUP_DYNAMIC_MESH'))
RESULTS=(('reports.','REPORTS'),('results.reports.','REPORTS'),('workspace.quantities.','REPORTS'),
         ('results.scaffolds.','SURFACES'),('results.graphics.','GRAPHICS'),('results.cell_selections.','SURFACES'))


def creates(op):
    """True for an operation that adds something and takes its values."""
    return not op.startswith('window.') and (op=='objects.put' or op.rsplit('.',1)[-1] in ('create','add'))


def label_of(name):
    words=re.sub(r'(?<=[a-z0-9])(?=[A-Z])',' ',str(name)).replace('_',' ').strip().lower()
    return words[:1].upper()+words[1:]


def text_of(value):
    if isinstance(value,bool):
        return 'Yes' if value else 'No'
    if isinstance(value,dict):
        if set(value)=={'value','unit'}:
            return f"{text_of(value['value'])} {value['unit']}".strip()
        return ', '.join(f'{label_of(k)} {text_of(v)}' for k,v in value.items())
    if isinstance(value,(list,tuple)):
        return ', '.join(map(text_of,value))
    return str(value)


def values_of(params):
    """(name, value) of everything that a call gives the new thing."""
    rows=[]
    for name,value in params.items():
        if name in NOT_SHOWN or value is None or value=='' or value==[] or value=={}:
            continue
        if isinstance(value,dict) and set(value)!={'value','unit'}:
            rows+=values_of(value)
        else:
            rows.append((name,value))
    return rows


def window_of(control):
    found=getattr(control,'_window',None)
    return found() if callable(found) else None


def card(window,lines):
    """A small card at the lower left of the window, clear of the 3D view. entry.unflash removes it."""
    if not isinstance(window,QWidget):
        return None
    label=QLabel('\n'.join(lines),window)
    label.setObjectName('showSteps.card')
    label.setTextFormat(Qt.PlainText)
    label.setAttribute(Qt.WA_TransparentForMouseEvents,True)
    label.setFocusPolicy(Qt.NoFocus)
    label.setStyleSheet(CARD_STYLE)
    label.setWordWrap(True)
    label.ensurePolished()                  # the border and padding count in the size
    width=min(420,max(200,window.width()-24))
    wanted=max(label.fontMetrics().horizontalAdvance(line) for line in lines)+30
    label.setFixedWidth(min(width,max(180,wanted)))
    label.setFixedHeight(max(label.heightForWidth(label.width()),label.sizeHint().height()))
    label.move(QPoint(12,max(0,window.height()-label.height()-40)))
    label.show()
    label.raise_()
    return label


def on_screen(widget):
    return widget is not None and widget.isVisibleTo(widget.window())


async def show_values(control,entry,rows,seconds,window,typing):
    """Show (name, widget, value) rows one after another. A row without a box on screen gets a card."""
    for name,widget,value in rows:
        if control.seconds()<=0:
            return
        mark=None
        try:
            if on_screen(widget):
                entry.reveal(widget)
                mark=entry.flash(widget)
                from .show_steps_su2 import type_value
                await type_value(entry,widget,value,typing,control._sleep)
            else:
                mark=card(window,[f'{label_of(name)}: {text_of(value)}'])
            await control.hold(min(seconds,control.seconds()))
        finally:
            entry.unflash(mark)


# ------------------------------------------------------------------------------------------ a plan
async def plan(shown,control,entry,params,touched):
    """Show the steps of plan.apply before it runs. After a step that would fail nothing more is shown."""
    from su2flow_ui.view.main_window.show_steps import controller as base
    steps=params['steps']
    session=shown._commands.session
    try:
        failed=session.apply_plan(steps,check=True)['failed']
    except Exception:
        failed=[]
    last=failed[0] if failed else len(steps)
    for index,step in enumerate(steps[:last]):
        seconds=control.seconds()
        if seconds<=0:
            return
        first=index<base.ONE_BY_ONE
        try:
            await plan_step(shown,control,entry,step,index+1 in failed,first,
                            seconds if first else min(FAST,seconds),touched)
        except Exception:                          # The show must never stop the operation.
            base.logger.exception('show steps: step %s was not shown',index+1)


async def plan_step(shown,control,entry,step,bad,first,seconds,touched):
    from .show_steps_su2 import SETTLE,page_of
    session=shown._commands.session
    do=step['do']
    window=window_of(control)
    if do=='set':
        from .model import step_scope
        try:
            scope=step_scope(session.case,step)
        except ValueError:                          # a zone that an earlier step adds
            scope='master'
        key=step['key'].upper()
        if bad:                                     # stay on its page, type nothing that will be refused
            place=page_of(session.nav,key)
            if place is not None:
                control._openPage(place[1])
            await control.hold(seconds)
            return
        frames=[]
        try:
            panel=await shown._setting(control,entry,(scope,key,step['value']),control.typing if first else 0.0,frames)
            if panel is not None and panel not in touched:
                touched.append(panel)
            await control.hold(seconds)
        finally:
            for frame in frames:
                entry.unflash(frame)
        return
    menu=ZONE_PAGE if do=='zone' else TYPE_PAGES.get(step.get('type'))
    if menu:
        control._openPage(menu)
        await control._sleep(SETTLE)
    if bad:
        await control.hold(seconds)
        return
    if do=='zone':
        rows=[('Zone file',step['file'])]
    elif do=='order':
        rows=[(f"Order of {step['list']}",step['order'])]
    else:
        rows=values_of(step['fields'])
    if first:
        await show_values(control,entry,[(name,None,value) for name,value in rows],seconds,window,0.0)
    elif rows:                                      # after ten steps one card holds the whole step
        mark=card(window,[f'{label_of(name)}: {text_of(value)}' for name,value in rows])
        try:
            await control.hold(seconds)
        finally:
            entry.unflash(mark)


# ------------------------------------------------------------------------------------------ a new thing
def open_new(control,op,params,result):
    """Open the page of what an operation just made. Answers that page's form, when it has one."""
    window=window_of(control)
    if op=='objects.put':
        menu=TYPE_PAGES.get(params.get('type'))
    else:
        menu=next((menu for prefix,menu in PAGES if op.startswith(prefix)),None)
    if menu:
        control._openPage(menu)
        return []
    category=next((name for prefix,name in RESULTS if op.startswith(prefix)),None)
    if category is None:
        return []
    from su2flow_ui.view.main_window.show_steps import actions
    from su2flow_ui.view.results.workspace.results_object import ResultsCategory
    actions._open_results_category(window,ResultsCategory[category])
    if category!='REPORTS':
        actions.reveal_created(window,op,result)
        return []
    from su2flow_ui.view.results.workspace.quantities_page import QuantitiesPage
    name=result.get('name') if isinstance(result,dict) else None
    for page in window.findChildren(QuantitiesPage):
        page.refresh(select=name)
        page.showTab('qty')
        return [form for form in (page._form,page._exportForm) if form is not None]
    return []


def box_of(forms,name,value):
    for form in forms:
        widget=form.control(name)
        if widget is None and isinstance(value,str):
            widget=form.control(f'{name}.{value}')          # one button of a row of choices
        if widget is not None:
            return widget
    return None


async def new_thing(shown,control,entry,op,params,result):
    """The values of a new report, surface, monitor or other object, one by one."""
    from su2flow_ui.view.main_window.show_steps import controller as base
    from .show_steps_su2 import SETTLE
    try:
        shown._forward(control)
        forms=open_new(control,op,params,result)
        await control._sleep(SETTLE)
        window=window_of(control)
        for index,(name,value) in enumerate(values_of(params)):
            seconds=control.seconds()
            if seconds<=0:
                break
            first=index<base.ONE_BY_ONE
            await show_values(control,entry,[(name,box_of(forms,name,value),value)],
                              seconds if first else min(FAST,seconds),window,control.typing if first else 0.0)
    except Exception:
        base.logger.exception('show steps: %s was not shown',op)


# ------------------------------------------------------------------------------------------ a boundary condition
def marker_item(page,marker):
    return next((item for item in page._boundaries.values() if item.bcname()==marker),None)


def open_preview(shown,page,params):
    """The boundary window of one marker with the new condition chosen. It never writes: its OK is off."""
    from su2flow_ui.app import app
    from PySide6.QtWidgets import QDialogButtonBox
    from .desktop_boundary import BoundaryDialog,mesh_zone,scope_of
    from su2flow_ui.view.widgets.layout_sizing import place_window
    from .original_boundary import kind_of
    item=marker_item(page,params['marker'])
    if item is None:
        return None
    page._ui.boundaries.setCurrentItem(item)
    kind=kind_of(params['type']) if params.get('type') else None
    markers=[i.bcname() for i in page._boundaries.values() if i.rname==item.rname]
    dialog=BoundaryDialog(page,app.window.su2_document,scope_of(item.rname),item.bcname(),markers,
                          kind or 'none',list(dict.fromkeys(i.bcname() for i in page._boundaries.values())),
                          mesh=lambda: mesh_zone(item.rname))
    dialog.buttons.button(QDialogButtonBox.Ok).setEnabled(False)
    dialog.setModal(False)
    dialog.setAttribute(Qt.WA_ShowWithoutActivating,True)
    place_window(dialog,page)
    dialog.show()
    return dialog


def boundary_boxes(dialog,values):
    """(name, box, value) in the order of the window. A list the person opens by hand stays untouched."""
    from .original_boundary import described
    for name,value in values.items():
        box=None
        if dialog.type is not None and isinstance(value,str) and dialog.type.findText(value)>=0:
            box=dialog.type
        elif dialog.values is not None:
            names=[row['name'] for row in described(dialog.values.cells)]
            if name in names:
                box=dialog.values.fields[names.index(name)]
        yield name,box,value['value'] if isinstance(value,dict) and set(value)=={'value','unit'} else value


async def boundary(shown,control,entry,params):
    """boundary.type.set: the marker, then its window with each value typed into its own box."""
    from su2flow_ui.view.main_window.show_steps import controller as base
    from .show_steps_su2 import SETTLE
    dialog=None
    try:
        page=control._openPage(TYPE_PAGES['Boundary'])
        if page is None:
            return
        await control._sleep(SETTLE)
        seconds=control.seconds()
        dialog=open_preview(shown,page,params)
        window=window_of(control)
        if dialog is None:
            await control.hold(seconds)
            return
        await control._sleep(SETTLE)
        rows=[('Condition',dialog.kind,dialog.kind.currentData())]
        await show_values(control,entry,rows,seconds,window,0.0)
        partner=params.get('partner')
        if partner and dialog.partner is not None:
            await show_values(control,entry,[('Partner',dialog.partner,partner)],control.seconds(),window,0.0)
        for name,value in (params.get('values') or {}).items():
            for row in boundary_boxes(dialog,{name:value}):   # read again: a choice can rebuild the boxes
                await show_values(control,entry,[row],control.seconds(),window,control.typing)
        rest=values_of(dict(options=params.get('options') or {},outputs=params.get('outputs') or {},
                            partner_type=params.get('partner_type'),partner_values=params.get('partner_values') or {}))
        await show_values(control,entry,[(name,None,value) for name,value in rest],control.seconds(),window,0.0)
    except Exception:
        base.logger.exception('show steps: the boundary condition of %s was not shown',params.get('marker'))
    finally:
        if dialog is not None and entry._alive(dialog):
            dialog.reject()
            dialog.deleteLater()
