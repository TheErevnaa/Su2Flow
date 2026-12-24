"""Vortex measures of the velocity gradient, for the Results graphics.

SU2 8.6.0 writes Vorticity and Q_Criterion only (CFlowOutput.cpp 1628). These
measures are computed from the SU2 Velocity, with G[i][j] = du_i/dx_j and its
symmetric and antisymmetric parts S and W:

``Lambda2``             minus the middle eigenvalue of S·S + W·W (Jeong and
                        Hussain 1995). Positive inside a vortex core.
``swirlingStrength``    imaginary part of the complex eigenvalues of G (Zhou et
                        al. 1999), zero where all are real. A rigid rotation at
                        the rate w gives w.
``helicity``            velocity · vorticity.
``normalisedHelicity``  the cosine between velocity and vorticity, zero where
                        one of them vanishes.

A 2D flow has du/dz = 0 and no velocity along z. Lambda2 and the swirling
strength keep their definition there: a 2D solenoidal flow gives Lambda2 = det G
and a swirling strength of sqrt(det G) where det G is positive. The vorticity is
normal to the velocity, so helicity is zero everywhere and is not offered.

Never import Qt here: the data server uses this module.
"""
import numpy as np

LAMBDA2, SWIRL, HELICITY, NORMALISED = "Lambda2", "swirlingStrength", "helicity", "normalisedHelicity"
NAMES = (LAMBDA2, SWIRL, HELICITY, NORMALISED)
#: codeName of the saved field object -> array name
ARRAYS = {"lambda2": LAMBDA2, SWIRL: SWIRL, HELICITY: HELICITY, NORMALISED: NORMALISED}
TEXT = {LAMBDA2: "λ2", SWIRL: "Swirling strength", HELICITY: "Helicity", NORMALISED: "Normalised helicity"}
NO_HELICITY = "Helicity is zero in a 2D flow: the vorticity is normal to the velocity."
ROUND_OFF = 1e-6    # relative; SU2 writes Velocity as 32-bit numbers in ParaView files
CHUNK = 200_000     # points per step, so the eigenvalue work arrays stay small


def allowed(dimension):
    """The measures that mean something in a 2D or 3D result."""
    return NAMES if dimension == 3 else (LAMBDA2, SWIRL)


def tensors(gradient):
    return np.asarray(gradient, float).reshape(-1, 3, 3)


def minus_lambda2(gradient):
    g = tensors(gradient)
    turned = g.transpose(0, 2, 1)
    s, w = (g + turned) / 2, (g - turned) / 2
    return -np.linalg.eigvalsh(s @ s + w @ w)[:, 1]     # ascending order


def swirling_strength(gradient):
    g = tensors(gradient)
    found = np.abs(np.linalg.eigvals(g).imag).max(axis=1)
    # A shear layer has a repeated eigenvalue, which rounding can turn into a complex pair.
    found[found <= ROUND_OFF * np.linalg.norm(g, axis=(1, 2))] = 0
    return found


def vorticity(gradient):
    g = tensors(gradient)
    return np.stack([g[:, 2, 1] - g[:, 1, 2], g[:, 0, 2] - g[:, 2, 0], g[:, 1, 0] - g[:, 0, 1]], axis=1)


def helicity(velocity, gradient):
    """(helicity, normalised helicity)."""
    u, w = np.asarray(velocity, float).reshape(-1, 3), vorticity(gradient)
    value = np.einsum("ni,ni->n", u, w)
    size = np.linalg.norm(u, axis=1) * np.linalg.norm(w, axis=1)
    kept = size > ROUND_OFF * ROUND_OFF * max(size.max(initial=0), np.finfo(float).tiny)
    cosine = np.divide(value, size, out=np.zeros_like(value), where=kept)
    return value, np.clip(cosine, -1, 1)


def measures(velocity, gradient, dimension):
    """array name -> values. A row with a non-finite gradient has no value."""
    g = tensors(gradient)
    good = np.isfinite(g).all(axis=(1, 2))
    out = {name: np.full(len(g), np.nan) for name in allowed(dimension)}
    rows = np.flatnonzero(good)
    for start in range(0, len(rows), CHUNK):
        at = rows[start:start + CHUNK]
        out[LAMBDA2][at] = minus_lambda2(g[at])
        out[SWIRL][at] = swirling_strength(g[at])
    if dimension == 3:
        value, cosine = helicity(velocity, g)
        out[HELICITY][good], out[NORMALISED][good] = value[good], cosine[good]
    return out
