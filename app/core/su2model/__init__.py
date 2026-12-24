"""SU2 v8.6 config model (Qt-free).

Layers (plan §2): L1 ``CfgDocument`` (lossless document), L2 ``Case``
(value sources and the binding API: ``read``, ``write``, ``Case.new``,
``get``/``set``/``unset``, ``validate``, ``subscribe``); L3 object views
come in later phases. ``load_schema`` gives the widget schema v0. ``dryrun`` runs SU2 itself as the
judge of a file. Nothing in this package imports Qt.

The option table lives in ``core.su2model.options`` (``load_options``);
it is imported on demand, not here.
"""
from .diagnostics import Diagnostic, InvalidDocumentError, errors, has_errors
from .tokenizer import (
    DELIMITERS,
    LogicalLine,
    OptionLine,
    TokenizeError,
    logical_lines,
    parse_line,
    split_option,
    split_physical_lines,
    tokenize_value,
)
from .document import DV_ORDER, CfgDocument, Entry
from .check import check_document
from .dryrun import (
    DryRunResult,
    Su2NotFoundError,
    dry_run,
    find_su2_home,
    python_parser_check,
    write_stub_mesh,
)
from .case import (
    EVENT_KINDS,
    MASTER,
    SOURCES,
    Case,
    CaseError,
    ChangeEvent,
    InvalidValueError,
    ReadOnlyKeyError,
    UnknownKeyError,
    UnknownScopeError,
    Value,
    new_case,
    read,
    write,
)
from .schema import Schema, SchemaGroup, SchemaKey, load_schema
from .package import NO_INHERITANCE, package_files
from .package import write as write_package

__all__ = [
    "Diagnostic", "InvalidDocumentError", "errors", "has_errors",
    "DELIMITERS", "LogicalLine", "OptionLine", "TokenizeError", "logical_lines",
    "parse_line", "split_option", "split_physical_lines", "tokenize_value",
    "DV_ORDER", "CfgDocument", "Entry", "check_document",
    "DryRunResult", "Su2NotFoundError", "dry_run", "find_su2_home",
    "python_parser_check", "write_stub_mesh",
    "EVENT_KINDS", "MASTER", "SOURCES", "Case", "CaseError", "ChangeEvent",
    "InvalidValueError", "ReadOnlyKeyError", "UnknownKeyError", "UnknownScopeError",
    "Value", "new_case", "read", "write",
    "Schema", "SchemaGroup", "SchemaKey", "load_schema",
    "NO_INHERITANCE", "package_files", "write_package",
]
