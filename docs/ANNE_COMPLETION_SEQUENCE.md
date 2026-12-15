# ANNE — End-to-End Completion Sequence

**Date:** 2026-12-15  
**Canonical repository:** `mgy421977-bit/anne-ai`  
**Status:** Execution order approved; implementation status must be verified from code and tests.

## Objective

Complete and verify the existing ANNE research platform in the exact sequence below. This is an integration, defect-resolution, and end-to-end verification effort — not a feature-expansion programme.

## Mandatory execution order

1. **Multi-stage cognitive processing** — verify the DUY → BAK → GÖR → ANLA → HİSSET → YAP pipeline and its actual runtime transitions.
2. **Persistent and layered memory** — verify Fractal Memory layers, lifecycle, retrieval, provenance, conflict handling, and integration with the cognitive runtime.
3. **Hypothesis generation and evaluation** — verify hypothesis creation, prioritisation, critique, evidence links, and bounded selection.
4. **Evidence and source tracking** — verify provenance, source independence, verification states, uncertainty, stale-evidence invalidation, and claim traceability.
5. **Metacognitive process supervision** — verify assessment of assumptions, unknowns, reasoning limits, review triggers, and anti-self-certification constraints.
6. **Experience recording** — verify canonical cycle traces, structured failures, experience persistence, lineage, and safe promotion rules.
7. **Contextual strategy adaptation** — verify that strategy changes are bounded, context-scoped, measurable, and never treated as truth or authority.
8. **Authority and safety boundaries** — verify fail-closed behaviour, human approval requirements, policy checks, and that learning/retries cannot bypass safety gates.
9. **Re-research and re-evaluation** — verify evidence-gap handling, bounded follow-up research, stale-result invalidation, re-evaluation, and feedback into the next cycle.

## Working rules

- Preserve this order. Do not jump ahead to new features.
- Inspect the actual repository implementation before changing anything.
- Do not assume that a design document means a capability is integrated or operational.
- Classify every finding as **IMPLEMENTED**, **PARTIAL**, **EXPERIMENTAL**, **HYPOTHESIS**, or **MISSING**.
- For each item, record: relevant files/functions, current behaviour, integration gaps, tests, risks, and a measurable exit criterion.
- Fix the smallest verified integration or defect necessary; preserve existing APIs and backward compatibility.
- Do not weaken evidence, ethical, safety, or agency gates.
- Do not claim learning improvement, reliability, or completion without reproducible tests and measurements.
- Do not add new modules or expand architecture unless a blocking gap is demonstrated and separately approved.

## Definition of done

The nine items are complete only when:

1. Each item has a code-backed audit and an explicit status.
2. Required components are connected in the real runtime, not merely present as isolated modules.
3. Unit, integration, regression, and end-to-end tests pass.
4. A traceable test cycle demonstrates the complete path from input through evidence and decision to memory/experience, guarded action or abstention, and a subsequent re-evaluation cycle.
5. Test results, known limitations, and remaining risks are documented.

**First action:** start with item 1 and proceed sequentially. Do not modify code until the relevant audit and test plan for that item are complete.
