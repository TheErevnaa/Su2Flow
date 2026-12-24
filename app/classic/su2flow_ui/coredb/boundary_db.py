#!/usr/bin/env python
# -*- coding: utf-8 -*-

from enum import Enum
import warnings


import su2flow_ui.coredb.libdb as xml
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.material_db import IMaterialObserver
from su2flow_ui.coredb.region_db import IRegionMaterialObserver, RegionDB, REGION_XPATH
from su2flow_ui.coredb.scalar_model_db import IUserDefinedScalarObserver
from su2flow_ui.base.selector_item import SelectorItem


BOUNDARY_CONDITION_XPATH = REGION_XPATH + '/boundaryConditions/boundaryCondition'


class BoundaryType(Enum):
    # Inlet
    VELOCITY_INLET	    = 'velocityInlet'
    # GG-876: a mesh patch of type mapped / mappedInternal (extrudeMesh,
    # recycling inlets). Its fields are those of a velocity inlet
    # (FIELD_TYPE_ALIASES); its mesh-patch mapping is editable (<mapped>).
    MAPPED              = 'mapped'
    FLOW_RATE_INLET	    = 'flowRateInlet'
    PRESSURE_INLET	    = 'pressureInlet'
    INTAKE_FAN          = 'intakeFan'
    ABL_INLET	        = 'ablInlet'
    OPEN_CHANNEL_INLET  = 'openChannelInlet'
    FREE_STREAM	        = 'freeStream'
    # farFieldRiemann / subsonicInlet removed (T9 R1): no v13 patch field
    # (v13 routes: freeStream, pressureInlet)
    SUPERSONIC_INFLOW	= 'supersonicInflow'
    SUPERSONIC_FREESTREAM = 'supersonicFreestream'
    # Mass-flow supply plenum chamber (acoustic, e.g. helmholtzResonance): p uses
    # plenumPressure (a lumped 0-D chamber model), U uses pressureInletVelocity.
    PLENUM              = 'plenum'
    # Wave boundary (OpenFOAM waves library, e.g. waveSubSurface): U uses
    # waveVelocity; the wave train is defined in constant/waveProperties.
    WAVE                = 'wave'
    # Outlet
    VELOCITY_OUTLET     = 'velocityOutlet'
    FLOW_RATE_OUTLET    = 'flowRateOutlet'
    PRESSURE_OUTLET	    = 'pressureOutlet'
    EXHAUST_FAN         = 'exhaustFan'
    OPEN_CHANNEL_OUTLET = 'openChannelOutlet'
    OUTFLOW	            = 'outflow'
    SUBSONIC_OUTFLOW	= 'subsonicOutflow'
    SUPERSONIC_OUTFLOW	= 'supersonicOutflow'
    # Wall
    WALL	            = 'wall'
    THERMO_COUPLED_WALL	= 'thermoCoupledWall'
    POROUS_JUMP	        = 'porousJump'
    FAN	                = 'fan'
    # Internal
    SYMMETRY	        = 'symmetry'
    INTERFACE	        = 'interface'
    EMPTY	            = 'empty'
    CYCLIC	            = 'cyclic'
    # cyclicACMI removed (T9 R1): v13 has no cyclicACMI patch; offered route is nonConformalCyclic
    NON_CONFORMAL_CYCLIC = 'nonConformalCyclic'
    NON_CONFORMAL_ERROR = 'nonConformalError'
    WEDGE	            = 'wedge'


class GeometricalType(Enum):
    PATCH       = 'patch'
    WALL        = 'wall'
    MAPPED_WALL = 'mappedWall'
    CYCLIC      = 'cyclic'
    CYCLIC_AMI  = 'cyclicAMI'

    NON_CONFORMAL_CYCLIC = 'nonConformalCyclic'
    NON_CONFORMAL_ERROR = 'nonConformalError'
    SYMMETRY    = 'symmetry'
    EMPTY       = 'empty'
    WEDGE       = 'wedge'
    # Zero-face placeholder patch (e.g. aachenBomb 'internalFaces'). Fields must
    # carry the 'internal' constraint patchField for it; any physical BC fatals.
    INTERNAL    = 'internal'
    # Kept as written when a FoamMesh hand-off file describes the mesh
    # (su2flow_ui/mesh/foammesh_handoff.py). Without one,
    # symmetryPlane is still normalised to symmetry at load.
    SYMMETRY_PLANE = 'symmetryPlane'
    # The 0-face patches createNonConformalCouples adds for a non-conformal
    # region interface; they ARE the coupling (v13 misalignedDuct).
    NON_CONFORMAL_MAPPED_WALL = 'nonConformalMappedWall'
    PROCESSOR   = 'processor'
    MAPPED_PATCH = 'mappedPatch'
    # v13 cyclicSlipPolyPatch: a cyclic patch whose fields are cyclicSlip (GAP-V03-70)
    CYCLIC_SLIP = 'cyclicSlip'


