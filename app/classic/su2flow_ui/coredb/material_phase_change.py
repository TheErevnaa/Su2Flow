# -*- coding: utf-8 -*-
"""The CoreDB material's ``phaseChange/solidLiquid`` block (PCM plan 5.3).

    sl = readSolidLiquid(db, mid)                 # phase_change.SolidLiquid | None
    writeSolidLiquid(db, mid, sl)                 # inside ``with coredb.CoreDB() as db:``
    removeSolidLiquid(db, mid)
    defaults = referenceDefaults(db, mid)         # rhoRef, beta, Tref, CpRef (plan 5.4)

The Solidification page reads the block from the material assigned to the region, never from a separately
chosen material; its Tsol / Tliq / L fields are per-entry overrides and never write back here.

Provenance in the element: ``origin`` (library | user), ``grade`` ("Tsolidus=reference;Tliquidus=reference;
latentHeatFusion=reference"; a value typed in the dialog is ``user``), ``references`` ("Tsolidus=a,b;..."; a
typed value has none, and the page shows that).
"""
from __future__ import annotations

from xml.sax.saxutils import escape

from su2flow_ui.base.material.library import phase_change as PC
from su2flow_ui.coredb.material_db import MaterialDB

NS = 'urn:su2flow:project'
BASE = '/phaseChange/solidLiquid'


def _fmt(v) -> str:
    return f'{float(v):.9g}'


def solidLiquidXML(sl: 'PC.SolidLiquid') -> str:
    """The ``<phaseChange>`` element for ``sl`` (raises PhaseChangeError if a value is not valid)."""
    err = PC.problems(sl)
    if err:
        raise PC.PhaseChangeError('; '.join(err))
    kids = []
    for prop in PC.PROPS:
        v = getattr(sl, prop)
        if v is not None:
            kids.append(f'<{prop}>{_fmt(v)}</{prop}>')
    solid = ''.join(f'<{k}>{_fmt(v)}</{k}>' for k, v in sl.solid.items() if k in ('rho', 'cp', 'kappa') and v)
    if solid:
        kids.append(f'<solid>{solid}</solid>')
    kids.append(f'<origin>{PC.ORIGIN_USER if sl.origin == PC.ORIGIN_USER else PC.ORIGIN_LIBRARY}</origin>')
    grade = ';'.join(f'{p}={sl.quality[p]}' for p in PC.PROPS if sl.quality.get(p))
    if grade:
        kids.append(f'<grade>{escape(grade)}</grade>')
    refs = ';'.join(f'{p}={",".join(sl.references[p])}' for p in PC.PROPS if sl.references.get(p))
    if refs:
        kids.append(f'<references>{escape(refs)}</references>')
    if sl.notes:
        kids.append(f'<notes>{escape(sl.notes)}</notes>')
    return f'<phaseChange xmlns="{NS}"><solidLiquid>{"".join(kids)}</solidLiquid></phaseChange>'


def hasSolidLiquid(db, mid: str) -> bool:
    return db.exists(MaterialDB.getXPath(mid) + BASE)


def writeSolidLiquidAt(db, xpath: str, sl: 'PC.SolidLiquid') -> None:
    """Same, for a material addressed by its xpath (Add to case builds the element before the id is a MaterialDB id)."""
    xml = solidLiquidXML(sl)
    if db.exists(xpath + '/phaseChange'):
        db.removeElement(xpath + '/phaseChange')
    db.addElementFromString(xpath, xml)


def _kv(text: str) -> dict:
    out = {}
    for part in (text or '').split(';'):
        if '=' in part:
            k, v = part.split('=', 1)
            out[k.strip()] = v.strip()
    return out


def readSolidLiquid(db, mid: str) -> 'PC.SolidLiquid | None':
    """The block as :class:`phase_change.SolidLiquid` (None when the material has none)."""
    xpath = MaterialDB.getXPath(mid) + BASE
    if not db.exists(xpath):
        return None

    def num(sub):
        try:
            if db.exists(xpath + sub):
                v = float(db.getValue(xpath + sub))
                return v if v == v else None
        except (LookupError, ValueError, TypeError):
            pass
        return None

    def text(sub):
        try:
            return (db.getValue(xpath + sub) or '').strip() if db.exists(xpath + sub) else ''
        except (LookupError, TypeError):
            return ''

    sl = PC.SolidLiquid(Tsolidus=num('/Tsolidus'), Tliquidus=num('/Tliquidus'), latentHeatFusion=num('/latentHeatFusion'),
                        origin=text('/origin') or PC.ORIGIN_USER, notes=text('/notes'))
    sl.solid = {k: v for k, v in ((k, num('/solid/' + k)) for k in ('rho', 'cp', 'kappa')) if v}
    for prop, g in _kv(text('/grade')).items():
        sl.quality[prop] = g
    for prop, keys in _kv(text('/references')).items():
        sl.references[prop] = [k for k in keys.split(',') if k]
    for prop in PC.PROPS:
        if getattr(sl, prop) is not None and not sl.quality.get(prop):
            sl.quality[prop] = PC.USER_GRADE
    return sl


# ------------------------------------------------------------------------------------ plan 5.4 defaults

def _floats(text, n):
    try:
        v = [float(t) for t in str(text or '').split()]
    except ValueError:
        return None
    return (v + [0.0] * n)[:n] if v else None

