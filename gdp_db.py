"""GDP v0.2 -> SQLite: generates the multi-project database schema from gdp-0.2.schema.json
and imports .gdp packages (zip or folder).

    python gdp_db.py ddl                                > gdp-0.2.db.sql
    python gdp_db.py load [--accept-newer] [--replace] db.sqlite a.gdp b.gdp ...

Every package is validated (gdp_validator) before import; a package with errors is refused.

The database holds many projects. The key of each entity is (project_key, local id).
Importing a package replaces all earlier data with the same project.uuid. If that uuid is
stored with a different project.id, the import is refused unless --replace is given.

Normalisations on import:
  - gamma, gamma_s -> rho, rho_s per row (g from the schema);
  - the effective campaign of points is written explicitly (NOT NULL);
  - protocol lists (campaigns.protocols, samples.protocol, cpt_tests.protocol) become link tables;
  - fraction limits are resolved from the registry or from upper_mm (custom).
Views resolve the effective standard, method and fraction limits per sample and per CPT test.
"""
from __future__ import annotations

import json
import re
import sqlite3
import sys
import tomllib
from pathlib import Path

from gdp_validator import csvfile
from gdp_validator import validate
from gdp_validator.package import Package, ignored

SCHEMA_PATH = Path(__file__).with_name("gdp-0.2.schema.json")
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
G = SCHEMA["constants"]["g"]["value"]

SQL_TYPE = {"id": "TEXT", "text": "TEXT", "code": "TEXT", "date": "TEXT",
            "datetime": "TEXT", "file_ref": "TEXT", "number": "REAL", "integer": "INTEGER", "bool": "INTEGER"}

# Differences between the package and the database (normalisation), applied over the package schema.
DB_DROP = {"lab_index": {"gamma", "gamma_s"},          # converted to rho, rho_s
           "samples": {"protocol"},                   # -> sample_protocols
           "cpt_tests": {"protocol"}}                 # -> cpt_test_protocols
DB_NOT_NULL = {"points": {"campaign"}}                # effective campaign
TABLE_ORDER = ["points", "units", "layers", "water", "samples", "lab_index", "cpt_tests", "cpt_data"]

FIXED_DDL = """\
PRAGMA foreign_keys = ON;

CREATE TABLE projects (
  project_key     INTEGER PRIMARY KEY,
  uuid            TEXT NOT NULL UNIQUE,
  id              TEXT NOT NULL,
  name            TEXT NOT NULL,
  location        TEXT,
  client          TEXT,
  crs             TEXT NOT NULL,
  vertical_datum  TEXT,
  producer_org    TEXT,
  producer_author TEXT,
  package_date    TEXT,
  software        TEXT,
  format_version  TEXT NOT NULL,
  imported_at     TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE campaigns (
  project_key   INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  campaign_id   TEXT NOT NULL,
  description   TEXT,
  organisation  TEXT,
  year          INTEGER,
  PRIMARY KEY (project_key, campaign_id)
);

CREATE TABLE protocols (
  project_key   INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  protocol_id   TEXT NOT NULL,
  description   TEXT,
  organisation  TEXT,
  fractions_source TEXT,
  clay_upper_mm    REAL,   -- resolved limits (registry or custom)
  silt_upper_mm    REAL,
  sand_upper_mm    REAL,
  gravel_upper_mm  REAL,
  cobbles_upper_mm REAL,
  PRIMARY KEY (project_key, protocol_id)
);

-- One row per test a protocol declares; standard and method come from the same protocol.
CREATE TABLE protocol_procedures (
  project_key  INTEGER NOT NULL,
  protocol_id  TEXT NOT NULL,
  test         TEXT NOT NULL,
  standard     TEXT,
  method       TEXT,
  PRIMARY KEY (project_key, protocol_id, test),
  FOREIGN KEY (project_key, protocol_id) REFERENCES protocols(project_key, protocol_id) ON DELETE CASCADE
);

CREATE TABLE campaign_protocols (
  project_key  INTEGER NOT NULL,
  campaign_id  TEXT NOT NULL,
  protocol_id  TEXT NOT NULL,
  position     INTEGER NOT NULL,   -- order in the campaign file
  PRIMARY KEY (project_key, campaign_id, protocol_id),
  FOREIGN KEY (project_key, campaign_id) REFERENCES campaigns(project_key, campaign_id) ON DELETE CASCADE,
  FOREIGN KEY (project_key, protocol_id) REFERENCES protocols(project_key, protocol_id) ON DELETE CASCADE
);
"""

