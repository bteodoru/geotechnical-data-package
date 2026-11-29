"""Protocols (spec §4.3): files, references, + lists, conflicts, resolution per row."""
import sqlite3

import pytest

import gdp_db
from gdp_validator import documents, tables
from gdp_validator import validate
from gdp_validator.context import Context
from gdp_validator.package import Package
from gdp_validator.report import Collector
from util import found, sub, write

C = "campaigns/C2026.toml"
LABY = "protocols/LABY.toml"
PIP = "protocols/LABY-PIP.toml"
SAMPLES_B = "sample_id,point_id,protocol,depth_top[m],depth_base[m],kind\n"


def _samples_b(pkg, protocol_f2_p2: str, protocol_f2_p1: str = "") -> None:
    write(pkg, "samples.csv", SAMPLES_B +
          "F1-P1,F1,,2.00,2.30,undisturbed\n"
          f"F2-P1,F2,{protocol_f2_p1},2.50,2.80,undisturbed\n"
          f"F2-P2,F2,{protocol_f2_p2},6.00,6.30,undisturbed\n")


def _ctx(path):
    ctx = Context(pkg=Package(path), out=Collector(False, None))
    documents.run_manifest(ctx)
    documents.run_campaigns(ctx)
    tables.run(ctx)
    return ctx


def _db(*pkgs):
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(gdp_db.ddl())
    for p in pkgs:
        gdp_db.load(db, p)
    return db


IMM = '''organisation = "Laborator Y"

[standards]
bulk_density = "SR EN ISO 17892-2"

[methods]
bulk_density = "immersion"
'''


# ---------------------------------------------------------------- files and references

def test_examples_resolve(pkg_b):
    ctx = _ctx(pkg_b)
    assert ctx.campaign_protocols("C2016") == ["LABX-2016"]
    assert ctx.resolve("C2026", [], "grain_size") == "LABY"
    assert ctx.resolve("C2026", ["LABY-PIP"], "grain_size") == "LABY-PIP"
    assert ctx.resolve("C2026", ["LABY-PIP"], "atterberg") == "LABY"
    assert ctx.resolve("C2016", [], "particle_density") is None


def test_protocol_unresolved_in_campaign(pkg_a):
    sub(pkg_a, C, '["LABY", "CPT-X"]', '["LABY", "CPT-Y"]')
    report = validate(pkg_a)
    assert ("error", "E06", "protocol_unresolved", C, None, "protocols") in found(report)
    [issue] = [i for i in report.issues if i.check == "protocol_unresolved"]
    assert issue.message == "protocol CPT-Y has no file protocols/CPT-Y.toml"


def test_protocol_unresolved_in_row(pkg_b):
    _samples_b(pkg_b, "LABY-PIPE")
    report = validate(pkg_b)
    assert ("error", "E06", "protocol_unresolved", "samples.csv", 4, "protocol") in found(report)
    assert ("warning", "W02", "unused_protocol", PIP, None, "") in found(report)


def test_protocol_unresolved_in_cpt_test(pkg_a):
    sub(pkg_a, "cpt/tests.csv", "test_id,point_id,", "test_id,point_id,protocol,")
    sub(pkg_a, "cpt/tests.csv", "CPT1,CPT1,", "CPT1,CPT1,CPT-Z,")
    assert ("error", "E06", "protocol_unresolved", "cpt/tests.csv", 2, "protocol") in found(validate(pkg_a))


def test_unused_protocol(pkg_a):
    write(pkg_a, "protocols/OLD.toml", 'description = "leftover"\n')
    report = validate(pkg_a)
    assert found(report) == {("warning", "W02", "unused_protocol", "protocols/OLD.toml", None, "")}
    assert report.issues[0].message == "protocol OLD is used by no campaign and no row"


def test_protocols_optional(pkg_a):
    """A campaign without protocols is valid while no test has data."""
    sub(pkg_a, C, 'protocols    = ["LABY", "CPT-X"]\n', "")
    for name in ("lab/index.csv", "cpt/tests.csv", "cpt/data/CPT1.csv", LABY, "protocols/CPT-X.toml"):
        (pkg_a / name).unlink()
    assert validate(pkg_a).issues == []


def test_reserved_protocol_file(pkg_b):
    (pkg_b / PIP).rename(pkg_b / "protocols/AUX.toml")
    _samples_b(pkg_b, "")
    report = validate(pkg_b)
    assert ("error", "E04", "reserved_name", "protocols/AUX.toml", None, "") in found(report)


def test_protocol_files_differ_only_in_case(pkg_b, tmp_path):
    import zipfile
    z = tmp_path / "b.gdp"
    with zipfile.ZipFile(z, "w") as out:
        for f in sorted(pkg_b.rglob("*")):
            if f.is_file():
                out.write(f, f.relative_to(pkg_b).as_posix())
        out.writestr("protocols/laby.toml", (pkg_b / LABY).read_text(encoding="utf-8"))
    report = validate(z)
    assert ("error", "E05", "duplicate_file_case", "protocols/laby.toml", None, "") in found(report)


