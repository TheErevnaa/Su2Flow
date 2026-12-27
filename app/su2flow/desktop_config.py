"""One SU2 document per open desktop project. Never regenerate imported files from defaults."""
from pathlib import Path

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import QFileDialog, QMessageBox, QInputDialog
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.general_db import GeneralDB
from su2flow_ui.coredb.turbulence_model_db import TurbulenceModelsDB
from su2flow_ui.view.setup.general.general_page import GeneralPage
from su2flow_ui.view.setup.models.models_page import ModelsPage
from core.su2model import package_files
from .boundary_names import shown
from .model import Session, marked_files
from .operating import default_edits,flow_type,note_start,refused,start_edits

MODELS={'inviscid':('EULER','NONE'),'laminar':('NAVIER_STOKES','NONE'),
        'SpalartAllmaras':('RANS','SA'),'kOmegaSST':('RANS','SST')}

def missing_zone_solver(case,scope):
    """Match the 8.6 zone_solver_missing condition without validating the full case."""
    if scope=='master' or case.zone_missing(scope):
        return False
    solver=case.get('SOLVER',scope)
    return solver.inherited_from=='master' and solver.value=='MULTIPHYSICS'


def solver_choices():
    options={}
    for compressible in (True,False):
        for model,(solver,turb) in MODELS.items():
            name=('' if compressible else 'INC_')+solver
            if turb!='NONE':
                name+=' / '+turb
            options[name]=(compressible,model)
    mapped={name.split(' / ')[0] for name in options}
    for solver in Session().options('SOLVER'):
        if solver not in mapped:
            options[solver]=None
    return options


def solver_name(choice):
    """The plain name of a choice such as INC_RANS / SST."""
    from .plain_names import name
    solver,_,turb=choice.partition(' / ')
    return name('SOLVER',solver)+(', '+name('KIND_TURB_MODEL',turb) if turb else '')


def new_solver(choice,transient=False):
    from su2_adapter import draft
    options=solver_choices()
    if choice not in options:
        raise ValueError('Unknown solver.')
    if options[choice] is not None:
        compressible,model=options[choice]
        return draft(compressible,transient,model)
    session=Session()
    session.set_field('SOLVER',choice)
    return session


TIMED=('EULER','NAVIER_STOKES','RANS','INC_EULER','INC_NAVIER_STOKES','INC_RANS','NEMO_EULER','NEMO_NAVIER_STOKES','HEAT_EQUATION')

def time_edits(case,transient,solver=None):
    """The keys of Steady and Transient. Without TIME_MARCHING SU2 solves each time step as a steady state.
    With it and TIME_DOMAIN= NO it stops (CConfig.cpp 4145-4150). A method the user chose is kept.
    An unsteady run refuses ITER (CConfig.cpp 4663). It moves to INNER_ITER, which SU2 reads in its place."""
    edits={'TIME_DOMAIN':'YES' if transient else 'NO'}
    method=case.get('TIME_MARCHING').value
    if transient and (solver or case.get('SOLVER').value) in TIMED and method in (None,'NO','STEADY'):
        edits['TIME_MARCHING']='DUAL_TIME_STEPPING-2ND_ORDER'
    elif not transient and method in ('TIME_STEPPING','DUAL_TIME_STEPPING-1ST_ORDER','DUAL_TIME_STEPPING-2ND_ORDER'):
        edits['TIME_MARCHING']='NO'
    if transient and case.is_set('ITER'):
        if not case.is_set('INNER_ITER'):
            edits['INNER_ITER']=str(case.get('ITER').raw)
        edits['ITER']=''                        # an empty text returns to the default
    return edits


def decode(case):
    solver=case.get('SOLVER','master').raw or ''
    turb=case.get('KIND_TURB_MODEL','master').raw
    name=solver.removeprefix('INC_')
    for model,(kind,key) in MODELS.items():
        if name==kind and (kind!='RANS' or key==turb):
            return not solver.startswith('INC_'),bool(case.get('TIME_DOMAIN','master').value),model
    return None

