"""Keys and references: E05, E06."""
from __future__ import annotations

from . import ids
from .context import Context, Row
from .schema import SCHEMA


def run(ctx: Context) -> None:
    for name, t in ctx.tables.items():
        spec = SCHEMA["tables"][name]
        _primary_key(ctx, t, spec)
        _foreign_keys(ctx, t, spec)
        _campaigns(ctx, t)
        _protocols(ctx, t)
        _attachments(ctx, t)


def _primary_key(ctx, t, spec) -> None:
    key = spec.get("primary_key")
    if not key or spec.get("strictly_increasing") in key:
        return
    id_fields = {f["name"] for f in spec["fields"] if f["type"] == "id"}
    seen: dict[tuple, Row] = {}
    for row in t.rows:
        if not all(f in row.values for f in key):
            continue
        k = tuple(ids.fold(row.values[f]) if f in id_fields else row.values[f] for f in key)
        first = seen.get(k)
        if first is None:
            seen[k] = row
            continue
        written = "/".join(row.cells[f] for f in key)
        if all(row.values[f] == first.values[f] for f in key):
            ctx.out.add("E05", "duplicate_key", t.path, row.line, t.col(key[0]), key=written, first_row=first.line)
        else:
            ctx.out.add("E05", "duplicate_key_case", t.path, row.line, t.col(key[0]), key=written,
                        other="/".join(first.cells[f] for f in key), first_row=first.line)


def _foreign_keys(ctx, t, spec) -> None:
    for fk in spec.get("foreign_keys", []):
        [field] = fk["fields"]
        target = fk["reference"]["table"]
        [target_field] = fk["reference"]["fields"]
        target_spec = SCHEMA["tables"][target]
        target_table = ctx.tables.get(target)
        if target_table is None:
            if target_spec["path"] in ctx.pkg.names() or target_spec.get("required"):
                continue                      # unreadable (E03) or required and absent (E02)
            keys, broken = set(), set()
        elif target_field not in target_table.usable or (target_spec.get("required") and not target_table.rows):
            continue                          # key column unusable (E03) or no rows (E02)
        else:
            keys = {r.values[target_field] for r in target_table.rows if target_field in r.values}
            broken = {r.cells.get(target_field) for r in target_table.rows if not r.ok}
        for row in t.rows:
            value = row.values.get(field)
            if value is not None and value not in keys and row.cells[field] not in broken:
                ctx.out.add("E06", "unresolved", t.path, row.line, t.col(field),
                            column=field, value=row.cells[field], table=target)


def _attachments(ctx, t) -> None:
    fields = [f["name"] for f in SCHEMA["tables"][t.name]["fields"] if f.get("references") == "attachment"]
    if not fields:
        return
    names = set(ctx.pkg.names())
    for field in fields:
        for row in t.rows:
            value = row.values.get(field)
            if value is None:
                continue
            path = value.split("#", 1)[0]
            if f"attachments/{path}" not in names:
                ctx.out.add("E06", "source_unresolved", t.path, row.line, t.col(field), value=path)


def _campaigns(ctx, t) -> None:
    fields = [f["name"] for f in SCHEMA["tables"][t.name]["fields"] if f.get("references") == "campaign"]
    for field in fields:
        for row in t.rows:
            value = row.values.get(field)
            if value is not None and value not in ctx.campaigns:
                ctx.out.add("E06", "campaign_unresolved", t.path, row.line, t.col(field), value=value)
    if t.name == "points" and len(ctx.campaigns) >= 2:
        for row in t.rows:
            if "point_id" in row.values and not row.cells.get("campaign"):
                ctx.out.add("E06", "campaign_required", t.path, row.line, t.col("campaign"), allowed=list(ctx.campaigns),
                            point_id=row.values["point_id"], count=len(ctx.campaigns))


def _protocols(ctx, t) -> None:
    fields = [f["name"] for f in SCHEMA["tables"][t.name]["fields"] if f.get("references") == "protocol"]
    for field in fields:
        for row in t.rows:
            for value in row.values.get(field, []):
                if value not in ctx.protocols:
                    ctx.out.add("E06", "protocol_unresolved", t.path, row.line, t.col(field), value=value)
