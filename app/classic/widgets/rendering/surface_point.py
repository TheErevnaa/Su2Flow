#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""The point of the model under a click.

``vtkPropPicker`` gives the nearest object and reads the position from the depth picture. In the Results view the walls
of the domain are drawn as a faint ghost: they are nearest everywhere, and a see-through surface is not in the depth
picture. So the position is taken from the faces of each object, and a ghost gives way to what is seen through it."""

import math

from vtkmodules.vtkRenderingCore import vtkCellPicker, vtkPropPicker

GHOST = 0.3         # an object fainter than this is looked through


def _size(actor) -> float:
    b = actor.GetBounds()
    return math.dist(b[0::2], b[1::2]) if b else math.inf


def pointUnder(x, y, renderer):
    """World position of the object seen at pixel ``x``, ``y`` of ``renderer``; None beside the model."""
    eye = renderer.GetActiveCamera().GetPosition()
    solid, ghosts = [], []
    for actor in renderer.GetActors():
        if not (actor.GetVisibility() and actor.GetPickable()):
            continue
        picker = vtkCellPicker()
        picker.SetTolerance(0.0005)
        picker.PickFromListOn()
        picker.AddPickList(actor)
        if not picker.Pick(x, y, 0, renderer) or picker.GetCellId() < 0:
            continue
        point = tuple(picker.GetPickPosition())
        if actor.GetProperty().GetOpacity() >= GHOST:
            solid.append((math.dist(eye, point), point))
        else:
            ghosts.append((_size(actor), point))
    if solid:
        return min(solid)[1]
    if ghosts:                      # the body inside, not the box around it
        return min(ghosts)[1]
    prop = vtkPropPicker()          # an object without faces of its own (a volume, a glyph)
    if prop.PickProp(x, y, renderer, renderer.GetActors()):
        return tuple(prop.GetPickPosition())
    return None


def flatPlane(renderer):
    """(axis, value) of the plane that holds every object of a flat model; None for a 3D model."""
    boxes = [a.GetBounds() for a in renderer.GetActors() if a.GetVisibility() and a.GetPickable()]
    boxes = [b for b in boxes if b and b[0] <= b[1]]
    if not boxes:
        return None
    low, high = ([pick(b[2 * i + e] for b in boxes) for i in range(3)] for e, pick in ((0, min), (1, max)))
    size = [b - a for a, b in zip(low, high)]
    flat = [i for i in range(3) if size[i] <= 1e-6 * max(size)]
    return (flat[0], low[flat[0]]) if len(flat) == 1 else None


def pointOnPlane(x, y, renderer, origin, normal):
    """The point of a plane seen at pixel ``x``, ``y``; None when the plane is seen from its edge."""
    ends = []
    for depth in (0., 1.):
        renderer.SetDisplayPoint(float(x), float(y), depth)
        renderer.DisplayToWorld()
        w = renderer.GetWorldPoint()
        if not w[3]:
            return None
        ends.append([c / w[3] for c in w[:3]])
    ray = [b - a for a, b in zip(*ends)]
    down = sum(r * n for r, n in zip(ray, normal))
    if abs(down) <= 1e-9 * math.hypot(*ray) * math.hypot(*normal):
        return None
    t = sum((o - a) * n for o, a, n in zip(origin, ends[0], normal)) / down
    return tuple(a + t * r for a, r in zip(ends[0], ray))


def pointBeside(x, y, renderer, through=None):
    """The point meant by a click beside the model: in the plane of a flat model, else in the plane through the point
    ``through`` that is parallel to the screen. None when neither is known."""
    flat = flatPlane(renderer)
    if flat is not None:
        origin, normal = [0., 0., 0.], [0., 0., 0.]
        origin[flat[0]], normal[flat[0]] = flat[1], 1.
        point = pointOnPlane(x, y, renderer, origin, normal)
        if point is not None:
            return point
    if through is None:
        return None
    return pointOnPlane(x, y, renderer, through, renderer.GetActiveCamera().GetDirectionOfProjection())
