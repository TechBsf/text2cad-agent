"""Planners: turn a request into a DesignIntent, then a DesignIntent into a CadPlan.

* LLMPlanner     - any LangChain chat model with structured output (Mistral, GPT, Claude...)
* RulePlanner    - deterministic offline parser (FR/EN), used for CI and as a baseline
* NoisyPlanner   - wraps another planner and injects realistic LLM mistakes, to measure
                   how much the verify / self-correct loop recovers
"""
from __future__ import annotations

import random
import re
import unicodedata
from typing import Protocol

from .layout import plan_from_intent
from .schema import AddHoles, CadPlan, CreateBox, CreateCylinder, DesignIntent, HoleRequirement


class Planner(Protocol):
    def understand(self, request: str) -> DesignIntent: ...
    def plan(self, intent: DesignIntent, feedback: str | None = None, attempt: int = 0) -> CadPlan: ...


# ---------------------------------------------------------------------------
# LLM planner
# ---------------------------------------------------------------------------
UNDERSTAND_PROMPT = """You are a mechanical design engineer. Extract the design intent of the part
described by the user. Units are millimetres (convert cm to mm). Only report what the user asked for:
do not invent features. A 'box' is any rectangular plate, block or flat bracket; a 'cylinder' is any disc, flange or washer.
If the part needs a shape or a feature the tools cannot build (L or angle bracket, hexagon, thread, counterbore,
countersink, slot, pocket...), set supported=false and explain why in unsupported_reason."""

PLAN_PROMPT = """You are a CAD agent. Produce the ordered list of CAD tool calls that builds the part.
Coordinate system: the part is centred on the origin, Z is the thickness/height axis, holes are drilled
from the top face and their (x, y) positions are measured from the part centre.
Rules: start with create_box or create_cylinder; apply vertical-edge fillets BEFORE drilling holes;
apply top chamfers last; keep every hole fully inside the part with a margin of at least one hole diameter;
place bolt-circle holes on a circle of 65 % of the outer radius.
Design intent (JSON): {intent}
{feedback}"""


class LLMPlanner:
    def __init__(self, chat_model):
        self._understand = chat_model.with_structured_output(DesignIntent)
        self._plan = chat_model.with_structured_output(CadPlan)

    def understand(self, request: str) -> DesignIntent:
        return self._understand.invoke([("system", UNDERSTAND_PROMPT), ("human", request)])

    def plan(self, intent: DesignIntent, feedback: str | None = None, attempt: int = 0) -> CadPlan:
        fb = ""
        if feedback:
            fb = ("Your previous plan was executed and the verifier rejected the part:\n"
                  f"{feedback}\nFix the plan so that every check passes.")
        return self._plan.invoke(PLAN_PROMPT.format(intent=intent.model_dump_json(), feedback=fb))


def make_llm(provider: str, model: str | None = None):
    if provider == "anthropic":
        from langchain_anthropic import ChatAnthropic
        return ChatAnthropic(model=model or "claude-sonnet-5-5", temperature=0)
    if provider == "mistral":
        from langchain_mistralai import ChatMistralAI  # optional dependency
        return ChatMistralAI(model=model or "mistral-large-latest", temperature=0)
    if provider == "openai":
        from langchain_openai import ChatOpenAI  # optional dependency
        return ChatOpenAI(model=model or "gpt-4o-mini", temperature=0)
    raise ValueError(f"unknown provider {provider!r}")


# ---------------------------------------------------------------------------
# Rule-based planner (offline baseline)
# ---------------------------------------------------------------------------
_NUM = r"(\d+(?:\.\d+)?)"
_WORDS = {"un": 1, "une": 1, "one": 1, "a": 1, "deux": 2, "two": 2, "trois": 3, "three": 3, "quatre": 4,
          "four": 4, "cinq": 5, "five": 5, "six": 6, "huit": 8, "eight": 8}
_COUNT = r"(\d+|" + "|".join(_WORDS) + r")"


def _count(tok: str) -> int:
    return int(tok) if tok.isdigit() else _WORDS[tok]


