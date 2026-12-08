"""Thin, deterministic CAD layer on top of CadQuery (OpenCascade kernel).

Each function takes the current solid and returns a new one, so a plan can be
replayed step by step and every intermediate state can be inspected.
"""
from __future__ import annotations

import math
from collections import Counter
from pathlib import Path

import cadquery as cq

_EDGE_SELECTORS = {"vertical": "|Z", "top": ">Z", "all": None}


def create_box(length: float, width: float, height: float) -> cq.Workplane:
    return cq.Workplane("XY").box(length, width, height)


def create_cylinder(radius: float, height: float) -> cq.Workplane:
    return cq.Workplane("XY").cylinder(height, radius)


def add_holes(
    part: cq.Workplane, diameter: float, positions: list[tuple[float, float]], depth: float | None = None
) -> cq.Workplane:
    if not positions:
        raise ValueError("add_holes needs at least one position")
    return part.faces(">Z").workplane(centerOption="CenterOfBoundBox").pushPoints(positions).hole(diameter, depth)


def fillet_edges(part: cq.Workplane, radius: float, edges: str = "vertical") -> cq.Workplane:
    sel = _EDGE_SELECTORS[edges]
    return (part.edges(sel) if sel else part.edges()).fillet(radius)


def chamfer_edges(part: cq.Workplane, size: float, edges: str = "top") -> cq.Workplane:
    sel = _EDGE_SELECTORS[edges]
    if edges == "top":
        return part.faces(">Z").edges().chamfer(size)
    return (part.edges(sel) if sel else part.edges()).chamfer(size)


def measure(part: cq.Workplane) -> dict:
    """Geometric facts used by the verifier: validity, bounding box, volume and holes."""
    solid = part.val()
    bb = solid.BoundingBox()
    # A cylindrical hole shows up as circular edges; count them by radius.
    radii = Counter()
    closed = set()
    for e in part.edges().vals():
        if e.geomType() == "CIRCLE":
            radii[round(e.radius(), 3)] += 1
            if e.IsClosed():  # full circles: holes and cylinder outlines (fillet arcs are open)
                c = e.arcCenter()
                closed.add((round(e.radius(), 3), round(c.x, 3), round(c.y, 3)))
    return {
        "valid": bool(solid.isValid()),
        "n_solids": len(part.solids().vals()),
        "bbox": [round(bb.xlen, 4), round(bb.ylen, 4), round(bb.zlen, 4)],
        "bbox_min": [round(bb.xmin, 4), round(bb.ymin, 4), round(bb.zmin, 4)],
        # (radius, x, y) of every full circle, one entry per centre and radius
        "circles": [list(c) for c in sorted(closed)],
        "volume": round(solid.Volume(), 4),
        "circle_edges_by_radius": {str(k): v for k, v in sorted(radii.items())},
    }


def export(part: cq.Workplane, path: str | Path) -> str:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    cq.exporters.export(part, str(path))
    return str(path)


def through_hole_volume(diameter: float, height: float) -> float:
    return math.pi * (diameter / 2) ** 2 * height
