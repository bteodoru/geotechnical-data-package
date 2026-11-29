import pytest

from gdp_validator import validate
from util import delete, found, sub

M = "manifest.toml"
C = "campaigns/C2026.toml"
P = "protocols/LABY.toml"
Q = "protocols/CPT-X.toml"
UUID_LINE = 'uuid           = "3f2a9c1e-5b7d-4e8a-9c21-7d4e5f6a8b90"\n'
STD_CPT = 'cpt = "SR EN ISO 22476-1"'
ATT = 'atterberg    = "fall_cone"'
SRC = 'source = "SR EN ISO 14688-1"'

CASES = [
    ("pkg_a", M, 'format  = "gdp"', "format  = gdp", ("error", "E01", "toml_syntax", M, None, "")),
    ("pkg_a", C, "year         = 2026", "year = = 2026", ("error", "E01", "toml_syntax", C, None, "")),
    ("pkg_a", M, UUID_LINE, "", ("error", "E01", "required_key", M, None, "project.uuid")),
    ("pkg_a", M, '"3f2a9c1e-', '"zz2a9c1e-', ("error", "E01", "schema_violation", M, None, "project.uuid")),
    ("pkg_a", C, "year         = 2026", "year         = 3026", ("error", "E01", "schema_violation", C, None, "year")),
    ("pkg_a", P, "[methods]", "[methods] = 1", ("error", "E01", "toml_syntax", P, None, "")),
    ("pkg_a", C, 'protocols    = ["LABY", "CPT-X"]', 'protocols    = "LABY"',
     ("error", "E01", "schema_violation", C, None, "protocols")),
    ("pkg_a", C, 'protocols    = ["LABY", "CPT-X"]', 'protocols    = ["LABY", "LABY"]',
     ("error", "E01", "schema_violation", C, None, "protocols")),
    ("pkg_a", C, "year         = 2026", 'year         = 2026\n[standards]\ncpt = "SR EN ISO 22476-1"',
     ("error", "E01", "schema_violation", C, None, "")),
    ("pkg_a", Q, STD_CPT, STD_CPT + '\nvane = "X"', ("error", "E10", "unknown_test", Q, None, "standards.vane")),
    ("pkg_a", P, ATT, ATT + '\nvane = "a"', ("error", "E10", "unknown_test", P, None, "methods.vane")),
    ("pkg_a", P, ATT, 'atterberg    = "thread"', ("error", "E10", "unknown_method", P, None, "methods.atterberg")),
    ("pkg_a", P, ATT, ATT + '\nwater_content = "oven"',
     ("error", "E10", "unknown_method", P, None, "methods.water_content")),
    ("pkg_a", P, SRC, 'source = "STAS 1243"', ("error", "E11", "fractions_source_unknown", P, None, "fractions.source")),
    ("pkg_a", P, SRC, 'source = "custom"', ("error", "E11", "custom_without_upper_mm", P, None, "fractions.upper_mm")),
    ("pkg_a", P, SRC, SRC + "\nupper_mm = { clay = 0.002, silt = 0.063, sand = 2.0, gravel = 63.0 }",
     ("error", "E11", "upper_mm_not_custom", P, None, "fractions.upper_mm")),
    ("pkg_a", Q, STD_CPT, 'cpt = "SR EN ISO 22476-12"',
     ("warning", "W05", "unknown_standard", Q, None, "standards.cpt")),
    ("pkg_b", "protocols/LABX-2016.toml", ", gravel = 70.0", "",
     ("error", "E01", "required_key", "protocols/LABX-2016.toml", None, "fractions.upper_mm.gravel")),
]


def _apply(request, pkg, file, old, new):
    p = request.getfixturevalue(pkg)
    sub(p, file, old, new)
    return p


@pytest.mark.parametrize("pkg,file,old,new,expected", CASES, ids=[c[4][2] + "-" + c[2][:12] for c in CASES])
def test_case(request, pkg, file, old, new, expected):
    assert expected in found(validate(_apply(request, pkg, file, old, new)))


def test_accepted_keys(pkg_a):
    sub(pkg_a, Q, STD_CPT, 'cpt = "SR EN ISO 22476-1:2012"\noedometer = "unknown"\nx_vane = "X"')
    sub(pkg_a, P, ATT, ATT + '\nx_cbr = "a"')
    sub(pkg_a, P, SRC, 'source = "SR EN ISO 14688-1:2018"')
    assert validate(pkg_a).issues == []


def test_unknown_method_message(pkg_a):
    sub(pkg_a, P, ATT, 'atterberg    = "thread"')
    [issue] = [i for i in validate(pkg_a).issues if i.check == "unknown_method"]
    assert issue.message == "method thread is not valid for atterberg (allowed: fall_cone, casagrande)"


