"""Pages of the Optimization section: records and settings."""
from html import escape

from PySide6.QtCore import Qt,QTimer
from PySide6.QtWidgets import QHBoxLayout,QLabel,QWidget
from .boundary_names import label as boundary_label,shown
from .keep_place import HeldButton,HeldLine
from .task_page import TaskPage

# Page of the generator: end of the MenuItem name that shows it.
MENUS={'objectives':'OBJECTIVES','constraints':'CONSTRAINTS','design_variables':'DESIGN_VARIABLES','ffd':'FFD_BOXES',
       'adjoint':'ADJOINT','optimizer':'SETTINGS','geometry':'SETTINGS','structural_optimization':'SETTINGS',
       'inverse_design':'SETTINGS'}


def menu_of(ident):
    """The MenuItem name of the Optimization page that shows a page of the generator, or None."""
    return 'MENU_OPTIMIZATION_'+MENUS[ident] if ident in MENUS else None


def place(nav,key):
    """(MenuItem name, 'Solution › Run Conditions') of the page that holds a setting, or None."""
    from su2flow_ui.view.main_window.navigator_view import MenuItem
    from .desktop_native import location
    found=location(nav).get(key)
    if found is None:
        return None
    page=found[0]
    name=menu_of(page.id)
    if name:
        return name,'Optimization › '+next(p.TITLE for p in PAGES if page.id in p.shows())
    from .page_order import HOME
    if HOME.get(key,page.id)!=page.id:          # its box is in the column of another page
        page=next(p for section in nav.sections for p in section.pages if p.id==HOME[key])
    for part in ('SETUP','SOLUTION'):
        for ident in (page.id,'cell_'+page.id):
            if f'MENU_{part}_{ident.upper()}' in MenuItem.__members__:
                return f'MENU_{part}_{ident.upper()}',f'{part.title()} › {page.title}'
    return None


def open_key(window,key,scope='master',menu=None):
    """Open the page of a setting and show its row. False when no page has it."""
    from su2flow_ui.view.main_window.navigator_view import MenuItem
    found=(menu,) if menu else place(window.su2_document.session.nav,key)
    if found is None or not window.navigateToMenu(found[0]):
        return False
    tries=[40]
    def reveal():
        page=window._menuPages[MenuItem[found[0]].value].widget
        if page is None or window._contentView.currentPage() is not page or not page.isVisible():
            tries[0]-=1
            if tries[0]>0:                      # the page before this one may still be saving
                QTimer.singleShot(50,window,reveal)
            return
        row=find(page,key,scope)
        if row is not None:
            from .keep_place import area_of,show
            row.setFocus()
            if area_of(row) is not None:
                show(area_of(row),row)
    QTimer.singleShot(50,window,reveal)
    return True


def find(page,key,scope='master'):
    """The editor of a setting on a page, with its groups opened, or the list that holds it. None when it has no row."""
    from .component_api import DESIGN_RECORDS
    from .show_steps_su2 import find as find_row
    if key=='MATH_PROBLEM' and getattr(page,'su2_problem',None) is not None:
        page._advancedSolverGroup.setCollapsed(False)
        return page.su2_problem
    if not isinstance(page,OptimizationPage):
        return find_row(page,scope,key)[1]
    if page.records is not None and DESIGN_RECORDS.get(key)==page.KIND:
        page.choose_scope(scope)
        return page.records.table
    from types import SimpleNamespace
    from .desktop_native import location
    group=page.groups.get(location(page.document.session.nav)[key][0].id)
    return find_row(SimpleNamespace(su2_parameters=group),scope,key)[1] if group is not None else None


class LinkLine(QLabel):
    """A line of text with one link. The Tab key stops at it once, and Enter follows the link."""
    def __init__(self):
        super().__init__(wordWrap=True)
        self.setTextFormat(Qt.RichText)
        self.setTextInteractionFlags(Qt.LinksAccessibleByMouse|Qt.LinksAccessibleByKeyboard)

    def focusInEvent(self,event):
        super().focusInEvent(event)
        super().focusNextPrevChild(True)            # Qt marks the link only at the next press of Tab