LINK_DDL = """\
CREATE TABLE sample_protocols (
  project_key  INTEGER NOT NULL,
  sample_id    TEXT NOT NULL,
  protocol_id  TEXT NOT NULL,
  position     INTEGER NOT NULL,   -- order in samples.protocol
  PRIMARY KEY (project_key, sample_id, protocol_id),
  FOREIGN KEY (project_key, sample_id) REFERENCES samples(project_key, sample_id) ON DELETE CASCADE,
  FOREIGN KEY (project_key, protocol_id) REFERENCES protocols(project_key, protocol_id) ON DELETE CASCADE
);

CREATE TABLE cpt_test_protocols (
  project_key  INTEGER NOT NULL,
  test_id      TEXT NOT NULL,
  protocol_id  TEXT NOT NULL,
  position     INTEGER NOT NULL,   -- order in cpt_tests.protocol
  PRIMARY KEY (project_key, test_id, protocol_id),
  FOREIGN KEY (project_key, test_id) REFERENCES cpt_tests(project_key, test_id) ON DELETE CASCADE,
  FOREIGN KEY (project_key, protocol_id) REFERENCES protocols(project_key, protocol_id) ON DELETE CASCADE
);
"""

VIEWS_DDL = """\
-- Sample + point + campaign of the point + unit derived from depth (interval join).
CREATE VIEW v_sample_context AS
SELECT s.project_key, pr.id AS project_id, s.sample_id, s.point_id, p.campaign_id,
       s.depth_top, s.depth_base,
       CASE WHEN s.depth_base IS NULL THEN s.depth_top
            ELSE (s.depth_top + s.depth_base) / 2.0 END AS depth_ref,
       p.elevation - CASE WHEN s.depth_base IS NULL THEN s.depth_top
            ELSE (s.depth_top + s.depth_base) / 2.0 END AS elevation_ref,
       l.unit_id
FROM samples s
JOIN projects pr ON pr.project_key = s.project_key
JOIN points p    ON p.project_key = s.project_key AND p.point_id = s.point_id
LEFT JOIN layers l
       ON l.project_key = s.project_key AND l.point_id = s.point_id
      AND l.depth_top <= (CASE WHEN s.depth_base IS NULL THEN s.depth_top
                               ELSE (s.depth_top + s.depth_base) / 2.0 END)
      AND ((CASE WHEN s.depth_base IS NULL THEN s.depth_top
                 ELSE (s.depth_top + s.depth_base) / 2.0 END) < l.depth_base
           OR l.depth_base = p.final_depth);  -- the last layer includes its base

-- Protocols that apply to a sample: its own (priority 0), then those of its point's campaign (priority 1).
CREATE VIEW v_sample_protocol_candidates AS
SELECT sp.project_key, sp.sample_id, sp.protocol_id, 0 AS priority
FROM sample_protocols sp
UNION ALL
SELECT s.project_key, s.sample_id, cp.protocol_id, 1 AS priority
FROM samples s
JOIN points p ON p.project_key = s.project_key AND p.point_id = s.point_id
JOIN campaign_protocols cp ON cp.project_key = p.project_key AND cp.campaign_id = p.campaign_id;

-- Effective standard and method of each test, per sample: from the first protocol (by priority) that
-- declares the test. The validator ensures that one priority level never declares a test twice.
CREATE VIEW v_sample_procedures AS
WITH c AS (
  SELECT k.project_key, k.sample_id, k.priority, q.protocol_id, q.test, q.standard, q.method
  FROM v_sample_protocol_candidates k
  JOIN protocol_procedures q ON q.project_key = k.project_key AND q.protocol_id = k.protocol_id)
SELECT project_key, sample_id, test, standard, method, protocol_id
FROM c
WHERE priority = (SELECT min(d.priority) FROM c d
                  WHERE d.project_key = c.project_key AND d.sample_id = c.sample_id AND d.test = c.test);

-- Effective grain-size fraction limits per sample, resolved like a test, independently of grain_size.
CREATE VIEW v_sample_fractions AS
WITH c AS (
  SELECT k.project_key, k.sample_id, k.priority, pt.protocol_id, pt.fractions_source,
         pt.clay_upper_mm, pt.silt_upper_mm, pt.sand_upper_mm, pt.gravel_upper_mm, pt.cobbles_upper_mm
  FROM v_sample_protocol_candidates k
  JOIN protocols pt ON pt.project_key = k.project_key AND pt.protocol_id = k.protocol_id
  WHERE pt.fractions_source IS NOT NULL)
SELECT project_key, sample_id, protocol_id, fractions_source,
       clay_upper_mm, silt_upper_mm, sand_upper_mm, gravel_upper_mm, cobbles_upper_mm
FROM c
WHERE priority = (SELECT min(d.priority) FROM c d
                  WHERE d.project_key = c.project_key AND d.sample_id = c.sample_id);

-- Protocols that apply to a CPT test: its own (priority 0), then those of its point's campaign (priority 1).
CREATE VIEW v_cpt_test_protocol_candidates AS
SELECT tp.project_key, tp.test_id, tp.protocol_id, 0 AS priority
FROM cpt_test_protocols tp
UNION ALL
SELECT t.project_key, t.test_id, cp.protocol_id, 1 AS priority
FROM cpt_tests t
JOIN points p ON p.project_key = t.project_key AND p.point_id = t.point_id
JOIN campaign_protocols cp ON cp.project_key = p.project_key AND cp.campaign_id = p.campaign_id;

-- Effective standard and method per CPT test.
CREATE VIEW v_cpt_test_procedures AS
WITH c AS (
  SELECT k.project_key, k.test_id, k.priority, q.protocol_id, q.test, q.standard, q.method
  FROM v_cpt_test_protocol_candidates k
  JOIN protocol_procedures q ON q.project_key = k.project_key AND q.protocol_id = k.protocol_id)
SELECT project_key, test_id, test, standard, method, protocol_id
FROM c
WHERE priority = (SELECT min(d.priority) FROM c d
                  WHERE d.project_key = c.project_key AND d.test_id = c.test_id AND d.test = c.test);

-- Laboratory results with their full context: unit, campaign, grain-size limits, liquid limit method.
CREATE VIEW v_lab AS
SELECT c.project_id, c.sample_id, c.point_id, c.depth_ref, c.unit_id, c.campaign_id,
       li.w, li.wL, li.wP, li.non_plastic, li.rho, li.rho_s,
       li.clay, li.silt, li.fines, li.sand, li.gravel, li.cobbles,
       f.fractions_source, f.clay_upper_mm, f.silt_upper_mm, f.sand_upper_mm, f.gravel_upper_mm,
       f.cobbles_upper_mm,
       (SELECT q.method FROM v_sample_procedures q
         WHERE q.project_key = c.project_key AND q.sample_id = c.sample_id
           AND q.test = 'atterberg') AS wL_method
FROM v_sample_context c
JOIN lab_index li ON li.project_key = c.project_key AND li.sample_id = c.sample_id
LEFT JOIN v_sample_fractions f ON f.project_key = c.project_key AND f.sample_id = c.sample_id;

-- Each CPT depth with the unit of the layer of the test's point.
CREATE VIEW v_cpt AS
SELECT d.project_key, t.point_id, d.test_id, d.depth, d.qc, d.fs, d.u, l.unit_id
FROM cpt_data d
JOIN cpt_tests t ON t.project_key = d.project_key AND t.test_id = d.test_id
JOIN points p    ON p.project_key = d.project_key AND p.point_id = t.point_id
LEFT JOIN layers l ON l.project_key = d.project_key AND l.point_id = t.point_id
                  AND l.depth_top <= d.depth
                  AND (d.depth < l.depth_base OR l.depth_base = p.final_depth);  -- the last layer includes its base
"""


