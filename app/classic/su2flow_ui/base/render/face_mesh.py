# -*- coding: utf-8 -*-
"""Face areas, face centres, cell volumes and cell centres of a mesh given by its faces."""
import numpy as np

from core.mesh_faces import job, steps

_VSMALL = 1.0e-300


class FaceMesh:
    """The caller sets points, faces (sizes, offsets, data), owner, neighbour and the counts."""

    def _groups(self):
        for n in np.unique(self.faceSizes):
            idx = np.nonzero(self.faceSizes == n)[0]
            for start, stop in steps(len(idx), text='face centres'):      # the window answers between two slices
                part = idx[start:stop]
                yield int(n), part, self.faceData[self.faceOffsets[part][:, None] + np.arange(n)[None, :]]

    def _faceGeometry(self):
        P = self.points
        nf = self.nFaces
        self.fC = np.zeros((nf, 3))
        self.fA = np.zeros((nf, 3))
        for n, idx, F in self._groups():
            p = P[F]                                          # (m, n, 3)
            if n == 3:
                self.fC[idx] = p.mean(1)
                self.fA[idx] = 0.5 * np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
                continue
            pAvg = p.mean(1)                                  # (m, 3)
            nxt = np.roll(p, -1, axis=1)
            a = np.cross(nxt - p, pAvg[:, None, :] - p)       # (m, n, 3)
            sumA = a.sum(1)
            magA = np.linalg.norm(sumA, axis=1)
            sumAHat = sumA / np.where(magA > _VSMALL, magA, 1.0)[:, None]
            an = np.einsum('mnk,mk->mn', a, sumAHat)
            c = p + nxt + pAvg[:, None, :]
            sumAn = an.sum(1)
            sumAnc = np.einsum('mn,mnk->mk', an, c)
            ok = sumAn > _VSMALL
            self.fC[idx] = np.where(ok[:, None],
                                    (1.0 / 3.0) * sumAnc / np.where(ok, sumAn, 1.0)[:, None],
                                    pAvg)
            self.fA[idx] = 0.5 * sumA

    def _cellCentres(self):
        nc = self.nCells
        ni = self.nInternal
        own, nei = self.owner, self.neighbour
        cEst = np.zeros((nc, 3))
        nCF = np.zeros(nc)
        np.add.at(cEst, own, self.fC)
        np.add.at(nCF, own, 1)
        np.add.at(cEst, nei, self.fC[:ni])
        np.add.at(nCF, nei, 1)
        job().checkpoint()
        cEst /= np.where(nCF > 0, nCF, 1.0)[:, None]
        cC = np.zeros((nc, 3))
        cV = np.zeros(nc)
        pv = np.einsum('ij,ij->i', self.fA, self.fC - cEst[own])
        pc = 0.75 * self.fC + 0.25 * cEst[own]
        np.add.at(cC, own, pv[:, None] * pc)
        np.add.at(cV, own, pv)
        job().checkpoint()
        pv = np.einsum('ij,ij->i', self.fA[:ni], cEst[nei] - self.fC[:ni])
        pc = 0.75 * self.fC[:ni] + 0.25 * cEst[nei]
        np.add.at(cC, nei, pv[:, None] * pc)
        np.add.at(cV, nei, pv)
        ok = np.abs(cV) > _VSMALL
        self.cC = np.where(ok[:, None], cC / np.where(ok, cV, 1.0)[:, None], cEst)
        self.cellVolumes = cV / 3.0
