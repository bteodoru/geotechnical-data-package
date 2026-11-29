-- GDP v0.2: multi-project database (SQLite).
-- Generated from gdp-0.2.schema.json by gdp_db.py. Do not edit by hand.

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

CREATE TABLE points (
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  point_id TEXT NOT NULL,
  type TEXT NOT NULL,
  campaign_id TEXT NOT NULL,
  easting REAL NOT NULL, -- [m]
  northing REAL NOT NULL, -- [m]
  elevation REAL, -- [m]
  final_depth REAL NOT NULL, -- [m]
  station REAL, -- [m]
  offset REAL, -- [m]
  alignment TEXT,
  date_start TEXT,
  date_end TEXT,
  method TEXT,
  source_file TEXT,
  remarks TEXT,
  PRIMARY KEY (project_key, point_id),
  FOREIGN KEY (project_key, campaign_id) REFERENCES campaigns(project_key, campaign_id) ON DELETE CASCADE
);

CREATE TABLE units (
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  unit_id TEXT NOT NULL,
  name TEXT NOT NULL,
  description TEXT,
  remarks TEXT,
  PRIMARY KEY (project_key, unit_id)
);

CREATE TABLE layers (
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  point_id TEXT NOT NULL,
  depth_top REAL NOT NULL, -- [m]
  depth_base REAL NOT NULL, -- [m]
  description TEXT NOT NULL,
  soil_symbol TEXT,
  unit_id TEXT,
  source_file TEXT,
  PRIMARY KEY (project_key, point_id, depth_top),
  FOREIGN KEY (project_key, point_id) REFERENCES points(project_key, point_id) ON DELETE CASCADE,
  FOREIGN KEY (project_key, unit_id) REFERENCES units(project_key, unit_id) ON DELETE CASCADE
);

CREATE TABLE water (
  row_id INTEGER PRIMARY KEY,
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  point_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  depth REAL NOT NULL, -- [m]
  datetime TEXT,
  source_file TEXT,
  remarks TEXT,
  FOREIGN KEY (project_key, point_id) REFERENCES points(project_key, point_id) ON DELETE CASCADE
);

CREATE TABLE samples (
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  sample_id TEXT NOT NULL,
  point_id TEXT NOT NULL,
  depth_top REAL NOT NULL, -- [m]
  depth_base REAL, -- [m]
  kind TEXT NOT NULL,
  source_file TEXT,
  remarks TEXT,
  PRIMARY KEY (project_key, sample_id),
  FOREIGN KEY (project_key, point_id) REFERENCES points(project_key, point_id) ON DELETE CASCADE
);

CREATE TABLE lab_index (
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  sample_id TEXT NOT NULL,
  w REAL, -- [%]
  wL REAL, -- [%]
  wP REAL, -- [%]
  non_plastic INTEGER,
  rho REAL, -- [Mg/m3]
  rho_s REAL, -- [Mg/m3]
  clay REAL, -- [%]
  silt REAL, -- [%]
  fines REAL, -- [%]
  sand REAL, -- [%]
  gravel REAL, -- [%]
  cobbles REAL, -- [%]
  source_file TEXT,
  remarks TEXT,
  PRIMARY KEY (project_key, sample_id),
  FOREIGN KEY (project_key, sample_id) REFERENCES samples(project_key, sample_id) ON DELETE CASCADE
);

CREATE TABLE cpt_tests (
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  test_id TEXT NOT NULL,
  point_id TEXT NOT NULL,
  date TEXT NOT NULL,
  cone_area REAL NOT NULL, -- [cm2]
  area_ratio REAL,
  filter_position TEXT,
  predrill_depth REAL, -- [m]
  equipment TEXT,
  source_file TEXT,
  remarks TEXT,
  PRIMARY KEY (project_key, test_id),
  FOREIGN KEY (project_key, point_id) REFERENCES points(project_key, point_id) ON DELETE CASCADE
);

CREATE TABLE cpt_data (
  project_key INTEGER NOT NULL REFERENCES projects(project_key) ON DELETE CASCADE,
  test_id TEXT NOT NULL,
  depth REAL NOT NULL, -- [m]
  qc REAL NOT NULL, -- [MPa]
  fs REAL NOT NULL, -- [kPa]
  u REAL, -- [kPa]
  inclination REAL, -- [deg]
  PRIMARY KEY (project_key, test_id, depth),
  FOREIGN KEY (project_key, test_id) REFERENCES cpt_tests(project_key, test_id) ON DELETE CASCADE
);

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

CREATE INDEX ix_layers_interval ON layers(project_key, point_id, depth_top, depth_base);
CREATE INDEX ix_samples_point ON samples(project_key, point_id);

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
