"""CLI:  python -m text2cad "Plaque 120x80x10 mm avec 4 trous de 8 mm et des congés de 5 mm" -o part.step"""
from __future__ import annotations

import argparse
import asyncio
import json
import sys

from mcp import Client, StdioServerParameters

from .agent import CadAgent
from .mcp_server import server
from .planners import LLMPlanner, RulePlanner, make_llm


async def _main(args) -> int:
    planner = RulePlanner() if args.provider == "rules" else LLMPlanner(make_llm(args.provider, args.model))
    target = (StdioServerParameters(command=sys.executable, args=["-m", "text2cad.mcp_server"])
              if args.stdio else server)
    async with Client(target) as client:
        agent = CadAgent(planner, client, max_attempts=args.max_attempts, export_path=args.output)
        state = await agent.run(args.request)
    print(json.dumps({
        "status": state["status"],
        "output": state.get("output_path"),
        "intent": state["intent"].model_dump(exclude_none=True),
        "attempts": state["attempts_log"],
        "checks": [c.model_dump() for c in state["report"].checks] if "report" in state else [],
        "trace": state["trace"],
    }, indent=2, ensure_ascii=False))
    return 0 if state["status"] == "success" else 1


def main() -> None:
    p = argparse.ArgumentParser(prog="text2cad")
    p.add_argument("request")
    p.add_argument("-o", "--output", default="out/part.step", help=".step, .stl or .svg")
    p.add_argument("--provider", default="rules", choices=["rules", "mistral", "anthropic", "openai"])
    p.add_argument("--model", default=None)
    p.add_argument("--max-attempts", type=int, default=3)
    p.add_argument("--stdio", action="store_true", help="run the CAD MCP server as a separate process")
    sys.exit(asyncio.run(_main(p.parse_args())))


if __name__ == "__main__":
    main()