TYPE_MAP = {
    BoundaryType.VELOCITY_INLET       : GeometricalType.PATCH,
    BoundaryType.MAPPED               : GeometricalType.PATCH,
    BoundaryType.FLOW_RATE_INLET      : GeometricalType.PATCH,
    BoundaryType.PRESSURE_INLET       : GeometricalType.PATCH,
    BoundaryType.INTAKE_FAN           : GeometricalType.PATCH,
    BoundaryType.ABL_INLET            : GeometricalType.PATCH,
    BoundaryType.OPEN_CHANNEL_INLET   : GeometricalType.PATCH,
    BoundaryType.FREE_STREAM          : GeometricalType.PATCH,
    # farFieldRiemann / subsonicInlet removed (T9 R1): no v13 patch field

    BoundaryType.PLENUM               : GeometricalType.PATCH,
    BoundaryType.WAVE                 : GeometricalType.PATCH,
    BoundaryType.SUPERSONIC_INFLOW    : GeometricalType.PATCH,
    BoundaryType.SUPERSONIC_FREESTREAM: GeometricalType.PATCH,
    BoundaryType.VELOCITY_OUTLET      : GeometricalType.PATCH,
    BoundaryType.FLOW_RATE_OUTLET     : GeometricalType.PATCH,
    BoundaryType.PRESSURE_OUTLET      : GeometricalType.PATCH,
    BoundaryType.EXHAUST_FAN          : GeometricalType.PATCH,
    BoundaryType.OPEN_CHANNEL_OUTLET  : GeometricalType.PATCH,
    BoundaryType.OUTFLOW              : GeometricalType.PATCH,
    BoundaryType.SUBSONIC_OUTFLOW     : GeometricalType.PATCH,
    BoundaryType.SUPERSONIC_OUTFLOW   : GeometricalType.PATCH,
    BoundaryType.WALL                 : GeometricalType.WALL,
    BoundaryType.THERMO_COUPLED_WALL  : GeometricalType.MAPPED_WALL,
    BoundaryType.POROUS_JUMP          : GeometricalType.CYCLIC,
    BoundaryType.FAN                  : GeometricalType.CYCLIC,
    BoundaryType.SYMMETRY             : GeometricalType.SYMMETRY,
    # v13 has no cyclicAMI (FF-P006 F4): an interface pair is a v13 `cyclic`
    # with a transformType (none / rotational / translational).
    BoundaryType.INTERFACE            : GeometricalType.CYCLIC,
    BoundaryType.EMPTY                : GeometricalType.EMPTY,
    BoundaryType.CYCLIC               : GeometricalType.CYCLIC,

    BoundaryType.NON_CONFORMAL_CYCLIC : GeometricalType.NON_CONFORMAL_CYCLIC,
    BoundaryType.NON_CONFORMAL_ERROR  : GeometricalType.NON_CONFORMAL_ERROR,
    BoundaryType.WEDGE                : GeometricalType.WEDGE,
}


# WS-A1a: physical boundary types removed for OpenFOAM v13 because they expand to
# NextFOAM-only patch fields (subsonicOutflow; farfieldRiemann and subsonicInlet were removed)
# that do not exist in Foundation v13 — the solver fatals with "Unknown
# patchField type" at read time. They are no longer offered in the picker, but a
# hand-edited or imported project could still carry one, so the case generator
# guards against them (see CaseGenerator._validate) rather than silently emitting
# an invalid patch field.
#
# NOTE: Supersonic Inflow/Outflow are intentionally NOT here — they expand to
# valid stock fixedValue/zeroGradient (decision A5), so they remain generatable
# even though they were trimmed from the picker.
# GG-876: the field writers see a Mapped boundary as the physical type it
# stands for (coredb_reader.Region.boundaries); the mesh patch keeps its
# mapped / mappedInternal type (polymesh/boundary.py).
FIELD_TYPE_ALIASES = {BoundaryType.MAPPED.value: BoundaryType.VELOCITY_INLET.value}
MAPPED_MESH_PATCH_TYPES = ('mapped', 'mappedInternal')


