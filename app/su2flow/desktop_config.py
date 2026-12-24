"""One SU2 document per open desktop project. Never regenerate imported files from defaults."""
from pathlib import Path

from PySide6.QtWidgets import QFileDialog, QMessageBox, QInputDialog
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.general_db import GeneralDB
from su2flow_ui.coredb.turbulence_model_db import TurbulenceModelsDB
from su2flow_ui.view.setup.general.general_page import GeneralPage
from su2flow_ui.view.setup.models.models_page import ModelsPage
from core.su2model import package_files
from .boundary_names import shown
from .model import Session, marked_files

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


def new_solver(choice,transient=False):
    from su2_adapter import draft
    options=solver_choices()
    if choice not in options:
        raise ValueError('Unknown SU2 8.6.0 solver.')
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
    for page in window.findChildren(ModelsPage):
        page._reloadAll()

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


class Document:
    def __init__(self,window):
        self.window=window
        self.session=Session()
        self.bound=None
        self.loaded=False
        self.pending={}
        self.groups=[]

    def attach(self,new):
        state=decode(new.case)
        apply_widgets(self.window,state)
        from .desktop_api import stop
        stop(self.window)
        self.session=new
        self.loaded=True
        self.bound=state
        self.pending.clear()
        self.refresh()
        self.tell_unknown()
        return state

    def unknown(self):
        """The lines of the open configuration that SU2 does not know."""
        case=self.session.case
        return ', '.join((f'{scope} / ' if scope!='master' else '')+f'{key}= {case.document(scope).get_raw(key)}'
                         for scope,key in self.session.unknown_keys())

    def tell_unknown(self):
        found=self.unknown()
        if found:
            self.window.appendConsole(f'SU2 8.6.0 does not know these settings and would stop: {found}. '
                                      'Save SU2 configuration as offers to remove them.\n')
        marked=marked_files(self.session.case)
        if marked:
            self.window.appendConsole('These files start with a UTF-8 byte-order mark and SU2 would stop: '
                                      +', '.join(marked.values())+
                                      '. Save SU2 configuration as offers to remove it.\n')

    def open(self,path,box=False):
        new=Session()
        new.open(str(Path(path).resolve()))
        state=self.attach(new)
        from .desktop_old_fits import tell
        tell(self,box)
        return state

    def new_dialog(self):
        options=solver_choices()
        choice,ok=QInputDialog.getItem(self.window,'New SU2 configuration',
            'Solver and turbulence model',list(options),0,False)
        if ok and self.confirm_discard():
            try:
                session=new_solver(choice,widgets(self.window)[1] if options[choice] else False)
                state=self.attach(session)
                self.window.appendConsole(f'New SU2 configuration · {choice}\n')
                if state is None:
                    self.window.appendConsole('Use SU2 settings for this solver. Legacy flow controls do not change its configuration.\n')
                for issue in session.validate_case():
                    if issue['severity']=='error':
                        self.window.appendConsole(shown(f"Required · {issue['key']} · {issue['message']}\n"))
            except Exception as exc:
                QMessageBox.warning(self.window,'New SU2 configuration',shown(exc))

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
            raise ValueError(f'{model} has no verified SU2 equivalent. Choose a supported model under Models.')
        solver,turb=MODELS[model]
        edits={}
        if (compressible,model)!=(self.bound[0],self.bound[2]):
            edits['SOLVER']=('' if compressible else 'INC_')+solver
            edits['KIND_TURB_MODEL']=turb
        if transient!=self.bound[1]:
            edits.update(time_edits(self.session.case,transient,edits.get('SOLVER')))
        self.session.apply_fields([dict(key=k,value=v,raw=True) if v else dict(key=k,unset=True) for k,v in edits.items()])
        self.bound=state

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
            if isinstance(draft,ListDraft) and not draft.rows and key!='CUSTOM_OUTPUTS' and \
                    self.session.case.table.get(key).default_kind in ('empty','required'):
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
            apply_outputs(self.window,self.session,edits)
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
        choice=QMessageBox.question(self.window,'Unsaved SU2 configuration',
            'Save the SU2 configuration separately before continuing?',
            QMessageBox.Save|QMessageBox.Discard|QMessageBox.Cancel,QMessageBox.Cancel)
        return choice==QMessageBox.Discard or (choice==QMessageBox.Save and self.save_dialog())

    def open_dialog(self):
        path,_=QFileDialog.getOpenFileName(self.window,'Open SU2 configuration','','SU2 (*.cfg)')
        if not path or not self.confirm_discard():
            return
        try:
            state=self.open(path,box=True)
            if state is None:
                QMessageBox.information(self.window,'SU2 configuration',
                    'This solver has no verified General and Models mapping. Those controls will not modify this document.')
            self.window.appendConsole(f'Opened SU2 configuration {path}\n')
        except Exception as exc:
            QMessageBox.warning(self.window,'Open SU2 configuration',shown(exc))

    def revert_pending(self):
        if not self.pending:
            return
        zones=self.session.zones()
        entries='\n'.join(f'{zones.get(scope,scope)} · {key}' for scope,key in self.pending)
        if QMessageBox.question(self.window,'Revert pending SU2 edits',
                'Discard all pending SU2 settings across all pages?\n\n'+entries,
                QMessageBox.Yes|QMessageBox.No,QMessageBox.No)==QMessageBox.Yes:
            self.pending.clear()
            self.refresh()

    def manage_zones(self):
        from .desktop_zones import Zones
        Zones(self.window).exec()

    def _first_place(self):
        """Beside the project, under its name. A project that was never saved has no place yet."""
        project=getattr(self.window,'_project',None)
        path=getattr(project,'path',None)
        if path is None or getattr(project,'isTempProject',True):
            return Path.home()/'draft.cfg'
        return Path(path).parent/(Path(path).stem+'.cfg')

    def save_dialog(self):
        try:
            session=self.current()
            path,_=QFileDialog.getSaveFileName(self.window,'Save SU2 configuration as',
                str(session.case.path or self._first_place()),'SU2 (*.cfg)')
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
                if QMessageBox.question(self.window,'Unknown settings','SU2 8.6.0 does not know these settings and would stop. '
                        'Remove them and save?\n\n'+unknown,QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                    return False
                session.remove_unknown()
            marked=marked_files(session.case)
            if marked and QMessageBox.question(self.window,'Byte-order mark','These files start with a UTF-8 byte-order mark '
                    'and SU2 would stop. Remove it and save?\n\n'+', '.join(marked.values()),
                    QMessageBox.Yes|QMessageBox.No,QMessageBox.No)!=QMessageBox.Yes:
                return False
            session.save(path,confirm=True,remove_mark=True)
            self.loaded=True
            self.refresh()
            self.window.appendConsole(f'Saved SU2 configuration {path}\n')
            return True
        except Exception as exc:
            warning=str(exc)
            zones=self.session.zones()
            missing=[zones[d.scope] for d in getattr(exc,'diagnostics',())
                     if getattr(d,'code',None)=='zone_solver_missing' and d.scope in zones]
            if missing:
                warning=('Choose a solver for each listed zone in General → SU2 settings → Solver → Solver Type.\n'
                         +'\n'.join(missing)+'\n\n'+warning)
            QMessageBox.warning(self.window,'Save SU2 configuration',shown(warning))
            return False

def install(cls):
    init=cls.__init__
    def setup(window):
        init(window)
        window.su2_document=Document(window)
        menu=window._ui.menuFile
        menu.addAction('New SU2 configuration…',lambda:window.su2_document.new_dialog())
        menu.addAction('Open SU2 configuration…',lambda:window.su2_document.open_dialog())
        menu.addAction('Manage SU2 zones…',lambda:window.su2_document.manage_zones())
        menu.addAction('Save SU2 configuration as…',lambda:window.su2_document.save_dialog())
    cls.__init__=setup
    reset=cls._resetForReload
    def reload(window,*args,**kwargs):
        from .desktop_api import project_changed
        project_changed(window)
        result=reset(window,*args,**kwargs)
        window.su2_document=Document(window)
        return result
    cls._resetForReload=reload
