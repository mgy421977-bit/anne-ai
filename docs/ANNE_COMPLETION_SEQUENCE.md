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

## Item 1 — Multi-stage cognitive processing audit

**Final status: COMPLETE (scope: six-stage execution order and truthful runtime trace).**

### Code-backed findings

- `src/anne/core/pipeline.py` implements separate `duy`, `bak`, `gor`, `anla`, `hisset`, and `yap` functions over a shared `CognitiveState`.
- `src/anne/core/cognitive_orchestrator.py` is the executive path: FailFast, DUY, BAK, ambiguity boundary, MITOS candidate generation, candidate selection, then GÖR, ANLA, HİSSET (conditional), and YAP.
- `src/anne/core/decision_loop.py` routes ordinary and cognitive calls through the orchestrator; `run_cognitive` exposes the executive path directly.
- `src/anne/core/cognitive_state.py` carries state for all six named stages.
- `src/anne/desktop.py` renders stage completion from the orchestrator's `stage_trace`.

### Verified defect

The orchestrator previously pre-populated its trace with GÖR, MITOS, and SELECT before those operations ran. A rejected candidate selection therefore returned a trace claiming GÖR had executed, even though `pipeline.gor()` is only called after successful selection. The trace also reported GÖR before MITOS/SELECT despite the actual call order being MITOS generation → SELECT → GÖR.

### Minimal correction applied

- Append each stage to the trace only at its actual execution point.
- Keep early-abort traces limited to stages that actually ran.
- Preserve the full chronological trace across retry and early-exit paths instead of truncating it to the first four entries.
- Update success/rejection trace tests and add direct-pipeline and retry-trace regression tests.

### Remaining integration gap (carried to item 3)

The canonical orchestrator currently calls `pipeline.gor(state, [hypothesis])` with only the already-selected candidate. Thus the GÖR stage is present and executed, but the canonical path does not expose the full candidate set to GÖR for comparative attention. This is carried forward to item 3 (hypothesis generation/evaluation) and does not block item 1's execution-order and trace-accuracy exit criteria.

### Test plan and exit criteria

1. Test successful orchestration: trace order reflects actual execution and includes all stages that ran.
2. Test selection rejection: trace ends at SELECT and contains neither GÖR nor downstream stages.
3. Test ambiguity clarification/abstention: trace ends at AMBIGUITY; MITOS and later stages are absent.
4. Test FailFast rejection: no cognitive stage is recorded after FAIL_FAST.
5. Test ANLA rejection: HİSSET is omitted when its precondition is not met; YAP is recorded as the guarded decision stage.
6. Test direct `AnnePipeline.run_with_fail_fast` path and canonical `DecisionLoop` path for equivalent gate ordering.
7. Run the focused test set, then the full regression suite and CI.

**Item 1 exit criterion:** stage traces must be generated from actual execution events, all early exits must be truthful, and both direct and canonical paths must preserve the required cognitive and safety ordering. The full item remains PARTIAL until the direct/canonical path tests and GÖR integration boundary are verified.

## CI evidence

- Historical main-branch baseline (2026-11-25): **668 passed, 3 skipped**.
- Working-branch CI (2026-12-15): **670 passed, 3 skipped**. Compile, whitespace, Ruff, Mypy, and ANLA ablation jobs all passed.
- The suite includes the new direct-pipeline six-stage ordering test and the retry early-exit full-trace regression test.
- An intermediate run exposed an incomplete expected trace in the new retry test; the test was corrected to include the recovery events (`FAILURE`, `CLASSIFY`, `REFRAME`, `RETRY_GATE`). The subsequent full CI run passed.

## Definition of done

The nine items are complete only when:

1. Each item has a code-backed audit and an explicit status.
2. Required components are connected in the real runtime, not merely present as isolated modules.
3. Unit, integration, regression, and end-to-end tests pass.
4. A traceable test cycle demonstrates the complete path from input through evidence and decision to memory/experience, guarded action or abstention, and a subsequent re-evaluation cycle.
5. Test results, known limitations, and remaining risks are documented.

**First action:** start with item 1 and proceed sequentially. Do not modify code until the relevant audit and test plan for that item are complete.