def _fields(table: str) -> list[dict]:
    return [f for f in SCHEMA["tables"][table]["fields"] if f["name"] not in DB_DROP.get(table, set())]


def _col_name(table: str, field: str) -> str:
    # in the database, references take the name of the target key
    if field == "campaign":
        return "campaign_id"
    if table == "layers" and field == "unit":
        return "unit_id"
    return field


def table_ddl(table: str) -> str:
    spec = SCHEMA["tables"][table]
    cols = ["  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE"]
    if table == "cpt_data":
        cols.append("  test_id TEXT NOT NULL")
    for f in _fields(table):
        unit = f" -- [{f['unit']}]" if "unit" in f else ""
        nn = " NOT NULL" if f.get("required") or f["name"] in DB_NOT_NULL.get(table, set()) else ""
        cols.append(f"  {_col_name(table, f['name'])} {SQL_TYPE[f['type']]}{nn},{unit}")
    pk = spec.get("primary_key")
    if table == "cpt_data":
        pk = ["test_id"] + pk
    constraints = []
    if pk:
        constraints.append(f"  PRIMARY KEY (project_key, {', '.join(pk)})")
    else:
        cols.insert(0, "  row_id INTEGER PRIMARY KEY")
    for fk in spec.get("foreign_keys", []):
        src = ", ".join(_col_name(table, c) for c in fk["fields"])
        ref = fk["reference"]
        constraints.append(f"  FOREIGN KEY (project_key, {src}) REFERENCES {ref['table']}"
                           f"(project_key, {', '.join(ref['fields'])}) ON DELETE CASCADE")
    for f in _fields(table):
        if f.get("references") == "campaign":
            constraints.append("  FOREIGN KEY (project_key, campaign_id) REFERENCES campaigns"
                               "(project_key, campaign_id) ON DELETE CASCADE")
    if table == "cpt_data":
        constraints.append("  FOREIGN KEY (project_key, test_id) REFERENCES cpt_tests"
                           "(project_key, test_id) ON DELETE CASCADE")
    body = cols + constraints
    # a comma after every line except the last (unit comments stay at the end)
    lines = []
    for i, line in enumerate(body):
        last = i == len(body) - 1
        if " -- [" in line:
            code, comment = line.split(" -- ", 1)
            code = code.rstrip(",") + ("" if last else ",")
            lines.append(f"{code} -- {comment}")
        else:
            lines.append(line.rstrip(",") + ("" if last else ","))
    return f"CREATE TABLE {table} (\n" + "\n".join(lines) + "\n);\n"


