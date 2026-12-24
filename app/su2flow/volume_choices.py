"""Suggested volume output names of SU2 8.6.0 for the case at hand, never a whitelist."""

from .output_choices import (INCOMPRESSIBLE, adjoint_turbulence, axes, coupled_heat, family, nemo_species, radiation,
                             species_labels, transition, turbulence)

BASE = {
    "COORDINATES": "Grid coordinates",
    "SOLUTION": "Conserved solution fields",
    "PRIMITIVE": "Primitive fields for the active model",
    "RESIDUAL": "Equation residuals",
    "PRESSURE": "Pressure",
    "TEMPERATURE": "Temperature",
    "MACH": "Mach number",
    "PRESSURE_COEFF": "Pressure coefficient",
    "VELOCITY-X": "Velocity along X",
    "VELOCITY-Y": "Velocity along Y",
}
VISCOUS = {
    "LAMINAR_VISCOSITY": "Laminar viscosity",
    "HEAT_FLUX": "Heat flux",
    "Y_PLUS": "Dimensionless wall distance",
}
DATA = {
    "EXTRAPOLATION": "Extrapolation · density or energy outside the model range",
    "FLUIDMODEL_NEWTONITER": "nIter_Newton · local fluid-model Newton iteration count",
    "ENTROPY": "Entropy · confirm the model units and reference before comparison",
}


INC_REQUIRED = ("PRESSURE", "VELOCITY-X", "VELOCITY-Y")
INC_BASE = {
    "COORDINATES": BASE["COORDINATES"],
    "SOLUTION": "Pressure, velocity and active solution variables",
    "PRIMITIVE": BASE["PRIMITIVE"],
    "RESIDUAL": BASE["RESIDUAL"],
    **{key: BASE[key] for key in INC_REQUIRED},
    "PRESSURE_COEFF": BASE["PRESSURE_COEFF"],
    "DENSITY": "Density",
    "RES_PRESSURE": "Pressure residual",
    "RES_VELOCITY-X": "X velocity residual",
    "RES_VELOCITY-Y": "Y velocity residual",
    "TIMESTEP": "Time steps and CFL numbers",
    "CFL": "Local flow CFL number",
    "DELTA_TIME": "Local flow time step",
    "MESH_QUALITY": "Orthogonality, aspect ratio and volume ratio",
}
INC_VISCOUS = {
    **VISCOUS,
    "TEMPERATURE": BASE["TEMPERATURE"],
    "HEAT_CAPACITY": "Heat capacity",
    "THERMAL_CONDUCTIVITY": "Thermal conductivity",
    "VORTEX_IDENTIFICATION": "Vorticity and Q criterion",
    "Q_CRITERION": "Q criterion",
    "SKIN_FRICTION-X": "Skin friction coefficient along X",
    "SKIN_FRICTION-Y": "Skin friction coefficient along Y",
}


TIME_AVERAGE = ("Time averages from WINDOW_START_ITER on · mean density, velocity, pressure and skin friction, "
                "pressure fluctuation p'p' and velocity fluctuations")


TURBULENCE_SOLUTION = {
    "SA": {"NU_TILDE": "Spalart–Allmaras working variable"},
    "SST": {"TKE": "Turbulent kinetic energy", "DISSIPATION": "Specific dissipation rate (Omega)"},
}


def _turbulence(case, scope, choices):
    solution = TURBULENCE_SOLUTION.get(case.get("KIND_TURB_MODEL", scope).value)
    if not solution:
        return
    choices.update(solution)
    for identifier, label in solution.items():
        choices["RES_" + identifier] = "Residual · " + label
    choices.update(EDDY_VISCOSITY="Turbulent eddy viscosity",
                   TURB_DELTA_TIME="Local turbulence time step",
                   TURB_CFL="Local turbulence CFL number",
                   TIMESTEP=INC_BASE["TIMESTEP"])


COMMON = {"COORDINATES": BASE["COORDINATES"], "SOLUTION": "Solution fields of the active equations"}


def _vector(choices, axes, prefix, label):
    for a in axes:
        choices[f"{prefix}-{a}"] = f"{label} along {a}"


