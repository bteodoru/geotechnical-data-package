"""Part 3 of format 0.2: non_plastic, rho/gamma and fines per row, cobbles, W08, coordinates in degrees,
samples across layer boundaries, vertical_datum."""
import sqlite3

import pytest

import gdp_db
from gdp_validator import validate
from util import found, sub, write

LAB = "lab/index.csv"
LAB_A_HEADER = "sample_id,w[%],wL[%],wP[%],rho[Mg/m3],rho_s[Mg/m3],clay[%],silt[%],sand[%],gravel[%],remarks\n"
M = "manifest.toml"


def _lab_a(pkg, text):
    write(pkg, LAB, text)


def _db(pkg):
    db = sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys = ON")
    db.executescript(gdp_db.ddl())
    gdp_db.load(db, pkg)
    return db


# ---------------------------------------------------------------- non_plastic

def test_non_plastic_valid(pkg_a):
    _lab_a(pkg_a, "sample_id,w[%],wL[%],wP[%],non_plastic,sand[%],silt[%],clay[%],gravel[%]\n"
                  "F1-P1,12.0,,,true,80,15,5,0\n"
                  "F1-P2,22.4,41,22,false,13,56,31,0\n"
                  "F1-P3,27.1,58,26,,8,44,48,0\n")
    assert validate(pkg_a).issues == []
    db = _db(pkg_a)
    assert db.execute("SELECT sample_id, non_plastic FROM v_lab ORDER BY 1").fetchall() == \
        [("F1-P1", 1), ("F1-P2", 0), ("F1-P3", None)]


def test_non_plastic_with_limits(pkg_a):
    _lab_a(pkg_a, "sample_id,wL[%],wP[%],non_plastic\nF1-P1,38,21,true\n")
    report = validate(pkg_a)
    assert {("error", "E10", "non_plastic_with_limits", LAB, 2, "wL[%]"),
            ("error", "E10", "non_plastic_with_limits", LAB, 2, "wP[%]")} <= found(report)
    [issue] = [i for i in report.issues if i.column == "wL[%]"]
    assert issue.message == "non_plastic is true, but wL has a value (38)"


def test_non_plastic_needs_atterberg_standard(pkg_a):
    sub(pkg_a, "protocols/LABY.toml", 'atterberg        = "SR EN ISO 17892-12"\n', "")
    sub(pkg_a, "protocols/LABY.toml", 'atterberg    = "fall_cone"\n', "")
    _lab_a(pkg_a, "sample_id,w[%],non_plastic\nF1-P1,12.0,true\nF1-P2,14.0,false\n")
    assert found(validate(pkg_a)) == {("error", "E11", "standard_missing", "campaigns/C2026.toml", None, "protocols")}
    _lab_a(pkg_a, "sample_id,w[%],non_plastic\nF1-P2,14.0,false\n")
    assert validate(pkg_a).issues == []


def test_non_plastic_bad_value(pkg_a):
    _lab_a(pkg_a, "sample_id,non_plastic\nF1-P1,yes\n")
    assert ("error", "E04", "bad_value", LAB, 2, "non_plastic") in found(validate(pkg_a))


# ---------------------------------------------------------------- rho / gamma per row

def test_rho_and_gamma_in_different_rows(pkg_a):
    _lab_a(pkg_a, "sample_id,w[%],rho[Mg/m3],rho_s[Mg/m3],gamma[kN/m3],gamma_s[kN/m3]\n"
                  "F1-P1,19.8,1.86,2.69,,\n"
                  "F1-P2,22.4,,,18.639,26.487\n")
    assert validate(pkg_a).issues == []
    rho = dict(_db(pkg_a).execute("SELECT sample_id, round(rho, 3) FROM lab_index").fetchall())
    assert rho == {"F1-P1": 1.86, "F1-P2": 1.9}


