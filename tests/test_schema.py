import json
import string
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((ROOT / "gdp-0.2.schema.json").read_text(encoding="utf-8"))

EXPECTED = {
    "E01": {"manifest_missing", "manifest_elsewhere", "toml_syntax", "schema_violation", "required_key", "version_unsupported",
            "vertical_datum_missing"},
    "E02": {"no_points", "no_campaigns"},
    "E03": {"missing_column", "wrong_unit", "duplicate_column", "bad_header", "unreadable", "not_utf8",
            "separator_unknown"},
    "E04": {"bad_value", "required_empty", "out_of_bounds", "row_length", "decimal_mark",
            "bad_date", "bad_datetime", "bad_id", "reserved_name", "bad_file_ref", "empty_list_item",
            "duplicate_list_item"},
    "E05": {"duplicate_key", "duplicate_key_case", "duplicate_file_case"},
    "E06": {"unresolved", "campaign_unresolved", "campaign_required", "protocol_unresolved", "source_unresolved",
            "source_backslash"},
    "E07": {"top_not_above_base", "beyond_final_depth"},
    "E08": {"overlap"},
    "E09": {"data_file_missing", "orphan_data_file", "not_increasing"},
    "E10": {"unknown_code", "wL_below_wP", "unknown_test", "unknown_method", "non_plastic_with_limits"},
    "E11": {"standard_missing", "protocol_standard_missing", "protocol_conflict", "fractions_missing",
            "fractions_source_unknown", "custom_without_upper_mm", "upper_mm_not_custom",
            "upper_mm_not_increasing", "cobbles_limit_missing"},
    "E12": {"both_groups"},
    "W01": {"gap", "not_from_surface", "not_to_final_depth"},
    "W02": {"unknown_column", "unknown_file", "unknown_profile", "unused_protocol"},
    "W03": {"implausible", "coordinates_look_like_degrees"},
    "W04": {"fractions_sum"},
    "W05": {"unknown_standard"},
    "W06": {"sample_outside_layers", "sample_crosses_boundary"},
    "W07": {"layer_without_unit"},
    "W08": {"density_not_below_particle_density", "saturation_above_limit"},
}

MISSING = {
    ("E01", "manifest_missing"), ("E01", "required_key"), ("E01", "vertical_datum_missing"),
    ("E02", "no_points"), ("E02", "no_campaigns"),
    ("E03", "missing_column"), ("E04", "required_empty"), ("E06", "campaign_required"),
    ("E11", "standard_missing"), ("E11", "protocol_standard_missing"), ("E11", "fractions_missing"),
    ("E11", "custom_without_upper_mm"), ("E11", "cobbles_limit_missing"),
}


def _checks():
    for rule in SCHEMA["rules"]:
        for cid, spec in rule["checks"].items():
            yield rule["code"], cid, spec


def test_check_ids():
    assert {r["code"]: set(r["checks"]) for r in SCHEMA["rules"]} == EXPECTED


def test_missing_flags():
    assert {(c, i) for c, i, s in _checks() if s.get("missing")} == MISSING
    for code, cid, spec in _checks():
        assert set(spec) <= {"message", "missing"}, (code, cid)
        assert isinstance(spec["message"], str) and spec["message"], (code, cid)


def test_placeholders():
    for code, cid, spec in _checks():
        for _, field, fmt, conv in string.Formatter().parse(spec["message"]):
            if field is None:
                continue
            assert field.isidentifier() and not fmt and conv is None, (code, cid, field)


def test_e01_text():
    e01 = next(r for r in SCHEMA["rules"] if r["code"] == "E01")
    assert e01["text"] == ("manifest.toml, the campaign files and the protocol files are valid TOML and match "
                           "their schemas (format, version, project.uuid, project.id, project.name, project.crs); "
                           "project.vertical_datum is present when a point has an elevation.")


def test_required_if():
    fields = {f["name"]: f for f in SCHEMA["tables"]["cpt_tests"]["fields"]}
    assert fields["area_ratio"]["required_if"] == {"data_column": "u"}
    assert fields["filter_position"]["required_if"] == {"data_column": "u"}


def test_ddl_unchanged():
    out = subprocess.run([sys.executable, "gdp_db.py", "ddl"], cwd=ROOT, capture_output=True,
                         text=True, check=True).stdout
    assert out == (ROOT / "gdp-0.2.db.sql").read_text(encoding="utf-8")
