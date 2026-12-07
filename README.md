<p align="center">
  <img src="docs/logo.svg" width="560" alt="text2cad-agent logo">
</p>

<p align="center">
  <a href="https://github.com/TechBsf/text2cad-agent/actions/workflows/ci.yml"><img src="https://github.com/TechBsf/text2cad-agent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <img src="https://img.shields.io/badge/python-3.11%2B-3776AB?logo=python&logoColor=white" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/LangGraph-agent-1C3C3C?logo=langchain&logoColor=white" alt="LangGraph">
  <img src="https://img.shields.io/badge/MCP-tool%20server-6E56CF?logo=modelcontextprotocol&logoColor=white" alt="MCP">
  <img src="https://img.shields.io/badge/CadQuery-OpenCascade-F59E0B?logo=freecad&logoColor=white" alt="CadQuery">
  <img src="https://img.shields.io/badge/Pydantic-structured%20outputs-E92063?logo=pydantic&logoColor=white" alt="Pydantic">
  <img src="https://img.shields.io/badge/tests-18%20passed-2EA44F?logo=pytest&logoColor=white" alt="Tests">
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green" alt="MIT license"></a>
</p>

# text2cad-agent

**A LangGraph agent that turns a design request written in French or English into a verified 3D CAD part (STEP / STL / SVG).**
The CAD kernel (CadQuery / OpenCascade) is exposed to the agent as an **MCP server**, and every generated part goes through an
**independent geometric verifier**. When a check fails, the agent **re-plans from the verifier's feedback** until the part matches the request.

```text
"Plaque de fixation 120x80x10 mm avec 4 trous de 8 mm et des congés de 5 mm"  ->  plate.step  (4/4 checks passed, 1 attempt)
```

| Mounting plate | Flange | Bracket (fillets + chamfers) |
|---|---|---|
| ![plate](docs/plate.svg) | ![flange](docs/flange.svg) | ![bracket](docs/bracket.svg) |

## Why

LLMs are good at understanding a design intent and bad at getting every number right: units, radius vs diameter, a forgotten
feature, a hole placed outside the part. In industrial CAD, a part that is "almost right" is wrong. This project explores an agent
architecture that stays **reliable, controllable and measurable** in spite of these errors:

1. **Structured outputs everywhere**: the LLM never writes free text that is executed. It returns a validated `DesignIntent`,
   then a validated `CadPlan` (Pydantic), i.e. a typed sequence of tool calls.
2. **Tools behind a protocol**: the CAD operations live in an MCP server (`create_box`, `add_holes`, `fillet_edges`, `measure`,
   `export_part`...). The same server can be used by Claude Desktop, an IDE or another agent.
3. **Verify, don't trust**: the verifier compares the *measured geometry* (bounding box, volume, holes, fillets, solid validity)
   with the *intent*, never with the plan. It cannot be fooled by a plan that is consistent with itself but wrong.
4. **Self-correction loop with memory**: failed checks are turned into feedback for the planner; every attempt is kept in the
   graph state and in the trace.
5. **Observability**: each node logs its latency, attempt number and number of MCP tool calls.

## Architecture

```mermaid
flowchart LR
    R[Text request] --> U[understand<br/>LLM -> DesignIntent]
    U --> P[plan<br/>LLM -> CadPlan]
    P --> E[execute<br/>MCP tool calls]
    E --> V[verify<br/>geometric checks]
    V -- all checks pass --> X[export STEP/STL/SVG]
    V -- failed checks as feedback --> P
    V -- max attempts reached --> F[give up + report]
    subgraph MCP server
      T1[create_box / create_cylinder]
      T2[add_holes / fillet_edges / chamfer_edges]
      T3[measure / export_part]
    end
    E <--> T1 & T2 & T3
```

