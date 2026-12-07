"""Independent verification of a generated part against the design intent.

The verifier only looks at measured geometry and at the intent extracted from
the request: it does not trust the plan. This is what lets the agent detect
its own mistakes (wrong units, missing feature, hallucinated dimension...).
"""
from __future__ import annotations

import math

from .schema import Check, DesignIntent, VerificationReport

REL_TOL = 0.005  # 0.5 %
ABS_TOL = 0.05  # mm


def _close(a: float, b: float, rel: float = REL_TOL) -> bool:
    return abs(a - b) <= max(ABS_TOL, rel * abs(b))


def _expected_volume(intent: DesignIntent) -> float:
    if intent.base == "box":
        v = intent.length * intent.width * intent.height
    else:
        v = math.pi * (intent.diameter / 2) ** 2 * intent.height
    for h in intent.holes:
        depth = intent.height if h.through or h.depth is None else h.depth
        v -= h.count * math.pi * (h.diameter / 2) ** 2 * depth
    return v


def verify(intent: DesignIntent, m: dict | None, execution_error: str | None = None) -> VerificationReport:
    if execution_error is not None or m is None:
        return VerificationReport(
            checks=[Check(name="execution", passed=False, detail=execution_error or "no geometry produced")]
        )

    checks: list[Check] = []
    checks.append(Check(name="valid_solid", passed=m["valid"] and m["n_solids"] == 1,
                        detail=f"valid={m['valid']}, solids={m['n_solids']}"))

    exp = intent.expected_bbox()
    got = m["bbox"]
    bbox_ok = all(_close(g, e) for g, e in zip(got, exp, strict=True))
    checks.append(Check(name="bounding_box", passed=bbox_ok,
                        detail=f"expected {exp[0]:g} x {exp[1]:g} x {exp[2]:g} mm, got {got[0]:g} x {got[1]:g} x {got[2]:g} mm"))

    circles = {float(k): v for k, v in m["circle_edges_by_radius"].items()}
    for h in intent.holes:
        r = h.diameter / 2
        n_edges = sum(v for k, v in circles.items() if abs(k - r) < 1e-3)
        if intent.fillet_radius and abs(intent.fillet_radius - r) < 1e-3 and intent.base == "box":
            n_edges -= 8  # vertical-edge fillets add 8 arcs of the same radius
        found = n_edges // 2  # each drilled hole has a top and a bottom circle
        checks.append(Check(name=f"holes_d{h.diameter:g}", passed=found == h.count,
                            detail=f"expected {h.count} hole(s) of {h.diameter:g} mm, found {found}"))

    if intent.fillet_radius and intent.base == "box":
        r = intent.fillet_radius
        n = sum(v for k, v in circles.items() if abs(k - r) < 1e-3)
        checks.append(Check(name="fillets", passed=n >= 8,
                            detail=f"expected vertical fillets R{r:g} (8 arcs), found {n} arc(s)"))

    v_exp = _expected_volume(intent)
    if intent.fillet_radius is None and intent.chamfer is None:
        checks.append(Check(name="volume", passed=_close(m["volume"], v_exp),
                            detail=f"expected {v_exp:.1f} mm3, got {m['volume']:.1f} mm3"))
    elif intent.chamfer is not None:
        checks.append(Check(name="chamfer", passed=m["volume"] < v_exp - 1e-6,
                            detail=f"volume {m['volume']:.1f} mm3 must be below {v_exp:.1f} mm3 once chamfered"))
    return VerificationReport(checks=checks)
