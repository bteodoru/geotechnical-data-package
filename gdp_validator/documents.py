"""manifest.toml, campaigns/<id>.toml and protocols/<id>.toml: E01, E02 no_campaigns, E06 protocol_unresolved,
E10 keys/methods, E11 fractions and protocol_conflict, W05."""
from __future__ import annotations

import datetime as dt
import re
import tomllib

from jsonschema import Draft202012Validator

from . import ids
from .context import Context
from .package import ignored
from .schema import SCHEMA, VERSION

MANIFEST = "manifest.toml"
CAMPAIGN_RE = re.compile(r"campaigns/([^/]+)\.toml")
PROTOCOL_RE = re.compile(r"protocols/([^/]+)\.toml")

VOCAB = SCHEMA["vocabularies"]
TESTS = VOCAB["tests"]
RESERVED = set(VOCAB["reserved_tests"])
FRACTIONS_REGISTRY = {k: v for k, v in VOCAB["fractions_registry"].items() if not k.startswith("$")}
STANDARDS_REGISTRY = set(VOCAB["standards_registry"])
PROFILES = {t["profile"] for t in SCHEMA["tables"].values() if "profile" in t}
# fractions from fine to coarse, in the order of the upper_mm properties of the protocol schema
UPPER_MM_ORDER = list(SCHEMA["documents"]["protocol"]["schema"]["properties"]["fractions"]["properties"]
                      ["upper_mm"]["properties"])

_VALIDATORS = {
    name: Draft202012Validator(doc["schema"], format_checker=Draft202012Validator.FORMAT_CHECKER)
    for name, doc in SCHEMA["documents"].items()
}


def strip_year(standard: str) -> str:
    """'SR EN ISO 17892-12:2018' -> 'SR EN ISO 17892-12'."""
    return standard.split(":", 1)[0].strip()


def _jsonable(obj):
    """TOML dates and times become ISO strings, as JSON Schema expects."""
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_jsonable(v) for v in obj]
    if isinstance(obj, (dt.date, dt.time)):  # datetime is a subclass of date
        return obj.isoformat()
    return obj


def _parse(ctx: Context, path: str) -> dict | None:
    text = ctx.pkg.read_bytes(path)
    try:
        return _jsonable(tomllib.loads(text.decode("utf-8-sig")))
    except (UnicodeDecodeError, tomllib.TOMLDecodeError) as exc:
        ctx.out.add("E01", "toml_syntax", path, detail=str(exc))
        return None


def _dropped(error) -> bool:
    """JSON Schema errors that dedicated protocol checks report with their own codes."""
    path = list(error.absolute_path)
    head = path[0] if path else None
    schema_path = list(error.schema_path)
    if head == "standards" and "propertyNames" in schema_path:
        return True
    if head == "methods" and error.validator in ("additionalProperties", "enum"):
        return True
    return head == "fractions" and ("then" in schema_path or "else" in schema_path)


def _schema_errors(ctx: Context, path: str, doc: dict, kind: str) -> None:
    seen: set[str] = set()
    for error in sorted(_VALIDATORS[kind].iter_errors(doc), key=lambda e: list(e.absolute_path)):
        if kind == "protocol" and _dropped(error):
            continue
        parent = [str(p) for p in error.absolute_path]
        if error.validator == "required":
            present = error.instance if isinstance(error.instance, dict) else {}
            for prop in error.validator_value:
                key = ".".join(parent + [prop])
                if prop not in present and key not in seen:
                    seen.add(key)
                    ctx.out.add("E01", "required_key", path, None, key, key=key)
        else:
            key = ".".join(parent)
            ctx.out.add("E01", "schema_violation", path, None, key, key=key or "(root)", detail=error.message)


def _version_ok(version: str, accept_newer: bool) -> bool:
    if version == VERSION:
        return True
    m = re.fullmatch(r"(\d+)\.(\d+)", version)
    major, minor = (int(x) for x in VERSION.split("."))
    return bool(accept_newer and m and int(m[1]) == major and int(m[2]) > minor)


