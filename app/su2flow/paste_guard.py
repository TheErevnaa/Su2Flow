"""Flag a pasted list at its own box instead of spreading it over the X, Y and Z boxes."""
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableWidgetItem, QToolTip

from su2flow_ui.view.widgets import xyz_boxes as xyz

_DECIMAL_COMMA=re.compile(r'[+-]?[0-9]+,[0-9]+')
_QUOTED=re.compile(r'"([^"]*)"|([^\s,;()\[\]"]+)')


def is_list(text):
    """More than one value in a text meant for one number."""
    text=str(text or '').strip()
    return len(xyz.splitVector(text))>1 and not _DECIMAL_COMMA.fullmatch(text)


def message(axis,name=''):
    others=' and '.join(a for a in xyz.AXES if a!=axis)
    return (f'Enter one finite number for {name or axis}. '
            f'Only the {axis} value belongs in this box. {others} have their own boxes.')


def _name(boxes,index):
    label=boxes.carrier.accessibleName().strip()
    return f'{label} {xyz.AXES[index]}' if label else xyz.AXES[index]


def _show(widget,text,position=None):
    if widget.isVisible():
        QToolTip.showText(position or widget.mapToGlobal(widget.rect().bottomLeft()),text,widget)


def install():
    """Patch the shared FoamFlow widgets once. Call before the main window is built."""
    if getattr(xyz.XyzBoxes,'_su2_paste_guard',False):
        return
    boxes,table=xyz.XyzBoxes,xyz.PointsTable
    problem,check,to_boxes=boxes.problem,boxes.check,boxes._toBoxes
    check_table,to_table,to_carrier=table.check,table._toTable,table._toCarrier

    def edited(self,box,text):
        # The base spreads three numbers here. The text stays where it was put.
        box.setProperty('typedBefore',text)
        if is_list(text):
            _show(box,self.problem(self.boxes.index(box)))

    def find_problem(self,index):
        if is_list(self.boxes[index].text()):
            return message(xyz.AXES[index],_name(self,index))
        return problem(self,index)

    def mark(self,*args,**kwargs):
        check(self,*args,**kwargs)
        for index,box in enumerate(self.boxes):
            box.setAccessibleDescription(self.problem(index))

    def fill(self,text):
        # A flagged box is stored in quotes. Read it back into the same box.
        text=str(text or '')
        if not self._busy and '"' in text:
            parts=[a or b for a,b in _QUOTED.findall(text)]
            if len(parts)==3:
                self._put(parts)
                self.check()
                return
        to_boxes(self,text)

    def paste(self,text):
        text=str(text or '').strip()
        row,column=self.table.currentRow(),self.table.currentColumn()
        if not text or row<0 or column<0 or not self.table.isEnabled():
            return False
        item=self.table.item(row,column)
        if item is None:
            item=QTableWidgetItem('')
            self.table.setItem(row,column,item)
        if is_list(text):
            if item.text().strip():
                self._su2_refused=(row,column)
                self.check()
            else:
                item.setText(' '.join(text.split()))
            _show(self.table,self.table.item(row,column).toolTip(),
                  self.table.viewport().mapToGlobal(self.table.visualItemRect(item).bottomLeft()))
        else:
            item.setText(text)
        return True

    def mark_table(self):
        check_table(self)
        refused=getattr(self,'_su2_refused',None)
        busy,self._busy=self._busy,True
        try:
            for r in range(self.table.rowCount()):
                for c in range(3):
                    item=self.table.item(r,c)
                    if item is not None and (is_list(item.text()) or refused==(r,c)):
                        item.setData(Qt.ItemDataRole.BackgroundRole,QColor(211,47,47,90))
                        item.setToolTip(message(xyz.AXES[c],f'point {r+1} {xyz.AXES[c]}'))
        finally:
            self._busy=busy

    def table_to_carrier(self,*args):
        if not self._busy:
            self._su2_refused=None
        to_carrier(self,*args)

    def table_from_carrier(self,text):
        if not self._busy:
            self._su2_refused=None
        to_table(self,text)

    boxes._edited,boxes.problem,boxes.check,boxes._toBoxes=edited,find_problem,mark,fill
    table.paste,table.check=paste,mark_table
    table._toCarrier,table._toTable=table_to_carrier,table_from_carrier
    boxes._su2_paste_guard=True