UNSUPPORTED_V13_BOUNDARY_TYPES = frozenset({
    # farFieldRiemann / subsonicInlet removed (T9 R1): no v13 patch field

    BoundaryType.SUBSONIC_OUTFLOW,
})


class WallHeatTransferMode(Enum):
    ADIABATIC = 'adiabatic'
    CONSTANT_TEMPERATURE = 'constantTemperature'
    TEMPERATURE_DISTRIBUTION = 'temperatureDistribution'
    CONSTANT_HEAT_FLUX = 'constantHeatFlux'
    CONVECTION = 'convection'
    SMOLUCHOWSKI_JUMP = 'smoluchowskiJump'
    EXTERNAL_COUPLED = 'externalCoupled'
    THERMAL_BAFFLE_1D = 'thermalBaffle1D'  # GG-007
    TEMPERATURE_PROFILE = 'temperatureProfile'  # GAP-V03-21: fixedProfile


class InterfaceMode(Enum):
    INTERNAL_INTERFACE = 'internalInterface'
    ROTATIONAL_PERIODIC = 'rotationalPeriodic'
    TRANSLATIONAL_PERIODIC = 'translationalPeriodic'
    REGION_INTERFACE = 'regionInterface'


class StructuralConstraint(Enum):
    CLAMPED = 'clamped'         # fixedValue (0 0 0) — no displacement
    TRACTION = 'traction'       # tractionDisplacement — applied load
    FREE = 'free'               # zeroGradient — unconstrained
    SYMMETRY = 'symmetry'       # symmetry plane