def test_campaign_keeps_only_its_keys(pkg_a):
    sub(pkg_a, C, "year         = 2026\n", 'year         = 2026\n\n[fractions]\nsource = "SR EN ISO 14688-1"\n')
    assert ("error", "E01", "schema_violation", C, None, "") in found(validate(pkg_a))


def test_samples_campaign_column_is_unknown(pkg_b):
    """samples.campaign was removed in 0.2: a sample belongs to its point's campaign."""
    write(pkg_b, "samples.csv", "sample_id,point_id,campaign,depth_top[m],depth_base[m],kind\n"
                                "F1-P1,F1,C2026,2.00,2.30,undisturbed\n")
    report = validate(pkg_b)
    assert ("warning", "W02", "unknown_column", "samples.csv", 1, "campaign") in found(report)
    assert _ctx(pkg_b).sample_campaign("F1-P1") == "C2016"


# ---------------------------------------------------------------- + lists

def test_list_items_trimmed(pkg_b):
    write(pkg_b, "protocols/LABY-IMM.toml", IMM)
    _samples_b(pkg_b, "LABY-PIP + LABY-IMM")
    assert validate(pkg_b).issues == []
    assert _ctx(pkg_b).row_by_key("samples", "sample_id", "F2-P2").values["protocol"] == ["LABY-PIP", "LABY-IMM"]


@pytest.mark.parametrize("cell,check,value", [
    ("LABY-PIP+", "empty_list_item", "LABY-PIP+"),
    ("+LABY-PIP", "empty_list_item", "+LABY-PIP"),
    ("LABY-PIP + + LABY", "empty_list_item", "LABY-PIP + + LABY"),
    ("LABY-PIP+LABY-PIP", "duplicate_list_item", "LABY-PIP+LABY-PIP"),
    ("LABY-PIP+LAB Y", "bad_id", "LAB Y"),
    ("LABY-PIP+NUL", "reserved_name", "NUL"),
])
def test_list_errors(pkg_b, cell, check, value):
    _samples_b(pkg_b, cell)
    report = validate(pkg_b)
    assert ("error", "E04", check, "samples.csv", 4, "protocol") in found(report)
    [issue] = [i for i in report.issues if i.check == check]
    assert issue.params["value"] == value


@pytest.mark.parametrize("cell", ["LABY-PIP+", "LABY-PIP + LABY-PIP", "LABY-PIP+LAB Y"])
def test_list_error_still_names_its_protocols(pkg_b, cell):
    """Regression: a list with an E04 left LABY-PIP out of the used protocols, so W02 unused_protocol followed."""
    _samples_b(pkg_b, cell)
    assert not any(i.check == "unused_protocol" for i in validate(pkg_b).issues)


def test_duplicate_item_message(pkg_b):
    _samples_b(pkg_b, "LABY-PIP+LABY-PIP")
    [issue] = [i for i in validate(pkg_b).issues if i.check == "duplicate_list_item"]
    assert issue.message == "LABY-PIP+LABY-PIP: LABY-PIP appears more than once"


def test_list_in_semicolon_dialect(pkg_b):
    """+ clashes with neither CSV dialect."""
    write(pkg_b, "protocols/LABY-IMM.toml", IMM)
    write(pkg_b, "samples.csv", SAMPLES_B.replace(",", ";") +
          "F1-P1;F1;;2,00;2,30;undisturbed\n"
          "F2-P1;F2;;2,50;2,80;undisturbed\n"
          "F2-P2;F2;LABY-PIP+LABY-IMM;6,00;6,30;undisturbed\n")
    assert validate(pkg_b).issues == []


# ---------------------------------------------------------------- conflicts

def test_conflict_in_campaign(pkg_b):
    sub(pkg_b, "campaigns/C2026.toml", '["LABY"]', '["LABY", "LABY-PIP"]')
    _samples_b(pkg_b, "")
    report = validate(pkg_b)
    assert found(report) == {("error", "E11", "protocol_conflict", "campaigns/C2026.toml", None, "protocols")}
    assert report.issues[0].message == "grain_size is declared by both LABY and LABY-PIP"


def test_conflict_in_row(pkg_b):
    _samples_b(pkg_b, "LABY-PIP+LABY")
    report = validate(pkg_b)
    conflicts = {(i.path, i.row, i.params["test"]) for i in report.issues if i.check == "protocol_conflict"}
    assert ("samples.csv", 4, "grain_size") in conflicts
    assert all(i.code == "E11" and i.level == "error" for i in report.issues if i.check == "protocol_conflict")


