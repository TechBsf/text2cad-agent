"""text2cad-bench: 50 CAD requests scored against reference specs.

    python bench/run_bench.py                                   # offline configurations (CI)
    python bench/run_bench.py --llm mistral:mistral-large-latest --llm openai:gpt-4o-mini

Each run ends in one of five outcomes:
  pass            part built and it matches the reference spec
  correct_reject  out-of-scope request, and the agent refused it (or could not read it)
  flagged_fail    the agent failed and said so (gave up, or could not read the request)
  silent_fail     the agent returned a part as a success, but the part is wrong      <- the costly one
  false_accept    out-of-scope request, and the agent returned a part anyway         <- also costly

Failures are traced back to a cause:
  understanding   the extracted intent differs from the reference (field list kept), or the request was not read
  planning        intent right, but no plan passed the checks (layout, feature order...)
  execution       a CAD tool raised an error
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from mcp import Client

from text2cad.agent import CadAgent
from text2cad.mcp_server import server
from text2cad.planners import LLMPlanner, NoisyPlanner, RulePlanner, make_llm
from text2cad.schema import DesignIntent
from text2cad.scoring import gold_report, intent_diff, reward

HERE = Path(__file__).parent
logging.getLogger("mcp").setLevel(logging.CRITICAL)  # tool errors are expected under fault injection


def load_tasks() -> list[dict]:
    return [json.loads(x) for x in (HERE / "tasks.jsonl").read_text(encoding="utf-8").splitlines() if x]


def score_run(task: dict, st: dict | None, exc: Exception | None) -> dict:
    gold = DesignIntent(**task["gold"]) if task["gold"] else None
    status = "error" if st is None else st["status"]
    row = {"id": task["id"], "tier": task["tier"], "tags": task["tags"], "status": status,
           "attempts": len(st["attempts_log"]) if st else 0, "reward": 0.0, "failed_checks": [], "intent_diff": [],
           "cause": None, "error": f"{type(exc).__name__}: {exc}"[:200] if exc else None}
    if gold is None:  # out of scope
        row["outcome"] = {"success": "false_accept", "failed": "flagged_fail"}.get(status, "correct_reject")
        row["reward"] = 1.0 if row["outcome"] == "correct_reject" else 0.0
        if row["outcome"] == "false_accept":
            row["cause"] = "understanding"
        return row
    if st is None or status == "rejected":
        row.update(outcome="flagged_fail", cause="understanding")
        return row
    row["intent_diff"] = intent_diff(st["intent"], gold)
    rep = gold_report(gold, st.get("measurement"), st.get("execution_error"))
    row["reward"] = round(reward(rep), 3)
    row["failed_checks"] = [c.name for c in rep.checks if not c.passed]
    ok = rep.passed and status == "success"
    if ok:
        row["outcome"] = "pass"
    else:
        row["outcome"] = "silent_fail" if status == "success" else "flagged_fail"
        row["cause"] = ("understanding" if row["intent_diff"] else
                        "execution" if st.get("execution_error") else "planning")
    return row


async def run_config(name: str, make_planner, max_attempts: int, seeds: list[int]) -> dict:
    tasks, rows = load_tasks(), []
    async with Client(server) as client:
        for seed in seeds:
            for t in tasks:
                agent = CadAgent(make_planner(seed), client, max_attempts=max_attempts)
                t0, st, exc = time.perf_counter(), None, None
                try:
                    st = await agent.run(t["request"])
                except Exception as e:  # request not understood, LLM/validation error
                    exc = e
                row = score_run(t, st, exc)
                row.update(seed=seed, ms=round((time.perf_counter() - t0) * 1000, 1),
                           tool_calls=sum(e.get("tool_calls", 0) for e in st["trace"]) if st else 0)
                rows.append(row)
    return summarize(name, rows)


def summarize(name: str, rows: list[dict]) -> dict:
    n = len(rows)
    oc = Counter(r["outcome"] for r in rows)
    by_tier = defaultdict(list)
    for r in rows:
        by_tier[r["tier"]].append(r["outcome"] in ("pass", "correct_reject"))
    ok_rows = [r for r in rows if r["outcome"] == "pass"]
    return {
        "config": name, "runs": n,
        "solved": (oc["pass"] + oc["correct_reject"]) / n,
        "pass_at_1": sum(r["attempts"] == 1 for r in ok_rows) / n,
        "silent_fail": (oc["silent_fail"] + oc["false_accept"]) / n,
        "flagged_fail": oc["flagged_fail"] / n,
        "mean_reward": statistics.mean(r["reward"] for r in rows),
        "mean_attempts_when_solved": statistics.mean(r["attempts"] for r in ok_rows) if ok_rows else 0,
        "by_tier": {k: sum(v) / len(v) for k, v in by_tier.items()},
        "outcomes": dict(oc),
        "causes": dict(Counter(r["cause"] for r in rows if r["cause"])),
        "rows": rows,
    }


TIERS = ("basic", "standard", "hard", "out_of_scope")


def to_markdown(results: list[dict]) -> str:
    out = ["| Configuration | Runs | Solved | Accepted on 1st attempt | Silent failures | Flagged failures | Mean reward | "
           + " | ".join(t.replace("_", " ") for t in TIERS) + " |",
           "|---|---|---|---|---|---|---|" + "---|" * len(TIERS)]
    for r in results:
        out.append(f"| {r['config']} | {r['runs']} | {r['solved']:.0%} | {r['pass_at_1']:.0%} | {r['silent_fail']:.0%} | "
                   f"{r['flagged_fail']:.0%} | {r['mean_reward']:.2f} | "
                   + " | ".join(f"{r['by_tier'].get(t, 0):.0%}" for t in TIERS) + " |")
    out.append("\nFailure causes (all runs): " + "; ".join(
        f"**{r['config']}**: " + (", ".join(f"{k} {v}" for k, v in sorted(r["causes"].items())) or "none") for r in results))
    return "\n".join(out)


def failure_table(result: dict) -> str:
    tasks = {t["id"]: t for t in load_tasks()}
    out = ["| Task | Tier | Request | Outcome | Cause | Detail |", "|---|---|---|---|---|---|"]
    seen = set()
    for r in result["rows"]:
        if r["outcome"] in ("pass", "correct_reject") or r["id"] in seen:
            continue
        seen.add(r["id"])
        detail = (f"intent differs on: {', '.join(r['intent_diff'])}" if r["intent_diff"] else
                  f"failed checks: {', '.join(r['failed_checks'])}" if r["failed_checks"] else (r["error"] or "part returned for an unsupported request"))
        out.append(f"| {r['id']} | {r['tier']} | {tasks[r['id']]['request']} | {r['outcome']} | {r['cause']} | {detail} |")
    return "\n".join(out)


async def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=3, help="seeds for the fault-injection configurations")
    ap.add_argument("--p", type=float, default=0.4)
    ap.add_argument("--llm", action="append", default=[], help="provider:model, e.g. mistral:mistral-large-latest (repeatable)")
    ap.add_argument("--no-offline", action="store_true", help="only run the --llm configurations")
    ap.add_argument("--out", default=str(HERE / "results"))
    args = ap.parse_args()
    seeds = list(range(args.seeds))

    results = []
    if not args.no_offline:
        results += [
            await run_config("rule-based parser + verify/self-correct", lambda s: RulePlanner(), 3, [0]),
            await run_config(f"rule-based + injected faults (p={args.p}), 1 attempt",
                             lambda s: NoisyPlanner(RulePlanner(), args.p, s), 1, seeds),
            await run_config(f"rule-based + injected faults (p={args.p}) + verify/self-correct",
                             lambda s: NoisyPlanner(RulePlanner(), args.p, s), 3, seeds),
        ]
    for spec in args.llm:
        provider, _, model = spec.partition(":")
        llm = make_llm(provider, model or None)
        results.append(await run_config(f"{provider} {model}".strip() + " + verify/self-correct",
                                        lambda s, llm=llm: LLMPlanner(llm), 3, [0]))

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    for r in results:
        slug = "".join(c if c.isalnum() else "-" for c in r["config"].lower()).strip("-")[:60]
        (out / f"{slug}.json").write_text(json.dumps(r, indent=2, ensure_ascii=False), encoding="utf-8")
    md = to_markdown(results)
    md += "\n\n### Failures of the first configuration\n\n" + failure_table(results[0]) if results else ""
    (out / ("results.md" if not args.no_offline else "results_llm.md")).write_text(md + "\n", encoding="utf-8")
    print(md)


if __name__ == "__main__":
    asyncio.run(main())