class BoundaryDB:
    BOUNDARY_CONDITIONS_XPATH = '/regions/region/boundaryConditions'
    ABL_INLET_CONDITIONS_XPATH = '/general/atmosphericBoundaryLayer'

    _coupledBoundaryType = {
        BoundaryType.THERMO_COUPLED_WALL,
        BoundaryType.POROUS_JUMP,
        BoundaryType.FAN,
        BoundaryType.INTERFACE,
        BoundaryType.CYCLIC,

        BoundaryType.NON_CONFORMAL_CYCLIC,
    }

    @classmethod
    def getXPath(cls, bcid):
        return f'{BOUNDARY_CONDITION_XPATH}[@bcid="{bcid}"]'

    @classmethod
    def getXPathByName(cls, rname, bcname):
        return f'{REGION_XPATH}[name="{rname}"]/boundaryConditions/boundaryCondition[name="{bcname}"]'

    @classmethod
    def getBoundaryName(cls, bcid):
        return coredb.CoreDB().getValue(cls.getXPath(bcid) + '/name')

    @classmethod
    def getBoundaryRegion(cls, bcid):
        return coredb.CoreDB().getValue(cls.getXPath(bcid) + '/../../name')

    @classmethod
    def getBoundaryText(cls, bcid):
        rname = cls.getBoundaryRegion(bcid)
        r = '' if rname == '' else rname + ':'
        return f'{r}{cls.getBoundaryName(bcid)}' if bcid else ''

    @classmethod
    def getBoundaryTypeByName(cls, rname, bcname):
        return coredb.CoreDB().getValue(
            f'/regions/region[name="{rname}"]/boundaryConditions/boundaryCondition[name="{bcname}"]/physicalType')

    @classmethod
    def needsCoupledBoundary(cls, bctype: BoundaryType):
        return bctype in cls._coupledBoundaryType

    # ─────────────────────────────────────────────────────────────────────
    # Typed setters for boundary condition mutations.
    # These replace raw db.setValue() calls in view dialog files.
    # All accept an optional db= parameter; omitting it emits a
    # DeprecationWarning to support incremental migration.
    # ─────────────────────────────────────────────────────────────────────

    @classmethod
    def _get_db(cls, db, method_name):
        """Return db instance, issuing deprecation warning if db is None."""
        if db is None:
            warnings.warn(
                f"BoundaryDB.{method_name}() called without explicit db= is deprecated",
                DeprecationWarning, stacklevel=3
            )
            return coredb.CoreDB()
        return db

    # ── Velocity ──

    @classmethod
    def setWallMotionType(cls, bcid, motion_type, db=None):
        """Set wall motion type (stationaryWall / movingWall)."""
        db = cls._get_db(db, 'setWallMotionType')
        xpath = cls.getXPath(bcid) + '/velocity/wallMotion/type'
        db.setValue(xpath, motion_type if isinstance(motion_type, str) else motion_type.value)

    @classmethod
    def setAtmosphericWall(cls, bcid, enabled, db=None):
        """Set whether this wall uses atmospheric wall treatment."""
        db = cls._get_db(db, 'setAtmosphericWall')
        xpath = cls.getXPath(bcid) + '/velocity/wallMotion/stationaryWall/atmosphericWall'
        db.setValue(xpath, 'true' if enabled else 'false')

    @classmethod
    def setMovingWallMotion(cls, bcid, motion, db=None):
        """Set moving wall motion type (translational/rotational/meshMotion)."""
        db = cls._get_db(db, 'setMovingWallMotion')
        xpath = cls.getXPath(bcid) + '/velocity/wallMotion/movingWall/motion'
        db.setValue(xpath, motion if isinstance(motion, str) else motion.value)

    @classmethod
    def setTranslationalWallVelocity(cls, bcid, x, y, z, db=None):
        """Set translational moving wall velocity vector."""
        db = cls._get_db(db, 'setTranslationalWallVelocity')
        base = cls.getXPath(bcid) + '/velocity/translationalMovingWall/velocity'
        db.setValue(f'{base}/x', str(x))
        db.setValue(f'{base}/y', str(y))
        db.setValue(f'{base}/z', str(z))

    @classmethod
    def setRotationalWallSpeed(cls, bcid, speed, db=None):
        """Set rotational moving wall speed."""
        db = cls._get_db(db, 'setRotationalWallSpeed')
        xpath = cls.getXPath(bcid) + '/velocity/rotationalMovingWall/speed'
        db.setValue(xpath, str(speed))

    @classmethod
    def setRotationAxisOrigin(cls, bcid, x, y, z, db=None):
        """Set rotation axis origin point."""
        db = cls._get_db(db, 'setRotationAxisOrigin')
        base = cls.getXPath(bcid) + '/velocity/rotationalMovingWall/rotationAxisOrigin'
        db.setValue(f'{base}/x', str(x))
        db.setValue(f'{base}/y', str(y))
        db.setValue(f'{base}/z', str(z))

    @classmethod
    def setRotationAxisDirection(cls, bcid, x, y, z, db=None):
        """Set rotation axis direction vector."""
        db = cls._get_db(db, 'setRotationAxisDirection')
        base = cls.getXPath(bcid) + '/velocity/rotationalMovingWall/rotationAxisDirection'
        db.setValue(f'{base}/x', str(x))
        db.setValue(f'{base}/y', str(y))
        db.setValue(f'{base}/z', str(z))

    # ── Shear ──

    @classmethod
    def setShearCondition(cls, bcid, condition, db=None):
        """Set wall shear condition (noSlip / slip)."""
        db = cls._get_db(db, 'setShearCondition')
        xpath = cls.getXPath(bcid) + '/velocity/shearCondition'
        db.setValue(xpath, condition if isinstance(condition, str) else condition.value)

    @classmethod
    def setWallRoughness(cls, bcid, height, constant, db=None):
        """Set wall roughness parameters."""
        db = cls._get_db(db, 'setWallRoughness')
        base = cls.getXPath(bcid) + '/velocity/wallRoughness'
        db.setValue(f'{base}/height', str(height))
        db.setValue(f'{base}/constant', str(constant))

    # ── Contact Angles ──

    @classmethod
    def setContactAngleModel(cls, bcid, model, db=None):
        """Set wall adhesion contact angle model."""
        db = cls._get_db(db, 'setContactAngleModel')
        xpath = cls.getXPath(bcid) + '/wallAdhesions/model'
        db.setValue(xpath, model if isinstance(model, str) else model.value)

    # ── Radiation ──

    @classmethod
    def setWallEmissivity(cls, bcid, emissivity, db=None):
        """Set wall emissivity for radiation."""
        db = cls._get_db(db, 'setWallEmissivity')
        xpath = cls.getXPath(bcid) + '/radiation/wallEmissivity'
        db.setValue(xpath, str(emissivity))

    # ── Turbulence ──

    @classmethod
    def setTurbulenceCoefficients(cls, bcid, *, cmu=None, kappa=None,
                                   e=None, roughness_factor=None, db=None):
        """Set turbulence wall function coefficients."""
        db = cls._get_db(db, 'setTurbulenceCoefficients')
        base = cls.getXPath(bcid) + '/turbulence'
        if cmu is not None:
            db.setValue(f'{base}/Cmu', str(cmu))
        if kappa is not None:
            db.setValue(f'{base}/kappa', str(kappa))
        if e is not None:
            db.setValue(f'{base}/E', str(e))
        if roughness_factor is not None:
            db.setValue(f'{base}/roughnessFactor', str(roughness_factor))

    # ── Interface ──

    @classmethod
    def setInterfaceMode(cls, bcid, mode, db=None):
        """Set interface mode (internalInterface/rotational/translational/region)."""
        db = cls._get_db(db, 'setInterfaceMode')
        xpath = cls.getXPath(bcid) + '/interface/mode'
        db.setValue(xpath, mode if isinstance(mode, str) else mode.value)

    @classmethod
    def getBoundarySelectorItems(cls, types=None, regions=None) -> list[SelectorItem]:
        db = coredb.CoreDB()

        items = []
        for rname in db.getRegions():
            if regions is not None and rname not in regions:   # FA-A40-14
                continue
            r = '' if rname == '' else rname + ':'
            for bcid, bcname, ptype in db.getBoundaryConditions(rname):
                if types is None or BoundaryType(ptype) in types:
                    items.append(SelectorItem(f'{r}{bcname}', bcname, str(bcid)))

        return items

    @classmethod
    def getBoundarySelectorItemsForCoupling(cls, coupleBcid, inRegion=True):
        db = coredb.CoreDB()

        items = []
        regions = [cls.getBoundaryRegion(coupleBcid)] if inRegion else db.getRegions()
        for rname in regions:
            r = '' if rname == '' or inRegion else rname + ':'
            for id_, bcname, ptype in db.getBoundaryConditions(rname):
                bcid = str(id_)
                if bcid != coupleBcid:
                    items.append(SelectorItem(f'{r}{bcname}', bcname, bcid))

        return items

    @classmethod
    def getBoundaryConditionsByType(cls, physicalType: BoundaryType, rname=None) -> list[tuple[int, str]]:
        """Returns list of boundary conditions in the region

        Returns list of boundary conditions for the type

        Args:
            physicalType: physical type
            rname: region name, None or '' for all regions

        Returns:
            List of boundary conditions in tuple, '(bcid, name)'
        """
        regionXPath = RegionDB.getXPath(rname) if rname else REGION_XPATH

        return [
            # (int(e.attrib['bcid']), e.find('name', namespaces=nsmap).text)
            (int(e.attrib['bcid']), xml.getText(e, 'name'))
            for e
            in coredb.CoreDB().getElements(
                f'{regionXPath}/boundaryConditions/boundaryCondition[physicalType="{physicalType.value}"]')]


