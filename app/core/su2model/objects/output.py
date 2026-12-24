"""``Output``: what SU2 writes and how often (plan §6, layer L3).

Shape (decided for P5a): **one ``Output`` per scope** (id ``"output"``), not
one object per file. SU2 has no per-file record: ``OUTPUT_FILES`` is a list
and ``OUTPUT_WRT_FREQ`` is aligned with it **by position** (fewer
frequencies than files: the last one repeats; unset: 250 steady / 1
unsteady for every file — ``CConfig.cpp`` 3745-3771). The per-file view is
the field pair ``files`` / ``file_frequencies``; changing ``files`` keeps
every retained file's frequency (``set_files``).

Fields are the lower-case key names (``volume_output``, ``conv_filename``,
``screen_wrt_freq_inner`` ...), except ``files`` (``OUTPUT_FILES``) and
``file_frequencies`` (``OUTPUT_WRT_FREQ``). A field's value is what SU2 uses
in the scope (own, inherited from the master, or SU2's default);
``SCREEN_OUTPUT`` and ``HISTORY_OUTPUT`` are never inherited
(``package.NO_INHERITANCE``). ``set(field, v)`` writes the key in this scope;
setting a key that is not set here to the value it already has writes
nothing (never write a value nobody chose). ``set(field, None)`` unsets.

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any, Mapping

from ..diagnostics import Diagnostic
from ._util import as_tuple, changes_needed, commit, effective_value
from .base import ObjectError, ObjectType, ObjectView

FILES = "OUTPUT_FILES"
FREQ = "OUTPUT_WRT_FREQ"

#: field -> key, in display order
FIELDS: dict[str, str] = {
    "files": FILES,
    "file_frequencies": FREQ,
    "volume_output": "VOLUME_OUTPUT",
    "history_output": "HISTORY_OUTPUT",
    "screen_output": "SCREEN_OUTPUT",
    "screen_wrt_freq_inner": "SCREEN_WRT_FREQ_INNER",
    "screen_wrt_freq_outer": "SCREEN_WRT_FREQ_OUTER",
    "screen_wrt_freq_time": "SCREEN_WRT_FREQ_TIME",
    "history_wrt_freq_inner": "HISTORY_WRT_FREQ_INNER",
    "history_wrt_freq_outer": "HISTORY_WRT_FREQ_OUTER",
    "history_wrt_freq_time": "HISTORY_WRT_FREQ_TIME",
    "output_precision": "OUTPUT_PRECISION",
    "volume_output_precision": "VOLUME_OUTPUT_PRECISION",
    "tabular_format": "TABULAR_FORMAT",
    "conv_filename": "CONV_FILENAME",
    "breakdown_filename": "BREAKDOWN_FILENAME",
    "volume_filename": "VOLUME_FILENAME",
    "surface_filename": "SURFACE_FILENAME",
    "restart_filename": "RESTART_FILENAME",
    "solution_filename": "SOLUTION_FILENAME",
    "restart_adj_filename": "RESTART_ADJ_FILENAME",
    "solution_adj_filename": "SOLUTION_ADJ_FILENAME",
    "volume_adj_filename": "VOLUME_ADJ_FILENAME",
    "surface_adj_filename": "SURFACE_ADJ_FILENAME",
    "volume_sens_filename": "VOLUME_SENS_FILENAME",
    "surface_sens_filename": "SURFACE_SENS_FILENAME",
    "wrt_forces_breakdown": "WRT_FORCES_BREAKDOWN",
    "wrt_performance": "WRT_PERFORMANCE",
    "wrt_restart_overwrite": "WRT_RESTART_OVERWRITE",
    "wrt_surface_overwrite": "WRT_SURFACE_OVERWRITE",
    "wrt_volume_overwrite": "WRT_VOLUME_OVERWRITE",
    "wrt_restart_compact": "WRT_RESTART_COMPACT",
    "wrt_zone_conv": "WRT_ZONE_CONV",
    "wrt_zone_hist": "WRT_ZONE_HIST",
}
KEY_FIELD = {k: f for f, k in FIELDS.items()}
#: field labels, equal to the navigation item labels (output.json, output_files.json;
#: tests/su2model/test_brief_f_labels.py checks they stay equal)
LABELS = {
    "files": "Output Files",
    "file_frequencies": "Write Interval per File",
    "volume_output": "Volume Output Fields",
    "history_output": "History Output Fields",
    "screen_output": "Screen Output Fields",
    "screen_wrt_freq_inner": "Screen Interval (Inner Iterations)",
    "screen_wrt_freq_outer": "Screen Interval (Outer Iterations)",
    "screen_wrt_freq_time": "Screen Interval (Time Steps)",
    "history_wrt_freq_inner": "History Interval (Inner Iterations)",
    "history_wrt_freq_outer": "History Interval (Outer Iterations)",
    "history_wrt_freq_time": "History Interval (Time Steps)",
    "output_precision": "Text Output Digits",
    "volume_output_precision": "Field Precision",
    "tabular_format": "History File Format",
    "conv_filename": "History File Base Name",
    "breakdown_filename": "Forces Breakdown File",
    "volume_filename": "Volume File Base Name",
    "surface_filename": "Surface File Base Name",
    "restart_filename": "Restart File",
    "solution_filename": "Start-Up Solution File",
    "restart_adj_filename": "Adjoint Restart File",
    "solution_adj_filename": "Start-Up Adjoint Solution File",
    "volume_adj_filename": "Adjoint Volume File Base Name",
    "surface_adj_filename": "Adjoint Surface File Base Name",
    "volume_sens_filename": "Volume Sensitivity File",
    "surface_sens_filename": "Surface Sensitivity File Base Name",
    "wrt_forces_breakdown": "Write Forces Breakdown",
    "wrt_performance": "Print Performance Summary",
    "wrt_restart_overwrite": "Overwrite Restart File",
    "wrt_surface_overwrite": "Overwrite Surface Files",
    "wrt_volume_overwrite": "Overwrite Volume Files",
    "wrt_restart_compact": "Compact Restart Files",
    "wrt_zone_conv": "Per-Zone Screen Convergence",
    "wrt_zone_hist": "Per-Zone History Files",
}
ALL_KEYS = tuple(FIELDS.values())
OBJECT_ID = "output"

#: SU2's files when OUTPUT_FILES is not set (CConfig.cpp, before 3744)
DEFAULT_FILES = ("RESTART", "PARAVIEW", "SURFACE_PARAVIEW")


def _label(field: str) -> str:
    return LABELS.get(field) or field.replace("_", " ").capitalize()


def _files(case: Any, scope: str) -> tuple:
    v = effective_value(case, scope, FILES)
    return tuple(v) if isinstance(v, tuple) else DEFAULT_FILES


def _freq_set(case: Any, scope: str) -> bool:
    """OUTPUT_WRT_FREQ set here or inherited from the master."""
    return case.get(FREQ, scope).is_set


def effective_frequencies(case: Any, scope: str) -> tuple | None:
    """One frequency per file of ``files`` as SU2 expands them, or ``None``
    when ``OUTPUT_WRT_FREQ`` is not set (SU2's default: 250 steady, 1
    unsteady; it depends on the run, so it is not guessed here)."""
    if not _freq_set(case, scope):
        return None
    freq = effective_value(case, scope, FREQ)
    if not isinstance(freq, tuple) or not freq:
        return None
    n = len(_files(case, scope))
    return tuple(freq[min(i, len(freq) - 1)] for i in range(n))


class OutputView(ObjectView):
    type = "Output"

    def fields(self) -> dict[str, Any]:
        return {f: effective_value(self.case, self.scope, k) for f, k in FIELDS.items()}

    def keys(self) -> tuple[str, ...]:
        doc = self.case.document(self.scope)
        return tuple(k for k in ALL_KEYS if doc.has(k))

    def labels(self) -> dict[str, str]:
        return {f: _label(f) for f in FIELDS}

    def sources(self) -> dict[str, str]:
        """Where each field's value comes from (``Value.source``)."""
        return {f: self.case.get(k, self.scope).source for f, k in FIELDS.items()}

    def set(self, field: str, value: Any) -> None:
        if field not in FIELDS:
            raise ObjectError("unknown_field", f"Output has no field {field!r}")
        if field == "files":
            self.set_files(value)
            return
        key = FIELDS[field]
        commit(self.case, self.scope, changes_needed(self.case, self.scope, {key: value}))

    def set_files(self, files: Any, frequencies: Mapping[str, Any] | None = None, *,
                  explicit: bool = False) -> None:
        """Set ``OUTPUT_FILES`` and keep ``OUTPUT_WRT_FREQ`` aligned.

        The frequency is optional (P9 GB4; SU2 repeats the last frequency for
        the files after it and uses 250 steady / 1 unsteady when
        OUTPUT_WRT_FREQ is unset, CConfig.cpp:3744-3771):

        * OUTPUT_WRT_FREQ not set in this scope and no ``frequencies``
          given: only OUTPUT_FILES is written. A zone then pairs its files
          with the master's list, as SU2 does with a hand-written file.
        * OUTPUT_WRT_FREQ set in this scope, or ``frequencies``
          (``{FILE: n}``) given: every retained file keeps its frequency.
          New files without a frequency at the end of the list get the
          repeated last value (nothing is written for them). A new file
          without a frequency *before* a file that has one is refused
          (``frequency_required``): its place in the list would need a
          value nobody chose."""
        case, scope = self.case, self.scope
        if files is None:
            commit(case, scope, changes_needed(case, scope, {FILES: None}))
            return
        new = tuple(as_tuple(files, "a list of output files"))
        frequencies = dict(frequencies or {})
        changes: dict[str, Any] = {FILES: new}
        eff = effective_frequencies(case, scope)
        own = case.document(scope).has(FREQ)
        if (eff is not None and own) or frequencies:
            old_files = _files(case, scope)
            known = dict(zip(old_files, eff or ()))
            known.update(frequencies)
            raw = effective_value(case, scope, FREQ)
            repeat_tail = isinstance(raw, tuple) and len(raw) < len(old_files)
            out = []
            for i, f in enumerate(new):
                if f in known:
                    out.append(known[f])
                elif all(g not in known for g in new[i:]):
                    break   # the rest repeat the last frequency (or SU2's default if none)
                else:
                    raise ObjectError("frequency_required", f"give the write frequency of the "
                                      f"new output file {f} (frequencies={{{f!r}: n}}) or put it "
                                      "after the files that have one", key=FREQ)
            if repeat_tail:
                while len(out) > 1 and out[-1] == out[-2]:
                    out.pop()
            if not out:
                out = None
            changes[FREQ] = tuple(out) if out else None
        commit(case, scope, changes_needed(case, scope, changes, explicit=explicit))