@pytest.mark.parametrize("row,column", [
    ("F1-P1,1.86,,18.2,", "gamma[kN/m3]"),
    ("F1-P1,1.86,,,26.4", "gamma_s[kN/m3]"),
    ("F1-P1,,2.69,18.2,", "gamma[kN/m3]"),
])
def test_rho_and_gamma_in_one_row(pkg_a, row, column):
    _lab_a(pkg_a, "sample_id,rho[Mg/m3],rho_s[Mg/m3],gamma[kN/m3],gamma_s[kN/m3]\n" + row + "\n")
    report = validate(pkg_a)
    assert ("error", "E12", "both_groups", LAB, 2, column) in found(report)
    [issue] = [i for i in report.issues if i.code == "E12"]
    assert issue.message.endswith("both have a value in this row")


# ---------------------------------------------------------------- fines, cobbles

def test_fines_instead_of_clay_and_silt(pkg_a):
    _lab_a(pkg_a, "sample_id,clay[%],silt[%],fines[%],sand[%],gravel[%]\n"
                  "F1-P1,,,62,30,8\n"
                  "F1-P2,31,56,,13,0\n")
    assert validate(pkg_a).issues == []
    db = _db(pkg_a)
    assert db.execute("SELECT fines, silt_upper_mm FROM v_lab WHERE sample_id = 'F1-P1'").fetchone() == (62.0, 0.063)


@pytest.mark.parametrize("row,column", [("F1-P1,20,,62,18,0", "clay[%]"), ("F1-P1,,40,60,0,0", "silt[%]")])
def test_fines_with_clay_or_silt(pkg_a, row, column):
    _lab_a(pkg_a, "sample_id,clay[%],silt[%],fines[%],sand[%],gravel[%]\n" + row + "\n")
    assert ("error", "E12", "both_groups", LAB, 2, column) in found(validate(pkg_a))


def test_cobbles_in_the_sum(pkg_a):
    _lab_a(pkg_a, "sample_id,fines[%],sand[%],gravel[%],cobbles[%]\nF1-P1,10,30,45,15\nF1-P2,10,30,45,5\n")
    report = validate(pkg_a)
    assert found(report) == {("warning", "W04", "fractions_sum", LAB, 3, "")}
    assert report.issues[0].params == {"sum": "90"}
    db = _db(_fix_sum(pkg_a))
    assert db.execute("SELECT cobbles, cobbles_upper_mm FROM v_lab WHERE sample_id = 'F1-P1'").fetchone() == \
        (15.0, 200.0)


def _fix_sum(pkg):
    _lab_a(pkg, "sample_id,fines[%],sand[%],gravel[%],cobbles[%]\nF1-P1,10,30,45,15\n")
    return pkg


def test_custom_limits_with_cobbles(pkg_b):
    sub(pkg_b, "protocols/LABX-2016.toml", "gravel = 70.0 }", "gravel = 70.0, cobbles = 250.0 }")
    assert validate(pkg_b).issues == []
    db = _db(pkg_b)
    assert db.execute("SELECT cobbles_upper_mm FROM v_sample_fractions WHERE sample_id = 'F1-P1'").fetchone() == (250.0,)
    sub(pkg_b, "protocols/LABX-2016.toml", "cobbles = 250.0", "boulders = 630.0")
    assert ("error", "E01", "schema_violation", "protocols/LABX-2016.toml", None, "fractions.upper_mm") in \
        found(validate(pkg_b))


LAB_B_COBBLES = ("sample_id,w[%],gamma[kN/m3],clay[%],silt[%],sand[%],gravel[%],cobbles[%]\n"
                 "F1-P1,18.5,18.4,22,63,15,0,{f1}\n"
                 "F2-P1,19.1,18.6,25,61,14,0,{f2}\n"
                 "F2-P2,26.4,19.2,46,46,8,0,\n")
LABX = "protocols/LABX-2016.toml"


def test_cobbles_limit_missing(pkg_b):
    """A row with cobbles whose custom fraction limits have no cobbles limit: reported once, at the protocol."""
    # two rows of campaign C2016 (protocol LABX-2016) with cobbles
    sub(pkg_b, "samples.csv", "F2-P1,", "F1-P2,F1,,3.00,3.30,undisturbed\nF2-P1,")
    write(pkg_b, LAB, LAB_B_COBBLES.format(f1="0", f2="") + "F1-P2,20.0,18.5,20,60,15,0,5\n")
    report = validate(pkg_b)
    assert found(report) == {("error", "E11", "cobbles_limit_missing", LABX, None, "fractions.upper_mm.cobbles")}
    [issue] = [i for i in report.issues if i.check == "cobbles_limit_missing"]
    assert issue.message == ("protocol LABX-2016 gives custom fraction limits without cobbles, "
                             "and rows with cobbles take their limits from it")
    assert validate(pkg_b, draft=True).ok
    sub(pkg_b, LABX, "gravel = 70.0 }", "gravel = 70.0, cobbles = 200.0 }")
    assert not any(i.check == "cobbles_limit_missing" for i in validate(pkg_b).issues)