def _structure(case, scope, axes):
    """CElasticityOutput.cpp. Without a coupled heat equation it has no PRIMITIVE or RESIDUAL group."""
    choices = COMMON.copy()
    _vector(choices, axes, "DISPLACEMENT", "Displacement")
    if case.get("TIME_DOMAIN", scope).value:
        _vector(choices, axes, "VELOCITY", "Velocity")
        _vector(choices, axes, "ACCELERATION", "Acceleration")
    choices.update(STRESS="All stress components and the von Mises stress", VON_MISES_STRESS="Von Mises stress")
    for name in ("XX", "YY", "ZZ", "XY", *(("XZ", "YZ") if len(axes) == 3 else ())):
        choices["STRESS-" + name] = "Stress component " + name.lower()
    if case.get("TOPOLOGY_OPTIMIZATION", scope).value:
        choices["TOPOL_DENSITY"] = "Filtered topology density"
    if coupled_heat(case, scope):
        choices.update(TEMPERATURE=BASE["TEMPERATURE"], HEAT_FLUX=VISCOUS["HEAT_FLUX"],
                       RES_TEMPERATURE="Temperature residual")
    return choices


def _heat():
    """CHeatOutput.cpp."""
    return {**COMMON, "PRIMITIVE": "Heat flux", "RESIDUAL": BASE["RESIDUAL"], "TEMPERATURE": BASE["TEMPERATURE"],
            "HEAT_FLUX": VISCOUS["HEAT_FLUX"], "RES_TEMPERATURE": "Temperature residual",
            "MESH_QUALITY": INC_BASE["MESH_QUALITY"]}


def _nemo(case, scope, axes):
    """CNEMOCompOutput.cpp."""
    species = nemo_species(case, scope)
    choices = {**COMMON, "PRIMITIVE": BASE["PRIMITIVE"], "RESIDUAL": BASE["RESIDUAL"]}
    for i in species:
        choices["DENSITY_" + i] = "Partial density of species " + i
    _vector(choices, axes, "MOMENTUM", "Momentum")
    choices.update(ENERGY="Total energy", ENERGY_VE="Vibrational-electronic energy")
    if species:
        choices["AUXILIARY"] = "Mass fractions of all species"
    for i in species:
        choices["MASSFRAC_" + i] = "Mass fraction of species " + i
    choices.update(PRESSURE=BASE["PRESSURE"], TEMPERATURE_TR="Translational-rotational temperature",
                   TEMPERATURE_VE="Vibrational-electronic temperature", MACH=BASE["MACH"],
                   PRESSURE_COEFF=BASE["PRESSURE_COEFF"])
    _vector(choices, axes, "VELOCITY", "Velocity")
    if case.get("SOLVER", scope).value == "NEMO_NAVIER_STOKES":
        choices.update(VISCOUS, THERMAL_CONDUCTIVITY_TR="Translational-rotational thermal conductivity",
                       THERMAL_CONDUCTIVITY_VE="Vibrational-electronic thermal conductivity",
                       VORTEX_IDENTIFICATION=INC_VISCOUS["VORTEX_IDENTIFICATION"],
                       Q_CRITERION=INC_VISCOUS["Q_CRITERION"])
        _vector(choices, axes, "SKIN_FRICTION", "Skin friction coefficient")
    for i in species:
        choices["RES_DENSITY_" + i] = "Residual of the partial density of species " + i
    _vector(choices, axes, "RES_MOMENTUM", "Momentum residual")
    choices.update(RES_ENERGY="Total energy residual", RES_ENERGY_VE="Vibrational-electronic energy residual")
    choices.update({key: INC_BASE[key] for key in ("TIMESTEP", "CFL", "DELTA_TIME", "MESH_QUALITY")})
    return choices


