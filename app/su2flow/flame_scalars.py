"""Ordered auxiliary scalar records in a direct SU2 flamelet configuration."""

from dataclasses import dataclass
import re
from .species import number

NAMES = "USER_SCALAR_NAMES"
SOURCES = "USER_SOURCE_NAMES"
CONTROLS = "CONTROLLING_VARIABLE_NAMES"
INITIAL = "SPECIES_INIT"
BOUNDS = ("SPECIES_CLIPPING_MIN", "SPECIES_CLIPPING_MAX")
INLETS = "MARKER_INLET_SPECIES"


@dataclass(frozen=True)
class Scalar:
    name: str
    production: str
    consumption: str
    initial: float
    limits: tuple
    inlets: tuple


def read(case):
    get = lambda k: case.get(k).value
    if (
        case.zone_scopes()
        or get("KIND_SCALAR_MODEL") != "FLAMELET"
        or get("FLUID_MODEL") != "FLUID_FLAMELET"
        or get("SOLVER") not in ("INC_NAVIER_STOKES", "INC_RANS")
        or get("MATH_PROBLEM") != "DIRECT"
        or get("DIFFUSIVITY_MODEL") != "FLAMELET"
    ):
        raise ValueError(
            "Open a single-zone direct flamelet configuration. For nonreacting mass fractions use Species & Combustion."
        )
    if (
        get("MARKER_WALL_SPECIES")
        or get("SPECIFIED_INLET_PROFILE")
        or get("FLAME_INIT_METHOD") != "NONE"
        or get("SPARK_REACTION_RATES")
    ):
        raise ValueError("Review wall species, ignition and profile dependencies under More settings.")
    controls = get(CONTROLS) or ()
    names = get(NAMES) or ()
    sources = get(SOURCES) or ()
    size = len(controls) + len(names)
    initial = get(INITIAL) or ()
    if (
        len(controls) not in (2, 3)
        or len(get("CONTROLLING_VARIABLE_SOURCE_NAMES") or ()) != len(controls)
        or len(sources) != 2 * len(names)
        or len(initial) != size
        or size > 20
    ):
        raise ValueError("Check scalar counts, initial values and source pairs under More settings.")
    bounds = [get(k) or () for k in BOUNDS]
    if (get("SPECIES_CLIPPING") or any(bounds)) and any(len(v) != size for v in bounds):
        raise ValueError("Use matching minimum and maximum lists under More settings.")
    inlets = get(INLETS) or ()
    markers = [r.marker for r in get("MARKER_INLET") or ()]
    if (
        len(set(markers)) != len(markers)
        or sorted(markers) != sorted(r.marker for r in inlets)
        or any(len(r.values) != size for r in inlets)
    ):
        raise ValueError("Align all inlet species rows with the inlets under More settings.")
    return [
        Scalar(
            name,
            *sources[2 * i : 2 * i + 2],
            initial[j],
            tuple(b[j] for b in bounds if b),
            tuple(r.values[j] for r in inlets),
        )
        for i, name in enumerate(names)
        for j in (i + len(controls),)
    ]


def changes(case, rows):
    previous = read(case)
    get = lambda k: case.get(k).value
    controls = get(CONTROLS)
    n = len(controls)
    names = [r.name for r in rows]
    if len(names) + n > 20:
        raise ValueError(
            "The solver supports at most 20 transported scalars including the controlling variables."
        )
    if get("RESTART_SOL") and [r.name for r in previous] != names:
        raise ValueError("Turn off restart before changing the scalar names or count.")
    reserved = {
        name.casefold() for name in (*controls, *(get("LOOKUP_NAMES") or ()), "NONE", "NULL", "ZERO")
    }
    inlets = get(INLETS) or ()
    bounded = bool(get(BOUNDS[0]))
    for row in rows:
        if row.name.casefold() in reserved:
            raise ValueError(
                "Choose a distinct scalar name that is not a control, lookup or reserved name."
            )
        reserved.add(row.name.casefold())
        for token in (row.name, row.production, row.consumption):
            if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_.-]*", token) or token.upper() == "NONE":
                raise ValueError("Enter one identifier per scalar and source. Use NULL for a zero term.")
        if len(row.limits) != (2 if bounded else 0) or len(row.inlets) != len(inlets):
            raise ValueError("Supply all inlet and clipping values.")
        for value in (row.initial, *row.inlets):
            if row.limits and not row.limits[0] <= value <= row.limits[1]:
                raise ValueError(f"{row.name} needs initial and inlet values within the clipping range.")
    removed = set(r.name for r in previous) - set(names)
    if removed:
        lines = case.to_bytes("master").decode("utf-8", errors="replace").splitlines()
        for line in lines:
            key, _, value = line.split("%", 1)[0].partition("=")
            # NO is both nitric oxide and the spelling of a false Boolean.
            if key.strip() not in (NAMES, SOURCES) and value.strip() not in ("NO","YES") and any(
                re.search(r"(?<![A-Za-z0-9])" + re.escape(name) + r"(?![A-Za-z0-9])", value, re.I)
                for name in removed
            ):
                raise ValueError(
                    f"Review the linked {key.strip()} entry before renaming or removing a scalar."
                )
    result = []

    def write(key, values):
        if tuple(values) != tuple(get(key) or ()):
            result.append(
                dict(key=key, value=list(values)) if values else dict(key=key, value="NONE", raw=True)
            )

    write(NAMES, names)
    write(SOURCES, [v for r in rows for v in (r.production, r.consumption)])
    write(INITIAL, [*get(INITIAL)[:n], *(r.initial for r in rows)])
    if bounded:
        for i, key in enumerate(BOUNDS):
            write(key, [*get(key)[:n], *(r.limits[i] for r in rows)])
    values = [[*inlet.values[:n], *(r.inlets[i] for r in rows)] for i, inlet in enumerate(inlets)]
    if any(tuple(v) != r.values for r, v in zip(inlets, values)):
        result.append(
            dict(key=INLETS, value=[dict(marker=r.marker, values=v) for r, v in zip(inlets, values)])
        )
    return result
