import pytest
from mcp import Client

from text2cad.agent import CadAgent
from text2cad.mcp_server import server
from text2cad.planners import RulePlanner
from text2cad.schema import AddHoles, CadPlan

pytestmark = pytest.mark.anyio


class FirstPlanForgetsHoles(RulePlanner):
    """Simulates an LLM that drops a feature on its first plan, then reads the feedback."""

    def __init__(self):
        self.feedback_seen: list[str | None] = []

    def plan(self, intent, feedback=None, attempt=0):
        self.feedback_seen.append(feedback)
        plan = super().plan(intent, feedback, attempt)
        if attempt == 0:
            return CadPlan(steps=[s for s in plan.steps if not isinstance(s, AddHoles)])
        return plan


async def test_success_first_try(tmp_path):
    async with Client(server) as c:
        agent = CadAgent(RulePlanner(), c, export_path=str(tmp_path / "plate.step"))
        st = await agent.run("Plaque 120x80x10 mm avec 4 trous de 8 mm et des congés de 5 mm")
    assert st["status"] == "success" and len(st["attempts_log"]) == 1
    assert (tmp_path / "plate.step").exists()
    assert [e["node"] for e in st["trace"]] == ["understand", "plan", "execute", "verify", "export"]


async def test_self_correction_uses_verifier_feedback():
    planner = FirstPlanForgetsHoles()
    async with Client(server) as c:
        st = await CadAgent(planner, c, max_attempts=3).run("Plaque 120x80x10 mm avec 4 trous de 8 mm")
    assert st["status"] == "success"
    assert [a["passed"] for a in st["attempts_log"]] == [False, True]
    assert "holes_d8" in st["attempts_log"][0]["failed_checks"]
    assert planner.feedback_seen[1] and "expected 4 hole(s)" in planner.feedback_seen[1]


async def test_gives_up_after_max_attempts():
    class AlwaysWrong(RulePlanner):
        def plan(self, intent, feedback=None, attempt=0):
            return CadPlan(steps=[s for s in super().plan(intent).steps if not isinstance(s, AddHoles)])

    async with Client(server) as c:
        st = await CadAgent(AlwaysWrong(), c, max_attempts=2).run("Bloc 60x40x30 mm avec un trou central de 10 mm")
    assert st["status"] == "failed" and len(st["attempts_log"]) == 2