def _dg(case, scope, axes):
    """CFlowCompFEMOutput.cpp. It has no residual, velocity or mesh quality fields."""
    solver = case.get("SOLVER", scope).value
    choices = {**COMMON, "PRIMITIVE": BASE["PRIMITIVE"], "DENSITY": INC_BASE["DENSITY"]}
    _vector(choices, axes, "MOMENTUM", "Momentum")
    choices["ENERGY"] = "Total energy"
    choices.update({key: BASE[key] for key in ("PRESSURE", "TEMPERATURE", "MACH", "PRESSURE_COEFF")})
    if solver == "FEM_NAVIER_STOKES":
        choices["LAMINAR_VISCOSITY"] = VISCOUS["LAMINAR_VISCOSITY"]
    if solver == "FEM_LES" and case.get("KIND_SGS_MODEL", scope).value != "IMPLICIT_LES":
        choices["EDDY_VISCOSITY"] = "Turbulent eddy viscosity"
    return choices


def _adjoint(case, scope, kind, axes):
    """CAdjFlowCompOutput, CAdjFlowIncOutput, CAdjHeatOutput and CAdjElasticityOutput."""
    choices = {**COMMON, "SOLUTION": "Adjoint solution fields"}
    timed = case.get("TIME_DOMAIN", scope).value
    if kind == "adjoint structure":
        _vector(choices, axes, "ADJOINT", "Adjoint displacement")
        if coupled_heat(case, scope):
            choices["ADJ_TEMPERATURE"] = "Adjoint temperature"
    else:
        if kind == "adjoint heat":
            names = {"TEMPERATURE": "temperature"}
        elif kind == "adjoint compressible":
            names = {"DENSITY": "density", **{"MOMENTUM-" + a: "momentum along " + a for a in axes}, "ENERGY": "energy"}
        else:
            names = {"PRESSURE": "pressure", **{"VELOCITY-" + a: "velocity along " + a for a in axes}}
            # CAdjFlowIncOutput.cpp writes the enthalpy also without an energy equation.
            names.update({"TEMPERATURE": "temperature"} if coupled_heat(case, scope) else {"ENTHALPY": "enthalpy"})
        names.update({name: TURBULENCE_LABELS[name] for name in adjoint_turbulence(case, scope)})
        # The adjoint volume names number the species. The histories use the Cantera names.
        names.update({f"SPECIES_{i}": f"mass fraction {i}" for i in range(len(species_labels(case, scope)))})
        choices["RESIDUAL"] = "Adjoint equation residuals"
        for name, label in names.items():
            choices["ADJ_" + name] = "Adjoint " + label
            choices["RES_ADJ_" + name] = "Residual of the adjoint " + label
        if radiation(case, scope):
            choices.update(ADJ_P1_ENERGY="Adjoint radiative energy", RES_P1_ENERGY="Residual of the adjoint radiative energy")
    choices["SENSITIVITY"] = "Sensitivity of the objective to the grid coordinates"
    _vector(choices, axes, "SENSITIVITY", "Sensitivity")
    if timed and kind in ("adjoint heat", "adjoint structure"):
        choices["SENSITIVITY_N"] = "Sensitivities to the initial conditions"
    return choices


TURBULENCE_LABELS = {"NU_TILDE": "Spalart–Allmaras variable", "TKE": "turbulent kinetic energy",
                     "DISSIPATION": "specific dissipation rate"}


def _solution(case, scope, available):
    """Offered names that a compact restart file keeps (COutput.hpp 310: these groups and coordinates)."""
    kind = family(case, scope)
    kept = {"COORDINATES", "SOLUTION"}
    if kind.startswith("adjoint"):
        return kept | {k for k in available if k.startswith(("ADJ_", "ADJOINT-", "SENSITIVITY")) and k != "SENSITIVITY_N"}
    if kind == "structure":
        kept |= {k for k in available if k.startswith(("DISPLACEMENT-", "VELOCITY-", "ACCELERATION-"))}
    if kind in ("structure", "heat"):
        return kept | {"TEMPERATURE"}
    if kind in ("nemo", "dg"):
        return kept | {"ENERGY", "ENERGY_VE"} | {k for k in available if k.startswith(("DENSITY", "MOMENTUM-"))}
    if kind == "incompressible":
        kept |= {"P1-RAD"} | {k for k in available if k.startswith("VELOCITY-")} | set(INC_REQUIRED)
        if coupled_heat(case, scope):
            kept.add("TEMPERATURE")
    kept.update(turbulence(case, scope))
    if transition(case, scope):
        kept |= {"INTERMITTENCY", "RE_THETA_T"}
    return kept | {k for k in available if k.startswith("SPECIES_")}


