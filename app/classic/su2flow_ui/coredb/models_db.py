import logging
from enum import Enum

from su2flow_ui.coredb import coredb

logger = logging.getLogger(__name__)


# --------------------------------------------------------------- FF-0115 ---
# One leaf defaults one leaf.  These three replace a per-function `try` whose
# handler returned a hardcoded default DICTIONARY: a single unparseable value
# discarded every sibling the user had set, and said so at `logger.debug`.


def _readerDB(db):
    """The receiver for a model read when the caller did not name one.

    FF-0115 item 1.  Was `coredb.CoreDB()`, the EDITABLE singleton, which
    returns the literal `$NAME` for a leaf carrying a batch parameter.  The
    reader resolves it.  Every one of the thirty call sites passes no `db`, so
    this fallback -- not the call site -- decided the receiver at all of them.

    The import is here and not at module scope because it cannot be at module
    scope: `coredb_reader` imports `material_db`, which imports this module.
    The receiver could not be corrected where it is declared, which is worth
    knowing before someone tries to tidy it upward.
    """
    if db is not None:
        return db
    from su2flow_ui.coredb.coredb_reader import CoreDBReader
    return CoreDBReader()


def _asBool(raw):
    """`'true'` and nothing else, named so a failed cast can say what it was."""
    return raw == 'true'


def _raw(db, xpath):
    """The stored string, or None if this project has no such leaf.

    An absent leaf is an OLDER PROJECT, which is what the surrounding `try`
    was written for and is not a defect.  It stays at debug.
    """
    from su2flow_ui.coredb.libdb import ValueException
    try:
        return db.getValue(xpath)
    except LookupError:
        logger.debug('%s is absent from this project; using the default', xpath)
        return None
    except ValueException as ex:
        # The read-only receiver this entry installed RESOLVES `$name`, and
        # raises when the name is not in its cached mapping. Reported loudly
        # and charged to the ONE leaf, exactly as an unreadable value is: a
        # reader holding a default for every leaf must not take its caller
        # down over one of them. The message already names the parameter and
        # the xpath, so it is passed through rather than re-worded.
        logger.error(
            '%s could not be resolved (%s). This ONE value falls back to its '
            'default; every sibling the user set is kept.', xpath, ex)
        return None


def _cast(raw, default, cast, xpath):
    """Convert one stored string, defaulting THAT key and no other.

    A conversion failure is not an old project.  It is a value the product
    cannot read, and under FF-0115 it must not take the user's other settings
    with it, so it is reported at ERROR and costs exactly one key.
    """
    if raw is None or raw == '':
        return default
    if cast is None:
        return raw
    try:
        return cast(raw)
    except (ValueError, TypeError):
        logger.error(
            '%s holds %r, which %s cannot read. This ONE value falls back to '
            '%r; every sibling the user set is kept. Before FF-0115 the whole '
            'block reverted to hardcoded defaults and said so at debug level.',
            xpath, raw, getattr(cast, '__name__', cast), default)
        return default


def _leaf(db, xpath, default, cast=None):
    """`_raw` then `_cast`: the ordinary case, one call."""
    return _cast(_raw(db, xpath), default, cast, xpath)


class IndexedEnum(Enum):
    def __new__(cls, *args, **kwargs):
        obj = object.__new__(cls)
        obj.index = len(cls.__members__)
        return obj

    @classmethod
    def byIndex(cls, index):
        for member in cls.__members__.values():
            if member.index == index:
                return member

        raise KeyError(index)


class MultiphaseModel(Enum):
    OFF = 'off'
    VOLUME_OF_FLUID = 'volumeOfFluid'
    EULER_EULER = 'eulerEuler'
    COMPRESSIBLE_VOF = 'compressibleVoF'
    DRIFT_FLUX = 'driftFlux'


class RadiationModel(Enum):
    OFF = 'off'
    P1 = 'p1'
    FVDOM = 'fvdom'
    VIEW_FACTOR = 'viewfactor'
    OPAQUE_SOLID = 'opaqueSolid'


