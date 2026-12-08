"""Scoring against a reference specification, for benchmarks and training data.

The agent's own verifier checks the part against the intent the agent extracted. That catches planning and
execution errors, but not a misread request: if the agent reads "4 x 3 x 0.25 in" as millimetres, its part
matches its own (wrong) intent. Here the measured part is checked against a hand-written reference spec instead,
which is what a benchmark, and a reward for RL, needs.
"""
from __future__ import annotations

from . import cad_tools as ct
from .layout import plan_from_intent
from .schema import CadPlan, DesignIntent, VerificationReport
from .verifier import _close, verify


def execute_local(plan: CadPlan) -> tuple[dict | None, str | None]:
    """Run a plan directly on the CAD layer (no MCP round-trip). Returns (measurement, error)."""
    part = None
    try:
        for step in plan.steps:
            args = step.model_dump(exclude={"tool"})
            fn = getattr(ct, step.tool)
            part = fn(**args) if step.tool.startswith("create_") else fn(part, **args)
        return ct.measure(part), None
    except Exception as exc:  # OpenCascade errors, impossible fillets...
        return None, f"{type(exc).__name__}: {exc}"[:300]


def gold_report(gold: DesignIntent, measurement: dict | None, error: str | None = None) -> VerificationReport:
    return verify(gold, measurement, error)


def reward(report: VerificationReport) -> float:
    """Verifiable reward in [0, 1]: 0 if nothing valid was built, else the share of reference checks passed.

    Partial credit gives a denser signal than pass/fail; 1.0 means the part is exactly what was asked."""
    by_name = {c.name: c for c in report.checks}
    if "execution" in by_name or not by_name.get("valid_solid", None) or not by_name["valid_solid"].passed:
        return 0.0
    return sum(c.passed for c in report.checks) / len(report.checks)


def _holes_key(i: DesignIntent) -> list[tuple]:
    return sorted((round(h.diameter, 2), h.count, h.through, round(h.depth or 0, 2)) for h in i.holes)


def intent_diff(pred: DesignIntent, gold: DesignIntent) -> list[str]:
    """Fields where the extracted intent differs from the reference (empty list = request understood)."""
    diff = []
    if pred.base != gold.base:
        return ["base"]
    for f in ("length", "width", "diameter", "height", "fillet_radius", "chamfer"):
        a, b = getattr(pred, f), getattr(gold, f)
        if (a is None) != (b is None) or (a is not None and not _close(a, b)):
            diff.append(f)
    if _holes_key(pred) != _holes_key(gold):
        diff.append("holes")
    return diff


def reference_plan(gold: DesignIntent) -> CadPlan | None:
    """A plan that passes every reference check, found by searching the layout parameters.

    Used to prove each benchmark task is solvable, and to produce 'chosen' plans for training data."""
    for margin in (1.0, 0.9, 0.8, 0.7, 0.6, 0.55, 0.5, 0.45, 0.4):
        for bc in (0.65, 0.7, 0.75, 0.6, 0.8, 0.55):
            plan = plan_from_intent(gold, margin=margin, bolt_circle=bc)
            m, err = execute_local(plan)
            if gold_report(gold, m, err).passed:
                return plan
            if gold.base == "box":
                break  # bolt-circle ratio is irrelevant for boxes
    return None

