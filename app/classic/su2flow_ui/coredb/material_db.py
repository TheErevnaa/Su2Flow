#!/usr/bin/env python
# -*- coding: utf-8 -*-

from PySide6.QtCore import QCoreApplication, QObject

from su2flow_ui.base.material.material import NON_NEWTONIAN_VISCOSITY_SPECIFICATIONS
from su2flow_ui.coredb.general_db import GeneralDB
import su2flow_ui.coredb.libdb as xml
from su2flow_ui.base.material.material import Phase, MaterialType, SpecificHeatSpecification, DensitySpecification, TransportSpecification
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.models_db import ModelsDB
from .configurations import ConfigurationException
from .material_schema import MaterialSchema
from .turbulence_model_db import TurbulenceModelsDB, TurbulenceModel

MATERIAL_XPATH = '/materials/material'

class IMaterialObserver(QObject):
    def materialRemoving(self, db, mid: str):
        pass
    #
    # def mixtureAdded(self, db, mid: str, species, primary):
    #     pass
    #
    # def mixtureRemoving(self, db, mid: str):
    #     pass

    def specieAdded(self, db, mid: str, mixtureID):
        pass

    def specieRemoving(self, db, mid: str, primarySpecie: str):
        pass

    def _removeSpecieInComposition(self, primarySpecie, specieElement):
        mixture = specieElement.getparent()
        mixture.remove(specieElement)

        allZero = True
        for specie in xml.getElements(mixture, 'specie'):
            allZero = allZero and (float(xml.getText(specie, 'value')) == 0)

        if allZero:
            element = xml.getElement(mixture, f'specie[mid="{primarySpecie}"]')
            xml.setText(element, 'value', '1')


def _rootElement():
    return coredb.CoreDB().getElement(MaterialDB.MATERIALS_XPATH)


def _newID(db):
    return db.availableID(MATERIAL_XPATH, 'mid')


def _newName(db, name):
    return db.toUniqueText(MATERIAL_XPATH, 'name', name)