def test_cobbles_with_registry_limits(pkg_b):
    """Limits from the registry always have cobbles."""
    write(pkg_b, LAB, LAB_B_COBBLES.format(f1="", f2="0"))
    assert validate(pkg_b).issues == []


def test_cobbles_limit_missing_in_row_protocol(pkg_b):
    """The protocol reported is the one that gives the row its fractions, here a delta protocol on the row."""
    write(pkg_b, "protocols/FR.toml", '[fractions]\nsource = "custom"\n'
                                      'upper_mm = { clay = 0.002, silt = 0.06, sand = 2.0, gravel = 60.0 }\n')
    sub(pkg_b, "samples.csv", "F2-P2,F2,LABY-PIP,", "F2-P2,F2,LABY-PIP+FR,")
    write(pkg_b, LAB, LAB_B_COBBLES.format(f1="", f2="").replace("F2-P2,26.4,19.2,46,46,8,0,",
                                                                  "F2-P2,26.4,19.2,46,46,8,0,0"))
    assert found(validate(pkg_b)) == {("error", "E11", "cobbles_limit_missing", "protocols/FR.toml", None,
                                       "fractions.upper_mm.cobbles")}


# ---------------------------------------------------------------- W08

def test_density_not_below_particle_density(pkg_a):
    sub(pkg_a, LAB, "F1-P1,19.8,38,21,1.86,2.69", "F1-P1,19.8,38,21,2.50,2.45")
    report = validate(pkg_a)
    assert found(report) == {("warning", "W08", "density_not_below_particle_density", LAB, 2, "rho[Mg/m3]")}
    assert report.issues[0].message == "rho (2.50) is not below rho_s (2.45): impossible for a soil"


def test_saturation_above_limit(pkg_a):
    # w = 40 %, rho = 2.00, rho_s = 2.70: e = 2.7 * 1.4 / 2 - 1 = 0.89, Sr = 0.4 * 2.7 / 0.89 = 121.3 %
    sub(pkg_a, LAB, "F1-P1,19.8,38,21,1.86,2.69", "F1-P1,40.0,38,21,2.00,2.70")
    report = validate(pkg_a)
    assert found(report) == {("warning", "W08", "saturation_above_limit", LAB, 2, "w[%]")}
    assert report.issues[0].message == "degree of saturation Sr = 121.3 % > 105 % (from w, rho and rho_s of this row)"


def test_saturation_from_unit_weights(pkg_b):
    sub(pkg_b, LAB, "gamma[kN/m3],", "gamma[kN/m3],gamma_s[kN/m3],")
    sub(pkg_b, LAB, "F1-P1,18.5,35,20,18.4,", "F1-P1,18.5,35,20,18.4,26.5,")
    sub(pkg_b, LAB, "F2-P1,19.1,36,20,18.6,", "F2-P1,45.0,36,20,19.62,26.487,")   # rho 2.0, rho_s 2.7
    sub(pkg_b, LAB, "F2-P2,26.4,55,25,19.2,", "F2-P2,26.4,55,25,19.2,,")
    sub(pkg_b, "protocols/LABX-2016.toml", 'bulk_density  = "unknown"', 'bulk_density  = "unknown"\nparticle_density = "unknown"')
    report = validate(pkg_b)
    assert found(report) == {("warning", "W08", "saturation_above_limit", LAB, 3, "w[%]")}
    assert report.issues[0].params["bulk"] == "gamma"


def test_plausible_saturation_no_warning(pkg_a):
    sub(pkg_a, LAB, "F1-P1,19.8,38,21,1.86,2.69", "F1-P1,29.0,38,21,1.96,2.70")   # Sr ≈ 100 %
    assert validate(pkg_a).issues == []


