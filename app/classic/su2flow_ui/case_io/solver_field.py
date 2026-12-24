#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The array name of every Results field, and the lists of fields the forms offer.

The arrays are those that the SU2 result reader (``su2_results``) puts in the
prepared frame. The names are also stored in projects, so they stay as they are.
"""

import logging

from su2flow_ui.base.constants import VectorComponent
from su2flow_ui.base.field import AGE, COORDINATE, DENSITY, HEAT_TRANSFER_COEFF, MACH_NUMBER, INTERMITTENCY
from su2flow_ui.base.field import MODIFIED_TURBULENT_VISCOSITY, PRESSURE, Q, SPECIFIC_DISSIPATION_RATE
from su2flow_ui.base.field import TEMPERATURE, TOTAL_PRESSURE, TURBULENT_DISSIPATION_RATE, TURBULENT_KINETIC_ENERGY
from su2flow_ui.base.field import VELOCITY, VORTICITY, WALL_HEAT_FLUX, WALL_SHEAR_STRESS, WALL_Y_PLUS
from su2flow_ui.base.field import CELSIUS_TEMPERATURE, TRANSITION_ONSET_MOMENTUM_THICKNESS_RE
from su2flow_ui.base.field import (
    TURBULENT_VISCOSITY, REYNOLDS_STRESS, VELOCITY_VARIANCE,
    ELLIPTIC_RELAXATION_FACTOR, Q_FIELD, ZETA_FIELD, LAMINAR_KINETIC_ENERGY,
    TURBULENT_THERMAL_DIFFUSIVITY
)
from su2flow_ui.base.field import BasicField, CollateralField, Field, GeometryField, PhaseField, SpecieField
from su2flow_ui.base.field import (
    DISPLACEMENT, EMITTED_RADIATIVE_FLUX, EQUIVALENT_STRESS, FLAME_WRINKLING, HEAT_RELEASE_RATE, HELICITY,
    INCIDENT_RADIATION, INCIDENT_RADIATIVE_FLUX, INTERFACIAL_AREA_DENSITY, LAMBDA2, LAMINAR_FLAME_SPEED,
    MESH_QUALITY_FIELDS, NORMALISED_HELICITY, RADIATIVE_HEAT_FLUX, REGRESS_VARIABLE, SAUTER_DIAMETER,
    STATIC_PRESSURE, STRESS_COMPONENT_FIELDS, SWIRLING_STRENGTH, TURBULENT_KINETIC_ENERGY_KT)
from su2flow_ui.base.field import (
    ExpressionField, PhaseBasicField, PhaseCollateralField, PhaseSpecieField, SolidificationFractionField,
    UserScalarField)
from su2flow_ui.coredb import coredb
from su2flow_ui.coredb.general_db import GeneralDB
from su2flow_ui.coredb.material_db import MaterialDB
from su2flow_ui.coredb.models_db import ModelsDB
from su2flow_ui.coredb.region_db import RegionDB
from su2flow_ui.coredb.scalar_model_db import UserDefinedScalarsDB
from su2flow_ui.coredb.turbulence_model_db import TurbulenceModelsDB

logger = logging.getLogger(__name__)


SOLVER_FIELDS = {
    COORDINATE                              : 'coord',
    PRESSURE                                : 'p',
    VELOCITY                                : 'U',
    TURBULENT_KINETIC_ENERGY                : 'k',
    TURBULENT_DISSIPATION_RATE              : 'epsilon',
    SPECIFIC_DISSIPATION_RATE               : 'omega',
    MODIFIED_TURBULENT_VISCOSITY            : 'nuTilda',
    INTERMITTENCY                           : 'gammaInt',
    TRANSITION_ONSET_MOMENTUM_THICKNESS_RE  : 'ReThetat',
    TURBULENT_VISCOSITY                     : 'nut',
    REYNOLDS_STRESS                         : 'R',
    VELOCITY_VARIANCE                       : 'v2',
    ELLIPTIC_RELAXATION_FACTOR              : 'f',
    Q_FIELD                                 : 'q',
    ZETA_FIELD                              : 'zeta',
    LAMINAR_KINETIC_ENERGY                  : 'kl',
    TURBULENT_THERMAL_DIFFUSIVITY           : 'alphat',
    TEMPERATURE                             : 'T',
    CELSIUS_TEMPERATURE                     : 'TCelsius',
    DENSITY                                 : 'rho',
    AGE                                     : 'age',
    HEAT_TRANSFER_COEFF                     : 'wallHeatTransferCoeff',
    MACH_NUMBER                             : 'Ma',  # R2-fix2 K GG-788 (MachNo.C:87)
    Q                                       : 'Q',
    TOTAL_PRESSURE                          : 'totalPressure',
    VORTICITY                               : 'vorticity',
    WALL_HEAT_FLUX                          : 'wallHeatFlux',
    WALL_SHEAR_STRESS                       : 'wallShearStress',
    WALL_Y_PLUS                             : 'yPlus',
    STATIC_PRESSURE                         : 'p',
    LAMBDA2                                 : 'Lambda2',
    INCIDENT_RADIATION                      : 'G',
    RADIATIVE_HEAT_FLUX                     : 'qr',
    INCIDENT_RADIATIVE_FLUX                 : 'qin',
    EMITTED_RADIATIVE_FLUX                  : 'qem',
    DISPLACEMENT                            : 'D',
    EQUIVALENT_STRESS                       : 'sigmaEq',
    REGRESS_VARIABLE                        : 'b',
    LAMINAR_FLAME_SPEED                     : 'Su',
    FLAME_WRINKLING                         : 'Xi',
    HEAT_RELEASE_RATE                       : 'Qdot',
    TURBULENT_KINETIC_ENERGY_KT             : 'kt',
    SAUTER_DIAMETER                         : 'd',
    INTERFACIAL_AREA_DENSITY                : 'kappai',
    **{f: f.codeName for f in (SWIRLING_STRENGTH, HELICITY, NORMALISED_HELICITY)},
    **{f: f.solverName for f in STRESS_COMPONENT_FIELDS},
    **{f: f.fileName for f in MESH_QUALITY_FIELDS},
}


def getSolverFieldName(field: Field) -> str:
    """The array name of ``field``. A project can hold a field of a phase or of a model that
    SU2 does not have; it keeps its name, and the graphic says that the result has no such array."""
    if isinstance(field, ExpressionField):
        x = field.expression
        if x is None:
            raise LookupError(f'expression {field.expressionUuid} does not exist')
        from su2flow_ui.case_io.expression_resolver import expression_field_name
        return expression_field_name(x)
    if isinstance(field, PhaseSpecieField):
        return f'{MaterialDB.getOpenfoamName(field.sid)}.{MaterialDB.getOpenfoamName(field.mid)}'
    if isinstance(field, SolidificationFractionField):
        return f'{field.modelName}:alpha1'
    if isinstance(field, (PhaseBasicField, PhaseCollateralField)):
        return f'{SOLVER_FIELDS[field.base]}.{MaterialDB.getOpenfoamName(field.mid)}'
    if isinstance(field, (GeometryField, BasicField, CollateralField)):
        return SOLVER_FIELDS[field]
    if isinstance(field, PhaseField):
        return 'alpha.' + MaterialDB.getOpenfoamName(field.codeName)
    if isinstance(field, SpecieField):
        return MaterialDB.getOpenfoamName(field.codeName)
    if isinstance(field, UserScalarField):
        return UserDefinedScalarsDB.getFieldName(field.codeName)


def getSolverComponentName(field: Field, component: VectorComponent) -> str:
    solverFieldName = getSolverFieldName(field)
    if component == VectorComponent.MAGNITUDE:
        return f'mag({solverFieldName})'
    elif component == VectorComponent.X:
        return f'{solverFieldName}x'
    elif component == VectorComponent.Y:
        return f'{solverFieldName}y'
    elif component == VectorComponent.Z:
        return f'{solverFieldName}z'
    else:  # No way to reach here
        return ''


#: the fields each turbulence model of SU2 solves
_TURBULENCE_FIELDS = {
    'SpalartAllmaras': (MODIFIED_TURBULENT_VISCOSITY, TURBULENT_VISCOSITY),
    'kOmegaSST': (TURBULENT_KINETIC_ENERGY, SPECIFIC_DISSIPATION_RATE, TURBULENT_VISCOSITY),
    'kOmegaSSTLM': (TURBULENT_KINETIC_ENERGY, SPECIFIC_DISSIPATION_RATE, INTERMITTENCY,
                    TRANSITION_ONSET_MOMENTUM_THICKNESS_RE, TURBULENT_VISCOSITY),
}
for _des in ('SpalartAllmarasDES', 'SpalartAllmarasDDES', 'SpalartAllmarasIDDES'):
    _TURBULENCE_FIELDS[_des] = _TURBULENCE_FIELDS['SpalartAllmaras']
_TURBULENCE_FIELDS['kOmegaSSTDES'] = _TURBULENCE_FIELDS['kOmegaSST']


def radiationFields() -> list:
    """The radiation fields the case's radiation model writes ([] when off)."""
    from su2flow_ui.coredb.models_db import RadiationModel
    try:
        if not ModelsDB.isEnergyModelOn():
            return []
        model = ModelsDB.getRadiationModel()
    except Exception as e:  # noqa: BLE001 -- no database: no radiation
        logger.debug(f'radiation model unavailable: {e}')
        return []
    if model == RadiationModel.P1:
        return [INCIDENT_RADIATION, RADIATIVE_HEAT_FLUX]
    return []