def getBoundaryElements(rname):
    return coredb.CoreDB().getElements(f'{RegionDB.getXPath(rname)}/boundaryConditions/boundaryCondition')


class MaterialObserver(IMaterialObserver):
    def materialRemoving(self, db, mid: str):
        for wallAdhesion in db.getElements(
                f'{BOUNDARY_CONDITION_XPATH}/wall/wallAdhesions/wallAdhesion[mid="{mid}"]'):
            wallAdhesion.getparent().remove(wallAdhesion)

        for volumeFraction in db.getElements(
                f'{BOUNDARY_CONDITION_XPATH}/volumeFractions/volumeFraction[material="{mid}"]'):
            volumeFraction.getparent().remove(volumeFraction)

    def specieAdded(self, db, mid: str, mixtureID: str):
        for mixture in db.getElements(f'{BOUNDARY_CONDITION_XPATH}/species/mixture[mid="{mixtureID}"]'):
            mixture.append(xml.createElement('<specie xmlns="urn:su2flow:project">'
                                             f' <mid>{mid}</mid><value>0</value>'
                                             '</specie>'))

    def specieRemoving(self, db, mid: str, primarySpecie):
        for boundaryCondition in db.getElements(BOUNDARY_CONDITION_XPATH):
            for specie in xml.getElements(boundaryCondition, f'species/mixture/specie[mid="{mid}"]'):
                self._removeSpecieInComposition(primarySpecie, specie)