class FilmModel(Enum):
    OFF = 'off'
    ISOTHERMAL = 'isothermal'
    THERMAL = 'thermal'


class ModelsDB:
    MODELS_XPATH = '/models'
    # MRMP lane Z: MULTIPHASE_MODELS_XPATH deleted; the model is per region (RegionDB.multiphaseXPath(rname))
    SPECIES_MODELS_XPATH    = '/models/speciesModels'
    ENERGY_MODELS_XPATH     = '/models/energyModels'
    RADIATION_MODELS_XPATH  = '/models/radiationModels'
    DYNAMIC_MESH_XPATH      = '/models/dynamicMesh'

    # MRMP / FF-0841 (lane Z): the transitional delegates getMultiphaseModel, setMultiphaseModel,
    # isMultiphaseModelOn, isEulerEulerModel, isCompressibleVoF and isDriftFlux are deleted. Per region:
    # RegionDB.getMultiphaseModel / setMultiphase / isMultiphaseRegion / isEulerEulerRegion /
    # isCompressibleVoFRegion / isDriftFluxRegion (rname). Case level: anyMultiphaseRegion,
    # multiphaseModelsInCase, anyEulerEulerRegion, anyVoFSolverRegion (end of this module) and
    # RegionDB.caseMultiphaseModel (the case command only). The lines below keep the register-cited
    # line numbers of this module.
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #
    #

    # ── Radiation ──────────────────────────────────────────────

    @classmethod
    def getRadiationModel(cls, db=None):
        if db is None:
            db = coredb.CoreDB()
        try:
            val = db.getValue(cls.RADIATION_MODELS_XPATH + '/model')
            return RadiationModel(val)
        except (LookupError, ValueError, TypeError) as e:
            logger.debug(f"RadiationModel lookup failed: {e}")
            return RadiationModel.OFF

    @classmethod
    def setFvDOMParams(cls, nPhi=2, nTheta=2, maxIter=10, tolerance=1e-3, db=None):
        """Set the fvDOMCoeffs values v13 actually reads.

        There is no writeExplicitIntensityFields parameter: the keyword exists
        only in OpenFOAM.com, and Foundation v13 has no read for it anywhere
        (finding RAD-C-03).
        """
        if db is None:
            import warnings
            warnings.warn("setFvDOMParams without explicit db is deprecated", DeprecationWarning, stacklevel=2)
            db = coredb.CoreDB()
        xpath = cls.RADIATION_MODELS_XPATH + '/fvDOM'
        if not db.exists(cls.RADIATION_MODELS_XPATH):
            db.addElementFromString('/models', '<radiationModels xmlns="urn:su2flow:project"/>')
        if not db.exists(xpath):
            db.addElementFromString(cls.RADIATION_MODELS_XPATH, '<fvDOM xmlns="urn:su2flow:project"/>')

        for k, v in [('nPhi', nPhi), ('nTheta', nTheta), ('maxIter', maxIter), ('tolerance', tolerance)]:
            path = xpath + '/' + k
            if not db.exists(path):
                db.addElementFromString(xpath, f'<{k} xmlns="urn:su2flow:project"/>')
            db.setValue(path, str(v))

    @classmethod
    def setSootModel(cls, model, db=None):
        if db is None:
            import warnings
            warnings.warn("setSootModel without explicit db is deprecated", DeprecationWarning, stacklevel=2)
            db = coredb.CoreDB()
        db.setValue(cls.RADIATION_MODELS_XPATH + '/soot/model', model)

    @classmethod
    def setScatterModel(cls, model, sigma=0.0, C=0.0, db=None):
        if db is None:
            import warnings
            warnings.warn("setScatterModel without explicit db is deprecated", DeprecationWarning, stacklevel=2)
            db = coredb.CoreDB()
        db.setValue(cls.RADIATION_MODELS_XPATH + '/scatter/model', model)
        db.setValue(cls.RADIATION_MODELS_XPATH + '/scatter/constant/sigma', str(sigma))
        db.setValue(cls.RADIATION_MODELS_XPATH + '/scatter/constant/C', str(C))

    # ── Species / Energy ──────────────────────────────────────

    @classmethod
    def isSpeciesModelOn(cls, db=None):
        if db is None:
            db = coredb.CoreDB()
        return db.getValue(ModelsDB.SPECIES_MODELS_XPATH) != 'off'

    @classmethod
    def isEnergyModelOn(cls, db=None):
        if db is None:
            db = coredb.CoreDB()
        return db.getValue(ModelsDB.ENERGY_MODELS_XPATH) == 'on'

    # ── Thin Film ─────────────────────────────────────────────

    @classmethod
    def getFilmModel(cls, db=None):
        if db is None:
            db = coredb.CoreDB()
        try:
            val = db.getValue('/models/filmModels/model')
            return FilmModel(val)
        except (LookupError, ValueError, TypeError) as e:
            logger.debug(f"FilmModel lookup failed: {e}")
            return FilmModel.OFF

    @classmethod
    def isFilmModelOn(cls, db=None):
        return cls.getFilmModel(db) != FilmModel.OFF

    @classmethod
    def filmRegionSolverModule(cls, db=None):
        """FA-A46-2: the solver module of the film region. OpenFOAM 13
        registers `film` (film.C:36, isothermalFilm + energy) and
        `isothermalFilm` (isothermalFilm.C:47) as two modules."""
        return 'isothermalFilm' if cls.getFilmModel(db) == FilmModel.ISOTHERMAL else 'film'

    @classmethod
    def getFilmParams(cls, db=None):
        # FF-0115.  `thickness` is one of the sixteen: a batch parameter on it
        # used to return this block's hardcoded defaults, `enabled: False`
        # among them -- the film model switched OFF, and every other film
        # setting the user made gone with it.
        db = _readerDB(db)
        xp = '/models/filmModels'
        return cls._filmCreatedPatchParams(db, xp) | {  # FILM-F5
            'enabled': _leaf(db, xp + '/enabled', False, _asBool),
            'solverModule': 'film' if cls.getFilmModel(db) == FilmModel.THERMAL else 'isothermalFilm',
            'couplingMode': _leaf(db, xp + '/couplingMode', 'standalone'),
            'filmRegionName': _leaf(db, xp + '/filmRegionName', 'film'),
            'primaryRegionName': _leaf(db, xp + '/primaryRegionName', 'fluid'),
            'sourcePatches': _leaf(db, xp + '/region/sourcePatches', ''),
            'filmWallPatches': _leaf(db, xp + '/region/filmWallPatches', ''),
            'filmSurfacePatches': _leaf(db, xp + '/region/filmSurfacePatches', ''),
            'meshMode': _leaf(db, xp + '/region/meshMode', 'existing'),
            'extrudeModel': _leaf(db, xp + '/region/extrudeModel', 'linearNormal'),
            'nLayers': _leaf(db, xp + '/region/nLayers', 1, int),
            'thickness': _leaf(db, xp + '/region/thickness', 1e-4, float),
        }

    @staticmethod
    def _filmCreatedPatchParams(db, xp):
        """FILM-F5: the created patches (film_extrude.createdPatchEntries); optional leaves."""
        return {
            'extrudeDirection': _leaf(db, xp + '/region/extrudeDirection', 'outward'),
            'filmWallPatchNames': _leaf(db, xp + '/region/filmWallPatchNames', ''),
            'topPatchTypes': _leaf(db, xp + '/region/topPatchTypes', ''),
            'topPatchNames': _leaf(db, xp + '/region/topPatchNames', ''),
        }

    @classmethod
    def getFilmThermal(cls, db=None):
        # FF-0115, the second silencing row.  A batch parameter on
        # `temperature` used to return `enabled: False` and
        # `thermophysicalTransportModel: 'none'` while the database still held
        # `enabled` as true -- film thermal switched off by a value it could
        # not read.
        db = _readerDB(db)
        xp = '/models/filmModels/thermal'
        return {
            'enabled': _leaf(db, xp + '/enabled', False, _asBool),
            'temperature': _leaf(db, xp + '/temperature', 300.0, float),
            'thermophysicalTransportModel': _leaf(
                db, xp + '/thermophysicalTransportModel', 'none'),
        }

    @classmethod
    def getFilmInteractions(cls, db=None):
        # FF-0115.  Four siblings used to go with one unreadable leaf here.
        db = _readerDB(db)
        xp = '/models/filmModels/interactions'

        fct_enabled = _leaf(db, xp + '/filmCloudTransfer/enabled', False, _asBool)
        fct_ejection = _leaf(db, xp + '/filmCloudTransfer/ejectionModel', 'none')
        fct_delta = _leaf(db, xp + '/filmCloudTransfer/deltaStable', 0.0, float)

        result = {
            'filmCloudTransfer': {
                'enabled': fct_enabled,
                'ejectionModel': fct_ejection,
                'deltaStable': fct_delta,
                'targetCloudRegion': _leaf(
                    db, xp + '/filmCloudTransfer/targetCloudRegion', 'cloud'),
                'dCoeff': _leaf(db, xp + '/filmCloudTransfer/dCoeff', 3.3, float),  # DF-08: BrunDripping.C:58
                # SMC-028: optional ejection-model keys (blank = not written,
                # so v13's own default applies). transferOnly writes a bare
                # `filmCloudTransfer { type filmCloudTransfer; }` (no ejection
                # sub-dict, filmCloudTransfer.C:65), which the cloud -> film
                # direction of cylinderVoF needs.
                'transferOnly': _leaf(
                    db, xp + '/filmCloudTransfer/transferOnly', False, _asBool),
                'minParticlesPerParcel': _leaf(
                    db, xp + '/filmCloudTransfer/minParticlesPerParcel', ''),
                'ubarStar': _leaf(db, xp + '/filmCloudTransfer/ubarStar', ''),
                'deltaByR1Min': _leaf(
                    db, xp + '/filmCloudTransfer/deltaByR1Min', ''),
                'patchRadii': _leaf(db, xp + '/filmCloudTransfer/patchRadii', ''),
                'parcelDistribution': _leaf(
                    db, xp + '/filmCloudTransfer/parcelDistribution', ''),
            },
            'filmVoFTransfer': {
                'enabled': _leaf(
                    db, xp + '/filmVoFTransfer/enabled', False, _asBool),
                'targetVoFRegion': _leaf(
                    db, xp + '/filmVoFTransfer/targetVoFRegion', 'fluid'),
                'targetPhase': _leaf(
                    db, xp + '/filmVoFTransfer/targetPhase', 'liquid'),
                'deltaFactorToVoF': _leaf(
                    db, xp + '/filmVoFTransfer/deltaFactorToVoF', 1.0, float),
                'alphaToVoF': _leaf(
                    db, xp + '/filmVoFTransfer/alphaToVoF', 0.5, float),
                'transferRateCoeff': _leaf(
                    db, xp + '/filmVoFTransfer/transferRateCoeff', 0.1, float),
            }
        }
        # Legacy projects stored 0.0/0.0/0.0 (the old template). The old writer
        # emitted `deltaFactor`, which v13 never read, so those zeros never
        # reached the solver: filmVoFTransfer.C:66-74 ran on its own defaults
        # 1.0 / 0.5 / 0.1. An all-zero triple is therefore "unset", not a value.
        fvt = result['filmVoFTransfer']
        if (fvt['deltaFactorToVoF'], fvt['alphaToVoF'], fvt['transferRateCoeff']) == (0.0, 0.0, 0.0):
            fvt['deltaFactorToVoF'], fvt['alphaToVoF'], fvt['transferRateCoeff'] = 1.0, 0.5, 0.1
        return result