@pytest.mark.parametrize("file,old,new", [
    (Q, STD_CPT, STD_CPT + '\nvane = "X"'),
    (P, ATT, 'atterberg    = "thread"'),
    (P, ATT, ATT + '\nvane = "a"'),
    (P, SRC, SRC + "\nupper_mm = { clay = 0.002, silt = 0.063, sand = 2.0, gravel = 63.0 }"),
    (P, SRC, 'source = "custom"'),
])
def test_dropped_errors_not_duplicated(pkg_a, file, old, new):
    sub(pkg_a, file, old, new)
    assert not [i for i in validate(pkg_a).issues if i.code == "E01"]


def test_version(pkg_a):
    sub(pkg_a, M, 'version = "0.2"', 'version = "0.3"')
    assert found(validate(pkg_a)) == {("error", "E01", "version_unsupported", M, None, "version")}
    assert not [i for i in validate(pkg_a, accept_newer=True).issues if i.code == "E01"]


@pytest.mark.parametrize("version", ["0.1", "1.0"])
def test_version_not_accepted(pkg_a, version):
    sub(pkg_a, M, 'version = "0.2"', f'version = "{version}"')
    assert ("error", "E01", "version_unsupported", M, None, "version") in found(validate(pkg_a, accept_newer=True))


def test_no_campaigns(pkg_a):
    delete(pkg_a, C)
    assert ("error", "E02", "no_campaigns", "campaigns/", None, "") in found(validate(pkg_a))
    assert ("missing", "E02", "no_campaigns", "campaigns/", None, "") in found(validate(pkg_a, draft=True))


@pytest.mark.parametrize("file,old,new,check", [
    (M, UUID_LINE, "", "required_key"),
    (P, SRC, 'source = "custom"', "custom_without_upper_mm"),
])
def test_draft_missing(pkg_a, file, old, new, check):
    sub(pkg_a, file, old, new)
    assert [i.level for i in validate(pkg_a, draft=True).issues if i.check == check] == ["missing"]


def test_unknown_profile_is_w02(pkg_a):
    """Spec §2: a newer profile keeps the package readable; it is reported, not refused."""
    sub(pkg_a, M, 'lab_index = "0.2"', 'lab_index = "0.2"\noedometer = "0.1"')
    report = validate(pkg_a)
    assert found(report) == {("warning", "W02", "unknown_profile", M, None, "profiles.oedometer")}
    assert report.issues[0].message == "unknown profile oedometer: not checked"


LABX = "protocols/LABX-2016.toml"
LABX_LIMITS = "upper_mm = { clay = 0.005, silt = 0.05, sand = 2.0, gravel = 70.0 }"


@pytest.mark.parametrize("limits,pairs", [
    ("{ clay = 0.5, silt = 0.05, sand = 2.0, gravel = 70.0 }", [("clay", "0.5", "silt", "0.05")]),
    ("{ clay = 0.005, silt = 0.05, sand = 2.0, gravel = 2.0 }", [("sand", "2", "gravel", "2")]),
    ("{ clay = 0.005, silt = 0.05, sand = 2.0, gravel = 70.0, cobbles = 20.0 }",
     [("gravel", "70", "cobbles", "20")]),
    ("{ clay = 0.005, silt = 0.05, sand = 0.01, gravel = 70.0 }",
     [("silt", "0.05", "sand", "0.01")]),
])
def test_upper_mm_not_increasing(pkg_b, limits, pairs):
    sub(pkg_b, LABX, LABX_LIMITS, "upper_mm = " + limits)
    report = validate(pkg_b)
    issues = [i for i in report.issues if i.check == "upper_mm_not_increasing"]
    assert {(i.code, i.path, i.row, i.column) for i in issues} == {("E11", LABX, None, "fractions.upper_mm")}
    assert [(i.params["lower"], i.params["lower_value"], i.params["upper"], i.params["upper_value"])
            for i in issues] == pairs


def test_upper_mm_not_increasing_message(pkg_b):
    sub(pkg_b, LABX, LABX_LIMITS, "upper_mm = { clay = 0.005, silt = 0.05, sand = 2.0, gravel = 70.0, cobbles = 20 }")
    [issue] = [i for i in validate(pkg_b).issues if i.check == "upper_mm_not_increasing"]
    assert issue.message == ("upper_mm.cobbles (20) is not greater than upper_mm.gravel (70): "
                             "the limits increase from clay to cobbles")


def test_upper_mm_increasing_with_cobbles(pkg_b):
    sub(pkg_b, LABX, LABX_LIMITS, "upper_mm = { clay = 0.005, silt = 0.05, sand = 2.0, gravel = 70.0, cobbles = 200 }")
    assert validate(pkg_b).issues == []
