"""MCP server exposing the CAD kernel as tools.

The agent never imports CadQuery directly: it only sees these tools, exactly
as an external client (a desktop assistant, an IDE, another agent) would.
Run it standalone with:  python -m text2cad.mcp_server
"""
from __future__ import annotations

from mcp.server.mcpserver import MCPServer

from . import cad_tools

server = MCPServer(
    "text2cad-cad-tools",
    instructions="Parametric CAD tools (CadQuery/OpenCascade). Units are millimetres. "
    "Start with create_box or create_cylinder, then add features, then call measure.",
)

# One part per server session (an MCP server process serves a single agent run).
_STATE: dict = {"part": None, "history": []}


def _require_part():
    if _STATE["part"] is None:
        raise ValueError("No part yet: call create_box or create_cylinder first")
    return _STATE["part"]


def _ok(tool: str, **extra) -> dict:
    _STATE["history"].append(tool)
    return {"ok": True, "tool": tool, "n_steps": len(_STATE["history"]), **extra}


@server.tool()
def reset() -> dict:
    """Discard the current part and start from an empty model."""
    _STATE["part"], _STATE["history"] = None, []
    return {"ok": True}


@server.tool()
def create_box(length: float, width: float, height: float) -> dict:
    """Create a rectangular block centred on the origin (mm)."""
    _STATE["part"] = cad_tools.create_box(length, width, height)
    return _ok("create_box")


@server.tool()
def create_cylinder(radius: float, height: float) -> dict:
    """Create a cylinder centred on the origin, axis along Z (mm)."""
    _STATE["part"] = cad_tools.create_cylinder(radius, height)
    return _ok("create_cylinder")


@server.tool()
def add_holes(diameter: float, positions: list[list[float]], depth: float | None = None) -> dict:
    """Drill holes from the top face. positions are (x, y) from the part centre; depth=None means through."""
    pts = [(float(x), float(y)) for x, y in positions]
    _STATE["part"] = cad_tools.add_holes(_require_part(), diameter, pts, depth)
    return _ok("add_holes")


@server.tool()
def fillet_edges(radius: float, edges: str = "vertical") -> dict:
    """Round edges. edges: 'vertical', 'top' or 'all'."""
    _STATE["part"] = cad_tools.fillet_edges(_require_part(), radius, edges)
    return _ok("fillet_edges")


@server.tool()
def chamfer_edges(size: float, edges: str = "top") -> dict:
    """Chamfer edges. edges: 'vertical', 'top' or 'all'."""
    _STATE["part"] = cad_tools.chamfer_edges(_require_part(), size, edges)
    return _ok("chamfer_edges")


@server.tool()
def measure() -> dict:
    """Return validity, bounding box, volume and circular edges of the current part."""
    return cad_tools.measure(_require_part())


@server.tool()
def export_part(path: str) -> dict:
    """Export the current part. Format from the extension: .step, .stl, .svg."""
    return {"ok": True, "path": cad_tools.export(_require_part(), path)}


if __name__ == "__main__":
    server.run("stdio")
