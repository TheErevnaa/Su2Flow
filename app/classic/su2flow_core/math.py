#!/usr/bin/env python
# -*- coding: utf-8 -*-

import math
import numpy as np


def rotationMatrix(axis, theta):
    """
    Return the rotation matrix associated with counterclockwise rotation about
    the given axis by theta radians.
    From StackOverflow, https://stackoverflow.com/a/6802723
    """
    axis = np.asarray(axis)
    axis = axis / math.sqrt(np.dot(axis, axis))
    a = math.cos(theta / 2.0)
    b, c, d = -axis * math.sin(theta / 2.0)
    aa, bb, cc, dd = a * a, b * b, c * c, d * d
    bc, ad, ac, ab, bd, cd = b * c, a * d, a * c, a * b, b * d, c * d
    return np.array([[aa + bb - cc - dd, 2 * (bc + ad), 2 * (bd - ac)],
                     [2 * (bc - ad), aa + cc - bb - dd, 2 * (cd + ab)],
                     [2 * (bd + ac), 2 * (cd - ab), aa + dd - bb - cc]])


def unitVector(v):
    return v / math.sqrt(np.dot(v, v))


def directionsAreParallel(a, b, tol=1e-12):
    """True when a and b are zero or parallel/anti-parallel (no rotation axis a x b)."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    return float(np.linalg.norm(np.cross(a, b))) <= tol * max(1.0, float(np.linalg.norm(a)) * float(np.linalg.norm(b)))


def calculateDirectionsByRotation(drag, lift, aoa, aos):
    """The SU2 8.6.0 force directions (CFVMFlowSolverBase.inl, ComputeAeroCoeffsFromForceMoment).

    From drag x and lift z they are drag (cos a cos b, sin b, sin a cos b) and lift (-sin a, 0, cos a):
    the sideslip turns the drag about the lift before the angle of attack turns both. It never turns the lift."""
    pitchAxis = np.cross(drag, lift)

    rotationAoA = rotationMatrix(pitchAxis, math.radians(aoa))
    rotationAoS = rotationMatrix(lift, math.radians(aos))

    drag = np.dot(rotationAoA, np.dot(rotationAoS, drag))
    lift = np.dot(rotationAoA, lift)

    drag = unitVector(drag)
    lift = unitVector(lift)

    return list(drag), list(lift)
