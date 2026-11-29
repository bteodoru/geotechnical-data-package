"""Identifiers (spec §3): pattern, case-insensitive uniqueness (E05), Windows reserved file names (E04)."""
import zipfile

import pytest

from gdp_validator import validate
from util import found, sub

B16 = "campaigns/C2016.toml"


@pytest.mark.parametrize("value", [".F1", "F1.", "."])
def test_dot_at_start_or_end_is_bad_id(pkg_a, value):
    sub(pkg_a, "samples.csv", "F1-P3,F1,6.00", f"{value},F1,6.00")
    report = validate(pkg_a)
    assert ("error", "E04", "bad_id", "samples.csv", 4, "sample_id") in found(report)
    [issue] = [i for i in report.issues if i.check == "bad_id"]
    assert issue.message.startswith(f"{value} is not a valid identifier")


def test_inner_dot_accepted(pkg_a):
    sub(pkg_a, "samples.csv", "F1-P3,F1,6.00", "F1.P3,F1,6.00")
    sub(pkg_a, "lab/index.csv", "F1-P3,27.1", "F1.P3,27.1")
    assert validate(pkg_a).issues == []


def test_duplicate_key_case(pkg_a):
    sub(pkg_a, "samples.csv", "F1-P2,F1,3.00", "f1-p1,F1,3.00")
    sub(pkg_a, "lab/index.csv", "F1-P2,22.4", "f1-p1,22.4")
    report = validate(pkg_a)
    assert ("error", "E05", "duplicate_key_case", "samples.csv", 3, "sample_id") in found(report)
    issue = next(i for i in report.issues if i.check == "duplicate_key_case" and i.path == "samples.csv")
    assert issue.message == "key f1-p1 differs only in letter case from F1-P1 (row 2)"
    assert not [i for i in report.issues if i.check == "duplicate_key"]


def test_duplicate_point_id_case(pkg_a):
    sub(pkg_a, "points.csv", "CPT1,cpt", "f1,cpt")
    report = validate(pkg_a)
    assert ("error", "E05", "duplicate_key_case", "points.csv", 3, "point_id") in found(report)


def test_value_keeps_its_case(pkg_a):
    """A reference must match the identifier as written: f1 does not resolve to F1."""
    sub(pkg_a, "samples.csv", "F1-P3,F1,6.00", "F1-P3,f1,6.00")
    assert ("error", "E06", "unresolved", "samples.csv", 4, "point_id") in found(validate(pkg_a))


@pytest.mark.parametrize("name", ["CON", "nul", "Com1", "LPT9", "aux.1"])
def test_reserved_test_id(pkg_a, name):
    sub(pkg_a, "cpt/tests.csv", "CPT1,CPT1,", f"{name},CPT1,")
    (pkg_a / "cpt/data/CPT1.csv").rename(pkg_a / f"cpt/data/{name}.csv")
    report = validate(pkg_a)
    assert ("error", "E04", "reserved_name", "cpt/tests.csv", 2, "test_id") in found(report)


@pytest.mark.parametrize("name", ["CON", "COM10", "CONSOLE", "LPT0"])
def test_reserved_only_for_file_names(pkg_a, name):
    """point_id does not name a file; COM10, CONSOLE and LPT0 are not reserved."""
    sub(pkg_a, "points.csv", "CPT1,cpt", f"{name},cpt")
    sub(pkg_a, "layers.csv", "CPT1,0.00", f"{name},0.00")
    sub(pkg_a, "layers.csv", "CPT1,0.60", f"{name},0.60")
    sub(pkg_a, "layers.csv", "CPT1,3.90", f"{name},3.90")
    sub(pkg_a, "cpt/tests.csv", "CPT1,CPT1,", f"CPT1,{name},")
    assert not [i for i in validate(pkg_a).issues if i.check == "reserved_name"]


def test_reserved_campaign_file(pkg_b):
    (pkg_b / B16).rename(pkg_b / "campaigns/PRN.toml")
    sub(pkg_b, "points.csv", "F1,borehole,C2016", "F1,borehole,PRN")
    report = validate(pkg_b)
    assert ("error", "E04", "reserved_name", "campaigns/PRN.toml", None, "") in found(report)


def test_bad_campaign_file_name(pkg_b):
    (pkg_b / B16).rename(pkg_b / "campaigns/C 2016.toml")
    assert ("error", "E04", "bad_id", "campaigns/C 2016.toml", None, "") in found(validate(pkg_b))


def test_campaign_files_differ_only_in_case(pkg_b, tmp_path):
    """Built as a zip: zip member names are case-sensitive on every file system."""
    gdp = tmp_path / "B.gdp"
    with zipfile.ZipFile(gdp, "w") as z:
        for f in sorted(pkg_b.rglob("*")):
            if f.is_file():
                z.write(f, f.relative_to(pkg_b).as_posix())
        z.writestr("campaigns/c2016.toml", (pkg_b / B16).read_text(encoding="utf-8"))
    report = validate(gdp)
    [issue] = [i for i in report.issues if i.check == "duplicate_file_case"]
    assert (issue.code, issue.path) == ("E05", "campaigns/c2016.toml")
    assert issue.message == "campaigns/c2016.toml differs only in letter case from campaigns/C2016.toml"
