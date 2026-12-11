---
title: text2cad-agent live demo
emoji: 🛠️
colorFrom: indigo
colorTo: purple
sdk: gradio
sdk_version: 6.33.0
app_file: app.py
pinned: true
license: mit
short_description: Type a sentence, get a verified 3D CAD part (LangGraph+MCP)
---

# text2cad-agent: live demo

Type a design request in French or English and get a 3D CAD part (STEP + STL) checked by an independent geometric verifier.
A LangGraph agent extracts the design intent, plans CAD tool calls served over MCP (CadQuery / OpenCascade), measures the part
and re-plans from the failed checks. Tick "Inject a fault" to watch the self-correction loop.

The planner is a free Groq-hosted LLM; if it is unavailable the demo falls back to the offline rule-based planner.

Source, tests and the 50-task benchmark: [github.com/TechBsf/text2cad-agent](https://github.com/TechBsf/text2cad-agent).
This Space is deployed automatically from the `demo/` folder of the repository.
