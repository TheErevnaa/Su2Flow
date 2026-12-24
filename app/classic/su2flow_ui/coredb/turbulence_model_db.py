#!/usr/bin/env python
# -*- coding: utf-8 -*-

from enum import Enum, auto

from PySide6.QtCore import QCoreApplication

from su2flow_ui.coredb import coredb
from .models_db import IndexedEnum


class TurbulenceModel(IndexedEnum):
    INVISCID            = 'inviscid'
    LAMINAR             = 'laminar'
    SPALART_ALLMARAS    = 'spalartAllmaras'
    K_EPSILON           = 'k-epsilon'
    TRANSITION_SST      = 'transitionSST'
    K_OMEGA             = 'k-omega'
    DES                 = 'des'
    LES                 = 'les'


TurbulenceRasModels = {
    TurbulenceModel.SPALART_ALLMARAS,
    TurbulenceModel.K_EPSILON,
    TurbulenceModel.K_OMEGA,
    TurbulenceModel.TRANSITION_SST
}


class KOmegaModel(Enum):
    SST = 'SST'


class RANSModel(Enum):
    SPALART_ALLMARAS = 'spalartAllmaras'
    K_OMEGA_SST = 'kOmegaSST'


class ShieldingFunctions(Enum):
    DDES = 'DDES'
    IDDES = 'IDDES'


class LengthScaleModel(Enum):
    CUBE_ROOT_VOLUME = 'cubeRootVol'
    VAN_DRIEST = 'vanDriest'
    SMOOTH = 'smooth'
    MAX_DELTA_XYZ = 'maxDeltaxyz'
    IDDES_DELTA = 'IDDESDelta'
    PRANDTL = 'Prandtl'


class TurbulenceFields(Enum):
    K = auto()
    EPSILON = auto()
    OMEGA = auto()
    NU_TILDA = auto()


class TurbulenceModelsDB:
    TURBULENCE_MODELS_XPATH = '/models/turbulenceModels'

    _RANSToRASModelMap = {
        RANSModel.SPALART_ALLMARAS: TurbulenceModel.SPALART_ALLMARAS,
        RANSModel.K_OMEGA_SST:      TurbulenceModel.K_OMEGA
    }

    @classmethod
    def getModel(cls, db=None):
        db = db or coredb.CoreDB()
        return TurbulenceModel(db.getValue(cls.TURBULENCE_MODELS_XPATH + '/model'))

    @classmethod
    def updateModel(cls, db, model):
        if TurbulenceModelsDB.getModel() == model:
            return

        db.setValue(TurbulenceModelsDB.TURBULENCE_MODELS_XPATH + '/model', model.value)

    @classmethod
    def getModelKey(cls, db=None):
        """The key of the stored model, such as SpalartAllmaras or kOmegaSST; laminar for none."""
        db = db or coredb.CoreDB()

        def stored(path):
            return db.getValue(f'{cls.TURBULENCE_MODELS_XPATH}/{path}')

        model = stored('model')
        if model == TurbulenceModel.SPALART_ALLMARAS.value:
            return 'SpalartAllmaras'
        if model == TurbulenceModel.K_OMEGA.value:
            return 'kOmegaSST'
        if model == TurbulenceModel.TRANSITION_SST.value:
            return 'kOmegaSSTLM'
        if model == TurbulenceModel.DES.value:
            if stored('des/RANSModel') == RANSModel.K_OMEGA_SST.value:
                return 'kOmegaSSTDES'
            shielding = stored('des/shieldingFunctions') if stored('des/DESOptions/delayedDES') == 'true' else ''
            return 'SpalartAllmaras' + (shielding if shielding in ('DDES', 'IDDES') else 'DES')
        # An older project can hold a model that SU2 does not have, such as k-epsilon.
        key = db.exists(cls.TURBULENCE_MODELS_XPATH + '/modelKey') and stored('modelKey')
        return key or 'laminar' if model in (TurbulenceModel.K_EPSILON.value, TurbulenceModel.LES.value) else 'laminar'

    @classmethod
    def setModelKey(cls, db, model_key):
        model = {'laminar': TurbulenceModel.LAMINAR, 'SpalartAllmaras': TurbulenceModel.SPALART_ALLMARAS,
                 'kOmegaSST': TurbulenceModel.K_OMEGA, 'kOmegaSSTLM': TurbulenceModel.TRANSITION_SST}[model_key]
        db.setValue(cls.TURBULENCE_MODELS_XPATH + '/modelKey', model_key)
        db.setValue(cls.TURBULENCE_MODELS_XPATH + '/model', model.value)
        if model == TurbulenceModel.K_OMEGA:
            db.setValue(cls.TURBULENCE_MODELS_XPATH + '/k-omega/model', 'SST')

    @classmethod
    def setTurbulence(cls, db, value):
        db.setValue(cls.TURBULENCE_MODELS_XPATH + '/turbulence', 'true' if value else 'false')

    @classmethod
    def setPrintCoeffs(cls, db, value):
        db.setValue(cls.TURBULENCE_MODELS_XPATH + '/printCoeffs', 'true' if value else 'false')

    # ---- MOD-009 / MA-019: optional leaves, written only when set ----

    _VANDRIEST_LEAVES = ('yPlusCutOff', 'minWallFaceFraction')

    @classmethod
    def setRawMomentumTransport(cls, db, value):
        db.setValue(cls.TURBULENCE_MODELS_XPATH + '/expert/rawMomentumTransport', value)

    @classmethod
    def setRawModelCoeffs(cls, db, value):
        db.setValue(cls.TURBULENCE_MODELS_XPATH + '/expert/rawModelCoeffs', value)

    @classmethod
    def getWallPrandtlNumber(cls, db=None):
        db = db or coredb.CoreDB()
        return db.getValue(cls.TURBULENCE_MODELS_XPATH + '/thermal/wallPrandtlNumber')

class TurbulenceField:
    def __init__(self, field, symbol, unit, sourceUnits, xpathName):
        self._field = field
        self._symbol = symbol
        self._unit = unit
        self._sourceUnits = sourceUnits
        self._xpathName = xpathName

    @property
    def xpathName(self):
        return self._xpathName

    @property
    def symbol(self):
        return self._symbol

    @property
    def unit(self):
        return self._unit

    @property
    def sourceUnits(self):
        return self._sourceUnits

    def name(self):
        return {
            TurbulenceFields.K:         QCoreApplication.translate('TurbulenceModel', 'Turbulent Kinetic Energy'),
            TurbulenceFields.EPSILON:   QCoreApplication.translate('TurbulenceModel', 'Turbulent Dissipation Rate'),
            TurbulenceFields.OMEGA:     QCoreApplication.translate('TurbulenceModel', 'Specific Dissipation Rate'),
            TurbulenceFields.NU_TILDA:  QCoreApplication.translate('TurbulenceModel', 'Modified Turbulent Viscosity'),
        }.get(self._field)

    def getLabelText(self):
        return f'{self._symbol} ({self._unit})'
