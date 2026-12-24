"""SU2 v8.6.0 option table.

Qt-free loader for ``data/su2_options_v8_6.json``, which is generated from the
SU2 v8.6.0 source by ``tools/extract_su2_options.py``. Do not edit the JSON by
hand; re-run the extractor.

Key lookups are case-insensitive, like SU2's own parser: the key is
upper-cased in ASCII only (a-z) and then compared exactly; nothing is
stripped, so a key with a stray (non-ASCII) space is not found, just as
SU2 rejects it. Enum values are case-sensitive and kept exactly as SU2
spells them.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from .tokenizer import ascii_upper

DATA_FILE = Path(__file__).resolve().parent / "data" / "su2_options_v8_6.json"

#: Codec families (plan section 4.3). Every option carries exactly one.
CODECS: tuple[str, ...] = (
    "scalar", "enum", "enum_list", "numeric_list", "marker_list", "marker_pairs",
    "marker_stride", "marker_enum_values", "aligned_list", "semicolon_grouped",
    "python_grammar", "token_list", "raw_expression", "file_list",
)


@dataclass(frozen=True)
class TemplateHint:
    """Text from the v8.6 config_template.cfg. The example is never a default."""

    description: str
    example: str
    section: str


@dataclass(frozen=True)
class OptionSpec:
    name: str
    option_class: str
    value_type: str
    enum_values: tuple[str, ...] | None
    default: object | None
    default_text: str | None
    description: str
    group: str
    python_only: bool
    codec: str
    stride: int | None
    # further fields
    enum_map: str | None = None
    arity: int | None = None
    allow_fewer: bool | None = None
    build_flag: str | None = None
    python_parser_case: bool = False
    description_source: str | None = None
    template: TemplateHint | None = None
    #: what SU2 does when the key is absent: "value" (``default``; its
    #: config text is ``default_config``), "empty", "computed", "required"
    #: or "none"; ``default_note`` explains computed/required/empty cases.
    default_kind: str | None = None
    default_note: str | None = None
    default_config: str | None = None

    @property
    def is_enum(self) -> bool:
        return self.enum_values is not None


def _freeze(value):
    if isinstance(value, list):
        return tuple(_freeze(v) for v in value)
    return value


def _spec_from_json(d: dict) -> OptionSpec:
    t = d.get("template")
    ev = d.get("enum_values")
    return OptionSpec(
        name=d["name"],
        option_class=d["option_class"],
        value_type=d["value_type"],
        enum_values=tuple(ev) if ev is not None else None,
        default=_freeze(d.get("default")),
        default_text=d.get("default_text"),
        description=d.get("description") or "",
        group=d.get("group") or "",
        python_only=bool(d.get("python_only")),
        codec=d["codec"],
        stride=d.get("stride"),
        enum_map=d.get("enum_map"),
        arity=d.get("arity"),
        allow_fewer=d.get("allow_fewer"),
        build_flag=d.get("build_flag"),
        python_parser_case=bool(d.get("python_parser_case")),
        description_source=d.get("description_source"),
        template=TemplateHint(t["description"], t["example"], t.get("section", "")) if t else None,
        default_kind=d.get("default_kind"),
        default_note=d.get("default_note"),
        default_config=d.get("default_config"),
    )


class OptionTable:
    """The SU2 v8.6 option list. Immutable after construction."""

    def __init__(self, data: dict):
        self.su2_version: str = data["su2_version"]
        self.source: dict = data.get("source", {})
        self._options: dict[str, OptionSpec] = {
            k.upper(): _spec_from_json(v) for k, v in data["options"].items()
        }
        self._enums: dict[str, tuple[str, ...]] = {k: tuple(v) for k, v in data.get("enums", {}).items()}
        self._deprecated: dict[str, str] = {k.upper(): v for k, v in data.get("deprecated", {}).items()}
        self._deprecated_values: dict[str, dict[str, str]] = {
            k.upper(): dict(v) for k, v in data.get("deprecated_values", {}).items()
        }
        for spec in self._options.values():
            if spec.codec not in CODECS:
                raise ValueError("option %s has unknown codec %r" % (spec.name, spec.codec))

    # -- keys -------------------------------------------------------------
    def has(self, key: str) -> bool:
        return isinstance(key, str) and ascii_upper(key) in self._options

    def get(self, key: str) -> OptionSpec:
        if not isinstance(key, str):
            raise KeyError(key)
        try:
            return self._options[ascii_upper(key)]
        except KeyError:
            raise KeyError(key) from None

    def keys(self) -> list[str]:
        return sorted(self._options)

    def __len__(self) -> int:
        return len(self._options)

    def __contains__(self, key: object) -> bool:
        return isinstance(key, str) and self.has(key)

    def __iter__(self):
        return iter(self.keys())

    # -- deprecation ------------------------------------------------------
    def is_deprecated(self, key: str) -> str | None:
        """SU2's message for a removed option name, or None."""
        if not isinstance(key, str):
            return None
        return self._deprecated.get(ascii_upper(key))

    def deprecated_keys(self) -> list[str]:
        return sorted(self._deprecated)

    def deprecated_value(self, key: str, value: str) -> str | None:
        """SU2's message for a deprecated enum value of a valid key, or None."""
        if not isinstance(key, str):
            return None
        return self._deprecated_values.get(ascii_upper(key), {}).get(value)

    # -- enums ------------------------------------------------------------
    def enum(self, map_name: str) -> tuple[str, ...]:
        """Values of an SU2 enum map (e.g. ``Solver_Map``) in source order."""
        return self._enums[map_name]

    def enum_maps(self) -> list[str]:
        return sorted(self._enums)


def load_options_from(path: str | Path) -> OptionTable:
    with open(path, encoding="utf-8") as f:
        return OptionTable(json.load(f))


@lru_cache(maxsize=1)
def load_options() -> OptionTable:
    """The cached SU2 v8.6 option table."""
    return load_options_from(DATA_FILE)