def run_manifest(ctx: Context) -> bool:
    """Validate the manifest; False means the remaining checks must be skipped."""
    if ctx.pkg.read_bytes(MANIFEST) is None:
        found = ctx.pkg.misplaced_manifests()
        if found:                             # wrong root: the package cannot be interpreted
            ctx.out.add("E01", "manifest_elsewhere", MANIFEST, found=", ".join(found))
            return False
        ctx.out.add("E01", "manifest_missing", MANIFEST)
        return True
    doc = _parse(ctx, MANIFEST)
    if doc is None:
        return True
    ctx.manifest = doc
    version = doc.get("version")
    if isinstance(version, str) and re.fullmatch(r"\d+\.\d+", version) and not _version_ok(version, ctx.accept_newer):
        ctx.out.add("E01", "version_unsupported", MANIFEST, None, "version", version=version, expected=VERSION)
        return False
    _schema_errors(ctx, MANIFEST, doc, "manifest")
    profiles = doc.get("profiles")
    for name in (profiles if isinstance(profiles, dict) else {}):
        if name not in PROFILES:               # a newer profile: readable, not checked
            ctx.out.add("W02", "unknown_profile", MANIFEST, None, f"profiles.{name}", profile=name)
    return True


def document_files(ctx: Context, pattern: re.Pattern) -> dict[str, str]:
    """id -> path, for <folder>/<id>.toml one level deep."""
    out = {}
    for name in ctx.pkg.names():
        m = pattern.fullmatch(name)
        if m and not ignored(name):
            out[m[1]] = name
    return dict(sorted(out.items()))


def campaign_files(ctx: Context) -> dict[str, str]:
    return document_files(ctx, CAMPAIGN_RE)


def protocol_files(ctx: Context) -> dict[str, str]:
    return document_files(ctx, PROTOCOL_RE)


def check_file_ids(ctx: Context, files: dict[str, str]) -> None:
    """Identifiers taken from file names: E04 bad_id / reserved_name, E05 duplicate_file_case."""
    seen: dict[str, str] = {}
    for key, path in files.items():
        check = ids.id_check(key, names_file=True)
        if check:
            ctx.out.add("E04", check, path, value=key)
        other = seen.setdefault(ids.fold(key), path)
        if other != path:
            ctx.out.add("E05", "duplicate_file_case", path, file=path, other=other)


def run_campaigns(ctx: Context) -> None:
    """Protocol files first, then the campaign files that list them."""
    files = protocol_files(ctx)
    check_file_ids(ctx, files)
    for pid, path in files.items():
        doc = _parse(ctx, path)
        ctx.protocols[pid] = doc
        if doc is None:
            continue
        _schema_errors(ctx, path, doc, "protocol")
        _check_standards(ctx, path, doc.get("standards"))
        _check_methods(ctx, path, doc.get("methods"))
        _check_fractions(ctx, path, doc.get("fractions"))

    files = campaign_files(ctx)
    if not files:
        ctx.out.add("E02", "no_campaigns", "campaigns/")
    check_file_ids(ctx, files)
    for cid, path in files.items():
        doc = _parse(ctx, path)
        ctx.campaigns[cid] = doc
        if doc is None:
            continue
        _schema_errors(ctx, path, doc, "campaign")
        listed = ctx.campaign_protocols(cid)
        for pid in listed:
            if pid not in ctx.protocols:
                ctx.out.add("E06", "protocol_unresolved", path, None, "protocols", value=pid)
        check_conflicts(ctx, listed, path, None, "protocols")