class RegionMaterialObserver(IRegionMaterialObserver):
    def materialsUpdating(self, db, rname: str, primary: str, secondaries: list[str], species):
        def addWallAdhesion(parent, mid1, mid2):
            if xml.getElement(parent, f'wallAdhesion[mid="{mid1}"][mid="{mid2}"]') is None:
                parent.append(xml.createElement('<wallAdhesion xmlns="urn:su2flow:project"> '
                                                f'  <mid>{mid1}</mid>'
                                                f'  <mid>{mid2}</mid>'
                                                '   <contactAngle>90</contactAngle>'
                                                '   <advancingContactAngle>90</advancingContactAngle>'
                                                '   <recedingContactAngle>90</recedingContactAngle>'
                                                '   <characteristicVelocityScale>0.001</characteristicVelocityScale>'
                                                '</wallAdhesion>'))

        speicesXML = f'''<mixture xmlns="urn:su2flow:project">
                            <mid>{primary}</mid>{self._specieRatiosXML(species)}
                         </mixture>'''

        for boundaryCondtion in getBoundaryElements(rname):
            wallAdhesions = xml.getElement(boundaryCondtion, 'wall/wallAdhesions')
            volumeFractions = xml.getElement(boundaryCondtion, 'volumeFractions')
            # wallAdhesions.clear()
            # volumeFractions.clear()

            for i in range(len(secondaries)):
                addWallAdhesion(wallAdhesions, primary, secondaries[i])
                for j in range(i + 1, len(secondaries)):
                    addWallAdhesion(wallAdhesions, secondaries[i], secondaries[j])

                if xml.getElement(volumeFractions, f'volumeFraction[material="{secondaries[i]}"]') is None:
                    volumeFractions.append(xml.createElement('<volumeFraction xmlns="urn:su2flow:project">'
                                                             f' <material>{secondaries[i]}</material>'
                                                             f' <fraction>0</fraction>'
                                                             '</volumeFraction>'))

            speciesElement = xml.getElement(boundaryCondtion, 'species')
            kept = (xml.getElement(speciesElement, f'mixture[mid="{primary}"]')
                    if species else None)
            if kept is None:
                # FA-A40-5: other mixtures' blocks stay; readers select by mid.
                if species:
                    speciesElement.append(xml.createElement(speicesXML))
            else:
                # FF-0006: the primary mixture's authored composition stays;
                # add new species at 0. FA-A40-5: other mixtures' blocks stay.
                for mid in species:
                    if xml.getElement(kept, f'specie[mid="{mid}"]') is None:
                        kept.append(xml.createElement(
                            '<specie xmlns="urn:su2flow:project">'
                            f'<mid>{mid}</mid><value>0</value></specie>'))


class ScalarObserver(IUserDefinedScalarObserver):
    def scalarAdded(self, db, scalarID):
        scalarXML = f'''<scalar xmlns="urn:su2flow:project">
                            <scalarID>{scalarID}</scalarID>
                            <value>0</value>
                        </scalar>'''

        for scalars in db.getElements(BOUNDARY_CONDITION_XPATH + '/userDefinedScalars'):
            scalars.append(xml.createElement(scalarXML))

    def scalarRemoving(self, db, scalarID):
        for scalars in db.getElements(BOUNDARY_CONDITION_XPATH + '/userDefinedScalars'):
            xml.removeElement(scalars, f'scalar[scalarID="{scalarID}"]')


# ------------------------------------------------------- BND2 phase 3 (owner, 2026-11-19; module tail)
# The v13 value rule: a wall adhesion (a material pair's contact angles) is added with no FoamFlow
# angles. v13 reads theta0, uTheta, thetaAdv and thetaRec with no default (contactAngleModels
# constant :45, dynamic :45-48, gravitational :46-49; alphaContactAngle :118-122), so the new pair
# starts blank and a Save of a model that needs them refuses it blank (commands/boundary/wall.py
# check_contact_v13). old -> new: contactAngle / advancing / receding 90 and the velocity scale
# 0.001 -> blank. A pair already stored keeps its values.
_materialsUpdatingWithAngles = RegionMaterialObserver.materialsUpdating


