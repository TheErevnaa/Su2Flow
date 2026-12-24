"""Codec family 2 (plan §4.3): single enum options, case-sensitive.

The typed value is the enum value as a ``str``, spelled exactly as SU2
spells it (``spec.enum_values``). SU2 v8.6 compares enum values
case-sensitively: ``SOLVER= euler`` is rejected (``enum_case``). An enum
option takes exactly one token (``multiple_values`` otherwise), and an
empty value is fatal (``empty_value``).

Standard library only; no Qt.
"""
from __future__ import annotations

from typing import Any

from ..diagnostics import Diagnostic
from ..tokenizer import TokenizeError, tokenize_value
from ._common import not_offered
from .base import Codec, CodecError

#: Scalar transport schemes (``COptionConvect``). SU2 v8.6 rejects every
#: value of its ``Centered_Map`` for them, ``NONE`` included, whatever the
#: solver ("Centered schemes are not available for scalar transport",
#: ``CConfig::SetPostprocessing``). Proof: cross_key_rules_v8_6.py, P8 cases.
SCALAR_CONV_KEYS = ("CONV_NUM_METHOD_TURB", "CONV_NUM_METHOD_HEAT", "CONV_NUM_METHOD_SPECIES")
CENTERED_MAP = ("NONE", "JST", "JST_KE", "JST_MAT", "LAX-FRIEDRICH", "LD2", "CDS")

#: Single-key values SU2 v8.6 rejects in every setup (P8 round 2, dry runs
#: in cross_key_rules_v8_6.py): key -> {value: (code, SU2's message)}.
REJECTED_VALUES: dict[str, dict[str, tuple[str, str]]] = {
    "SOLVER": {
        "NONE": ("solver_unsupported", "PHYSICAL_PROBLEM must be set (CConfig.cpp:5313)"),
        "TEMPLATE_SOLVER": ("solver_unsupported", "No valid solver was chosen (CConfig.cpp:6967)"),
        "FEM_RANS": ("solver_unsupported", "FEM RANS not available"),
    },
    "TIME_DISCRE_TURB": {
        v: ("time_discre_scalar", "Only TIME_DISCRE_TURB = EULER_IMPLICIT, EULER_EXPLICIT have "
            "been implemented (CConfig.cpp:5255)")
        for v in ("RUNGE-KUTTA_EXPLICIT", "CLASSICAL_RK4_EXPLICIT", "ADER_DG")},
    "NUM_METHOD_GRAD": {
        "LEAST_SQUARES": ("gradient_least_squares", "LEAST_SQUARES gradient method not allowed "
                          "for viscous / source terms; use WEIGHTED_LEAST_SQUARES or GREEN_GAUSS "
                          "(CConfig.cpp:5925)"),
    },
}


def _not_allowed(value: str, spec: Any) -> CodecError:
    allowed = spec.enum_values or ()
    exact = [a for a in allowed if a.upper() == value.upper()]
    if exact:
        return CodecError("enum_case",
                          f"invalid option value {value!r}: enum values are case-sensitive; "
                          f"write {exact[0]}", key=spec.name)
    return CodecError("invalid_enum",
                      f"invalid option value {value!r}; allowed: {', '.join(allowed)}",
                      key=spec.name)


class EnumCodec(Codec):
    family = "enum"

    def decode(self, value_text: str, spec: Any) -> str:
        try:
            tokens = tokenize_value(value_text)
        except TokenizeError as exc:
            raise CodecError(exc.code, str(exc), key=spec.name) from None
        if len(tokens) != 1:
            raise CodecError("multiple_values",
                             f"an enum option takes one value, got {len(tokens)}: "
                             + " ".join(tokens), key=spec.name)
        value = tokens[0]
        if spec.enum_values and value not in spec.enum_values:
            raise _not_allowed(value, spec)
        return value

    def encode(self, value: Any, spec: Any) -> str:
        if not isinstance(value, str):
            raise CodecError("wrong_type", f"expected an enum value (str), got "
                             f"{type(value).__name__}", key=spec.name)
        if not spec.enum_values:
            raise CodecError("no_enum_values", "the option table lists no values for this enum",
                             key=spec.name)
        if value not in spec.enum_values:
            raise _not_allowed(value, spec)
        return value

    def check(self, value: Any, spec: Any) -> list[Diagnostic]:
        if spec.name in SCALAR_CONV_KEYS and value in CENTERED_MAP:
            return [Diagnostic("error", "scalar_centered_scheme",
                               f"{spec.name}= {value}: SU2 v8.6 stops (\"Centered schemes are not "
                               "available for scalar transport\"); use an upwind scheme such as "
                               "SCALAR_UPWIND, or leave the key unset", key=spec.name)]
        rejected = REJECTED_VALUES.get(spec.name, {}).get(value)
        if rejected is not None:
            return [Diagnostic("error", rejected[0], f"{spec.name}= {value}: SU2 v8.6 stops "
                               f"(\"{rejected[1]}\")", key=spec.name)]
        return not_offered((value,), spec) if isinstance(value, str) else []


CODEC = EnumCodec()

__all__ = ["CODEC", "EnumCodec", "SCALAR_CONV_KEYS", "CENTERED_MAP", "REJECTED_VALUES"]
