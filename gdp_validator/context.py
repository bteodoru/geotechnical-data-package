"""State shared by the validation phases."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .package import Package
from .report import Collector
from .schema import SCHEMA


@dataclass
class Row:
    line: int
    cells: dict[str, str]
    values: dict[str, Any]
    ok: bool = True


@dataclass
class Table:
    name: str
    path: str
    header: dict[str, str]          # canonical field name -> header cell as written
    rows: list[Row]
    usable: set[str]
    delimiter: str = ","
    decimal: str = "."

    def col(self, name: str) -> str:
        if name in self.header:
            return self.header[name]
        return canonical_header(self.name, name)


def canonical_header(table: str, name: str) -> str:
    for f in SCHEMA["tables"][table]["fields"]:
        if f["name"] == name:
            return f"{name}[{f['unit']}]" if f.get("unit") else name
    return name


@dataclass
class Context:
    pkg: Package
    out: Collector
    accept_newer: bool = False
    manifest: dict | None = None
    campaigns: dict[str, dict | None] = field(default_factory=dict)
    protocols: dict[str, dict | None] = field(default_factory=dict)
    tables: dict[str, Table] = field(default_factory=dict)
    cpt_data: dict[str, Table] = field(default_factory=dict)
    _index: dict = field(default_factory=dict, repr=False)

    def row_by_key(self, table: str, key_field: str, value) -> Row | None:
        """First row of `table` whose parsed `key_field` equals `value`."""
        k = (table, key_field)
        if k not in self._index:
            t = self.tables.get(table)
            idx: dict = {}
            for r in (t.rows if t else []):
                if key_field in r.values:
                    idx.setdefault(r.values[key_field], r)
            self._index[k] = idx
        return self._index[k].get(value)

    def _campaign_or_single(self, value) -> str | None:
        if value is not None:
            return value if value in self.campaigns else None
        return next(iter(self.campaigns)) if len(self.campaigns) == 1 else None

    def point_campaign(self, point_id: str) -> str | None:
        """Effective campaign of a point: points.campaign ?? the only campaign."""
        row = self.row_by_key("points", "point_id", point_id)
        return None if row is None else self._campaign_or_single(row.values.get("campaign"))

    def sample_campaign(self, sample_id: str) -> str | None:
        """Effective campaign of a sample: the campaign of its point."""
        row = self.row_by_key("samples", "sample_id", sample_id)
        point = None if row is None else row.values.get("point_id")
        return None if point is None else self.point_campaign(point)

    def campaign_protocols(self, campaign: str | None) -> list[str]:
        """Default protocols of a campaign, as listed in its file."""
        doc = self.campaigns.get(campaign) if campaign else None
        listed = doc.get("protocols") if isinstance(doc, dict) else None
        return [p for p in listed if isinstance(p, str)] if isinstance(listed, list) else []

    def declared(self, protocol: str) -> set[str]:
        """Test keys a protocol declares ([standards] or [methods]), plus "fractions" if it has [fractions]."""
        doc = self.protocols.get(protocol)
        if not isinstance(doc, dict):
            return set()
        out = {k for section in ("standards", "methods") if isinstance(doc.get(section), dict) for k in doc[section]}
        return out | ({"fractions"} if "fractions" in doc else set())

    def resolve(self, campaign: str | None, row_protocols: list[str], test: str) -> str | None:
        """Protocol that gives `test` (or "fractions") for a row: the row's protocols first, then the campaign's."""
        for protocols in (row_protocols, self.campaign_protocols(campaign)):
            for protocol in protocols:
                if test in self.declared(protocol):
                    return protocol
        return None