def _materialsUpdatingBlankAngles(self, db, rname: str, primary: str, secondaries: list, species):
    def pairs():
        for n, bc in enumerate(getBoundaryElements(rname)):
            for a in xml.getElements(bc, 'wall/wallAdhesions/wallAdhesion'):
                yield (n, tuple(m.text for m in xml.getElements(a, 'mid'))), a

    before = {key for key, _a in pairs()}
    _materialsUpdatingWithAngles(self, db, rname, primary, secondaries, species)
    for key, a in list(pairs()):
        if key in before:
            continue
        for leaf in ('contactAngle', 'advancingContactAngle', 'recedingContactAngle',
                     'characteristicVelocityScale'):
            e = xml.getElement(a, leaf)
            if e is not None:
                e.text = ''


_materialsUpdatingBlankAngles.__wrapped__ = _materialsUpdatingWithAngles
RegionMaterialObserver.materialsUpdating = _materialsUpdatingBlankAngles


# FF-0958 (2026-12-11; module tail): a boundary written after the region's phases, species and user scalars
# were chosen (Create Baffles Now, a .foammesh re-import, a copy from another region).
def completeRegionBoundaries(db, rname: str):
    """Give every boundary of the region the entries it lacks for the region's phases (wall adhesion, angles
    blank; volume fraction 0), species and user-defined scalars; an entry that is stored keeps its values.

    It runs the rule the phase change runs (RegionMaterialObserver.materialsUpdating, which only adds), so a
    boundary has the same entries whichever came first. In the caller's transaction."""
    from su2flow_ui.base.material.material import MaterialType
    from su2flow_ui.coredb.material_db import MaterialDB
    primary = RegionDB.getMaterial(rname)
    if primary:
        species = {}
        if db.exists(MaterialDB.getXPath(primary)) and MaterialDB.getType(primary) == MaterialType.MIXTURE:
            primarySpecie = MaterialDB.getPrimarySpecie(primary)
            species = {mid: mid == primarySpecie for mid in MaterialDB.getSpecies(primary)}
            if species and not any(species.values()):      # as RegionDB.updateMaterials: the fractions sum to 1
                species[next(iter(species))] = True
        RegionMaterialObserver().materialsUpdating(db, rname, primary, RegionDB.getSecondaryMaterials(rname), species)
    # R11.5 (13-12): a missing scalar entry is the one ScalarObserver.scalarAdded writes, so the region's
    # boundaries and a newly added scalar share one default (T9 guard C4: no second copy of value=0).
    for scalarID, _name in db.getUserDefinedScalarsInRegion(rname):
        lacking = [scalars for scalars in (xml.getElement(b, 'userDefinedScalars') for b in getBoundaryElements(rname))
                   if scalars is not None and xml.getElement(scalars, f'scalar[scalarID="{scalarID}"]') is None]
        ScalarObserver().scalarAdded(_ScalarContainers(lacking), scalarID)


def addMissingWallAdhesions(boundary, primary: str, secondaries: list):
    """FF-0958: the wall adhesion of every phase pair of the region (the primary with each secondary, and each two
    secondaries), for ONE boundary not yet in the tree (CoreDB.addBoundaryCondition); a pair stored keeps its values.
    A new pair is blank, as in _materialsUpdatingBlankAngles: v13 reads theta0, uTheta, thetaAdv and thetaRec with no
    default (alphaContactAngleFvPatchScalarField.C:118-122)."""
    if not primary or not secondaries:
        return
    parent = xml.getElement(boundary, 'wall/wallAdhesions')
    if parent is None:
        return
    phases = [primary] + list(secondaries)
    for i in range(len(phases)):
        for j in range(i + 1, len(phases)):
            mid1, mid2 = phases[i], phases[j]
            if xml.getElement(parent, f'wallAdhesion[mid="{mid1}"][mid="{mid2}"]') is None:
                parent.append(xml.createElement(
                    '<wallAdhesion xmlns="urn:su2flow:project">'
                    f'<mid>{mid1}</mid><mid>{mid2}</mid><contactAngle></contactAngle>'
                    '<advancingContactAngle></advancingContactAngle><recedingContactAngle></recedingContactAngle>'
                    '<characteristicVelocityScale></characteristicVelocityScale></wallAdhesion>'))


# R11.5 (13-12; module tail): completeRegionBoundaries hands ScalarObserver.scalarAdded only the scalar lists
# that lack the scalar, so the observer adds its own entry there and nowhere else.
class _ScalarContainers:
    """The db stand-in scalarAdded reads: the given userDefinedScalars elements, for every xpath."""
    def __init__(self, containers):
        self._containers = list(containers)

    def getElements(self, _xpath):
        return self._containers
