# -*- coding: utf-8 -*-
"""Mesh-quality cell fields for the Results "Mesh-quality fields" graphic.

Each field reduces a face quantity to the cells:

* ``nonOrthoAngle`` -- max over the internal faces of ``acos(d.S/(|d||S|))`` in degrees;
* ``skewness`` -- max over all faces of the cell;
* ``aspectRatio`` -- from the face area sums in the geometric directions;
* ``cellVolume`` -- the cell volume;
* ``cellDeterminant`` -- of the face area tensor over the internal faces;
* ``faceWeight`` -- min over the internal faces of ``min(dOwn, dNei)/(dOwn + dNei)``; 1 for a cell with none.

``su2flow.quality_fields`` builds the mesh. No Qt import.
"""
from __future__ import annotations

from pathlib import Path
from typing import Dict, Sequence

import numpy as np

from su2flow_ui.volume_ops import job

FIELDS = ('nonOrthoAngle', 'skewness', 'aspectRatio', 'cellVolume',
          'cellDeterminant', 'faceWeight')

SOURCE = 'SU2Flow mesh-quality fields'
_ROOT_VSMALL = 1.0e-150
_VSMALL = 1.0e-300


class MeshQualityError(RuntimeError):
    """Mesh-quality fields could not be produced."""


# --------------------------------------------------------------------- #
# geometry
# --------------------------------------------------------------------- #
def _geometric_dirs(mesh) -> np.ndarray:
    """True for each direction the cells extend in. The caps of a planar mesh (type empty) take theirs out."""
    empty = np.zeros(3)
    for p in mesh.boundary:
        if p.get('type') == 'empty':
            empty += np.abs(mesh.fA[p['startFace']:p['startFace'] + p['nFaces']]).sum(0)
    size = np.linalg.norm(empty)
    return empty / size <= 1e-6 if size else np.ones(3, bool)


def _face_skewness(p, fC, fA, faces, ownC, neiC, factor):
    """Skewness of each face (factor 0.2 inside, 0.4 on the boundary). ``faces``: (rows, node IDs) by face size."""
    Cpf = fC - ownC
    d = neiC - ownC
    sv = Cpf - (np.einsum('ij,ij->i', fA, Cpf)
                / (np.einsum('ij,ij->i', fA, d) + _ROOT_VSMALL))[:, None] * d
    svHat = sv / (np.linalg.norm(sv, axis=1) + _ROOT_VSMALL)[:, None]
    fd = factor * np.linalg.norm(d, axis=1) + _ROOT_VSMALL
    for rows, nodes in faces:
        for start in range(0, len(rows), 65536):
            job.current().checkpoint()
            i = rows[start:start + 65536]
            reach = (p[nodes[start:start + 65536]] - fC[i][:, None, :]) @ svHat[i][:, :, None]
            fd[i] = np.maximum(fd[i], np.abs(reach[:, :, 0]).max(axis=1))
    return np.linalg.norm(sv, axis=1) / fd