def _local(case, scope):
    kind = family(case, scope)
    if not kind:
        return {}
    xyz = axes(case, scope)
    if kind.startswith("adjoint"):
        return _adjoint(case, scope, kind, xyz)
    if kind == "structure":
        return _structure(case, scope, xyz)
    if kind == "heat":
        return _heat()
    if kind == "dg":
        return _dg(case, scope, xyz)
    choices = _nemo(case, scope, xyz) if kind == "nemo" else _flow(case, scope)
    if case.get('TIME_DOMAIN', scope).value:
        choices['TIME_AVERAGE'] = TIME_AVERAGE
    if kind != "nemo":
        if len(xyz) == 3:
            choices["VELOCITY-Z"] = "Velocity along Z"
            if "RES_VELOCITY-Y" in choices:
                choices["RES_VELOCITY-Z"] = "Z velocity residual"
            if "SKIN_FRICTION-Y" in choices:
                choices["SKIN_FRICTION-Z"] = "Skin friction coefficient along Z"
        if transition(case, scope):
            choices.update(INTERMITTENCY="Transition intermittency", RE_THETA_T="Transition momentum thickness Reynolds number",
                           RES_INTERMITTENCY="Residual · transition intermittency",
                           RES_RE_THETA_T="Residual · transition momentum thickness Reynolds number",
                           INTERMITTENCY_SEP="Separation intermittency", INTERMITTENCY_EFF="Effective intermittency",
                           TURB_INDEX="Turbulence index")
        elif "NU_TILDE" in choices and "BCM" in map(str, case.get("SA_OPTIONS", scope).value or ()):
            choices["INTERMITTENCY"] = "Intermittency of the BCM transition model"
        if radiation(case, scope):
            choices["P1-RAD"] = "Radiative energy"
        if kind == "incompressible" and coupled_heat(case, scope):
            choices["TEMPERATURE"] = BASE["TEMPERATURE"]
        for label in species_labels(case, scope):
            choices['SPECIES_' + label] = 'Transported mass fraction · ' + label
            choices['RES_SPECIES_' + label] = 'Transported species residual · ' + label
    return choices


def _flow(case, scope):
    solver = case.get("SOLVER", scope).value
    if solver in INCOMPRESSIBLE:
        choices = INC_BASE.copy()
        if solver != "INC_EULER":
            choices.update(INC_VISCOUS)
        if solver == "INC_RANS":
            choices["EDDY_VISCOSITY"] = "Turbulent eddy viscosity"
            _turbulence(case, scope, choices)
        return choices
    choices = BASE.copy()
    if solver != "EULER":
        choices.update(VISCOUS)
    if solver == "RANS":
        _turbulence(case, scope, choices)
    if case.get("FLUID_MODEL", scope).value == "DATADRIVEN_FLUID":
        choices.update(DATA)
    return choices


def suggestions(case, scope):
    zones = case.zone_scopes() if scope == "master" else ()
    if not zones:
        return _local(case, scope)
    # A master edit affects only zones that inherit this particular list.
    sets = [_local(case, z) for z in zones if "VOLUME_OUTPUT" not in case.keys(z)]
    if not sets:
        return {}
    shared = {}
    for key, description in sets[0].items():
        if all(key in zone for zone in sets):
            shared[key] = (description if all(zone[key] == description for zone in sets)
                           else "Output depends on the solver in each zone")
    return shared


def warnings(case, scope):
    available = _local(case, scope)
    fields = case.get("VOLUME_OUTPUT", scope).value or ()
    required = _solution(case, scope, available)
    requested = [k for k in fields if k in available and k not in required]
    if not requested:
        return []
    if not case.get("WRT_RESTART_COMPACT", scope).value:
        return []
    files = case.get("OUTPUT_FILES", scope).value or ()
    if files and not any(f in ("RESTART", "RESTART_ASCII", "CSV") for f in files):
        return []
    label = ", ".join(requested)
    return [f"Compact restart files omit the requested {label} output. "
            "Turn off WRT_RESTART_COMPACT for full restart output or use ParaView volume output."]