class RulePlanner:
    """Small deterministic parser for French and English part descriptions."""

    def understand(self, request: str) -> DesignIntent:
        t = request.lower().replace("×", "x").replace("ø", "diametre ")
        t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode()  # strip accents
        t = re.sub(r"(\d),(\d)", r"\1.\2", t)  # French decimal comma
        scale = 10.0 if re.search(r"\d\s*cm\b", t) else 1.0
        f = lambda s: float(s) * scale  # noqa: E731

        holes: list[HoleRequirement] = []
        blind = re.search(r"(?:borgnes?|blind)[^.]*?(?:profondeur|depth|deep)\s*(?:de\s*|of\s*)?" + _NUM, t) \
            or re.search(r"(?:borgnes?|blind)[^.]*?" + _NUM + r"\s*mm\s*(?:deep|de profondeur)", t)
        for m in re.finditer(_COUNT + r"\s+(?:blind\s+|through\s+)?(?:trous?|holes?)\s+(?:traversants?\s+|borgnes?\s+|blind\s+|through\s+)?"
                             r"(?:de\s+|of\s+)?(?:diametre\s*|diameter\s*)?" + _NUM, t):
            holes.append(HoleRequirement(diameter=f(m.group(2)), count=_count(m.group(1))))
        for m in re.finditer(_COUNT + r"\s+" + _NUM + r"\s*(?:mm|cm)\s+(?:through\s+|blind\s+)?holes?", t):
            holes.append(HoleRequirement(diameter=f(m.group(2)), count=_count(m.group(1))))
        for m in re.finditer(r"(?:trou central|al[eé]sage central)\s*(?:de\s*)?(?:diametre\s*)?" + _NUM, t):
            holes.append(HoleRequirement(diameter=f(m.group(1)), count=1))
        for m in re.finditer(r"(?:central|centre|center)\s+(?:hole|bore)\s*(?:of\s*)?" + _NUM, t):
            holes.append(HoleRequirement(diameter=f(m.group(1)), count=1))
        for m in re.finditer(r"(?:a|one)\s+" + _NUM + r"\s*mm\s+(?:central|centre|center)\s+(?:hole|bore)", t):
            holes.append(HoleRequirement(diameter=f(m.group(1)), count=1))
        if blind:
            holes = [h.model_copy(update={"through": False, "depth": f(blind.group(1))}) for h in holes]

        fillet = re.search(r"(?:cong[eé]s?|fillets?|arrondis?|rounded corners?)\s*(?:de\s*|of\s*|r\s*)?" + _NUM, t) \
            or re.search(_NUM + r"\s*mm\s*(?:fillets?|corner radius)", t)
        chamfer = re.search(r"(?:chanfreins?|chamfers?)\s*(?:de\s*|of\s*)?" + _NUM, t) \
            or re.search(_NUM + r"\s*mm\s*chamfers?", t)
        common = dict(holes=holes,
                      fillet_radius=f(fillet.group(1)) if fillet else None,
                      chamfer=f(chamfer.group(1)) if chamfer else None)

        if re.search(r"cylindre|cylinder|disque|disc|bride|flange|rondelle|washer|entretoise|spacer", t):
            d = re.search(r"(?:diametre|diameter)\s*(?:ext[eé]rieur\s*|outer\s*)?(?:de\s*|of\s*)?" + _NUM, t) \
                or re.search(_NUM + r"\s*(?:mm|cm)\s*(?:de diametre|diameter|od)", t)
            h = re.search(r"(?:hauteur|height|[eé]paisseur|thickness|long(?:ueur)?|length)\s*(?:de\s*|of\s*)?" + _NUM, t) \
                or re.search(_NUM + r"\s*(?:mm|cm)\s*(?:thick|tall|high|long|d'[eé]paisseur|de haut)", t)
            if not (d and h):
                raise ValueError(f"could not read diameter and height in: {request!r}")
            return DesignIntent(name="cylindrical part", base="cylinder", diameter=f(d.group(1)),
                                height=f(h.group(1)), **{**common, "fillet_radius": None})

        dims = re.search(_NUM + r"\s*(?:mm|cm)?\s*x\s*" + _NUM + r"\s*(?:mm|cm)?\s*x\s*" + _NUM, t)
        if not dims:
            raise ValueError(f"could not read L x W x H in: {request!r}")
        return DesignIntent(name="prismatic part", base="box", length=f(dims.group(1)),
                            width=f(dims.group(2)), height=f(dims.group(3)), **common)

    # Layouts tried after the verifier reports a layout problem: (edge margin scale, bolt-circle ratio)
    RELAYOUTS = ((0.6, 0.75), (0.45, 0.55))

    def plan(self, intent: DesignIntent, feedback: str | None = None, attempt: int = 0) -> CadPlan:
        # Holes too close to a wall or merging into each other show up as wall_thickness or volume failures:
        # move the holes instead of re-sending the same plan.
        if feedback and ("wall_thickness" in feedback or "volume" in feedback) and attempt >= 1:
            margin, bc = self.RELAYOUTS[min(attempt, len(self.RELAYOUTS)) - 1]
            return plan_from_intent(intent, margin=margin, bolt_circle=bc)
        return plan_from_intent(intent)


