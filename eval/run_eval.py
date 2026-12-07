"""Evaluation harness.

Configurations (all share the same MCP CAD server and the same verifier):
  baseline      - RulePlanner, no fault injection (sanity check of tools + verifier)
  noisy_single  - planner with injected LLM-style errors, one attempt (no self-correction)
  noisy_agent   - same injected errors, verify + self-correction loop (max 3 attempts)
  llm           - a real LLM planner (needs an API key), e.g. --provider anthropic

Metrics: success rate, mean attempts, mean tool calls, p50/p95 latency of the agent loop.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from pathlib import Path

from mcp import Client

from text2cad.agent import CadAgent
from text2cad.mcp_server import server
from text2cad.planners import LLMPlanner, NoisyPlanner, RulePlanner, make_llm

HERE = Path(__file__).parent


def load_prompts() -> list[dict]:
    return [json.loads(line) for line in (HERE / "prompts.jsonl").read_text(encoding="utf-8").splitlines() if line]


def _pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(q * (len(xs) - 1))))]


async def run_config(name: str, make_planner, max_attempts: int, seeds: list[int]) -> dict:
    prompts = load_prompts()
    rows = []
    async with Client(server) as client:
        for seed in seeds:
            for p in prompts:
                planner = make_planner(seed)
                agent = CadAgent(planner, client, max_attempts=max_attempts)
                t0 = time.perf_counter()
                try:
                    st = await agent.run(p["request"])
                    ok, attempts = st["status"] == "success", len(st["attempts_log"])
                    calls = sum(e.get("tool_calls", 0) for e in st["trace"])
                except Exception as exc:  # understanding failure, LLM error...
                    ok, attempts, calls = False, 0, 0
                    print(f"[{name}] {p['id']} seed={seed}: {type(exc).__name__}: {exc}")
                rows.append({"id": p["id"], "seed": seed, "ok": ok, "attempts": attempts, "tool_calls": calls,
                             "ms": (time.perf_counter() - t0) * 1000,
                             "injected": getattr(planner, "injected", [])})
    lat = [r["ms"] for r in rows]
    return {
        "config": name, "runs": len(rows),
        "success_rate": sum(r["ok"] for r in rows) / len(rows),
        "first_try_success": sum(r["ok"] and r["attempts"] == 1 for r in rows) / len(rows),
        # injected error whose part still passed every check
        "undetected_faults": sum(bool(r["ok"] and r["injected"] and r["injected"][-1] != "none") for r in rows),
        "mean_attempts": statistics.mean(r["attempts"] for r in rows),
        "mean_tool_calls": statistics.mean(r["tool_calls"] for r in rows),
        "p50_ms": _pct(lat, 0.5), "p95_ms": _pct(lat, 0.95),
        "rows": rows,
    }


def to_markdown(results: list[dict], p: float) -> str:
    out = ["| Configuration | Runs | Success | First-try success | Faults accepted by verifier | Mean attempts | "
           "Mean MCP tool calls | p50 latency | p95 latency |",
           "|---|---|---|---|---|---|---|---|---|"]
    for r in results:
        out.append(f"| {r['config']} | {r['runs']} | {r['success_rate']:.0%} | {r['first_try_success']:.0%} | {r['undetected_faults']} | "
                   f"{r['mean_attempts']:.2f} | {r['mean_tool_calls']:.1f} | {r['p50_ms']:.0f} ms | {r['p95_ms']:.0f} ms |")
    out.append(f"\nFault-injection probability per plan: p = {p}.")
    return "\n".join(out)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=5)
    ap.add_argument("--p", type=float, default=0.4, help="fault-injection probability per plan")
    ap.add_argument("--provider", default=None, help="also evaluate a real LLM planner (anthropic, openai)")
    ap.add_argument("--model", default=None)
    ap.add_argument("--out", default=str(HERE / "results"))
    args = ap.parse_args()
    seeds = list(range(args.seeds))

    results = [
        await run_config("baseline (rules, no faults)", lambda s: RulePlanner(), 1, [0]),
        await run_config("noisy planner, single attempt", lambda s: NoisyPlanner(RulePlanner(), args.p, s), 1, seeds),
        await run_config("noisy planner + verify/self-correct (max 3)",
                         lambda s: NoisyPlanner(RulePlanner(), args.p, s), 3, seeds),
    ]
    if args.provider:
        llm = make_llm(args.provider, args.model)
        results.append(await run_config(f"LLM planner ({args.provider}) + self-correct",
                                        lambda s: LLMPlanner(llm), 3, [0]))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
    md = to_markdown(results, args.p)
    (out / "results.md").write_text(md + "\n", encoding="utf-8")
    print(md)


if __name__ == "__main__":
    asyncio.run(main())