def ddl() -> str:
    header = (f"-- GDP v{SCHEMA['version']}: multi-project database (SQLite).\n"
              f"-- Generated from {SCHEMA_PATH.name} by gdp_db.py. Do not edit by hand.\n\n")
    tables = "\n".join(table_ddl(t) for t in TABLE_ORDER)
    index = ("CREATE INDEX ix_layers_interval ON layers(project_key, point_id, depth_top, depth_base);\n"
             "CREATE INDEX ix_samples_point ON samples(project_key, point_id);\n")
    return header + FIXED_DDL + "\n" + tables + "\n" + LINK_DDL + "\n" + index + "\n" + VIEWS_DDL


# ---------------------------------------------------------------- import

HEADER_RE = re.compile(r"^(?P<name>[A-Za-z_][A-Za-z0-9_]*)(\[(?P<unit>[^\]]+)\])?$")


def read_table(pkg: Package, path: str, table: str) -> list[dict]:
    text = pkg.read_text(path)
    if text is None:
        return []
    dialect, records = csvfile.records(text)
    header = records[0][1]
    spec = {f["name"]: f for f in SCHEMA["tables"][table]["fields"]}
    names = []
    for h in header:
        m = HEADER_RE.match(h.strip())
        names.append(m["name"] if m else h.strip())   # the header was validated
    rows = []
    for _, raw in records[1:]:
        if not any(v.strip() for v in raw):
            continue
        row = {}
        for name, value in zip(names, raw):
            value = value.strip()
            f = spec.get(name)
            if f is None:            # x_ or unknown: not stored
                continue
            if value == "":
                row[name] = None
            elif f["type"] == "number":
                row[name] = csvfile.parse_number(value, dialect["decimal"])
            elif f["type"] == "integer":
                row[name] = int(value)
            elif f["type"] == "bool":
                row[name] = 1 if value == "true" else 0
            else:
                row[name] = value
        rows.append(row)
    return rows


