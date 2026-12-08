"""Structured outputs exchanged between the agent's nodes.

Every LLM call in the agent returns one of these Pydantic models, so the
output is validated before it ever reaches the CAD kernel.
"""
from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, PositiveFloat


# ---------------------------------------------------------------------------
# 1. Design intent: what the user asked for (output of the "understand" node)
# ---------------------------------------------------------------------------
class HoleRequirement(BaseModel):
    diameter: PositiveFloat = Field(description="Hole diameter in mm")
    count: int = Field(ge=1, description="Number of holes with this diameter")
    through: bool = Field(default=True, description="Through hole (True) or blind hole")
    depth: PositiveFloat | None = Field(default=None, description="Depth in mm for blind holes")


class DesignIntent(BaseModel):
    """Engineering requirements extracted from a natural-language request.

    This is the contract the generated part is checked against, independently
    of the plan the agent chose to build it.
    """

    name: str = Field(description="Short name for the part, e.g. 'mounting plate'")
    base: Literal["box", "cylinder"]
    length: PositiveFloat | None = Field(default=None, description="Box size along X (mm)")
    width: PositiveFloat | None = Field(default=None, description="Box size along Y (mm)")
    diameter: PositiveFloat | None = Field(default=None, description="Cylinder diameter (mm)")
    height: PositiveFloat = Field(description="Size along Z / thickness (mm)")
    holes: list[HoleRequirement] = Field(default_factory=list)
    fillet_radius: PositiveFloat | None = Field(default=None, description="Radius of vertical-edge fillets (mm)")
    chamfer: PositiveFloat | None = Field(default=None, description="Size of top-edge chamfers (mm)")
    supported: bool = Field(default=True, description="False if the part needs a shape or feature the CAD tools cannot build")
    unsupported_reason: str | None = Field(default=None, description="Why the request cannot be built with the available tools")

    def expected_bbox(self) -> tuple[float, float, float]:
        if self.base == "box":
            assert self.length and self.width
            return (self.length, self.width, self.height)
        assert self.diameter
        return (self.diameter, self.diameter, self.height)


# ---------------------------------------------------------------------------
# 2. CAD plan: an ordered sequence of tool calls (output of the "plan" node)
# ---------------------------------------------------------------------------
class CreateBox(BaseModel):
    tool: Literal["create_box"] = "create_box"
    length: PositiveFloat
    width: PositiveFloat
    height: PositiveFloat


class CreateCylinder(BaseModel):
    tool: Literal["create_cylinder"] = "create_cylinder"
    radius: PositiveFloat
    height: PositiveFloat


class AddHoles(BaseModel):
    tool: Literal["add_holes"] = "add_holes"
    diameter: PositiveFloat
    positions: list[tuple[float, float]] = Field(description="(x, y) centres on the top face, origin at part centre")
    depth: PositiveFloat | None = Field(default=None, description="None = through hole")


class FilletEdges(BaseModel):
    tool: Literal["fillet_edges"] = "fillet_edges"
    radius: PositiveFloat
    edges: Literal["vertical", "top", "all"] = "vertical"


class ChamferEdges(BaseModel):
    tool: Literal["chamfer_edges"] = "chamfer_edges"
    size: PositiveFloat
    edges: Literal["vertical", "top", "all"] = "top"


CadStep = Annotated[
    CreateBox | CreateCylinder | AddHoles | FilletEdges | ChamferEdges,
    Field(discriminator="tool"),
]


class CadPlan(BaseModel):
    reasoning: str = Field(default="", description="One or two sentences explaining the plan")
    steps: list[CadStep] = Field(min_length=1)


# ---------------------------------------------------------------------------
# 3. Verification report (output of the "verify" node)
# ---------------------------------------------------------------------------
class Check(BaseModel):
    name: str
    passed: bool
    detail: str


class VerificationReport(BaseModel):
    checks: list[Check]

    @property
    def passed(self) -> bool:
        return all(c.passed for c in self.checks)

    def feedback(self) -> str:
        failed = [c for c in self.checks if not c.passed]
        return "\n".join(f"- {c.name}: {c.detail}" for c in failed)