def check_conflicts(ctx: Context, protocols: list[str], path: str, line: int | None, column: str) -> None:
    """E11 protocol_conflict: two protocols of one list declare the same test (or both have [fractions])."""
    first: dict[str, str] = {}
    for pid in dict.fromkeys(protocols):
        for test in sorted(ctx.declared(pid)):
            if test in first:
                ctx.out.add("E11", "protocol_conflict", path, line, column, test=test, first=first[test], second=pid)
            else:
                first[test] = pid


def _check_standards(ctx: Context, path: str, standards) -> None:
    if not isinstance(standards, dict):
        return
    for key, value in standards.items():
        if key not in TESTS and key not in RESERVED and not key.startswith("x_"):
            ctx.out.add("E10", "unknown_test", path, None, f"standards.{key}", key=key)
        elif isinstance(value, str) and value and not key.startswith("x_"):
            std = strip_year(value)
            if std != "unknown" and std not in STANDARDS_REGISTRY:
                ctx.out.add("W05", "unknown_standard", path, None, f"standards.{key}", standard=value)


def _check_methods(ctx: Context, path: str, methods) -> None:
    if not isinstance(methods, dict):
        return
    for key, value in methods.items():
        column = f"methods.{key}"
        if key.startswith("x_"):
            continue
        if key not in TESTS:
            ctx.out.add("E10", "unknown_test", path, None, column, key=key)
            continue
        allowed = TESTS[key]["methods"]
        if not allowed:
            ctx.out.add("E10", "unknown_method", path, None, column, allowed=[], method=value, test=key)
        elif value not in allowed:
            ctx.out.add("E10", "unknown_method", path, None, column, allowed=allowed, method=value, test=key)


def _check_fractions(ctx: Context, path: str, fractions) -> None:
    if not isinstance(fractions, dict) or not isinstance(fractions.get("source"), str):
        return
    source = fractions["source"]
    if source == "custom":
        if "upper_mm" not in fractions:
            ctx.out.add("E11", "custom_without_upper_mm", path, None, "fractions.upper_mm")
        else:
            _check_increasing(ctx, path, fractions["upper_mm"])
        return
    if strip_year(source) not in FRACTIONS_REGISTRY:
        ctx.out.add("E11", "fractions_source_unknown", path, None, "fractions.source", source=source)
    if "upper_mm" in fractions:
        ctx.out.add("E11", "upper_mm_not_custom", path, None, "fractions.upper_mm")


def _check_increasing(ctx: Context, path: str, upper_mm) -> None:
    """E11 upper_mm_not_increasing: each limit given is greater than the previous one given (clay ... cobbles)."""
    if not isinstance(upper_mm, dict):
        return                                # E01 schema_violation
    given = [(k, upper_mm[k]) for k in UPPER_MM_ORDER
             if isinstance(upper_mm.get(k), (int, float)) and not isinstance(upper_mm[k], bool)]
    for (lower, lower_value), (upper, upper_value) in zip(given, given[1:]):
        if upper_value <= lower_value:
            ctx.out.add("E11", "upper_mm_not_increasing", path, None, "fractions.upper_mm", lower=lower,
                        lower_value=format(lower_value, "g"), upper=upper, upper_value=format(upper_value, "g"))


def run_manifest_points(ctx: Context) -> None:
    """Manifest against points.csv: E01 vertical_datum_missing, W03 coordinates_look_like_degrees."""
    points = ctx.tables.get("points")
    rows = points.rows if points else []
    project = ctx.manifest.get("project") if isinstance(ctx.manifest, dict) else None
    if isinstance(project, dict) and not project.get("vertical_datum") \
            and any("elevation" in r.values for r in rows):
        ctx.out.add("E01", "vertical_datum_missing", MANIFEST, None, "project.vertical_datum")
    located = [r.values for r in rows if "easting" in r.values and "northing" in r.values]
    if located and all(abs(v["easting"]) <= 180 and abs(v["northing"]) <= 90 for v in located):
        ctx.out.add("W03", "coordinates_look_like_degrees", points.path, None, points.col("easting"))
