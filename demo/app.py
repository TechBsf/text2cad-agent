"""Live demo of text2cad-agent (Hugging Face Space, Gradio).

Type a design request in French or English: the LangGraph agent extracts the intent, plans CAD tool calls,
runs them on the MCP CAD server, verifies the measured geometry and re-plans until every check passes.

LLM: a free Groq model when the GROQ_API_KEY secret is set. Without a key, or when the free quota is used up,
the demo falls back to the offline rule-based planner, so it always answers.
"""
from __future__ import annotations

import asyncio
import json
import os
import random
import sys
import tempfile
import uuid
from pathlib import Path

import gradio as gr

ROOT = Path(__file__).resolve().parent
for p in (ROOT / "src", ROOT.parent / "src"):  # Space bundle or repository checkout
    if p.is_dir():
        sys.path.insert(0, str(p))

from mcp import Client  # noqa: E402

from text2cad.agent import CadAgent  # noqa: E402
from text2cad.mcp_server import server  # noqa: E402
from text2cad.planners import LLMPlanner, NoisyPlanner, RulePlanner, _corrupt  # noqa: E402

GROQ_MODEL = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b")
OUT = Path(tempfile.gettempdir()) / "text2cad-demo"
LOCK = asyncio.Lock()  # the in-process MCP server holds one part at a time

EXAMPLES = [
    "Plaque de fixation 120x80x10 mm avec 4 trous de 8 mm et des congés de 5 mm",
    "Flange, diameter 100 mm, thickness 12 mm, central hole 40 mm and 6 bolt holes of 9 mm",
    "Bloc de 6 x 4 x 2 cm avec un trou central de 1 cm",
    "Cover 80 x 60 x 5 mm with 2 mm chamfers and four 4 mm holes",
    "Rondelle diamètre 30 mm épaisseur 3 mm trou de 12 mm",
]


class FirstPlanFault:
    """Corrupts the first plan only (unit error, wrong hole count...), to show the self-correction loop."""

    def __init__(self, inner):
        self.inner, self.injected = inner, None

    def understand(self, request):
        self._request = request
        return self.inner.understand(request)

    def plan(self, intent, feedback=None, attempt=0):
        plan = self.inner.plan(intent, feedback, attempt)
        if attempt:
            return plan
        rng = random.Random(self._request)
        self.injected = rng.choice(NoisyPlanner.MODES)
        return _corrupt(plan, self.injected, rng)


def _llm_planner():
    key = os.getenv("GROQ_API_KEY")
    if not key:
        return None
    from langchain_groq import ChatGroq
    return LLMPlanner(ChatGroq(model=GROQ_MODEL, temperature=0, max_retries=1, timeout=30))


async def _run(planner, request: str, inject: bool, step: Path, stl: Path):
    if inject:
        planner = FirstPlanFault(planner)
    async with Client(server) as client:
        agent = CadAgent(planner, client, max_attempts=3, export_path=str(step))
        state = await agent.run(request)
        if state["status"] == "success":
            await client.call_tool("export_part", {"path": str(stl)})
    return state, getattr(planner, "injected", None)


def _report(state, engine: str, injected: str | None) -> str:
    status = {"success": "✅ Part verified", "failed": "❌ Not solved in 3 attempts",
              "rejected": "⛔ Request refused (outside what the CAD tools can build)"}[state["status"]]
    lines = [f"### {status}", f"Planner: **{engine}**"]
    if injected:
        lines.append(f"Fault injected in the first plan: `{injected}` (the verifier is not told which one).")
    if state["status"] == "rejected":
        lines.append(f"Reason: {state['intent'].unsupported_reason}")
        return "\n\n".join(lines)
    for a in state.get("attempts_log", []):
        failed = ", ".join(a["failed_checks"]) or "none"
        lines.append(f"- Attempt {a['attempt'] + 1}: {'passed' if a['passed'] else 'rejected'} (failed checks: {failed})")
    if "report" in state:
        rows = "\n".join(f"| {'✅' if c.passed else '❌'} | {c.name} | {c.detail} |" for c in state["report"].checks)
        lines.append("**Final verification (measured geometry vs intent)**\n\n| | Check | Detail |\n|---|---|---|\n" + rows)
    return "\n\n".join(lines)


async def generate(request: str, inject: bool):
    request = (request or "").strip()[:400]
    if not request:
        raise gr.Error("Type a design request first.")
    run_dir = OUT / uuid.uuid4().hex[:10]
    step, stl = run_dir / "part.step", run_dir / "part.stl"
    llm = _llm_planner()
    engine = f"LLM ({GROQ_MODEL} on Groq)" if llm else "offline rule-based parser (no LLM key set)"
    async with LOCK:
        try:
            state, injected = await _run(llm or RulePlanner(), request, inject, step, stl)
        except Exception as exc:  # quota, timeout or malformed LLM output: answer anyway
            if llm is None:
                raise gr.Error(f"The agent failed: {exc}") from exc
            print(f"LLM planner failed, falling back to rules: {exc!r}", flush=True)
            engine = "offline rule-based parser (LLM temporarily unavailable)"
            state, injected = await _run(RulePlanner(), request, inject, step, stl)
    ok = state["status"] == "success"
    details = {
        "intent": state["intent"].model_dump(exclude_none=True) if "intent" in state else None,
        "final_plan": state["plan"].model_dump() if "plan" in state else None,
        "trace": state.get("trace", []),
    }
    files = [str(step), str(stl)] if ok else None
    return (str(stl) if ok else None), _report(state, engine, injected), files, json.dumps(details, indent=2, ensure_ascii=False)


with gr.Blocks(title="text2cad-agent: text to verified 3D CAD part") as demo:
    gr.Markdown(
        "# text2cad-agent\n"
        "From a sentence (French or English) to a **verified 3D CAD part**. A LangGraph agent extracts the design intent, "
        "plans CAD tool calls served over **MCP** (CadQuery / OpenCascade), and an **independent geometric verifier** checks the "
        "measured part; failed checks are fed back and the agent re-plans. "
        "Source, tests and 50-task benchmark: [github.com/TechBsf/text2cad-agent](https://github.com/TechBsf/text2cad-agent)\n\n"
        "Supported: plates, blocks, discs, flanges and washers with holes (through or blind), fillets and chamfers. "
        "Other shapes are refused on purpose rather than approximated."
    )
    with gr.Row():
        with gr.Column(scale=2):
            request = gr.Textbox(label="Design request", lines=3, value=EXAMPLES[0])
            inject = gr.Checkbox(label="Inject a fault in the first plan (to watch the agent correct itself)")
            run = gr.Button("Generate the part", variant="primary")
            gr.Examples(EXAMPLES, inputs=request)
        with gr.Column(scale=3):
            model = gr.Model3D(label="Generated part (STL preview)", clear_color=(0.95, 0.95, 0.97, 1.0), height=420)
    report = gr.Markdown()
    files = gr.File(label="Download (STEP for CAD software, STL for 3D printing)", file_count="multiple")
    with gr.Accordion("Design intent, final plan and node trace (JSON)", open=False):
        details = gr.Code(language="json")
    run.click(generate, [request, inject], [model, report, files, details], concurrency_limit=1)

if __name__ == "__main__":
    demo.queue(max_size=20).launch()
