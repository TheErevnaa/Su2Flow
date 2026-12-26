"""A copy of a case that is only read, so that a check of all rules takes a fraction of its time.

The generator searches the whole file for each question of its rules. The copy keeps the place of each key and each
answer about boundaries. A copy of the copy, which a check may edit, asks the generator again."""
from copy import deepcopy

from core.su2model.case import Case
from core.su2model.document import CfgDocument
from core.su2model.tokenizer import ascii_upper


class StillDocument(CfgDocument):
    def held(self):
        owner,first=self.__dict__.get('_still',(None,None))
        return first if owner==id(self) else None

    def has(self,key):
        first=self.held()
        return super().has(key) if first is None else ascii_upper(key) in first

    def entry(self,key):
        first=self.held()
        return super().entry(key) if first is None else first[ascii_upper(key)]


class Answers:
    def __init__(self,scope,inner,known):
        self.scope,self.inner,self.known=scope,inner,known

    def exists(self,kind,fields=None):
        place=self.scope,kind,repr(fields)
        if place not in self.known:
            answer=self.inner.exists(kind,fields)
            if answer is None:              # "not known" holds for this moment only
                return None
            self.known[place]=answer
        return self.known[place]


class StillCase(Case):
    def _objects_for(self,scope):
        inner=super()._objects_for(scope)
        owner,known=self.__dict__.get('_still',(None,None))
        return inner if inner is None or owner!=id(self) else Answers(scope,inner,known)


def still(case):
    case=deepcopy(case)
    if type(case) is not Case:
        return case
    for scope in case.scopes():
        document=case.document(scope)
        first={}
        for entry in document.entries():
            first.setdefault(entry.name,entry)
        if type(document) is CfgDocument:
            document.__class__=StillDocument
            document._still=id(document),first
    case.__class__=StillCase
    case._still=id(case),{}
    return case
