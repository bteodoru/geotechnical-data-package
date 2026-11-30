# Changelog

## Unreleased

- Spec §10–§11 (English and Romanian): the mapping to AGS 4 was checked field by field against the AGS 4.2 dictionary, by converting `proiect_A` into a file the AGS checker accepts. Water levels map to WSTG and WSTD (WSTK is an AGS 3 group); the CPT groups are CPTG and CPTT in AGS 4.2 (SCPG and SCPT in 4.0–4.1.1). The table now names the AGS heading of each field and the values that have no place in AGS (protocol identity, campaign year, diacritics under AGS Rule 1).

## 0.2.0

Format version 0.2. It is not compatible with 0.1: a 0.1 package must be updated (`version = "0.2"`) before the 0.2 tools accept it. Before 1.0, each minor version may contain incompatible changes.

Files renamed for version 0.2: `gdp-0.2.schema.json`, `gdp-0.2.db.sql`, `spec/gdp-0.2-spec.md`, `spec/gdp-0.2-spec.ro.md`, `locales/gdp-0.2.ro.json`.

Protocols replace the procedural part of campaigns (spec §4):

- New files `protocols/<id>.toml` with `description`, `organisation`, `[standards]`, `[methods]` and `[fractions]`. A protocol describes how a laboratory or a field contractor works, is reused unchanged across projects, declares only the tests it covers and never refers to another protocol.
- `campaigns/<id>.toml` keeps only `description`, `organisation`, `year` and `protocols` (the campaign's default protocols); `[standards]`, `[methods]` and `[fractions]` in a campaign file are now an E01 error.
- `samples.campaign` is removed: a sample belongs to the campaign of its point. New optional column `protocol` in `samples.csv` and `cpt/tests.csv` (type `id_list`: identifiers separated by `+`, spaces around `+` ignored).
- Resolution: for each test with data in a row, standard and method come from the row's protocol that declares the test, otherwise from the campaign's; always both from the same protocol. `[fractions]` is resolved the same way, independently of `grain_size`. `lab_index` rows take the protocols of their sample, CPT data those of their test.
- New checks: E04 `empty_list_item`, `duplicate_list_item`; E06 `protocol_unresolved`; E11 `protocol_conflict` (two protocols of one list declare the same test), `protocol_standard_missing` (a protocol declares a test through `[methods]` only); W02 `unused_protocol`. E11 `standard_missing` and `fractions_missing` now point to the campaign's `protocols` list. Protocol files follow the identifier rules of campaign files (E04, E05).
- Database: tables `protocols`, `protocol_procedures`, `campaign_protocols`, `sample_protocols`, `cpt_test_protocols` replace `campaign_procedures` and the fraction limits of `campaigns`; views `v_sample_procedures`, `v_sample_fractions`, `v_cpt_test_procedures` resolve standard, method and fraction limits per sample and per CPT test; `v_lab` takes them per sample. A fractions source with a year (`SR EN ISO 14688-1:2018`) now resolves its limits.
- Examples: `proiect_A` uses protocols `LABY` and `CPT-X`; `proiect_B` uses `LABX-2016` (old laboratory), `LABY` (the same file as in `proiect_A`) and the delta protocol `LABY-PIP` on one sample.

Laboratory data and plausibility:

- `lab_index.non_plastic` (bool): `true` means a non-plastic soil; `wL` and `wP` must then be empty (E10 `non_plastic_with_limits`). A `true` value is an `atterberg` result, so its standard is required (E11).
- E12 applies per row: a row has values either in `rho`/`rho_s` or in `gamma`/`gamma_s`, never in both; a file may hold both column groups. The importer converts `gamma`/`gamma_s` per row.
- `lab_index.fines[%]`: the fraction finer than the `silt` limit, when sedimentation was not done; a row has either `fines` or `clay`/`silt` (E12).
- `lab_index.cobbles[%]`: between the `gravel` and `cobbles` limits. `cobbles` added to the fractions registry (SR EN ISO 14688-1: 200 mm) and as an optional key of `upper_mm`. Custom limits must increase from `clay` to `cobbles` (E11 `upper_mm_not_increasing`), and give `cobbles` when a row with `cobbles` uses them (E11 `cobbles_limit_missing`). W04 sums clay + silt (or fines) + sand + gravel + cobbles.
- New warning W08 (physical impossibilities from several columns of one row): `density_not_below_particle_density` (ρ ≥ ρs) and `saturation_above_limit` (Sr > 105 %, from w, ρ or γ/g, ρs or γs/g). Validation now has 20 rules.
- W03 `coordinates_look_like_degrees`: every point has |easting| ≤ 180 and |northing| ≤ 90.
- W06 `sample_crosses_boundary`: a sample interval crosses a layer boundary of its point; the unit is still derived from the reference depth.
- E01 `vertical_datum_missing`: `project.vertical_datum` is required when a point has an elevation (planned for 0.1.1, now in 0.2).
- Database: `lab_index` gains `non_plastic`, `fines`, `cobbles`; `protocols` and `v_sample_fractions` gain `cobbles_upper_mm`; `v_lab` shows the new columns and all fraction limits.
- Spec §13: decisions 30–37 for version 0.2; decisions 5 and 10 revised.

Validation and tools:

- Unknown profiles: an unknown key in `[profiles]` is a warning (W02 `unknown_profile`), no longer a manifest schema error, so a package with a newer profile stays readable (spec §2).
- Identifiers: unique without regard to letter case (`F1` and `f1` cannot coexist in one table; E05 `duplicate_key_case`); no `.` at the start or the end (E04 `bad_id`). Identifiers that name files (`test_id`, campaign identifiers) cannot be Windows reserved names (`CON`, `PRN`, `AUX`, `NUL`, `COM1`–`COM9`, `LPT1`–`LPT9`; E04 `reserved_name`); campaign files must not differ only in letter case (E05 `duplicate_file_case`); campaign file names must be valid identifiers.
- `source_file` (`file_ref`): relative path, `/` as the only separator, no `..` segment, no absolute path (E04 `bad_file_ref`); a relative path written with `\` gets its own message (E06 `source_backslash`).
- Depths in CPT data files and `cpt_tests.predrill_depth` must be ≥ 0 (E04 `out_of_bounds`). A negative water depth is accepted: a level above ground level (artesian). E07 text updated.
- Importer: a package whose `project.uuid` is already stored with a different `project.id` is refused unless `--replace` is given. Comments and printed output of `gdp_db.py` are in English.

Specification clarifications (English and Romanian):

- CPTu means: the data file has a `u` column. `cone_area` is usually 10 or 15 cm², not restricted. CPT `depth` and `final_depth` are measured along the penetration; `inclination` is from the vertical.
- `project.crs` is a projected CRS with metres as unit.
- Tables are prepared in a spreadsheet and exported; existing CSV files are corrected in a text editor (§1).
- `producer.date` is informative; it does not identify the version of a package (§4.1).
- §5.2: the soil symbol examples use SR EN ISO 14688-2 symbols only.
- §12: the procedure views list every test of the protocols that apply, tests of the other kind included; queries select the test. §13 open item 9: an attribute for the kind of each test, with the next field-test profile.

Specification text aligned with the schema (English and Romanian):

- Keys: layers are identified by point and top depth; E05 lists the primary keys of each table.
- Unknown files: readers ignore them, the validator reports them (W02).
- E04 includes the bounds check (`out_of_bounds`): `final_depth` and `depth_top` ≥ 0, `area_ratio` in [0, 1].
- Types: `file_ref` added to the list in §3.
- Geotechnical units are part of the core (`units.csv`); `units` is linked from `layers.unit`, not through `point_id`.
- §13: design decisions 26–29 (package root in a zip, unknown columns not read, misplaced manifest, identifiers up to 64 characters).

## 0.1.0 (draft)

First public version of GDP, for review and feedback. The format may still change.

- Specification v0.1 in English, with a Romanian translation: package structure, manifest and campaign files, core tables (points, units, layers, water, samples), profiles `lab_index` and `cpt`, 19 validation rules.
- Machine-readable schema `gdp-0.1.schema.json`, normative over the text: tables, fields, units (UCUM), vocabularies, registries, validation rules and message templates.
- Two CSV dialects (`,` with decimal point, `;` with decimal comma), detected per file; ISO dates; UTF-8.
- Reference validator (library and command line) with draft mode, text and JSON output, Romanian messages.
- SQLite importer for many projects in one database, with generated DDL.
- Two example packages and a pytest suite.
- Scope: soils only.
