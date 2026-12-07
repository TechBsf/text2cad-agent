"""Deterministic placement of holes for a given design intent."""
from __future__ import annotations

import math

from .schema import AddHoles, CadPlan, ChamferEdges, CreateBox, CreateCylinder, DesignIntent, FilletEdges


def _box_positions(n: int, length: float, width: float, d: float) -> list[tuple[float, float]]:
    m = max(1.5 * d, 0.12 * min(length, width))
    x, y = length / 2 - m, width / 2 - m
    if n == 1:
        return [(0.0, 0.0)]
    if n == 2:
        return [(-x, 0.0), (x, 0.0)]
    if n == 4:
        return [(-x, -y), (x, -y), (-x, y), (x, y)]
    cols = math.ceil(n / 2)
    xs = [-x + i * (2 * x / (cols - 1)) for i in range(cols)] if cols > 1 else [0.0]
    pts = [(xx, yy) for yy in (-y, y) for xx in xs]
    return pts[:n]


def _circle_positions(n: int, radius: float) -> list[tuple[float, float]]:
    return [(round(radius * math.cos(2 * math.pi * i / n), 4), round(radius * math.sin(2 * math.pi * i / n), 4))
            for i in range(n)]


def plan_from_intent(intent: DesignIntent) -> CadPlan:
    steps: list = []
    if intent.base == "box":
        steps.append(CreateBox(length=intent.length, width=intent.width, height=intent.height))
    else:
        steps.append(CreateCylinder(radius=intent.diameter / 2, height=intent.height))

    # Round the outer vertical edges before drilling: afterwards, hole seams are vertical edges too.
    if intent.fillet_radius:
        steps.append(FilletEdges(radius=intent.fillet_radius, edges="vertical"))

    centre_used = False
    for h in intent.holes:
        depth = None if h.through else h.depth
        if h.count == 1 and not centre_used:
            pts, centre_used = [(0.0, 0.0)], True
        elif intent.base == "box":
            pts = _box_positions(h.count, intent.length, intent.width, h.diameter)
        else:
            pts = _circle_positions(h.count, 0.65 * intent.diameter / 2)
        steps.append(AddHoles(diameter=h.diameter, positions=pts, depth=depth))

    if intent.chamfer:
        steps.append(ChamferEdges(size=intent.chamfer, edges="top"))
    return CadPlan(reasoning="base solid, outer fillets, holes, then top chamfer", steps=steps)