| Module | Role |
|---|---|
| `src/text2cad/agent.py` | LangGraph state machine (understand, plan, execute, verify, export / give_up) |
| `src/text2cad/mcp_server.py` | MCP server exposing the CAD tools (in-process or `stdio`) |
| `src/text2cad/cad_tools.py` | Deterministic CadQuery layer + measurements |
| `src/text2cad/verifier.py` | Independent checks of the part against the intent |
| `src/text2cad/planners.py` | `LLMPlanner` (any LangChain chat model), `RulePlanner` (offline baseline), `NoisyPlanner` (fault injection) |
| `src/text2cad/schema.py` | Pydantic contracts: `DesignIntent`, `CadPlan`, `VerificationReport` |
| `eval/` | 20 FR/EN prompts and the evaluation harness |

## Quickstart

```bash
pip install -e ".[dev,anthropic]"

# offline, deterministic planner (no API key needed)
text2cad "Bride de diamètre 120 mm, épaisseur 15 mm, alésage central de 50 mm et 6 trous de 10 mm" -o out/flange.step

# LLM planner (structured outputs + self-correction)
export ANTHROPIC_API_KEY=...
text2cad "Cover plate 110 x 70 x 4 mm with 4 holes of 4.5 mm and 6 mm fillets" --provider anthropic -o out/cover.stl

# run the CAD tools as a separate MCP process (stdio)
text2cad "Bloc 60x40x30 mm" --stdio
```

The command prints the extracted intent, each attempt, every check and the execution trace as JSON.

### Use the CAD tools from any MCP client

```json
{ "mcpServers": { "text2cad": { "command": "python", "args": ["-m", "text2cad.mcp_server"] } } }
```

## Evaluation

`python eval/run_eval.py` runs the 20 prompts of `eval/prompts.jsonl` (plates, blocks, flanges, washers, spacers; through and
blind holes, bolt circles, fillets, chamfers, cm/mm units, French and English).

To measure what the verify / self-correct loop is worth, `NoisyPlanner` injects the errors LLM planners actually make
(unit confusion, radius given for diameter, dropped feature, off-by-one hole count, swapped axes, hole outside the part),
with probability *p* = 0.4 per plan, over 5 seeds. The verifier is never told which error was injected.

| Configuration | Runs | Success | First-try success | Faults accepted by verifier | Mean attempts | Mean MCP tool calls | p50 latency | p95 latency |
|---|---|---|---|---|---|---|---|---|
| baseline (rules, no faults) | 20 | 100% | 100% | 0 | 1.00 | 4.5 | 34 ms | 56 ms |
| noisy planner, single attempt | 100 | 56% | 56% | 0 | 1.00 | 4.4 | 27 ms | 52 ms |
| noisy planner + verify/self-correct (max 3) | 100 | 94% | 56% | 1 | 1.63 | 7.2 | 45 ms | 118 ms |

* The loop brings success from **56 % to 94 %** at the cost of 1.6 attempts and 7 MCP calls on average, with latency still under ~0.1 s
  for the CAD side.
* The single "fault accepted" case is benign: an extra hole was injected *outside* a 24 mm washer, so it cut nothing and the
  part is geometrically correct.
* Remaining failures are runs where three consecutive plans were corrupted (0.4^3 ≈ 6 %, matching the measured 6 %).

Add `--provider anthropic` (or `openai`) to evaluate a real LLM planner on the same prompts; the numbers above do not include an
LLM run, since they are reproduced in CI without an API key.

## Tests

```bash
pytest -q   # 18 tests: CAD layer, MCP server, parser, agent graph, self-correction from verifier feedback
```

## Limits and next steps

* Prismatic and cylindrical parts only; next: sketches + extrusions, pockets, patterns, multi-body assemblies with mating constraints.
* Multimodal input (a sketch or a photo as an extra modality) and style / company design-rule constraints.
* Multi-agent split: a design-rules agent and a manufacturability agent reviewing the plan before execution.
* LLM-as-a-judge only for what geometry cannot check (naming, intent ambiguity); geometry stays checked by code.

## License

MIT