# ---------------------------------------------------------------------------
# Fault injection
# ---------------------------------------------------------------------------
class NoisyPlanner:
    """Injects the kind of errors LLM planners make, with probability p per plan.

    Error modes: unit confusion (cm vs mm), radius/diameter confusion, a dropped
    feature, an off-by-one hole count, swapped axes, a hole placed outside the part.
    The verifier never sees which error was injected.
    """

    MODES = ("unit_x10", "radius_for_diameter", "drop_holes", "off_by_one", "swap_axes", "hole_outside")

    def __init__(self, inner: Planner, p: float = 0.4, seed: int = 0):
        self.inner, self.p, self.seed = inner, p, seed
        self.injected: list[str] = []

    def understand(self, request: str) -> DesignIntent:
        self._request = request
        return self.inner.understand(request)

    def plan(self, intent: DesignIntent, feedback: str | None = None, attempt: int = 0) -> CadPlan:
        plan = self.inner.plan(intent, feedback, attempt)
        rng = random.Random(f"{self.seed}|{self._request}|{attempt}")
        if rng.random() >= self.p:
            self.injected.append("none")
            return plan
        mode = rng.choice(self.MODES)
        self.injected.append(mode)
        return _corrupt(plan, mode, rng)


def _corrupt(plan: CadPlan, mode: str, rng: random.Random) -> CadPlan:
    steps = [s.model_copy(deep=True) for s in plan.steps]
    base = steps[0]
    hole_idx = [i for i, s in enumerate(steps) if isinstance(s, AddHoles)]
    if mode == "unit_x10":
        base.height *= 10
    elif mode == "swap_axes" and isinstance(base, CreateBox) and base.length != base.width:
        base.length, base.width = base.width, base.length
    elif mode == "radius_for_diameter" and isinstance(base, CreateCylinder):
        base.radius /= 2
    elif mode == "radius_for_diameter" and hole_idx:
        steps[hole_idx[0]].diameter /= 2
    elif mode == "drop_holes" and hole_idx:
        del steps[rng.choice(hole_idx)]
    elif mode == "off_by_one" and hole_idx:
        s = steps[hole_idx[-1]]
        s.positions = s.positions[:-1] if len(s.positions) > 1 else s.positions * 2
        if len(s.positions) == 2 and s.positions[0] == s.positions[1]:
            s.positions[1] = (s.positions[1][0] + 2 * s.diameter, s.positions[1][1])
    elif mode == "hole_outside" and hole_idx:
        s = steps[hole_idx[0]]
        x, y = s.positions[0]
        s.positions[0] = (x + 1000.0, y)
    else:  # mode not applicable to this part: fall back to a unit error
        base.height *= 10
    return CadPlan(reasoning=plan.reasoning, steps=steps)