# Solar load: only what the case writers carry out is kept (2026-11-13).
#
# The solar flux reaches the solver through the wall conditions of P1 (G) and
# viewFactor (qr). OpenFOAM v13's fvDOM wall condition reads no external flux,
# so with fvDOM (or opaqueSolid, or radiation off) there is no solar load: the
# dialog does not show the Solar Load tab there, and a project saved earlier
# with the box ticked reads as "not enabled". Likewise the dialog offers the
# shadowing methods None and Fast Projected only. A project saved earlier with
# the old `meshRayTracing` token (which never traced a ray) reads as Fast
# Projected, the one method that computes shadows; an old `fvDOM` target mode
# reads as Auto. The schema keeps both old tokens so those projects still open.
SOLAR_LOAD_MODELS = (RadiationModel.P1, RadiationModel.VIEW_FACTOR)
# FA-A75 (2026-11-14): the solar heat reaches the solver one of two ways, the
# user's choice. 'wallHeatSource': the absorbed flux is written on the wall's
# temperature condition (externalTemperature q, coupledTemperature qs), with any
# radiation model or none. 'viewFactor': qro = -incident flux on the qr
# condition, viewFactor model only. The solar load itself is no longer tied to
# SOLAR_LOAD_MODELS.
SOLAR_HEAT_ROUTES = ('wallHeatSource', 'viewFactor')
_SOLAR_OPTIONAL_LEAVES = ('heatRoute', 'northVector', 'upVector', 'fluidSidePatches',
                          'followSun', 'sunUpdateInterval')
