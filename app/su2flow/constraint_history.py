"""Raw constraints from the staged manifest paired with recorded SU2 project evaluations."""
from pathlib import Path
import json
import math
import re

import numpy as np
from core.result_data import columns

PREFIX = "Constraint "
SOURCE = "history_project.csv"


class History(dict):
    def __init__(self, ids, values, index, record, multiplier):
        field, op, bound = record
        residual = "VALUE_MINUS_BOUND" if op == "=" else "RAW_MARGIN"
        super().__init__(EVALUATION=ids, VALUE=values, BOUND=np.full(len(ids),bound,dtype=float))
        with np.errstate(over="ignore", invalid="ignore"):
            delta = (bound-values) if op == "<" else (values-bound)
            self[residual] = np.where(np.isfinite(delta),delta,np.nan)
            if multiplier is not None:
                scaled = delta * multiplier
                self["SCALED_RESIDUAL" if op=="=" else "SCALED_MARGIN"] = np.where(
                    np.isfinite(scaled),scaled,np.nan)
        self.metadata = dict(source=SOURCE, index=index, field=field, operator=op, bound=bound,
                             multiplier=multiplier, residual=residual)

    def summary(self):
        info = self.metadata
        rule = {"<":"bound − value",">":"value − bound","=":"value − bound"}[info["operator"]]
        label = "Equality residual" if info["operator"]=="=" else "Raw margin"
        text = f"{label} = {rule} · {len(self['VALUE'])} evaluations · Project CSV precision."
        scale = info["multiplier"]
        if scale is not None:
            text += f" SLSQP scale × {scale:g}."
            if scale==0:
                text += " Inactive constraint."
            elif scale<0 and info["operator"]!="=":
                text += " Negative scale reverses the inequality."
        return text+" Check convergence and solver tolerances separately."


def _number(value):
    return type(value) in (int,float) and math.isfinite(value)


def _record(item):
    if isinstance(item,dict):
        field, op, bound = item.get("field"), item.get("op"), item.get("bound")
        if (isinstance(field,str) and re.fullmatch(r"[A-Z][A-Z0-9_]*",field)
                and field!="EVALUATION" and op in ("<",">","=") and _number(bound)):
            return field,op,float(bound)


def _scale(manifest, index, record):
    # Only reconstruct the signed SLSQP residual when all routing data agree.
    argv = manifest.get("argv")
    if not isinstance(argv,list) or argv.count("-o")!=1 or argv[argv.index("-o")+1:][:1]!=["SLSQP"]:
        return None
    targets = manifest.get("targets")
    rows = targets.get("constraints") if isinstance(targets,dict) else None
    if not isinstance(rows,list) or len(rows)!=len(manifest["constraints"]):
        return None
    row = rows[index-1]
    if _record(row)!=record or row.get("surface_column") is not None:
        return None
    factor = row.get("multiplier")
    if not _number(factor) or "effective_op" not in row:
        return None
    op = record[1]
    effective = None if factor==0 else (op if factor>0 else {"<":">",">":"<","=":"="}[op])
    if row["effective_op"]==effective:
        return float(factor)


def views(root, name=None, *, names_only=False):
    from .run_tables import evaluation_ids
    folder = Path(root)
    path, history = folder/"manifest.json", folder/SOURCE
    try:
        if any(p.is_symlink() or not p.is_file() for p in (path,history)):
            return {}
        manifest = json.loads(path.read_text(encoding="utf-8-sig"))
        if (not isinstance(manifest,dict) or manifest.get("mode")!="optimization"
                or manifest.get("version")!="8.6.0" or manifest.get("errors")):
            return {}
        records = manifest.get("constraints")
        if not isinstance(records,list) or not records:
            return {}
        data = columns(history)
        evaluation_ids(data)
        result = {}
        for index,item in enumerate(records,1):
            record = _record(item)
            if not record or record[0] not in data:
                continue
            field,op,bound = record
            title = f"{PREFIX}{index} · {field} {op} {bound!r}"
            if name is None or name==title:
                result[title] = None if names_only else History(
                    data["EVALUATION"],data[field],index,record,_scale(manifest,index,record))
        return result
    except (OSError,ValueError,OverflowError):
        # A running solver may be rewriting the file. Never suppress raw table discovery.
        return {}