def getAvailableFields(includeCoordinate=False, region=None) -> list[Field]:
    """The fields of the current physics; ``region`` is accepted for the callers that name one."""
    fields = [PRESSURE, VELOCITY, *_TURBULENCE_FIELDS.get(TurbulenceModelsDB.getModelKey(), ())]
    if ModelsDB.isSpeciesModelOn():
        for mixture, _ in RegionDB.getMixturesInRegions():
            fields.extend(SpecieField(sid) for sid in MaterialDB.getSpecies(mixture))
    if includeCoordinate:
        fields.append(COORDINATE)
    fields += [Q, TOTAL_PRESSURE, VORTICITY, WALL_SHEAR_STRESS, WALL_Y_PLUS]
    if ModelsDB.isEnergyModelOn():
        fields += [TEMPERATURE, CELSIUS_TEMPERATURE, DENSITY, HEAT_TRANSFER_COEFF, WALL_HEAT_FLUX]
        if GeneralDB.isCompressible():
            fields.append(MACH_NUMBER)
    fields.extend(UserScalarField(str(sid)) for sid, _ in coredb.CoreDB().getUserDefinedScalars())
    return fields + [f for f in radiationFields() if f not in fields]


#: The report and monitor lists offer the same fields.
reportFields = postProcessReportFields = getAvailableFields


