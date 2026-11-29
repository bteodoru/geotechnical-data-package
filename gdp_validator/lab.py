"""lab_index rows: E10 wL_below_wP and non_plastic_with_limits, W04, W08."""
from __future__ import annotations

from .context import Context
from .schema import SCHEMA

FRACTIONS = ("clay", "silt", "fines", "sand", "gravel", "cobbles")
G = SCHEMA["constants"]["g"]["value"]
RHO_W = SCHEMA["constants"]["rho_w"]["value"]
SR_MAX = next(r for r in SCHEMA["rules"] if r["code"] == "W08")["limits"]["Sr_max"]


def run(ctx: Context) -> None:
    t = ctx.tables.get("lab_index")
    if t is None:
        return
    for row in t.rows:
        v = row.values
        if "wL" in v and "wP" in v and v["wL"] < v["wP"]:
            ctx.out.add("E10", "wL_below_wP", t.path, row.line, t.col("wL"), wL=row.cells["wL"], wP=row.cells["wP"])
        if v.get("non_plastic") is True:
            for name in ("wL", "wP"):
                if row.cells.get(name):
                    ctx.out.add("E10", "non_plastic_with_limits", t.path, row.line, t.col(name),
                                column=name, value=row.cells[name])
        _consistency(ctx, t, row)
        if not row.ok or not any(f in v for f in FRACTIONS):
            continue
        total = sum(v.get(f, 0.0) for f in FRACTIONS)
        if abs(total - 100) > 1:
            ctx.out.add("W04", "fractions_sum", t.path, row.line, "", sum=format(round(total, 6), "g"))


def _density(v: dict, rho: str, gamma: str) -> tuple[str, float] | None:
    """(column as named, value in Mg/m3) from rho, or from gamma / g."""
    if rho in v:
        return rho, v[rho]
    if gamma in v:
        return gamma, v[gamma] / G
    return None


def _consistency(ctx, t, row) -> None:
    """W08: impossibilities that follow from several columns of the row."""
    v = row.values
    bulk, solid = _density(v, "rho", "gamma"), _density(v, "rho_s", "gamma_s")
    if bulk is None or solid is None or bulk[1] <= 0:
        return
    params = {"bulk": bulk[0], "solid": solid[0]}
    if bulk[1] >= solid[1]:
        ctx.out.add("W08", "density_not_below_particle_density", t.path, row.line, t.col(bulk[0]), **params,
                    value=row.cells[bulk[0]], solid_value=row.cells[solid[0]])
        return
    if "w" not in v:
        return
    w = v["w"] / 100
    e = solid[1] * (1 + w) / bulk[1] - 1        # > 0 when rho < rho_s and w >= 0
    if e <= 0:
        return
    sr = 100 * w * solid[1] / (e * RHO_W)
    if sr > SR_MAX:
        ctx.out.add("W08", "saturation_above_limit", t.path, row.line, t.col("w"), **params,
                    sr=f"{sr:.1f}", max=format(SR_MAX, "g"))
