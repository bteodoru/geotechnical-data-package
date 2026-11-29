"""Protocols against the data: E11 standard_missing, protocol_standard_missing, fractions_missing, cobbles_limit_missing,
protocol_conflict (row lists); W02 unused_protocol."""
from __future__ import annotations

from .context import Context
from .documents import FRACTIONS_REGISTRY, TESTS, check_conflicts
from .schema import SCHEMA

LAB_FIELDS = [f for f in SCHEMA["tables"]["lab_index"]["fields"] if "test" in f]


def lab_tests(values: dict) -> set[str]:
    """Tests with data in a lab_index row; a field with data_if counts only when it has that value."""
    return {f["test"] for f in LAB_FIELDS
            if f["name"] in values and ("data_if" not in f or values[f["name"]] == f["data_if"])}


def data_rows(ctx: Context):
    """(campaign, row protocols, tests with data) for every lab_index row and every CPT test."""
    lab = ctx.tables.get("lab_index")
    for row in (lab.rows if lab else []):
        sample = ctx.row_by_key("samples", "sample_id", row.values.get("sample_id"))
        if sample is None:
            continue
        tests = lab_tests(row.values)
        if "grain_size" in tests:
            tests.add("fractions")
        yield ctx.sample_campaign(sample.values["sample_id"]), sample.values.get("protocol", []), tests
    cpt = ctx.tables.get("cpt_tests")
    for row in (cpt.rows if cpt else []):
        if "point_id" in row.values:
            yield ctx.point_campaign(row.values["point_id"]), row.values.get("protocol", []), {"cpt"}


def run(ctx: Context) -> None:
    _row_conflicts(ctx)
    missing: set[tuple[str, str]] = set()
    without_standard: set[tuple[str, str]] = set()
    for campaign, protocols, tests in data_rows(ctx):
        if not isinstance(ctx.campaigns.get(campaign), dict):
            continue                          # no effective campaign (E06) or unreadable file (E01)
        for test in tests:
            protocol = ctx.resolve(campaign, protocols, test)
            if protocol is None:
                missing.add((campaign, test))
            elif test != "fractions":
                standards = ctx.protocols[protocol].get("standards")
                if not isinstance(standards, dict) or test not in standards:
                    without_standard.add((protocol, test))
    for campaign, test in sorted(missing):
        path = f"campaigns/{campaign}.toml"
        if test == "fractions":
            ctx.out.add("E11", "fractions_missing", path, None, "protocols",
                        allowed=list(FRACTIONS_REGISTRY) + ["custom"], campaign=campaign)
        else:
            ctx.out.add("E11", "standard_missing", path, None, "protocols",
                        allowed=[TESTS[test]["reference_standard"], "unknown"], test=test, campaign=campaign)
    for protocol, test in sorted(without_standard):
        ctx.out.add("E11", "protocol_standard_missing", f"protocols/{protocol}.toml", None, f"standards.{test}",
                    allowed=[TESTS[test]["reference_standard"], "unknown"], protocol=protocol, test=test)
    for protocol in sorted(_without_cobbles_limit(ctx)):
        ctx.out.add("E11", "cobbles_limit_missing", f"protocols/{protocol}.toml", None, "fractions.upper_mm.cobbles",
                    protocol=protocol)
    _unused(ctx)


def _without_cobbles_limit(ctx: Context) -> set[str]:
    """Protocols that give the fraction limits of a row with cobbles: custom upper_mm without a cobbles limit."""
    out: set[str] = set()
    lab = ctx.tables.get("lab_index")
    for row in (lab.rows if lab else []):
        sample = ctx.row_by_key("samples", "sample_id", row.values.get("sample_id"))
        if "cobbles" not in row.values or sample is None:
            continue
        protocol = ctx.resolve(ctx.sample_campaign(sample.values["sample_id"]), sample.values.get("protocol", []),
                               "fractions")
        fractions = ctx.protocols[protocol].get("fractions") if protocol else None
        if isinstance(fractions, dict) and fractions.get("source") == "custom" \
                and isinstance(fractions.get("upper_mm"), dict) and "cobbles" not in fractions["upper_mm"]:
            out.add(protocol)
    return out


def _row_conflicts(ctx: Context) -> None:
    for name in ("samples", "cpt_tests"):
        t = ctx.tables.get(name)
        for row in (t.rows if t else []):
            if len(row.values.get("protocol", [])) > 1:
                check_conflicts(ctx, row.values["protocol"], t.path, row.line, t.col("protocol"))


def _named(row) -> set[str]:
    """Protocols a row names, read from the cell: a list with an E04 (empty or repeated item) still names them."""
    return {item.strip() for item in row.cells.get("protocol", "").split(SCHEMA["types"]["id_list"]["separator"])
            if item.strip()}


def _unused(ctx: Context) -> None:
    used = {p for cid in ctx.campaigns for p in ctx.campaign_protocols(cid)}
    for name in ("samples", "cpt_tests"):
        t = ctx.tables.get(name)
        used |= {p for row in (t.rows if t else []) for p in _named(row)}
    for pid in ctx.protocols:
        if pid not in used:
            ctx.out.add("W02", "unused_protocol", f"protocols/{pid}.toml", protocol=pid)
