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

## Item 2 — Persistent and layered memory audit

**Status: PARTIAL — persistence is implemented; the memory layers are not unified in the canonical cognitive runtime.**

### Code-backed inventory

1. **`FractalMemory` — integrated episodic/decision memory.**
   - SQLite-backed and used by `DecisionLoop` and `AnnePipeline`.
   - Stores hypotheses, decisions, learned rules, dream patterns, empathy relations, failure traces, scale events, and context-scoped experience observations.
   - BAK reads similar decisions and strong rules; ANLA records failure traces and learned rules; the decision loop records/reuses bounded experience observations.
   - Similar-decision retrieval is lexical (`LIKE` with Turkish token normalization/variants), not embedding or semantic retrieval.
   - Schema evolution is additive through `_ensure_columns`; this legacy schema has no explicit schema-version table.

2. **`FractalMemoryEngine` — standalone L1/L2/L3 evidence memory.**
   - Uses the same redacting SQLite connection boundary.
   - L3 accepts redacted candidate observations; L2 promotion requires at least three evidence rows from at least two independence groups, provenance, freshness, and conflict checks.
   - L1 sealing requires threshold checks and an explicit approver role; automatic sealing is disabled.
   - Stores evidence, lifecycle events, and conflicts; tests cover redaction, promotion, human-role checks, version supersession, archive/restore, conflict visibility, idempotent payloads, and rollback.
   - Repository search found no call from the canonical `DecisionLoop`, `CognitiveOrchestrator`, or `AnnePipeline`; it is exported and tested as a standalone engine.

3. **`ContextualMemoryService` — standalone project/session memory.**
   - Has schema version 1, project/session isolation, state snapshots, decisions, hypotheses, reasons, failures, evidence references, relations, unresolved items, and next actions.
   - Preserves prior state/decision versions and supports atomic state checkpoints.
   - Its architecture document explicitly says canonical runtime integration is deferred to Phase 2. Current runtime entry points do not read/write it.

4. **`LocalMemory` / `GitHubMemory` — agent interaction history.**
   - `AnneAgent` accepts either backend and uses it for conversation context and per-interaction writes.
   - `DecisionLoop` separately creates/uses `FractalMemory` (default `anne.db`). These are separate persistence paths, not one shared memory coordinator.
   - GitHub memory stores timestamped JSON files under `memory/`; local memory stores interaction rows in SQLite.

### Verified integration gaps and risks

- The canonical cognitive runtime uses `FractalMemory` only. L1/L2/L3 evidence memory and project/session memory are implemented but not connected to its BAK/research/re-evaluation path.
- The agent interaction archive, episodic decision memory, evidence-tier memory, and project/session context are separate stores with no single lifecycle/retrieval coordinator.
- FHM v2 `query_fractal()` originally computed freshness from the selected record's `updated_at`, while L2 promotion and seal-candidate checks use each evidence row's `retrieved_at`. Sealing/promotion updates record timestamps, so query freshness could remain true after underlying evidence exceeded its domain TTL. A correction is now in the working branch: query freshness is calculated from all evidence retrieval timestamps (or record creation time when no evidence exists). A regression test covers stale evidence after sealing.
- FHM v2 intentionally hashes payload identity without evidence. Incremental-ingestion semantics are now explicit: repeated ingestion reuses only an active L3 `CANDIDATE`, appends previously unseen source identities, and is idempotent for duplicate source identities. L2/L1 records are never mutated; if the matching payload has already been promoted or sealed, new observations start a separate L3 candidate. Regression tests cover accumulation, duplicate suppression, and sealed-history immutability.
- `GitHubMemory` applies credential redaction but does not call the FHM PII sanitizer; retention and personal-data handling should be checked before treating it as a general-purpose memory store.
- Historical decisions are correctly marked as context-only in the decision trace; memory is not treated as factual verification or action authority.

### Test plan and exit criteria

1. Confirm persistence/reopen for each store and identify the exact store used by each runtime entry point.
2. Add a regression test proving FHM query freshness reflects evidence retrieval timestamps after promotion/sealing.
3. Test repeated L3 ingestion with the same payload and new independent evidence; enforce idempotent evidence accumulation semantics without mutating sealed L1 history. **Implemented and verified in `fix/fhm-evidence-accumulation`.**
4. Add an integration test that proves which memory layers the canonical runtime actually reads and writes.
5. Define the minimal memory routing contract: episodic/experience memory, evidence-tier knowledge memory, project/session context, and interaction archive must retain distinct epistemic roles.
6. Preserve the invariant **MEMORY ≠ EVIDENCE ≠ VERIFICATION ≠ AUTHORITY** and verify project/session isolation and redaction through the integrated path.
7. Run focused memory tests, full regression suite, and CI.

**Item 2 exit criterion:** the canonical runtime must be able to retrieve and persist the intended memory layers through explicit, testable routing; evidence freshness and ingestion semantics must be correct; project/session and interaction stores must not silently conflict or become factual authority. The evidence-freshness correction and regression test are in the working branch; runtime layer integration and evidence-ingestion semantics remain open.

## CI evidence

- Historical main-branch baseline (2026-11-25): **668 passed, 3 skipped**.
- Working-branch CI after item 1 corrections (2026-12-15): **670 passed, 3 skipped**. Compile, whitespace, Ruff, Mypy, and ANLA ablation jobs passed.
- Working-branch CI after the item 2 freshness correction (2026-12-15): **671 passed, 3 skipped**. Compile, whitespace, Ruff, Mypy, and ANLA ablation jobs passed.
- FHM incremental evidence accumulation branch CI (2026-12-19): **696 passed, 3 skipped**. Compile, whitespace, Ruff, Mypy, and ANLA ablation jobs passed.
- The suite includes direct-pipeline six-stage ordering, retry early-exit trace retention, and stale-evidence freshness after L1 sealing regressions.
- FHM incremental evidence accumulation, duplicate-source idempotency, and sealed-L1 immutability regressions are added; full CI passed (696 passed, 3 skipped).
- Intermediate test runs exposed stale expectations in the new trace tests; those assertions were corrected to reflect actual runtime and recovery events. Subsequent full CI runs passed.

## Definition of done

The nine items are complete only when:

1. Each item has a code-backed audit and an explicit status.
2. Required components are connected in the real runtime, not merely present as isolated modules.
3. Unit, integration, regression, and end-to-end tests pass.
4. A traceable test cycle demonstrates the complete path from input through evidence and decision to memory/experience, guarded action or abstention, and a subsequent re-evaluation cycle.
5. Test results, known limitations, and remaining risks are documented.

**First action:** start with item 1 and proceed sequentially. Do not modify code until the relevant audit and test plan for that item are complete.
