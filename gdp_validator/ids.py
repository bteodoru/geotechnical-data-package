"""Identifiers (types.id) and attachment paths (types.file_ref): the checks shared by tables and documents."""
from __future__ import annotations

import re

from .schema import SCHEMA

TYPES = SCHEMA["types"]
ID_RE = re.compile(TYPES["id"]["pattern"])
_RESERVED = TYPES["id"]["reserved_file_names"]
RESERVED_RE = re.compile(_RESERVED["pattern"], re.IGNORECASE if _RESERVED["case_insensitive"] else 0)
FILE_REF_RE = re.compile(TYPES["file_ref"]["pattern"])


def id_check(value: str, names_file: bool) -> str | None:
    """The E04 sub-check an identifier fails, or None."""
    if not ID_RE.match(value):
        return "bad_id"
    if names_file and RESERVED_RE.match(value):
        return "reserved_name"
    return None


def file_ref_check(value: str) -> tuple[str, str] | None:
    """(code, sub-check) a file_ref fails, or None. A relative path written with \\ gets its own message."""
    if FILE_REF_RE.match(value):
        return None
    slashed = value.replace("\\", "/")
    if "\\" in value and FILE_REF_RE.match(slashed):
        return "E06", "source_backslash"
    return "E04", "bad_file_ref"


def fold(value: str) -> str:
    """Identifiers are unique without regard to letter case."""
    return value.casefold()