def widgets(window):
    from su2_adapter import selected_model
    page=window._contentView.currentPage()
    if isinstance(page,GeneralPage):
        flow=page._flowTypeCombo.currentData()          # None while no solver is chosen
        return (flow=='compressible' if flow else GeneralDB.isCompressible(),
                page._ui.transient_.isChecked(),selected_model())
    return GeneralDB.isCompressible(),GeneralDB.isTimeTransient(),selected_model()

def apply_widgets(window,state):
    if state is None:
        return
    compressible,transient,model=state
    with coredb.CoreDB() as db:
        GeneralDB.setFlowType(compressible,db)
        db.setValue('/general/timeTransient','true' if transient else 'false')
        if model=='inviscid':
            db.setValue('/models/turbulenceModels/model','inviscid')
            db.setValue('/models/turbulenceModels/modelKey','inviscid')
        else:
            TurbulenceModelsDB.setModelKey(db,model)
    for page in window.findChildren(GeneralPage):
        page._load()
        # The document can still hold the case before this one, and a case without a flow type sets both controls.
        box,time=page._flowTypeCombo,page._ui
        with QSignalBlocker(box),QSignalBlocker(time.steady),QSignalBlocker(time.transient_):
            box.setCurrentIndex(box.findData('compressible' if compressible else 'incompressible'))
            (time.transient_ if transient else time.steady).setChecked(True)
    for page in window.findChildren(ModelsPage):
        page._reloadAll()

RUNNING='Wait until the run ends or stop it, then open another configuration.'


def stopping_text(session,found,most=12):
    """One line for each line of the file that stops SU2."""
    zones=session.zones()
    lines=[(f'{zones[scope]}, ' if scope in zones else '')+f'line {number}: {why}: {text}'
           for scope,number,text,why in found[:most]]
    if len(found)>most:
        lines.append(f'and {len(found)-most} more lines.')
    return '\n'.join(lines)


def run_active(window):
    """True and a message while a run is active: the case shown stays the one that is running."""
    if getattr(getattr(window,'su2_job',None),'active',False):
        QMessageBox.warning(window,'Case settings',RUNNING)
        return True
    return False


def no_models(case):
    """What to say where Flow Type and Viscous Model of the pages do not apply."""
    from .plain_names import name
    solver=case.get('SOLVER','master').value
    what='this solver' if solver in (None,'NONE') else name('SOLVER',solver)
    where='each zone' if solver=='MULTIPHYSICS' else what
    return f'Set up {where} under Setup > General > More settings. Flow Type and Viscous Model do not apply to it.'


def objective_expression(text):
    """Accept a formula or a complete single-quoted SU2 value pasted into the form."""
    text=text.strip()
    if len(text)>=2 and text.startswith("'") and text.endswith("'"):
        text=text[1:-1]
    if "'" in text or '"' in text:
        raise ValueError("Custom Objective Expression needs a formula without quotes or one matching pair of single quotes.")
    if not text.strip():
        raise ValueError("Enter a custom objective expression.")
    return text


def flow_values(case):
    """(scope, key, value as written, boundary names) of the inlet and outlet values of a case."""
    found=[]
    for scope in case.scopes():
        for key in ('MARKER_INLET','MARKER_OUTLET'):
            if case.is_set(key,scope):
                held=case.get(key,scope)
                names=tuple(row.marker for row in held.value or () if getattr(row,'marker',None))
                if names:
                    found.append((scope,key,held.raw,names))
    return found


