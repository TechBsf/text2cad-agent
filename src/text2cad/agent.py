"""LangGraph agent: understand -> plan -> execute (MCP tools) -> verify -> self-correct.

    request ─► understand ─► plan ─► execute ─► verify ──passed──► export ─► END
                               ▲                  │
                               └──── feedback ────┘  (until max_attempts)

* understand : LLM call with structured output -> DesignIntent (the contract)
* plan       : LLM call with structured output -> CadPlan (ordered tool calls)
* execute    : every step is an MCP tool call on the CAD server, then `measure`
* verify     : deterministic geometric checks of the measured part vs the intent
* the failed checks are fed back to the planner, which re-plans (memory of attempts in state)
"""
from __future__ import annotations

import json
import time
from typing import Any, TypedDict

from langgraph.graph import END, StateGraph
from mcp import Client

from .planners import Planner
from .schema import CadPlan, DesignIntent, VerificationReport
from .verifier import verify


class AgentState(TypedDict, total=False):
    request: str
    intent: DesignIntent
    plan: CadPlan
    measurement: dict | None
    execution_error: str | None
    report: VerificationReport
    attempt: int
    feedback: str | None
    attempts_log: list[dict]
    trace: list[dict]
    status: str
    output_path: str | None


def _text(result: Any) -> str:
    return "".join(getattr(c, "text", "") for c in result.content)


class CadAgent:
    def __init__(self, planner: Planner, mcp_client: Client, max_attempts: int = 3, export_path: str | None = None):
        self.planner, self.client = planner, mcp_client
        self.max_attempts, self.export_path = max_attempts, export_path
        self.graph = self._build()

    # -- observability -------------------------------------------------------
    @staticmethod
    def _log(state: AgentState, node: str, t0: float, **extra) -> list[dict]:
        return state.get("trace", []) + [{"node": node, "ms": round((time.perf_counter() - t0) * 1000, 2),
                                          "attempt": state.get("attempt", 0), **extra}]

    async def _call(self, tool: str, args: dict) -> tuple[bool, str]:
        res = await self.client.call_tool(tool, args)
        return (not res.is_error), _text(res)

    # -- nodes ---------------------------------------------------------------
    async def understand(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        intent = self.planner.understand(state["request"])
        return {"intent": intent, "attempt": 0, "attempts_log": [], "feedback": None,
                "trace": self._log(state, "understand", t0)}

    async def plan(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        plan = self.planner.plan(state["intent"], state.get("feedback"), state.get("attempt", 0))
        return {"plan": plan, "trace": self._log(state, "plan", t0, n_steps=len(plan.steps))}

    async def execute(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        n_calls = 1
        await self._call("reset", {})
        for step in state["plan"].steps:
            args = step.model_dump(exclude={"tool"})
            ok, out = await self._call(step.tool, args)
            n_calls += 1
            if not ok:
                return {"measurement": None, "execution_error": f"tool {step.tool} failed: {out[:300]}",
                        "trace": self._log(state, "execute", t0, tool_calls=n_calls, error=True)}
        ok, out = await self._call("measure", {})
        n_calls += 1
        return {"measurement": json.loads(out) if ok else None, "execution_error": None if ok else out,
                "trace": self._log(state, "execute", t0, tool_calls=n_calls)}

    async def check(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        report = verify(state["intent"], state.get("measurement"), state.get("execution_error"))
        log = state.get("attempts_log", []) + [{"attempt": state["attempt"], "passed": report.passed,
                                                 "failed_checks": [c.name for c in report.checks if not c.passed]}]
        return {"report": report, "attempts_log": log, "feedback": None if report.passed else report.feedback(),
                "attempt": state["attempt"] + 1,
                "trace": self._log(state, "verify", t0, passed=report.passed)}

    async def export(self, state: AgentState) -> AgentState:
        t0 = time.perf_counter()
        path = None
        if self.export_path:
            ok, out = await self._call("export_part", {"path": self.export_path})
            path = json.loads(out)["path"] if ok else None
        return {"status": "success", "output_path": path, "trace": self._log(state, "export", t0)}

    async def give_up(self, state: AgentState) -> AgentState:
        return {"status": "failed", "output_path": None}

    async def reject(self, state: AgentState) -> AgentState:
        # Refusing an out-of-scope request is better than returning a part that only looks right.
        return {"status": "rejected", "output_path": None, "attempts_log": [],
                "trace": state.get("trace", []) + [{"node": "reject", "reason": state["intent"].unsupported_reason}]}

    @staticmethod
    def _route_intent(state: AgentState) -> str:
        return "plan" if state["intent"].supported else "reject"

    def _route(self, state: AgentState) -> str:
        if state["report"].passed:
            return "export"
        return "plan" if state["attempt"] < self.max_attempts else "give_up"

    def _build(self):
        g = StateGraph(AgentState)
        for name in ("understand", "plan", "execute", "export", "give_up", "reject"):
            g.add_node(name, getattr(self, name))
        g.add_node("verify", self.check)
        g.set_entry_point("understand")
        g.add_conditional_edges("understand", self._route_intent, {"plan": "plan", "reject": "reject"})
        g.add_edge("plan", "execute")
        g.add_edge("execute", "verify")
        g.add_conditional_edges("verify", self._route, {"export": "export", "plan": "plan", "give_up": "give_up"})
        g.add_edge("export", END)
        g.add_edge("give_up", END)
        g.add_edge("reject", END)
        return g.compile()

    async def run(self, request: str) -> AgentState:
        return await self.graph.ainvoke({"request": request, "trace": []}, {"recursion_limit": 50})