SOLAR_SHADOWING_METHODS = ('off', 'fastProjected')
SOLAR_TARGET_MODES = ('auto', 'viewFactor', 'P1')


# ---- MRMP / FF-0841: case-level ("any region") multiphase queries ---------------------------------------
# The multiphase model is stored per region (RegionDB.getMultiphaseModel(rname)). A case-level question --
# maxAlphaCo in the root controlDict, the flow type lock, the material / energy / radiation / turbulence
# pages, the Models summary -- asks over every region. Appended so no register-cited line moves.

def _mrmpDB(db):
    return db if db is not None else coredb.CoreDB()


def _anyMultiphaseRegion(db=None) -> bool:
    from su2flow_ui.coredb.region_db import RegionDB
    return bool(RegionDB.multiphaseRegions(db))


def _multiphaseModelsInCase(db=None) -> set:
    """The multiphase models the regions of the case run (OFF not included)."""
    from su2flow_ui.coredb.region_db import RegionDB
    db = _mrmpDB(db)
    return {RegionDB.getMultiphaseModel(r, db) for r in RegionDB.multiphaseRegions(db)}


def _anyEulerEulerRegion(db=None) -> bool:
    return MultiphaseModel.EULER_EULER in _multiphaseModelsInCase(db)


ModelsDB.anyMultiphaseRegion = classmethod(lambda cls, db=None: _anyMultiphaseRegion(db))
ModelsDB.multiphaseModelsInCase = classmethod(lambda cls, db=None: _multiphaseModelsInCase(db))
ModelsDB.anyEulerEulerRegion = classmethod(lambda cls, db=None: _anyEulerEulerRegion(db))


# --------------------------------------------------------------------------- DF-02 / DF-03 (GW.6 gap, owner yes 2026-12-07)
# fvDOM maxIter defaults to 50 and tolerance to 0 in OpenFOAM 13 (src/radiationModels/radiationModels/fvDOM/
# fvDOM.C:297-305); a call that omits them stores those, not 10 / 1e-3. Appended so no cited line moves.
_setFvDOMParams_before_df02 = ModelsDB.setFvDOMParams.__func__


def _setFvDOMParams_df02(cls, nPhi=2, nTheta=2, maxIter=50, tolerance=0, db=None):
    return _setFvDOMParams_before_df02(cls, nPhi=nPhi, nTheta=nTheta, maxIter=maxIter, tolerance=tolerance, db=db)


_setFvDOMParams_df02.before_df02 = _setFvDOMParams_before_df02  # not __wrapped__: inspect.signature would show the old defaults
ModelsDB.setFvDOMParams = classmethod(_setFvDOMParams_df02)