class MaterialDB(object):
    MATERIALS_XPATH = 'materials'

    _observers = []

    @classmethod
    def registerObserver(cls, observer):
        cls._observers.append(observer)

    @classmethod
    def getXPath(cls, mid: str) -> str:
        return f'{MATERIAL_XPATH}[@mid="{mid}"]'

    @classmethod
    def getXPathByName(cls, name: str) -> str:
        return f'{MATERIAL_XPATH}[name="{name}"]'

    @classmethod
    def getName(cls, mid: str):
        return coredb.CoreDB().getValue(cls.getXPath(mid) + '/name')

    @staticmethod
    def deriveOpenfoamName(name: str) -> str:
        """Derive a valid OpenFOAM phase/field token from a display name."""
        return name.replace(' ', '').replace('-', '_')

    @classmethod
    def getOpenfoamName(cls, mid: str) -> str:
        """Explicit OpenFOAM phase/field identity for a material.

        Returns the user-set ``<material>/openfoamName`` override when present,
        otherwise the token derived from the material display name. This is the
        single source of truth for phase-qualified field names (alpha.<p>, U.<p>,
        …) and the phaseProperties ``phases`` list across every multiphase solver.
        """
        db = coredb.CoreDB()
        xpath = cls.getXPath(mid) + '/openfoamName'
        if db.exists(xpath):
            override = db.getValue(xpath)
            if override and override.strip():
                return override.strip()
        return cls.deriveOpenfoamName(cls.getName(mid))

    @classmethod
    def getPhase(cls, mid: str) -> Phase:
        return Phase(coredb.CoreDB().getValue(cls.getXPath(mid) + '/phase'))

    @classmethod
    def getType(cls, mid: str):
        return MaterialType(coredb.CoreDB().getValue(cls.getXPath(mid) + '/type'))

    @classmethod
    def dbTextToPhase(cls, DBText) -> Phase:
        if DBText == 'gas':
            return Phase.GAS
        elif DBText == 'liquid':
            return Phase.LIQUID
        elif DBText == 'solid':
            return Phase.SOLID

    @classmethod
    def getPhaseText(cls, phase) -> str:
        return {
            Phase.GAS:      QCoreApplication.translate('MaterialDB', 'Gas'),
            Phase.LIQUID:   QCoreApplication.translate('MaterialDB', 'Liquid'),
            Phase.SOLID:    QCoreApplication.translate('MaterialDB', 'Solid')
        }.get(phase)

    @classmethod
    def densitySpecToText(cls, spec) -> str:
        texts = {
            DensitySpecification.CONSTANT:                   QCoreApplication.translate('MaterialDB', 'Constant'),
            DensitySpecification.PERFECT_GAS:                QCoreApplication.translate('MaterialDB', 'Perfect Gas'),
            DensitySpecification.POLYNOMIAL:                 QCoreApplication.translate('MaterialDB', 'Polynomial'),
            DensitySpecification.R_POLYNOMIAL:               QCoreApplication.translate('MaterialDB', 'rPolynomial'),
            DensitySpecification.INCOMPRESSIBLE_PERFECT_GAS: QCoreApplication.translate('MaterialDB',
                                                                                        'Incompressible-perfect-gas'),
            DensitySpecification.REAL_GAS_PENG_ROBINSON:     QCoreApplication.translate('MaterialDB',
                                                                                        'Real-gas-peng-robinson'),
            DensitySpecification.BOUSSINESQ:                 QCoreApplication.translate('MaterialDB', 'Boussinesq'),
            DensitySpecification.PERFECT_FLUID:              QCoreApplication.translate('MaterialDB', 'Perfect Fluid'),
            DensitySpecification.TABLE:                      QCoreApplication.translate('MaterialDB', 'Table'),
        }

        if spec in texts:
            return texts[spec]
        else:
            return 'Unknown Spec.'

    @classmethod
    def specificHeatSpecToText(cls, spec) -> str:
        texts = {
            SpecificHeatSpecification.CONSTANT:   QCoreApplication.translate('MaterialDB', 'Constant'),
            SpecificHeatSpecification.POLYNOMIAL: QCoreApplication.translate('MaterialDB', 'Polynomial'),
            SpecificHeatSpecification.JANAF:      QCoreApplication.translate('MaterialDB', 'JANAF'),
            SpecificHeatSpecification.TABLE:      QCoreApplication.translate('MaterialDB', 'Table'),
        }

        if spec in texts:
            return texts[spec]
        else:
            return 'Unknown Spec.'

    @classmethod
    def transportSpecToText(cls, spec) -> str:
        texts = {
            TransportSpecification.CONSTANT:         QCoreApplication.translate('MaterialDB', 'Constant'),
            TransportSpecification.SUTHERLAND:       QCoreApplication.translate('MaterialDB', 'Sutherland'),
            TransportSpecification.POLYNOMIAL:       QCoreApplication.translate('MaterialDB', 'Polynomial'),
            TransportSpecification.CROSS_POWER_LAW:  QCoreApplication.translate('MaterialDB', 'Cross'),
            TransportSpecification.HERSCHEL_BULKLEY: QCoreApplication.translate('MaterialDB', 'Herschel-bulkley'),
            TransportSpecification.BIRD_CARREAU:     QCoreApplication.translate('MaterialDB', 'Bird-Carreau'),
            TransportSpecification.POWER_LAW:        QCoreApplication.translate('MaterialDB', 'Non-newtonian-power-law'),
            TransportSpecification.CASSON:           QCoreApplication.translate('MaterialDB', 'Casson'),
            TransportSpecification.STRAIN_RATE_FUNCTION:
                QCoreApplication.translate('MaterialDB', 'Strain-rate function'),
            TransportSpecification.TABLE:            QCoreApplication.translate('MaterialDB', 'Table'),
        }

        if spec in texts:
            return texts[spec]
        else:
            return 'Unknown Spec.'

    @classmethod
    def isFluid(cls, mid):
        return cls.getPhase(mid) != Phase.SOLID

    @classmethod
    def getMaterialComposition(cls, xpath, mid: str):
        if MaterialDB.getType(mid) == MaterialType.MIXTURE:
            return [(xml.getText(e, 'mid'), float(xml.getText(e, 'value')))
                    for e in coredb.CoreDB().getElements(f'{xpath}/mixture[mid="{mid}"]/specie')]

        return [(mid, 1)]

    @classmethod
    def getPrimarySpecie(cls, mid: str) -> str:
        return xml.getText(_rootElement(), f'material[@mid="{mid}"]/mixture/primarySpecie')

    @classmethod
    def getSpecies(cls, mid: str):
        return {xml.getAttribute(e.getparent(), 'mid'): xml.getText(e.getparent(), 'name')
                for e in xml.getElements(_rootElement(), f'material/specie[mixture="{mid}"]')}

    @classmethod
    def getMixture(cls, mid: str):
        return xml.getText(coredb.CoreDB().getElement(MaterialDB.getXPath(mid) + '/specie'), 'mixture')

    @classmethod
    def getMaterials(cls, type_=None) -> list[(str, str, str, str)]:
        """Returns configured materials

        Returns configured materials with name, chemicalFormula and phase

        Args:
            type_: Material type (nonmixture, mixture, specie, or None)

        Returns:
            List of materials in tuple, '(id, name, chemicalFormula, phase)'
        """
        elements = coredb.CoreDB().getElements('/materials/material')

        if type_ is None:
            return [(xml.getAttribute(e, 'mid'),
                     xml.getText(e, 'name'),
                     xml.getText(e, 'type'),
                     xml.getText(e, 'phase'))
                    for e in elements if xml.getText(e, 'type') != 'specie']
        else:
            return [(xml.getAttribute(e, 'mid'),
                     xml.getText(e, 'name'),
                     xml.getText(e, 'type'),
                     xml.getText(e, 'phase'))
                    for e in elements if xml.getText(e, 'type') == type_]

    @classmethod
    def addNonMixture(cls, db, base: str) -> str:
        mid = _newID(db)
        name = _newName(db, base)
        _rootElement().append(MaterialSchema.newNonMixture(mid, name, base))
        db.setValue(MaterialDB.getXPath(mid) + '/name', name)   # For increase configuCount of CoreDB

        return mid

    @classmethod
    def removeMaterial(cls, db, mid: str):
        materials = _rootElement()

        material = xml.getElement(materials, f'material[@mid="{mid}"]')
        materialType = MaterialType(xml.getText(material, 'type'))
        if material is None or materialType == MaterialType.SPECIE:
            raise LookupError

        if len(xml.getElements(materials, 'material')) == 1:  # this is the last material in the list
            raise ConfigurationException(
                QCoreApplication.translate('MaterialDB',
                                           "Material cannot be removed. At least one material is required."))

        for observer in cls._observers:
            observer.materialRemoving(db, mid)

        if materialType == MaterialType.MIXTURE:
            for sid in MaterialDB.getSpecies(mid):
                xml.removeElement(materials, f'material[@mid="{sid}"]')

        materials.remove(material)

    @classmethod
    def availableDensitySpec(cls, mtype: MaterialType, phase: Phase) -> list[DensitySpecification]:
        densitySpecs = [
            DensitySpecification.CONSTANT,
        ]

        # Compressible flow forces the energy equation on; offer the
        # temperature/pressure-dependent density laws as soon as the flow type
        # is compressible so the material dialog is not order-dependent on the
        # energy toggle (obliqueShock: material step precedes the models step).
        from su2flow_ui.coredb.general_db import GeneralDB
        if ModelsDB.isEnergyModelOn() or GeneralDB.isCompressible():
            if phase == Phase.GAS:
                densitySpecs.extend([
                    DensitySpecification.PERFECT_GAS,
                    DensitySpecification.POLYNOMIAL,
                    DensitySpecification.R_POLYNOMIAL,
                    DensitySpecification.INCOMPRESSIBLE_PERFECT_GAS,
                ])

                if GeneralDB.isPressureBased() \
                    and not ModelsDB.anyMultiphaseRegion() \
                    and mtype == MaterialType.NONMIXTURE:
                    # FA-A45-4: thermos.csv has PengRobinsonGas only in heheuPsiThermo mixture rows,
                    # so no non-mixture combination is admitted: not offered
                    densitySpecs.extend([
                        DensitySpecification.BOUSSINESQ,
                    ])

            elif phase == Phase.LIQUID:
                # Compressible-liquid density laws are valid for multiphase
                # phases too — each VoF phase carries its own
                # physicalProperties.<phase> (compressibleVoF depthCharge3D
                # water is rPolynomial). Previously hidden when a multiphase
                # model was on.
                densitySpecs.extend([
                    DensitySpecification.POLYNOMIAL,
                    DensitySpecification.R_POLYNOMIAL,
                ])

                if GeneralDB.isPressureBased() \
                    and not ModelsDB.anyMultiphaseRegion() \
                    and mtype == MaterialType.NONMIXTURE:
                    densitySpecs.append(DensitySpecification.PERFECT_FLUID)

            else:  #phase == Phase.SOLID
                densitySpecs.extend([
                    # v13 heSolidThermo is rhoConst only: no polynomial density (ml-addcase)
                ])

        if _offersTable(mtype, phase):  # v70: Table, the whole forTabulated set (_offersTable)
            densitySpecs.append(DensitySpecification.TABLE)
        return densitySpecs


    @classmethod
    def availableSpecificHeatSpecs(cls, mtype: MaterialType, phase: Phase) -> list[SpecificHeatSpecification]:
        specificHeatSpecs = [
                SpecificHeatSpecification.CONSTANT,
        ]

        if ModelsDB.isEnergyModelOn():
            specificHeatSpecs.extend([
                    SpecificHeatSpecification.POLYNOMIAL,
            ])
            if phase == Phase.GAS:  # v13 has no solid janaf (forSolids.H, solidThermo template)
                specificHeatSpecs.append(SpecificHeatSpecification.JANAF)
            elif phase == Phase.SOLID:  # ml-wsolid 6.4: Cv(T) table -> eIcoTabulated
                specificHeatSpecs.append(SpecificHeatSpecification.TABLE)

        if _offersTable(mtype, phase):  # v70: Table, the whole forTabulated set (_offersTable)
            specificHeatSpecs.append(SpecificHeatSpecification.TABLE)
        return specificHeatSpecs


    @classmethod
    def availableTransportSpecs(cls, mtype: MaterialType, phase: Phase) -> list[TransportSpecification]:
        transportSpecs = [
            TransportSpecification.CONSTANT,
        ]

        if phase == Phase.GAS:
            if ModelsDB.isEnergyModelOn():
                transportSpecs.extend([
                    TransportSpecification.SUTHERLAND,
                    TransportSpecification.POLYNOMIAL,
                ])

        elif phase == Phase.LIQUID:
            if ModelsDB.isEnergyModelOn():
                transportSpecs.extend([
                    TransportSpecification.POLYNOMIAL,
                ])

            if TurbulenceModelsDB.getModel() != TurbulenceModel.INVISCID:
                transportSpecs.extend([
                    TransportSpecification.CROSS_POWER_LAW,
                    TransportSpecification.HERSCHEL_BULKLEY,
                    TransportSpecification.BIRD_CARREAU,
                    TransportSpecification.POWER_LAW,
                    # The last two entries of v13's generalisedNewtonianViscosityModel
                    # table. FF-0834: laminar writes them as laminar generalisedNewtonian;
                    # under RAS / LES v13 reads them from the model's coeffDict
                    # viscosityModel (RASModel.C:58-75, LESModel.C:58-75), written by
                    # MomentumTransport._constructTurbulentViscosity.
                    TransportSpecification.CASSON,
                    TransportSpecification.STRAIN_RATE_FUNCTION,
                ])

        else:  #phase == Phase.SOLID
            if ModelsDB.isEnergyModelOn():
                transportSpecs.extend([
                    TransportSpecification.POLYNOMIAL, TransportSpecification.TABLE,  # ml-wsolid 6.3: tabulatedSolid
                ])


        if _offersTable(mtype, phase):  # v70: Table, the whole forTabulated set (_offersTable)
            transportSpecs.append(TransportSpecification.TABLE)
        return transportSpecs