class OutputType(ObjectType):
    name = "Output"
    keys = ALL_KEYS

    def list(self, case: Any, scope: str) -> list[ObjectView]:
        return [OutputView(case, scope, OBJECT_ID)]

    def add(self, case: Any, scope: str, **fields: Any) -> ObjectView:
        view = OutputView(case, scope, OBJECT_ID)
        bad = sorted(set(fields) - set(FIELDS))
        if bad:
            raise ObjectError("unknown_field", f"Output has no field(s) {', '.join(bad)}")
        files = fields.pop("files", None)
        freq = fields.get("file_frequencies")
        changes = {FIELDS[f]: v for f, v in fields.items() if v is not None}
        commit(case, scope, changes_needed(case, scope, changes, explicit=True))
        if files is not None:
            if freq is not None:
                commit(case, scope, changes_needed(case, scope, {FILES: tuple(files)},
                                                   explicit=True))
            else:
                view.set_files(files, explicit=True)
        return view

    def remove(self, case: Any, obj: ObjectView) -> None:
        commit(case, obj.scope, {k: None for k in ALL_KEYS if case.document(obj.scope).has(k)})

    def validate(self, case: Any, scope: str) -> list[Diagnostic]:
        out: list[Diagnostic] = []
        if not _freq_set(case, scope):
            return out
        freq = effective_value(case, scope, FREQ)
        files = _files(case, scope)
        if isinstance(freq, tuple) and len(freq) > len(files):
            out.append(Diagnostic("warning", "output_frequency_extra",
                                  f"OUTPUT_WRT_FREQ has {len(freq)} values for {len(files)} "
                                  f"output files; SU2 ignores the last {len(freq) - len(files)}",
                                  key=FREQ, scope=scope))
        return out


def owners() -> dict[str, dict]:
    out = {k: {"object": "Output", "field": f} for f, k in FIELDS.items()}
    out[FREQ]["aligned_with"] = FILES
    return out


def key_fields(table: Any = None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for f, k in FIELDS.items():
        d: dict[str, Any] = {"name": f, "type": "value", "label": _label(f)}
        if k == FREQ:
            d["aligned_with"] = FILES
        out[k] = [d]
    return out


OUTPUT = OutputType()
OUTPUT.owners = owners
OUTPUT.key_fields = key_fields

TYPES: dict[str, ObjectType] = {"Output": OUTPUT}

__all__ = ["TYPES", "OUTPUT", "OutputType", "OutputView", "FIELDS", "ALL_KEYS",
           "DEFAULT_FILES", "effective_frequencies", "owners", "key_fields"]