def compute(mesh) -> Dict[str, np.ndarray]:
    """All six cell fields of ``mesh`` (a ``face_mesh.FaceMesh``)."""
    nC, nI, nF = mesh.nCells, mesh.nInternal, mesh.nFaces
    own, nei = mesh.owner, mesh.neighbour
    fC, fA, cC = mesh.fC, mesh.fA, mesh.cC
    P = mesh.points

    def faces_pts(idx):
        for n in np.unique(mesh.faceSizes[idx]).tolist():
            rows = np.flatnonzero(mesh.faceSizes[idx] == n)
            yield rows, mesh.faceData[mesh.faceOffsets[idx[rows]][:, None] + np.arange(n)]

    pf = np.arange(nI)
    pOwn = cC[own[pf]]
    pNei = cC[nei]
    S = fA[pf]
    d = pNei - pOwn
    ortho = np.einsum('ij,ij->i', d, S) / (np.linalg.norm(d, axis=1)
                                           * np.linalg.norm(S, axis=1) + _ROOT_VSMALL)
    angle = np.degrees(np.arccos(np.clip(ortho, -1.0, 1.0)))
    dOwn = np.abs(np.einsum('ij,ij->i', S, fC[pf] - pOwn))
    dNei = np.abs(np.einsum('ij,ij->i', S, pNei - fC[pf]))
    weight = np.minimum(dNei, dOwn) / (dNei + dOwn + _VSMALL)

    job.current().progress(.3, 'angles and face weights')
    job.current().checkpoint()
    nonOrtho = np.zeros(nC)
    fw = np.ones(nC)
    np.maximum.at(nonOrtho, own[pf], angle)
    np.minimum.at(fw, own[pf], weight)
    np.maximum.at(nonOrtho, nei, angle[:nI])
    np.minimum.at(fw, nei, weight[:nI])

    job.current().progress(.5, 'skewness')
    skew_f = np.zeros(nF)
    skew_f[pf] = _face_skewness(P, fC[pf], fA[pf], faces_pts(pf), pOwn, pNei, 0.2)
    bnd = np.arange(nI, nF)
    if len(bnd):
        n = fA[bnd] / (np.linalg.norm(fA[bnd], axis=1) + _ROOT_VSMALL)[:, None]
        Cpf = fC[bnd] - cC[own[bnd]]
        dB = n * np.einsum('ij,ij->i', n, Cpf)[:, None]
        skew_f[bnd] = _face_skewness(P, fC[bnd], fA[bnd], faces_pts(bnd),
                                     cC[own[bnd]], cC[own[bnd]] + dB, 0.4)
    skew = np.zeros(nC)
    np.maximum.at(skew, own, skew_f)
    np.maximum.at(skew, nei, skew_f[:nI])

    job.current().progress(.7, 'aspect ratio')
    job.current().checkpoint()
    geo = _geometric_dirs(mesh)
    nDims = int(geo.sum())
    sumMag = np.zeros((nC, 3))
    np.add.at(sumMag, own, np.abs(fA))
    np.add.at(sumMag, nei, np.abs(fA[:nI]))
    g = sumMag[:, geo]
    aspect = g.max(1) / (g.min(1) + _ROOT_VSMALL)
    if nDims == 3:
        v = np.maximum(_ROOT_VSMALL, mesh.cellVolumes)
        aspect = np.maximum(aspect, sumMag.sum(1) / 6.0 / v ** (2.0 / 3.0))

    job.current().progress(.8, 'cell determinant')
    job.current().checkpoint()
    det = np.zeros(nC)
    if nDims == 1:
        det[:] = 1.0
    else:
        avg = np.zeros(nC)
        cnt = np.zeros(nC)
        mag = np.linalg.norm(fA[pf], axis=1)
        np.add.at(avg, own[pf], mag)
        np.add.at(cnt, own[pf], 1)
        np.add.at(avg, nei, mag[:nI])
        np.add.at(cnt, nei, 1)
        has = cnt > 0
        avg = np.where(has, avg / np.where(has, cnt, 1), 1.0)
        T = np.zeros((nC, 3, 3))
        a_o = fA[pf] / avg[own[pf]][:, None]
        np.add.at(T, own[pf], np.einsum('ij,ik->ijk', a_o, a_o))
        job.current().checkpoint()
        a_n = fA[:nI] / avg[nei][:, None]
        np.add.at(T, nei, np.einsum('ij,ik->ijk', a_n, a_n))
        if nDims == 2:
            k = int(np.nonzero(~geo)[0][0])
            T[:, k, k] = 1.0
        det = np.where(has, np.abs(np.linalg.det(T)), 0.0)

    return {'nonOrthoAngle': nonOrtho, 'skewness': skew, 'aspectRatio': aspect,
            'cellVolume': mesh.cellVolumes.copy(), 'cellDeterminant': det,
            'faceWeight': fw}


async def generate(case_root: Path, time: str, names: Sequence[str], run_utility=None
                   ) -> Dict[str, object]:
    """The chosen fields at ``time``; su2flow.desktop_quality_fields installs the calculation."""
    raise MeshQualityError('Load an SU2 mesh first.')