def split_list(value: str | None) -> list[str]:
    """An id_list cell ("A + B") -> ["A", "B"]; the package was validated."""
    if not value:
        return []
    return [item.strip() for item in value.split(SCHEMA["types"]["id_list"]["separator"])]


def _documents(pkg: Package, folder: str) -> list[str]:
    """<folder>/<id>.toml files, skipping those the validator ignores (dotfiles, AppleDouble ._*, __MACOSX/)."""
    return sorted(n for n in pkg.names() if re.fullmatch(rf"{folder}/[^/]+\.toml", n) and not ignored(n))


class ImportRefused(ValueError):
    """The package is valid but would replace another project's data."""


def load(db: sqlite3.Connection, pkg_path: Path, accept_newer: bool = False, replace: bool = False) -> str:
    report = validate(pkg_path, accept_newer=accept_newer)
    if not report.ok:
        raise ValueError(f"{pkg_path}: invalid package\n{report.to_text()}")
    pkg = Package(pkg_path)
    manifest = tomllib.loads(pkg.read_text("manifest.toml"))
    proj, prod = manifest["project"], manifest.get("producer", {})
    uuid = proj["uuid"]

    cur = db.cursor()
    stored = cur.execute("SELECT id FROM projects WHERE uuid = ?", (uuid,)).fetchone()
    if stored and stored[0] != proj["id"] and not replace:
        raise ImportRefused(f"{pkg_path}: project.uuid {uuid} is stored as project {stored[0]}, the package "
                            f"names project {proj['id']}; a copied manifest? Use --replace to import anyway")
    cur.execute("DELETE FROM projects WHERE uuid = ?", (uuid,))   # complete snapshot: replace
    cur.execute("""INSERT INTO projects (uuid, id, name, location, client, crs, vertical_datum,
                   producer_org, producer_author, package_date, software, format_version)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
                (uuid, proj["id"], proj["name"], proj.get("location"), proj.get("client"), proj["crs"],
                 proj.get("vertical_datum"), prod.get("organisation"), prod.get("author"),
                 str(prod.get("date")) if prod.get("date") else None, prod.get("software"),
                 manifest["version"]))
    pk = cur.lastrowid

    # protocols and campaigns
    registry = SCHEMA["vocabularies"]["fractions_registry"]
    for name in _documents(pkg, "protocols"):
        pid = Path(name).stem
        doc = tomllib.loads(pkg.read_text(name))
        fr = doc.get("fractions", {})
        src = fr.get("source")
        if src == "custom":
            limits = fr["upper_mm"]
        else:                                  # a registry standard, possibly with its year
            limits = registry.get(src.split(":", 1)[0].strip(), {}) if src else {}
        cur.execute("INSERT INTO protocols VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (pk, pid, doc.get("description"), doc.get("organisation"), src, limits.get("clay"),
                     limits.get("silt"), limits.get("sand"), limits.get("gravel"), limits.get("cobbles")))
        standards, methods = doc.get("standards", {}), doc.get("methods", {})
        for test in sorted(set(standards) | set(methods)):
            cur.execute("INSERT INTO protocol_procedures VALUES (?,?,?,?,?)",
                        (pk, pid, test, standards.get(test), methods.get(test)))
    campaign_ids = []
    for name in _documents(pkg, "campaigns"):
        cid = Path(name).stem
        campaign_ids.append(cid)
        doc = tomllib.loads(pkg.read_text(name))
        cur.execute("INSERT INTO campaigns VALUES (?,?,?,?,?)",
                    (pk, cid, doc.get("description"), doc.get("organisation"), doc.get("year")))
        for position, pid in enumerate(doc.get("protocols", []), 1):
            cur.execute("INSERT INTO campaign_protocols VALUES (?,?,?,?)", (pk, cid, pid, position))
    single = campaign_ids[0] if len(campaign_ids) == 1 else None

    def insert(table: str, rows: list[dict], extra: dict | None = None):
        cols = [_col_name(table, f["name"]) for f in _fields(table)]
        names = [f["name"] for f in _fields(table)]
        if extra:
            cols = list(extra) + cols
        sql = f"INSERT INTO {table} (project_key, {', '.join(cols)}) VALUES ({', '.join('?' * (len(cols) + 1))})"
        for r in rows:
            vals = ([extra[k] for k in extra] if extra else []) + [r.get(n) for n in names]
            cur.execute(sql, [pk] + vals)

    def link_protocols(table: str, rows: list[dict], key: str):
        for r in rows:
            for position, pid in enumerate(split_list(r.get("protocol")), 1):
                cur.execute(f"INSERT INTO {table} VALUES (?,?,?,?)", (pk, r[key], pid, position))

    points = read_table(pkg, "points.csv", "points")
    for p in points:
        p["campaign"] = p.get("campaign") or single

    insert("points", points)
    insert("units", read_table(pkg, "units.csv", "units"))
    insert("layers", read_table(pkg, "layers.csv", "layers"))
    insert("water", read_table(pkg, "water.csv", "water"))

    samples = read_table(pkg, "samples.csv", "samples")
    insert("samples", samples)
    link_protocols("sample_protocols", samples, "sample_id")

    lab = read_table(pkg, "lab/index.csv", "lab_index")
    for r in lab:                      # per row: a file may hold both column groups (E12 is per row)
        if r.get("gamma") is not None:
            r["rho"] = r["gamma"] / G
        if r.get("gamma_s") is not None:
            r["rho_s"] = r["gamma_s"] / G
    insert("lab_index", lab)

    tests = read_table(pkg, "cpt/tests.csv", "cpt_tests")
    insert("cpt_tests", tests)
    link_protocols("cpt_test_protocols", tests, "test_id")
    for t in tests:
        data = read_table(pkg, f"cpt/data/{t['test_id']}.csv", "cpt_data")
        insert("cpt_data", data, extra={"test_id": t["test_id"]})

    db.commit()
    return f"{proj['id']} ({uuid}): {len(points)} points, {len(samples)} samples, {len(tests)} CPT tests"


def main(argv: list[str]) -> None:
    if argv[:1] == ["ddl"]:
        sys.stdout.write(ddl())
    elif argv[:1] == ["load"]:
        args = argv[1:]
        accept_newer = "--accept-newer" in args
        replace = "--replace" in args
        args = [a for a in args if a not in ("--accept-newer", "--replace")]
        if len(args) < 2:
            print(__doc__)
            return
        db_path = Path(args[0])
        new = not db_path.exists()
        db = sqlite3.connect(db_path)
        db.execute("PRAGMA foreign_keys = ON")
        if new:
            db.executescript(ddl())
        for p in args[1:]:
            try:
                print("loaded:", load(db, Path(p), accept_newer=accept_newer, replace=replace))
            except ValueError as exc:
                sys.exit(str(exc))
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