class Document:
    def __init__(self,window):
        self.window=window
        self.session=Session()
        self.bound=None
        self.loaded=False
        self.pending={}
        self.groups=[]
        self.flow_review=None
        self.exported=None          # the file of the last export, the first place for the next one

    def attach(self,new):
        state=decode(new.case)
        apply_widgets(self.window,state)
        from .desktop_api import stop
        stop(self.window)
        self.session=new
        self.loaded=True
        self.bound=state
        self.flow_review=None
        self.exported=None
        self.pending.clear()
        self.refresh()
        self.tell_unknown()
        return state

    def unknown(self):
        """The lines of the open configuration that SU2 does not know."""
        case=self.session.case
        rows=[]
        for scope,key in self.session.unknown_keys():
            note=case.table.is_deprecated(key)          # SU2's own words on an old name, with the new one
            rows.append((f'{scope} / ' if scope!='master' else '')+f'{key}= {case.document(scope).get_raw(key)}'
                        +(f' ({note.rstrip(".")})' if note else ''))
        return ', '.join(rows)

    def tell_unknown(self):
        found=self.unknown()
        if found:
            self.window.appendConsole(f'The solver does not know these settings and would stop: {found}. '
                                      'Export case settings file (.cfg) offers to remove them.\n')
        stopping=self.session.stopping_lines()
        if stopping:
            self.window.appendConsole('The solver would stop on these lines:\n'+stopping_text(self.session,stopping)+
                                      '\nExport case settings file (.cfg) offers to turn them into comments.\n')
        marked=marked_files(self.session.case)
        if marked:
            self.window.appendConsole('These files start with a UTF-8 byte-order mark and the solver would stop: '
                                      +', '.join(marked.values())+
                                      '. Export case settings file (.cfg) offers to remove it.\n')

    def open(self,path,box=False):
        new=Session()
        new.open(str(Path(path).resolve()))
        state=self.attach(new)
        stopping=new.stopping_lines() if box else []
        if stopping:
            QMessageBox.warning(self.window,'Import case settings file',
                'The solver would stop on these lines:\n\n'+stopping_text(new,stopping)+
                '\n\nExport case settings file (.cfg) offers to turn them into comments.')
        from .desktop_old_fits import tell
        tell(self,box)
        return state

    def new_dialog(self):
        if run_active(self.window):
            return
        options=solver_choices()
        named={solver_name(option):option for option in options}
        choice,ok=QInputDialog.getItem(self.window,'New case settings',
            'Solver and turbulence model',list(named),0,False)
        choice=named.get(choice,choice)
        if ok and self.confirm_discard():
            try:
                session=new_solver(choice,widgets(self.window)[1] if options[choice] else False)
                state=self.attach(session)
                self.window.appendConsole(f'New case settings · {solver_name(choice)}\n')
                if state is None:
                    self.window.appendConsole(no_models(session.case)+'\n')
                for issue in session.validate_case():
                    if issue['severity']=='error':
                        self.window.appendConsole(shown(f"Required · {issue['key']} · {issue['message']}\n"))
            except Exception as exc:
                QMessageBox.warning(self.window,'New case settings',shown(exc))

    def sync(self):
        # An unbound document has no verified correspondence to the shell.
        # Its widgets can still contain the model from the previous project.
        if self.bound is None:
            return
        state=widgets(self.window)
        if state==self.bound:
            return
        compressible,transient,model=state
        if model not in MODELS:
            raise ValueError(f'{model} has no verified equivalent. Choose a supported model under Models.')
        solver,turb=MODELS[model]
        edits={}
        if (compressible,model)!=(self.bound[0],self.bound[2]):
            edits['SOLVER']=('' if compressible else 'INC_')+solver
            edits['KIND_TURB_MODEL']=turb
        if transient!=self.bound[1]:
            edits.update(time_edits(self.session.case,transient,edits.get('SOLVER')))
        self.apply_solver([dict(key=k,value=v,raw=True) if v else dict(key=k,unset=True) for k,v in edits.items()])
        self.bound=state

    def apply_solver(self,rows):
        """One edit with the start values of a new case. After a change of the flow type the settings that the new
        solver refuses are kept for General, which offers the way out. None of them is changed here."""
        before=self.session.case
        solver=next((row.get('value') for row in rows if row['key']=='SOLVER'),None)
        start=start_edits(before,solver) if solver else []
        self.session.apply_fields(rows+start)
        after=self.session.case
        if start and after is not before:
            note_start(after,start)
        if solver and flow_type(before)!=flow_type(after)!=None:
            found,choose=refused(before,after)
            self.flow_review=dict(before=before,after=after,solver=after.get('SOLVER').value,rows=found,choose=choose,
                                  values=flow_values(after))

    def choose_flow(self,compressible):
        """Flow Type of a case whose solver or turbulence model is still open. Laminar flow is the start, Models has
        the rest. A RANS case without a model only changes its family."""
        case=self.session.case
        solver=case.get('SOLVER').value
        prefix='' if compressible else 'INC_'
        edits={}
        if solver in ('RANS','INC_RANS'):
            edits['SOLVER']=prefix+'RANS'
        elif solver in (None,'NONE'):
            edits['SOLVER']=prefix+'NAVIER_STOKES'
            if not case.is_set('KIND_TURB_MODEL'):
                edits['KIND_TURB_MODEL']='NONE'
            transient=bool(case.get('TIME_DOMAIN').value)
            if transient or not case.is_set('TIME_DOMAIN'):
                edits.update(time_edits(case,transient,edits['SOLVER']))
        if not edits or edits['SOLVER']==solver:
            return
        self.apply_solver([dict(key=k,value=v,raw=True) if v else dict(key=k,unset=True) for k,v in edits.items()])
        state=decode(self.session.case)
        apply_widgets(self.window,state)
        self.bound=state
        self.loaded=True

    def open_review(self):
        """(rows, choose) of the last change of the flow type that still hold for the open case."""
        review,case=self.flow_review,self.session.case
        if review is None or case.get('SOLVER').value!=review['solver']:
            return [],[]
        def same(row):
            held=case.get(row[1],row[0]) if row[0] in case.scopes() else None
            now=held.raw if held is not None and held.is_set else None
            return held is not None and now==(row[2] if review['after'].is_set(row[1],row[0]) else None)
        return [r for r in review['rows'] if same(r)],[r for r in review['choose'] if same(r)]

    def review_values(self):
        """(scope, key, boundaries) of the typed boundary values that mean something else since the flow type changed.
        A line goes once its setting is changed."""
        review,case=self.flow_review,self.session.case
        if review is None or case.get('SOLVER').value!=review['solver']:
            return []
        return [(scope,key,names) for scope,key,raw,names in review.get('values',())
                if scope in case.scopes() and case.is_set(key,scope) and case.get(key,scope).raw==raw]

    def use_defaults(self):
        """Settle the refused settings. Directly after the change of the flow type both are one step of Undo."""
        rows=self.open_review()[0]
        if not rows:
            return
        session,review=self.session,self.flow_review
        held=session.case
        session.apply_fields(default_edits(rows))
        stack=session.undo_stack
        if held is review['after'] and len(stack)>1 and stack[-1] is held and stack[-2] is review['before']:
            session.undo_stack=stack[:-1]
        self.refresh()

    def current(self, *, publish=True):
        from .numeric_fields import NumericDraft
        from .list_fields import ListDraft
        edits=[]
        for (scope,key),draft in self.pending.items():
            if isinstance(draft,str) and not draft.strip() and key!='CONFIG_LIST':
                edits.append(dict(scope=scope,key=key,unset=True))      # an emptied box means the SU2 default
                continue
            if key=='CUSTOM_OBJFUNC':
                edits.append(dict(scope=scope,key=key,value=objective_expression(draft)))
                continue
            if isinstance(draft,ListDraft):
                draft=draft.filled(self.session.case.table.get(key))    # a new row that nobody typed in
            if isinstance(draft,ListDraft) and not draft.rows and key!='CUSTOM_OUTPUTS' or \
                    isinstance(draft,NumericDraft) and draft.blank:
                edits.append(dict(scope=scope,key=key,unset=True))      # no entry left means the SU2 default
                continue
            if key=='CUSTOM_OUTPUTS' and isinstance(draft,ListDraft):
                edits.append(dict(scope=scope,key=key,rows=[list(row) for row in draft.rows]))
            else:
                raw=draft.serialize(self.session,key,scope) if isinstance(draft,(NumericDraft,ListDraft)) else draft
                edits.append(dict(scope=scope,key=key,value=raw,raw=True))
        self.sync()
        if edits:
            from .desktop_outputs import apply_outputs
            solver=next((row.get('value') for row in reversed(edits)
                         if (row['scope'],row['key'])==('master','SOLVER')),None)
            given={row['key'] for row in edits if row['scope']=='master'}
            start=[row for row in start_edits(self.session.case,str(solver).strip())
                   if row['key'] not in given] if solver else []
            before=self.session.case
            apply_outputs(self.window,self.session,edits+[dict(scope='master',**row) for row in start])
            if start and self.session.case is not before:
                note_start(self.session.case,start)
            if any(row['scope']=='master' and row['key'] in ('SOLVER','KIND_TURB_MODEL','TIME_DOMAIN') for row in edits):
                state=decode(self.session.case)
                if state!=self.bound:
                    if publish:
                        apply_widgets(self.window,state)
                    self.bound=state
                self.loaded=True
            self.pending.clear()
            if publish:
                self.refresh()
        return self.session

    def refresh(self):
        from shiboken6 import isValid
        if getattr(self.window,'su2_document',None) is self:
            for page in self.window.findChildren(ModelsPage):
                if hasattr(page,"su2_energy"):
                    page.su2_energy.load()
                if hasattr(page,'su2_radiation'):
                    page.su2_radiation.load()
                if hasattr(page,'su2_turbulence'):
                    page.su2_turbulence.load()
                if hasattr(page,'su2_structural'):
                    page.su2_structural.load()
                if hasattr(page,'su2_species'):
                    page.su2_species.load()
                if hasattr(page,'su2_scalars'):
                    page.su2_scalars.load()
            from .mesh_scale import show_unit
            show_unit(self.window)
        from .keep_place import Places
        self.groups=[g for g in self.groups if isValid(g)]
        places=Places(self.groups)
        for g in self.groups:
            g.reload()
        places.restore()

    def dirty(self):
        return bool(self.pending or self.session.case.modified or
                    (self.bound is not None and self.bound!=widgets(self.window)))

    def confirm_discard(self):
        if not self.dirty():
            return True
        choice=QMessageBox.question(self.window,'Unsaved case settings',
            'Save the case settings separately before continuing?',
            QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Cancel)
        return choice==QMessageBox.Discard or (choice==QMessageBox.Save and self.save_dialog())

    def open_dialog(self):
        if run_active(self.window):
            return
        path,_=QFileDialog.getOpenFileName(self.window,'Import case settings file','','Case settings (*.cfg)')
        if not path or not self.confirm_discard():
            return
        try:
            state=self.open(path,box=True)
            if state is None:
                QMessageBox.information(self.window,'Case settings',no_models(self.session.case))
            self.window.appendConsole(f'Opened case settings {path}\n')
            from .mesh_choice import opened
            opened(self.window)
        except Exception as exc:
            QMessageBox.warning(self.window,'Import case settings file',shown(exc))

    def revert_pending(self):
        if not self.pending:
            return
        zones=self.session.zones()
        from .boundary_names import label
        entries='\n'.join((f'{zones[scope]} · ' if scope in zones else '')+label(key) for scope,key in self.pending)
        if QMessageBox.question(self.window,'Revert changes',
                'Discard the changes that are not applied, on all pages?\n\n'+entries,
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.pending.clear()
            self.refresh()

    def manage_zones(self):
        from .desktop_zones import Zones
        window=Zones(self.window)
        window.exec()
        window.deleteLater()

    def _first_place(self):
        """Beside the project, under its name. A project that was never saved has no place yet."""
        project=getattr(self.window,'_project',None)
        path=getattr(project,'path',None)
        if path is None or getattr(project,'isTempProject',True):
            return Path.home()/'draft.cfg'
        return Path(path).parent/(Path(path).stem+'.cfg')

    def name_the_mesh(self):
        """Before an export: a configuration without MESH_FILENAME would make SU2 look for mesh.su2. Offer the name of
        the loaded mesh. Returns what to tell afterwards, or ''."""
        case=self.session.case
        if case.is_set('MESH_FILENAME','master') or case.zone_scopes() or case.get('MESH_FORMAT').value in ('BOX','RECTANGLE'):
            return ''
        import su2_results
        if getattr(self.window,'su2_raw_mesh',None) is None or not su2_results.active(self.window):
            return ''
        shown_mesh=self.window.su2_geometry[2].name
        missing=('The file has no MESH_FILENAME, so the solver would look for mesh.su2. Add the line, or enter the mesh '
                 'file under Setup > General > More settings.')
        if QMessageBox.question(self.window,'Mesh file',f'The configuration names no mesh file, so the solver would look for '
                f'mesh.su2. Write the name of the loaded mesh, {shown_mesh}, into it?',
                QMessageBox.Yes|QMessageBox.No,QMessageBox.Yes)!=QMessageBox.Yes:
            return missing
        from .mesh_choice import keep
        try:
            keep(self.window)
        except ValueError as exc:
            return f'{missing} {exc}'
        return f'Keep the mesh file {shown_mesh} beside the exported file.'

    def save_dialog(self):
        try:
            session=self.current()
            path,_=QFileDialog.getSaveFileName(self.window,'Export case settings file',
                str(self.exported or session.case.path or self._first_place()),'Case settings (*.cfg)')
            if not path:
                return False
            extra,strange=[],[]
            for scope,p in package_files(session.case,path).items():
                if p.exists() and p.resolve()!=Path(path).resolve():
                    extra.append(str(p))
                    held=session.case.document(scope).path
                    if held is None or Path(held).resolve()!=p.resolve():
                        strange.append(p.name)
            lost='\n\nTheir present content was not read here and will be lost: '+', '.join(strange) if strange else ''
            if extra and QMessageBox.question(self.window,'Existing zone configurations',
                    'Replace these additional files?\n'+'\n'.join(extra)+lost,QMessageBox.Yes|QMessageBox.No,
                    QMessageBox.No)!=QMessageBox.Yes:
                return False
            unknown=self.unknown()
            if unknown:
                if QMessageBox.question(self.window,'Unknown settings','The solver does not know these settings and would stop. '
                        'Remove them and save?\n\n'+unknown,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                    return False
                session.remove_unknown()
            stopping=session.stopping_lines()
            if stopping:
                if QMessageBox.question(self.window,'Lines that stop the solver','The solver would stop on these lines:\n\n'
                        +stopping_text(session,stopping)+'\n\nTurn them into comments and save?',
                        QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                    return False
                session.comment_out_stopping()
            marked=marked_files(session.case)
            if marked and QMessageBox.question(self.window,'Byte-order mark','These files start with a UTF-8 byte-order mark '
                    'and the solver would stop. Remove it and save?\n\n'+', '.join(marked.values()),
                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                return False
            missing_mesh=self.name_the_mesh()
            session.save(path,confirm=True,remove_mark=True)
            self.exported=str(Path(path))
            self.loaded=True
            self.refresh()
            self.window.appendConsole(f'Saved case settings {path}\n')
            if missing_mesh:
                self.window.appendConsole(missing_mesh+'\n')
            return True
        except Exception as exc:
            warning=str(exc)
            zones=self.session.zones()
            missing=[zones[d.scope] for d in getattr(exc,'diagnostics',())
                     if getattr(d,'code',None)=='zone_solver_missing' and d.scope in zones]
            if missing:
                warning=('Choose a solver for each listed zone in General → More settings → Solver → Physics.\n'
                         +'\n'.join(missing)+'\n\n'+warning)
            QMessageBox.warning(self.window,'Save case settings',shown(warning))
            return False

def install(cls):
    init=cls.__init__
    def setup(window):
        init(window)
        window.su2_document=Document(window)
        from . import file_menu
        file_menu.add(window,'New case settings file (.cfg)…',lambda:window.su2_document.new_dialog())
        file_menu.add(window,'Import case settings file (.cfg)…',lambda:window.su2_document.open_dialog())
        file_menu.add(window,'Zones and meshes…',lambda:window.su2_document.manage_zones())
        file_menu.add(window,'Export case settings file (.cfg)…',lambda:window.su2_document.save_dialog())
    cls.__init__=setup
    reset=cls._resetForReload
    def reload(window,*args,**kwargs):
        from .desktop_api import project_changed
        project_changed(window)
        from .desktop_project import closed
        closed()                        # before the window is emptied, so no save writes the empty one
        result=reset(window,*args,**kwargs)
        window.su2_document=Document(window)
        return result
    cls._resetForReload=reload