def test_conflict_on_fractions(pkg_b):
    sub(pkg_b, PIP, 'grain_size = "sieving_pipette"\n', 'grain_size = "sieving_pipette"\n\n[fractions]\nsource = "custom"\n'
        'upper_mm = { clay = 0.002, silt = 0.06, sand = 2.0, gravel = 60.0 }\n')
    write(pkg_b, "protocols/FR.toml", '[fractions]\nsource = "SR EN ISO 14688-1"\n')
    _samples_b(pkg_b, "LABY-PIP+FR")
    report = validate(pkg_b)
    assert [(i.path, i.params["test"]) for i in report.issues] == [("samples.csv", "fractions")]


def test_no_conflict_across_levels(pkg_b):
    """A row protocol and a campaign protocol may declare the same test: the row's wins."""
    _samples_b(pkg_b, "LABY-PIP", "LABY-PIP")
    assert validate(pkg_b).issues == []


# ---------------------------------------------------------------- resolution

def test_override_per_whole_test(pkg_b):
    """Standard and method come from one protocol: a row protocol with only a method gives no standard."""
    sub(pkg_b, PIP, 'grain_size = "SR EN ISO 17892-4"\n', "")
    report = validate(pkg_b)
    assert found(report) == {("error", "E11", "protocol_standard_missing", PIP, None, "standards.grain_size")}


def test_fractions_independent_of_grain_size(pkg_b):
    """Amendment 3: a delta protocol with only grain_size leaves the campaign's [fractions]; and vice versa."""
    db = _db(pkg_b)
    rows = dict(db.execute("SELECT sample_id, fractions_source FROM v_sample_fractions").fetchall())
    assert rows == {"F1-P1": "custom", "F2-P1": "SR EN ISO 14688-1", "F2-P2": "SR EN ISO 14688-1"}

    write(pkg_b, "protocols/FR.toml", '[fractions]\nsource = "custom"\n'
          'upper_mm = { clay = 0.002, silt = 0.06, sand = 2.0, gravel = 60.0 }\n')
    _samples_b(pkg_b, "LABY-PIP", "FR")
    ctx = _ctx(pkg_b)
    assert ctx.resolve("C2026", ["FR"], "grain_size") == "LABY"
    assert ctx.resolve("C2026", ["FR"], "fractions") == "FR"
    assert ctx.resolve("C2026", ["LABY-PIP"], "fractions") == "LABY"
    assert validate(pkg_b).issues == []
    db = _db(pkg_b)
    gs = dict(db.execute("SELECT sample_id, method FROM v_sample_procedures WHERE test = 'grain_size'").fetchall())
    assert gs == {"F1-P1": None, "F2-P1": "sieving_hydrometer", "F2-P2": "sieving_pipette"}
    fr = {r[0]: r[1:] for r in db.execute("SELECT sample_id, fractions_source, silt_upper_mm FROM v_sample_fractions")}
    assert fr == {"F1-P1": ("custom", 0.05), "F2-P1": ("custom", 0.06), "F2-P2": ("SR EN ISO 14688-1", 0.063)}


def test_fractions_missing_with_row_protocols(pkg_b):
    """[fractions] is required per row: a row protocol without it falls back to the campaign's."""
    sub(pkg_b, LABY, '\n[fractions]\nsource = "SR EN ISO 14688-1"\n', "")
    report = validate(pkg_b)
    assert ("error", "E11", "fractions_missing", "campaigns/C2026.toml", None, "protocols") in found(report)


def test_cpt_test_protocol(pkg_a):
    write(pkg_a, "protocols/CPT-Y.toml", '[standards]\ncpt = "unknown"\n')
    sub(pkg_a, "cpt/tests.csv", "test_id,point_id,", "test_id,point_id,protocol,")
    sub(pkg_a, "cpt/tests.csv", "CPT1,CPT1,", "CPT1,CPT1,CPT-Y,")
    assert validate(pkg_a).issues == []           # CPT-X stays in use: the campaign lists it
    db = _db(pkg_a)
    assert db.execute("SELECT standard, protocol_id FROM v_cpt_test_procedures WHERE test = 'cpt'").fetchall() == \
        [("unknown", "CPT-Y")]


def test_db_link_tables(pkg_b):
    write(pkg_b, "protocols/LABY-IMM.toml", IMM)
    _samples_b(pkg_b, "LABY-PIP + LABY-IMM")
    db = _db(pkg_b)
    assert db.execute("SELECT sample_id, protocol_id, position FROM sample_protocols ORDER BY position").fetchall() == \
        [("F2-P2", "LABY-PIP", 1), ("F2-P2", "LABY-IMM", 2)]
    assert db.execute("SELECT campaign_id, protocol_id FROM campaign_protocols ORDER BY 1").fetchall() == \
        [("C2016", "LABX-2016"), ("C2026", "LABY")]
    bd = dict(db.execute("SELECT sample_id, method FROM v_sample_procedures WHERE test = 'bulk_density'").fetchall())
    assert bd == {"F1-P1": None, "F2-P1": "linear_measurement", "F2-P2": "immersion"}
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
