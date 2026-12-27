"""SU2 state captured on the GUI thread for the existing recovery timer."""
import shutil
from tempfile import NamedTemporaryFile
import h5py
from core.source_store import StoredBytes
from .project_store import write_group
from .numeric_fields import NumericDraft
from .list_fields import ListDraft


def snapshot(data,pending):
    if not pending:
        return data
    records,mesh,solution,field,*extra=data
    display=dict(field) if isinstance(field,dict) else dict(point=field)
    rows=[]
    for (scope,key),value in pending.items():
        if isinstance(value,NumericDraft):
            kind,raw='numbers',value.entries
        elif isinstance(value,ListDraft):
            kind,raw='rows',value.rows
        elif isinstance(value,str):
            kind,raw='text',value
        else:
            raise ValueError('Unexpected draft for '+key)
        rows.append((scope,key,kind,raw))
    display['drafts']=rows
    return records,mesh,solution,display,*extra


def drafts(case,display):
    pending={}
    if not isinstance(display,dict):
        return pending
    for scope,key,kind,raw in display.get('drafts',[]):
        if scope not in case.scopes() or case.table.get(key) is None or (scope,key) in pending:
            raise ValueError('Invalid saved draft key')
        if kind=='numbers' and isinstance(raw,list) and all(isinstance(v,str) for v in raw):
            value=NumericDraft(tuple(raw))
        elif kind=='rows' and isinstance(raw,list) and all(
                isinstance(row,list) and all(isinstance(v,str) for v in row) for row in raw):
            value=ListDraft(tuple(tuple(row) for row in raw))
        elif kind=='text' and isinstance(raw,str):
            value=raw
        else:
            raise ValueError('Invalid saved draft for '+key)
        pending[scope,key]=value
    return pending


def write_recovery(db,data,xml,epoch,title_page=None,view=None):
    """``title_page`` and ``view`` are the notes that a normal save writes too."""
    from . import report_fields,shown_view
    from su2flow_ui.core_utils.atomic_io import ensure_free_space,fsync_file,replace_with_retry
    dest=db.recoveryPath
    before=db.workingCopyStamp()
    def size(value):
        if isinstance(value,(bytes,StoredBytes)):
            return len(value)
        if isinstance(value,tuple):
            return sum(map(size,value))
        return 0
    ensure_free_space(dest.parent,2*(before[1] if before else 0)+len(xml)+size(data)+db.SAVE_SPACE_MARGIN,
                      'write a recovery copy')
    with NamedTemporaryFile(dir=dest.parent,prefix=dest.name+'.',suffix='.tmp',delete=False) as tmp:
        from pathlib import Path
        stage=Path(tmp.name)
    try:
        if before:
            shutil.copyfile(db.workingCopyPath,stage)
            if before!=db.workingCopyStamp():
                return False
        with h5py.File(stage,'a' if before else 'w') as f:
            if 'configuration' in f:
                del f['configuration']
            f['configuration']=xml
            write_group(f,*data)
            f.flush()       # a full disk is an error here, not in the close
        report_fields.write(stage,title_page)
        shown_view.write(stage,view)
        fsync_file(stage)
        with db._recoveryLock:
            if epoch!=db.recoveryEpoch or before!=db.workingCopyStamp():
                return False
            replace_with_retry(stage,dest)
        return True
    finally:
        stage.unlink(missing_ok=True)

