#!/usr/bin/env python
# -*- coding: utf-8 -*-


from PySide6.QtCore import QObject

import su2flow_ui.coredb.libdb as xml
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.configurations import ConfigurationException
from su2flow_ui.coredb.material_db import IMaterialObserver, MaterialDB


USER_DEFINED_SCALAR_XPATH = 'models/userDefinedScalars/scalar'


class IUserDefinedScalarObserver(QObject):
    def scalarAdded(self, db, scalarID):
        pass

    def scalarRemoving(self, db, scalarID):
        pass


def _rootElement():
    return coredb.CoreDB().getElement(UserDefinedScalarsDB.SCALAR_XPATH)


class UserDefinedScalarsDB:
    SCALAR_XPATH = 'models/userDefinedScalars'

    _observers = []

    @classmethod
    def registerObserver(cls, observer):
        cls._observers.append(observer)

    @classmethod
    def getXPath(cls, scalarID):
        return f'{cls.SCALAR_XPATH}/scalar[@scalarID="{scalarID}"]'

    @classmethod
    def getFieldName(cls, scalarID):
        return coredb.CoreDB().getValue(f'{cls.SCALAR_XPATH}/scalar[@scalarID="{scalarID}"]/fieldName')

    @classmethod
    def removeUserDefinedScalar(cls, db, scalarID):
        scalars = _rootElement()

        scalar = xml.getElement(scalars, f'scalar[@scalarID="{scalarID}"]')
        if scalar is None:
            raise LookupError

        for observer in cls._observers:
            observer.scalarRemoving(db, scalarID)

        scalars.remove(scalar)

        db.increaseConfigCount()

    @classmethod
    def clearUserDefinedScalars(cls, db):
        # A2-01: a write, so in a transaction of its own (nested when the
        # caller holds one); polymesh_loader._clearForNewMesh calls it bare.
        with db:
            removed = False

            scalars = _rootElement()
            for scalar in xml.getElements(scalars, 'scalar'):
                if xml.getAttribute(scalar, 'scalarID') != '0':
                    scalars.remove(scalar)
                    removed = True

            if removed:
                db.increaseConfigCount()

class MaterialObserver(IMaterialObserver):
    def materialRemoving(self, db, mid: str):
        scalars = [xml.getText(e, 'fieldName') for e in db.getElements(f'{USER_DEFINED_SCALAR_XPATH}[material="{mid}"]')]
        if scalars:
            raise ConfigurationException(
                self.tr('{} is referenced by user-defined scalars {}').format(
                    MaterialDB.getName(mid), ' '.join(scalars)))
