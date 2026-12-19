# ANNE v0.1.0 — Research Preview

**Status:** Research preview — no AGI / no production reliability claim

## Included

- Six-stage cognitive pipeline (DUY…YAP / HEAR…ACT)
- EthicCore with operational axiom weights
- FractalMemory (SQLite) including Structured Failure Traces (SFT)
- **FHM v2** (merged 2026-11-25, `e538d97`): versioned L1, evidence provenance, conflict-aware query
- ANLA heuristic Semantic Validation Layer with hard-contradiction cap
- Ablation scaffold + **n=30** micro-fixture results under `benchmarks/results/`
- System card, decision logs, MatrAIx external-only assessment, roadmap
- Repo hygiene: runtime `anne.db` untracked; obsolete one-off branch-cleanup scripts removed (see `chore/repo-hygiene`)

## Not included / not claimed

- AGI, consciousness, or solved hallucination
- Published superiority on standard LLM benchmarks
- MatrAIx integration
- Formal Context Acquisition Layer at HEAR
- Full unification of FractalMemoryEngine / ContextualMemoryService into the canonical cognitive runtime (still PARTIAL)

## Reproduce ablation

```bash
pip install -e ".[dev]"
python benchmarks/scripts/run_anla_ablation.py
```

## License

Apache-2.0