# ---------------------------------------------------------------- coordinates in degrees

def test_coordinates_look_like_degrees(pkg_a):
    sub(pkg_a, "points.csv", "697412.35,634988.10", "27.58,47.16")
    sub(pkg_a, "points.csv", "697414.80,634986.55", "27.59,47.17")
    report = validate(pkg_a)
    assert found(report) == {("warning", "W03", "coordinates_look_like_degrees", "points.csv", None, "easting[m]")}


def test_one_projected_point_is_enough(pkg_a):
    sub(pkg_a, "points.csv", "697412.35,634988.10", "27.58,47.16")
    assert validate(pkg_a).issues == []


# ---------------------------------------------------------------- sample across a layer boundary

def test_sample_crosses_boundary(pkg_a):
    sub(pkg_a, "samples.csv", "F1-P2,F1,3.00,3.30", "F1-P2,F1,3.60,4.00")
    report = validate(pkg_a)
    assert found(report) == {("warning", "W06", "sample_crosses_boundary", "samples.csv", 3, "depth_base[m]")}
    assert report.issues[0].message == ("sample F1-P2 [3.60, 4.00] crosses a layer boundary of point F1 (3.80); "
                                        "its unit is taken at the reference depth 3.8")


def test_sample_crosses_boundary_decimal_comma(pkg_a):
    """Regression: boundaries were sorted with float() on the cell text, which failed on '3,80'."""
    write(pkg_a, "layers.csv", "point_id;depth_top[m];depth_base[m];description;unit\n"
                               "F1;0,00;0,60;a;U0\nF1;0,60;3,80;b;U1\nF1;3,80;8,00;c;U2\nCPT1;0,00;10,20;d;U2\n")
    write(pkg_a, "samples.csv", "sample_id;point_id;depth_top[m];depth_base[m];kind\n"
                                "F1-P1;F1;1,50;1,80;undisturbed\nF1-P2;F1;0,50;4,10;undisturbed\n"
                                "F1-P3;F1;6,00;6,30;undisturbed\n")
    report = validate(pkg_a)
    assert found(report) == {("warning", "W06", "sample_crosses_boundary", "samples.csv", 3, "depth_base[m]")}
    assert report.issues[0].message == ("sample F1-P2 [0,50, 4,10] crosses a layer boundary of point F1 "
                                        "(0,60, 3,80); its unit is taken at the reference depth 2.3")


def test_sample_crosses_boundary_listed_once(pkg_a):
    """A boundary written differently as base and as next top (3.8 / 3.80) is listed once, in depth order."""
    sub(pkg_a, "layers.csv", "F1,0.60,3.80,", "F1,0.60,3.8,")
    sub(pkg_a, "samples.csv", "F1-P2,F1,3.00,3.30", "F1-P2,F1,0.50,4.00")
    report = validate(pkg_a)
    assert found(report) == {("warning", "W06", "sample_crosses_boundary", "samples.csv", 3, "depth_base[m]")}
    assert "(0.60, 3.8)" in report.issues[0].message


def test_sample_touching_boundary(pkg_a):
    sub(pkg_a, "samples.csv", "F1-P2,F1,3.00,3.30", "F1-P2,F1,3.50,3.80")
    sub(pkg_a, "samples.csv", "F1-P3,F1,6.00,6.30", "F1-P3,F1,3.80,")
    assert validate(pkg_a).issues == []


# ---------------------------------------------------------------- vertical_datum

def test_vertical_datum_required_with_elevation(pkg_a):
    sub(pkg_a, M, 'vertical_datum = "Marea Neagră 1975"\n', "")
    report = validate(pkg_a)
    assert found(report) == {("error", "E01", "vertical_datum_missing", M, None, "project.vertical_datum")}
    assert [i.level for i in validate(pkg_a, draft=True).issues] == ["missing"]


def test_vertical_datum_not_required_without_elevation(pkg_a):
    sub(pkg_a, M, 'vertical_datum = "Marea Neagră 1975"\n', "")
    sub(pkg_a, "points.csv", ",elevation[m]", "")
    sub(pkg_a, "points.csv", ",52.40", "")
    sub(pkg_a, "points.csv", ",52.38", "")
    assert validate(pkg_a).issues == []