class OptimizationPage(TaskPage):
    """What the open case optimizes, one list of records, and the settings below it."""
    KIND=None               # kind of the records in the list
    GROUPS=()               # (page of the generator, title of its settings, open from the start)
    ALSO=()                 # pages of the generator that have nothing but the list

    @classmethod
    def shows(cls):
        return tuple(ident for ident,_,_ in cls.GROUPS)+cls.ALSO

    def build(self,layout):
        self.document=None
        self.records=None
        self.groups={}
        self.summary=QLabel(wordWrap=True)
        self.summary.setObjectName('optimizationSummary')
        self.summary.setTextFormat(Qt.PlainText)
        layout.addWidget(self.summary)
        self.problem=LinkLine()
        self.problem.setObjectName('optimizationProblem')
        self.problem.setToolTip('It decides between a flow solution and an adjoint run for the whole case.\nSU2 name: MATH_PROBLEM')
        self.problem.linkActivated.connect(lambda _:open_key(self.window_of(),'MATH_PROBLEM'))
        layout.addWidget(self.problem)
        from su2flow_ui.view.theming import themeManager
        themeManager.themeChanged.connect(self.recolor)
        self.notice=HeldLine()
        self.notice.setObjectName('optimizationNotice')
        self.notice.hide()
        layout.addWidget(self.notice)
        row=QWidget()
        actions=QHBoxLayout(row)
        actions.setContentsMargins(0,0,0,0)
        self.go=HeldButton('Open page')
        self.go.setAutoDefault(False)
        self.go.clicked.connect(self.open_waiting)
        self.go.hide()
        actions.addWidget(self.go)
        actions.addStretch()
        layout.addWidget(row)
        layout.addStretch(1)

    # ------------------------------------------------------------ document
    @staticmethod
    def window_of():
        from su2flow_ui.app import app
        return getattr(app,'window',None)

    @property
    def su2_groups(self):
        return list(self.groups.values())

    @property
    def revert(self):
        """The button in the line below the page."""
        return self.su2_footer.revert

    def showEvent(self,event):
        super().showEvent(event)
        QTimer.singleShot(0,self,self.follow)

    def follow(self):
        """Show the document that is open now."""
        document=getattr(self.window_of(),'su2_document',None)
        if document is None:
            return
        if document is self.document:
            for group in self.groups.values():
                group.reload()
            self.reload()
            return
        self.clear()
        self.document=document
        from .page_footer import footer_of
        footer_of(self,document)
        layout=self.layout()
        if self.KIND:
            from .desktop_design import Records
            self.records=Records(document.session,self.KIND,self.can_edit,document.refresh)
            self.records.document=document
            from su2flow_ui.view.setup.themed_style import mutedStyle
            mutedStyle(self.records.table.empty)
            self.records.layout().setContentsMargins(0,0,0,0)
            self.records.scope.activated.connect(lambda _:self.choose_scope(self.records.scope.currentData()))
            layout.insertWidget(layout.count()-1,self.records)
        from .desktop_fields import ParameterGroup
        for ident,title,opened in self.GROUPS:
            group=ParameterGroup(self,document,ident,title)
            group.body().layout().setContentsMargins(4,0,0,0)     # the groups inside have their own indent
            self.groups[ident]=group
            group.scope.activated.connect(lambda _,g=group:self.choose_scope(g.scope.currentData()))
            layout.insertWidget(layout.count()-1,group)
            if opened:
                group.setCollapsed(False)
        document.groups.append(self)
        self.reload()

    def clear(self):
        for widget in [self.records,*self.groups.values()]:
            if widget is not None:
                self.layout().removeWidget(widget)
                widget.setParent(None)
                widget.deleteLater()
        if self.document is not None:
            gone=[self,*self.groups.values()]
            self.document.groups=[g for g in self.document.groups if not any(g is w for w in gone)]
        self.records,self.groups=None,{}

    def reload(self,*_):
        """The document calls this after each change, undo and redo. A hidden page reads the case when it is shown."""
        if self.document is None or not self.isVisible():
            return
        session=self.document.session
        from . import optimization_case
        text=optimization_case.of(session)
        text=text.summary if text else ''
        self.summary.setText(text)
        self.summary.setVisible(bool(text))
        self.show_problem(session)
        if self.records is not None:
            if self.records.session is not session:     # another case: the marked row means nothing in it
                self.records.table.setCurrentCell(-1,-1)
            self.records.session=session
            self.records.reload()
        self.pending_changed()

    def show_problem(self,session):
        from su2flow_ui.view.theming import status_colors
        from .plain_names import name
        value=session.case.get('MATH_PROBLEM').value or 'DIRECT'
        text=(f'Math problem: {escape(name("MATH_PROBLEM",value))} · '
              f'<a href="general" style="color:{status_colors.accent()}">Change in General</a>')
        if text!=self.problem.text():               # a new text takes the mark off the link
            self.problem.setText(text)

    def recolor(self,*_):
        if self.document is not None:
            self.show_problem(self.document.session)

    def choose_scope(self,scope):
        """One configuration or zone for the list and all settings of the page."""
        if self.records is not None:
            index=self.records.scope.findData(scope)
            if index>=0 and index!=self.records.scope.currentIndex():
                self.records.scope.setCurrentIndex(index)
                self.records.reload()
        for group in self.groups.values():
            index=group.scope.findData(scope)
            if index>=0 and index!=group.scope.currentIndex():
                group.scope.setCurrentIndex(index)
                group.reload()

    # ------------------------------------------------------------ edits that wait
    def waiting(self):
        """(scope, key, MenuItem name, page) of the first edit that waits, or None."""
        for scope,key in self.document.pending:
            found=place(self.document.session.nav,key)
            return scope,key,*(found or ('','More settings'))
        return None

    def here(self,key):
        from .desktop_native import location
        found=location(self.document.session.nav).get(key)
        return found is not None and found[0].id in self.groups

    def can_edit(self):
        """A list changes the file. An edit that waits would be lost or refused then, so it comes first."""
        if self.document.pending:
            self.tell_waiting()
            return False
        try:
            self.records.session=self.document.current()
        except ValueError as exc:
            self.notice.setText(shown(exc))
            self.notice.show()
            return False
        self.notice.hide()
        return True

    def tell_waiting(self):
        scope,key,menu,where=self.waiting()
        item=self.document.session.nav.item(key)
        name=boundary_label(key) if 'MARKER' in key else item.label or key
        more=len(self.document.pending)-1
        others=f' and {more} more' if more else ''
        self.notice.setToolTip('\n'.join(k for _,k in self.document.pending))
        if self.here(key):
            self.notice.setText(f'“{name}”{others} on this page is not applied yet. '
                                'Apply or revert it before you change the list.')
        else:
            self.notice.setText(f'“{name}”{others} on {where} is not applied yet. '
                                'Apply or revert it there before you change the list.')
        self.notice.show()
        self.go.setText('Show it' if self.here(key) else 'Open '+where.rsplit(' › ',1)[-1])
        self.go.setVisible(bool(menu))

    def pending_changed(self):
        """An edit of another page shows its notice at once. One of this page does so when a list button is pressed."""
        if self.document is None or self.records is None:
            return
        found=self.waiting()
        if found and (not self.here(found[1]) or not self.notice.isHidden()):
            self.tell_waiting()
        elif not found:
            self.notice.hide()
            self.go.hide()

    def open_waiting(self):
        found=self.waiting()
        if found:
            open_key(self.window_of(),found[1],found[0])


class ObjectivesPage(OptimizationPage):
    TITLE='Objectives'
    KIND='Objective'
    GROUPS=(('objectives','Objective options',True),)


class ConstraintsPage(OptimizationPage):
    TITLE='Constraints'
    KIND='Constraint'
    ALSO=('constraints',)


class DesignVariablesPage(OptimizationPage):
    TITLE='Design Variables'
    KIND='DesignVariable'
    GROUPS=(('design_variables','Design variable options',True),)


class FFDBoxesPage(OptimizationPage):
    TITLE='FFD Boxes'
    KIND='FFDBox'
    GROUPS=(('ffd','FFD options',True),)


class AdjointPage(OptimizationPage):
    TITLE='Adjoint'
    GROUPS=(('adjoint','Adjoint settings',True),)


class OptimizationSettingsPage(OptimizationPage):
    TITLE='Settings'
    GROUPS=(('optimizer','Optimizer',True),('geometry','Geometry Evaluation',False),
            ('structural_optimization','Structural Optimization',False),('inverse_design','Inverse Design',False))


PAGES=(ObjectivesPage,ConstraintsPage,DesignVariablesPage,FFDBoxesPage,AdjointPage,OptimizationSettingsPage)