def _isTime(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def _graphicTimes() -> set:
    try:
        from su2flow_ui.base.graphic.graphics_db import GraphicsDB
        return {str(g.time) for g in GraphicsDB().getVisualReports().values() if getattr(g, 'time', None)}
    except Exception:  # noqa: BLE001 -- no graphics: the newest times only
        return set()


def writtenQualityFields() -> list:
    """The mesh-quality fields written at one of the newest times or at the time of a graphic."""
    from pathlib import Path
    from su2flow_ui.base.field_files import hasField
    from su2flow_ui.case_io.file_system import FileSystem
    root = FileSystem.caseRoot()
    if root is None:
        return []
    shown, found = _graphicTimes(), set()
    regions = list(coredb.CoreDB().getRegions()) or ['']
    for base in (Path(root), Path(root) / 'processor0'):
        if not base.is_dir():
            continue
        times = sorted((p for p in base.iterdir() if _isTime(p.name)), key=lambda p: float(p.name), reverse=True)
        for t in times[:2] + [p for p in times[2:] if p.name in shown]:
            for rname in regions:
                d = t / rname if rname else t
                found.update(f for f in MESH_QUALITY_FIELDS if f not in found and hasField(d, f.fileName))
    return [f for f in MESH_QUALITY_FIELDS if f in found]


def writtenOnlyFields(region=None) -> list:
    """The mesh-quality fields that are on disk although nothing in the setup makes them."""
    try:
        return writtenQualityFields()
    except Exception as e:  # noqa: BLE001 -- nothing readable: nothing extra
        logger.debug(f'mesh-quality fields not read: {e}')
        return []