# --------------------------------------------------------------------------- #
# v70 (material library integration, 06_INTEGRATION_PLAN.md section 6 item 7).
# The `table` specification -- rhoTabulated / hTabulated / tabulated transport,
# one set (forTabulated.H:47-65) -- is offered (MaterialDB.available*) for a
# fluid NON-mixture with energy on: the tables are entered in the Material
# dialog's Tabulated Properties group, which exists for exactly those
# materials. A mixture's species have no table editor, so a mixture is not
# offered it (the writer still writes one whose species hold tables, e.g. from
# the material library).
# --------------------------------------------------------------------------- #
def _offersTable(mtype: MaterialType, phase: Phase) -> bool:
    return (mtype == MaterialType.NONMIXTURE and phase in (Phase.GAS, Phase.LIQUID)
            and ModelsDB.isEnergyModelOn())


# FA-RG5-2: a VoF or drift-flux phase's viscosity is a physicalProperties
# viscosityModel, whose OpenFOAM 13 table holds only `constant`
# (viscosityModelNew.C:52-61, constantViscosityModel.C:37); the
# generalised-Newtonian laws live in the laminar momentumTransport table that
# these modules apply to the whole mixture. They are not offered there.
_availableTransportSpecs_before_phase_viscosity = MaterialDB.availableTransportSpecs.__func__
_CONSTANT_VISCOSITY_MULTIPHASE = ('volumeOfFluid', 'compressibleVoF', 'driftFlux')


def _availableTransportSpecs_phase_viscosity(cls, mtype, phase):
    specs = _availableTransportSpecs_before_phase_viscosity(cls, mtype, phase)
    try: from su2flow_ui.coredb.region_db import RegionDB; _r = (RegionDB.multiphaseRegions() or [''])[0]
    except Exception: _r = ''  # MRMP lane Z: no store open: the region-level read below still answers
    try: model = RegionDB.getMultiphaseModel(_r).value
    except Exception: model = None
    if model in _CONSTANT_VISCOSITY_MULTIPHASE:
        specs = [s for s in specs if s not in NON_NEWTONIAN_VISCOSITY_SPECIFICATIONS]
    return specs


MaterialDB.availableTransportSpecs = classmethod(_availableTransportSpecs_phase_viscosity)
