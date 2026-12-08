import json
from pathlib import Path

import pytest
from mcp import Client

from text2cad.agent import CadAgent
from text2cad.layout import plan_from_intent
from text2cad.mcp_server import server
from text2cad.planners import RulePlanner
from text2cad.schema import DesignIntent, HoleRequirement
from text2cad.scoring import execute_local, gold_report, intent_diff, reference_plan, reward

TASKS = [json.loads(x) for x in (Path(__file__).parents[1] / "bench" / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if x]


def test_benchmark_has_50_tasks_and_every_in_scope_task_is_solvable():
    assert len(TASKS) == 50
    for t in TASKS:
        if t["gold"]:
            assert reference_plan(DesignIntent(**t["gold"])) is not None, t["id"]


def test_wall_check_rejects_holes_too_close_to_the_bore():
    # default bolt circle puts 8 mm holes 0.5 mm away from the 30 mm bore
    g = DesignIntent(name="f", base="cylinder", diameter=60, height=8,
                     holes=[HoleRequirement(diameter=30, count=1), HoleRequirement(diameter=8, count=6)])
    rep = gold_report(g, *execute_local(plan_from_intent(g)))
    assert [c.name for c in rep.checks if not c.passed] == ["wall_thickness"]
    assert 0 < reward(rep) < 1
    assert gold_report(g, *execute_local(reference_plan(g))).passed


def test_intent_diff_catches_a_misread_request():
    gold = DesignIntent(**next(t["gold"] for t in TASKS if t["id"] == "h02"))  # inches
    pred = RulePlanner().understand(next(t["request"] for t in TASKS if t["id"] == "h02"))
    assert {"length", "width", "height", "holes"} <= set(intent_diff(pred, gold))


@pytest.mark.anyio
async def test_unsupported_request_is_rejected_not_built():
    class Refuses(RulePlanner):
        def understand(self, request):
            return DesignIntent(name="nut", base="box", length=17, width=17, height=8,
                                supported=False, unsupported_reason="hexagonal prism not available")

    async with Client(server) as c:
        st = await CadAgent(Refuses(), c).run("Hex nut M10, 17 mm across flats, 8 mm thick")
    assert st["status"] == "rejected" and st["trace"][-1]["node"] == "reject"
