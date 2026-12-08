---
title: Text2cad Agent
emoji: 🔥
colorFrom: indigo
colorTo: purple
sdk: static
pinned: false
short_description: From a sentence to a verified 3D CAD part (LangGraph + MCP)
---

# text2cad-agent: interactive 3D gallery

A LangGraph agent that turns a design request in French or English into a verified 3D CAD part.
CAD tools (CadQuery / OpenCascade) are served over MCP, and an independent geometric verifier checks every part;
failed checks are fed back and the agent re-plans.

- Benchmark: **text2cad-bench**, 50 tasks scored against reference specs (bounding box, holes, fillets, chamfers,
  1 mm minimum wall thickness). Under injected planner faults, self-correction lifts the solve rate from 43 % to 70 %.
- Parts, verification reports and plans shown here are read live from
  [`docs/gallery/`](https://github.com/TechBsf/text2cad-agent/tree/main/docs/gallery) on GitHub.

Source, tests, benchmark and evaluation: [github.com/TechBsf/text2cad-agent](https://github.com/TechBsf/text2cad-agent)

This Space is published automatically from the `space/` folder of the GitHub repository.
