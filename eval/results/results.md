| Configuration | Runs | Success | First-try success | Faults accepted by verifier | Mean attempts | Mean MCP tool calls | p50 latency | p95 latency |
|---|---|---|---|---|---|---|---|---|
| baseline (rules, no faults) | 20 | 100% | 100% | 0 | 1.00 | 4.5 | 36 ms | 51 ms |
| noisy planner, single attempt | 100 | 56% | 56% | 0 | 1.00 | 4.4 | 29 ms | 60 ms |
| noisy planner + verify/self-correct (max 3) | 100 | 94% | 56% | 1 | 1.63 | 7.2 | 44 ms | 107 ms |

Fault-injection probability per plan: p = 0.4.
