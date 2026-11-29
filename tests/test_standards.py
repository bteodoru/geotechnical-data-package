from gdp_validator import validate
from util import found, sub

C = "campaigns/C2026.toml"
B16 = "campaigns/C2016.toml"
LABY = "protocols/LABY.toml"
LABX = "protocols/LABX-2016.toml"


def _one(report, check):
    [issue] = [i for i in report.issues if i.check == check]
    return issue


def test_standard_missing_lab(pkg_a):
    sub(pkg_a, LABY, 'atterberg        = "SR EN ISO 17892-12"\n', "")
    sub(pkg_a, LABY, 'atterberg    = "fall_cone"\n', "")
    report = validate(pkg_a)
    assert ("error", "E11", "standard_missing", C, None, "protocols") in found(report)
    issue = _one(report, "standard_missing")
    assert issue.allowed == ("SR EN ISO 17892-12", "unknown")
    assert issue.message == ("atterberg has data in campaign C2026, but neither the campaign's protocols "
                             "nor the row's declare it")
    assert _one(validate(pkg_a, draft=True), "standard_missing").level == "missing"


def test_standard_missing_cpt(pkg_a):
    sub(pkg_a, C, '["LABY", "CPT-X"]', '["LABY"]')
    sub(pkg_a, "cpt/tests.csv", "test_id,point_id,", "test_id,point_id,protocol,")
    sub(pkg_a, "cpt/tests.csv", "CPT1,CPT1,", "CPT1,CPT1,,")
    report = validate(pkg_a)
    assert ("error", "E11", "standard_missing", C, None, "protocols") in found(report)
    assert ("warning", "W02", "unused_protocol", "protocols/CPT-X.toml", None, "") in found(report)


def test_standard_missing_other_campaign(pkg_b):
    sub(pkg_b, LABX, 'grain_size    = "unknown"\n', "")
    report = validate(pkg_b)
    assert ("error", "E11", "standard_missing", B16, None, "protocols") in found(report)
    assert _one(report, "standard_missing").params["campaign"] == "C2016"


def test_method_without_standard(pkg_b):
    """A protocol that declares a test only through [methods] gives it, without a standard."""
    sub(pkg_b, LABX, 'atterberg     = "unknown"\n', "")
    report = validate(pkg_b)
    assert found(report) == {("error", "E11", "protocol_standard_missing", LABX, None, "standards.atterberg")}
    issue = report.issues[0]
    assert issue.message == "protocol LABX-2016 declares atterberg without a standard, and atterberg has data with it"
    assert _one(validate(pkg_b, draft=True), "protocol_standard_missing").level == "missing"


def test_fractions_missing(pkg_a):
    sub(pkg_a, LABY, '\n[fractions]\nsource = "SR EN ISO 14688-1"', "")
    report = validate(pkg_a)
    assert found(report) == {("error", "E11", "fractions_missing", C, None, "protocols")}
    assert _one(report, "fractions_missing").allowed == ("SR EN ISO 14688-1", "custom")


def test_no_data_no_standard_needed(pkg_a):
    """A protocol may declare less than the data need only when another protocol gives the rest."""
    sub(pkg_a, LABY, 'particle_density = "SR EN ISO 17892-3"\n', "")
    assert ("error", "E11", "standard_missing", C, None, "protocols") in found(validate(pkg_a))
    sub(pkg_a, "lab/index.csv", "rho_s[Mg/m3],", "")
    for old in (",2.69,", ",2.70,", ",2.73,"):
        sub(pkg_a, "lab/index.csv", old, ",")
    assert validate(pkg_a).issues == []
