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

### Comparative attention correction

The canonical orchestrator now passes the selected MITOS candidate first and the remaining generated candidates to GÖR. GÖR keeps ANNE's selected candidate as its attention focus, compares the complete set for the lowest-probability alternatives, preserves every candidate below the low-probability threshold, and records a bounded comparison summary in the cognitive state. Regression coverage verifies the full candidate count, selected focus, and low-probability preservation.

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
- FHM v2 hashes payload identity without evidence. `ingest_l3()` now accumulates distinct source evidence across calls on mutable L3 CANDIDATE and L2 VERIFIED records. Stable source identity prevents repeated retrievals from inflating independent-evidence counts; a later retrieval refreshes that source's `retrieved_at`. SEALED L1 history is immutable: genuinely new evidence starts a separate L3 candidate, while re-ingesting only already-recorded evidence remains idempotent. Regression tests cover incremental promotion, deduplication, retrieval refresh, L2 accumulation, sealed-L1 immutability, and transaction rollback.
- `GitHubMemory` applies credential redaction but does not call the FHM PII sanitizer; retention and personal-data handling should be checked before treating it as a general-purpose memory store.
- Historical decisions are correctly marked as context-only in the decision trace; memory is not treated as factual verification or action authority.

### Test plan and exit criteria

1. Confirm persistence/reopen for each store and identify the exact store used by each runtime entry point.
2. Add a regression test proving FHM query freshness reflects evidence retrieval timestamps after promotion/sealing.
3. Test repeated L3 ingestion with the same payload and new independent evidence; define and enforce idempotent evidence accumulation semantics without mutating sealed L1 history.
4. Add an integration test that proves which memory layers the canonical runtime actually reads and writes.
5. Define the minimal memory routing contract: episodic/experience memory, evidence-tier knowledge memory, project/session context, and interaction archive must retain distinct epistemic roles.
6. Preserve the invariant **MEMORY ≠ EVIDENCE ≠ VERIFICATION ≠ AUTHORITY** and verify project/session isolation and redaction through the integrated path.
7. Run focused memory tests, full regression suite, and CI.

**Item 2 exit criterion:** the canonical runtime must be able to retrieve and persist the intended memory layers through explicit, testable routing; evidence freshness and ingestion semantics must be correct; project/session and interaction stores must not silently conflict or become factual authority. The evidence-freshness correction and regression test are in the working branch; runtime layer integration and evidence-ingestion semantics remain open.

## CI evidence

- Historical main-branch baseline (2026-11-25): **668 passed, 3 skipped**.
- Working-branch CI after item 1 corrections (2026-12-15): **670 passed, 3 skipped**. Compile, whitespace, Ruff, Mypy, and ANLA ablation jobs passed.
- Working-branch CI after the item 2 freshness correction (2026-12-15): **671 passed, 3 skipped**. Compile, whitespace, Ruff, Mypy, and ANLA ablation jobs passed.
- The suite includes direct-pipeline six-stage ordering, retry early-exit trace retention, and stale-evidence freshness after L1 sealing regressions.
- Intermediate test runs exposed stale expectations in the new trace tests; those assertions were corrected to reflect actual runtime and recovery events. Subsequent full CI runs passed.

## Definition of done

The nine items are complete only when:

1. Each item has a code-backed audit and an explicit status.
2. Required components are connected in the real runtime, not merely present as isolated modules.
3. Unit, integration, regression, and end-to-end tests pass.
4. A traceable test cycle demonstrates the complete path from input through evidence and decision to memory/experience, guarded action or abstention, and a subsequent re-evaluation cycle.
5. Test results, known limitations, and remaining risks are documented.

**First action:** start with item 1 and proceed sequentially. Do not modify code until the relevant audit and test plan for that item are complete.


---

## Independent repository audit addendum — 2026-12-19

**Audit scope:** read-only source review, test/CI inspection, and integration-path review of the repository snapshot available on 2026-12-19. This addendum records acceptance requirements; it does not certify production readiness. No local-machine execution, live VITA end-to-end run, real Kaggle worker run, or external penetration test was performed.

**Release posture:** **RESEARCH PREVIEW — NOT V1.0 ACCEPTED.** A green CI run is necessary but not sufficient for V1.0. The latest inspected CI run reported 694 passed and 3 skipped; compile/integrity, Ruff, Mypy (144 source files), and the configured ANLA ablation job passed. These results establish the tested repository state only, not full runtime integration or production security.

### Current status against the nine completion areas

| # | Area | Audit status | Acceptance focus |
|---|---|---|---|
| 1 | Multi-stage cognitive processing | PARTIAL | Six-stage path exists; GÖR does not receive the complete candidate set for comparative attention on the canonical path. Preserve truthful chronological stage traces. |
| 2 | Persistent and layered memory | PARTIAL | Episodic memory is used by the canonical runtime; FHM L1/L2/L3 and contextual project/session memory remain separate. Correct incremental evidence-ingestion semantics. |
| 3 | Hypothesis generation and evaluation | PARTIAL | MITOS candidate generation/selection exists; prove candidate comparison, critique, evidence linkage, and bounded selection on the canonical path. |
| 4 | Evidence and source tracking | PARTIAL | Provenance exists, but source independence, evidence accumulation, freshness, and claim-level verification need end-to-end proof. |
| 5 | Metacognitive supervision | PARTIAL | Traces and process observability exist; independent self-assessment and calibrated review triggers are not yet demonstrated. |
| 6 | Experience recording | PARTIAL | Trace and experience stores exist; demonstrate one canonical, persistent, replayable cycle across the runtime. |
| 7 | Contextual strategy adaptation | PARTIAL | Some bounded mechanisms exist; no reproducible measured improvement or safe promotion evidence has been established. |
| 8 | Authority and safety boundaries | IMPLEMENTED AT CODE/TEST LEVEL; EMPIRICAL VALIDATION OPEN | Approval/authorization gates exist. Security testing and adversarial validation remain required; code presence is not a security certification. |
| 9 | Re-research and re-evaluation | PARTIAL | Bounded research exists, but the complete evidence-gap → follow-up research → re-evaluation → experience update loop is not proven. |

### Blocking findings and acceptance gates

#### Gate A — P0: harden outbound web research before enabling untrusted research destinations

**Finding:** `src/anne/learning/web_research_transport.py` uses `urllib.request.urlopen()` and reads the response body without a configured maximum. The search adapters in `src/anne/learning/web_research.py` can fetch result URLs supplied by external search pages. The reviewed path did not demonstrate adequate scheme/host/IP validation or redirect-destination revalidation.

**Acceptance criteria:**
1. Permit only HTTP and HTTPS.
2. Resolve and reject loopback, private, link-local, reserved, and otherwise non-public destination addresses; defend against DNS rebinding by validating the address actually connected to.
3. Revalidate every redirect destination, with a strict redirect limit.
4. Enforce a hard response-byte limit while streaming; do not read an unbounded body into memory.
5. Apply explicit connect/read timeouts and acceptable content-type/response handling.
6. Add adversarial tests for private IPv4/IPv6, localhost aliases, redirect-to-private, DNS rebinding where testable, oversized responses, unsupported schemes, and malformed URLs.
7. Demonstrate the tests fail against the vulnerable behavior and pass after the minimal fix.

**Exit evidence:** focused security tests, full CI, and a documented threat-model note. Do not describe this as a completed penetration test.

#### Gate B — P1: make evidence-memory ingestion and freshness semantics correct

**Finding:** the reviewed FHM L3 identity path can return an existing record for the same domain/key/payload before adding newly supplied evidence. Repeated incremental ingestion may therefore fail to accumulate independent sources.

**Acceptance criteria:**
1. Define idempotency separately for observation identity and evidence identity.
2. Re-ingesting an existing observation with a genuinely new evidence item must add that evidence exactly once.
3. Duplicate evidence must remain idempotent.
4. New evidence must not silently rewrite sealed L1 history; preserve lifecycle/version rules.
5. Freshness must be calculated from evidence retrieval timestamps (or a documented fallback when no evidence exists), not made artificially fresh by promotion/sealing timestamps.
6. Test independent-source counts, duplicate ingestion, stale evidence after promotion/sealing, conflicts, rollback, and sealed-record immutability.

#### Gate C — P1: close the canonical research-runtime gap

**Finding:** ordinary questions use the canonical decision/orchestration path, while the reviewed MITOS research route proceeds through the text research client and web researcher into FHM separately. The research path does not demonstrate the same canonical DecisionLoop, EvidenceGate, and metacognitive trace path. The current web researcher ranks and combines retrieved snippets; it should not be represented as a complete research-synthesis engine.

**Acceptance criteria:**
1. Route research requests through the existing canonical orchestration and authorization boundaries without creating a parallel cognitive architecture.
2. Preserve source provenance, claim-to-source links, uncertainty, and the full execution trace.
3. Keep retrieval/ranking distinct from synthesis and verification; label each operation honestly.
4. Ensure research cannot bypass fail-fast, EvidenceGate, POV-GATE where applicable, or human approval.
5. Test ordinary and research requests through the same traceable runtime contract, including abstention and evidence-gap paths.

#### Gate D — P1: prove VITA contract execution in the real runtime

**Finding:** the VITA result contract contains useful deterministic metadata and approval boundaries, but the reviewed code did not establish a production runtime path that executes VITA calculations, builds the contract, validates it through POV-GATE, and returns the result to ANNE for human review.

**Acceptance criteria:**
1. Demonstrate one real, deterministic VITA calculation through the existing runtime.
2. Verify input/result hashes, engine and catalog versions, assumptions, warnings, units, and trace lineage.
3. Pass the result through POV-GATE and preserve explicit NOT_GRANTED / human-approval semantics.
4. Reject missing, stale, malformed, or hash-mismatched results.
5. Produce a reproducible integration test and retain its input/output fixtures.
6. Do not equate a PASS result with engineering approval or authorization.

#### Gate E — P1: correct hybrid-compute verification claims

**Finding:** the reviewed Kaggle result verifier checks that the returned input hash matches the submitted package and computes an output hash. This does not authenticate the worker or prove output correctness.

**Acceptance criteria:**
1. Until worker identity and result integrity are independently authenticated, label the state as input/package match, not verified computation.
2. Do not claim that a matching input hash proves output correctness.
3. If remote execution is retained, define an authenticated worker/result protocol, replay protection, provenance, and deterministic validation where possible.
4. Add tampering, replay, wrong-input, malformed-result, and worker-identity tests.
5. If no real Kaggle API/worker execution is available, document the integration as a package/prototype boundary rather than a live distributed-compute capability.

#### Gate F — P1: make ANLA evidence match its claims

**Finding:** the configured ablation is a small fixed fixture using a heuristic score, not a real model-generated, end-to-end evaluation. Its result cannot establish production hallucination reduction or generalization.

**Acceptance criteria:**
1. Retain the current fixture as a unit/heuristic regression test.
2. Label the result as fixture-level ablation, not a production hallucination metric.
3. Add a separately versioned, held-out evaluation set with documented sampling and labels before making broader efficacy claims.
4. Report false positives, false negatives, false blocks, abstentions, and confidence intervals where sample size permits.
5. Keep benchmark data, scoring rules, and run artifacts reproducible.

#### Gate G — P1/P2: prove the remaining cognitive and learning loop

**Acceptance criteria:**
1. GÖR receives the candidate set required for comparative attention; test selection quality and trace accuracy without bypassing MITOS or safety gates.
2. Demonstrate metacognitive checks against explicit assumptions, unknowns, and review triggers.
3. Persist one complete cycle with trace lineage and recoverable failure/abstention state.
4. Demonstrate contextual strategy changes are bounded and measured against a fixed baseline; no improvement claim without repeatable evidence.
5. Demonstrate evidence-gap detection, bounded re-research, stale-evidence invalidation, re-evaluation, and next-cycle feedback.
6. Keep memory, evidence, verification, and authority as distinct concepts.

#### Gate H — P2: reconcile documentation and release metadata

**Acceptance criteria:**
1. Update `ROADMAP.md` to match the actual repository state and this completion sequence.
2. Resolve the contradictory COMPLETE/PARTIAL wording in item 1 and any similar status contradictions.
3. Align `pyproject.toml` package version and project URLs with the canonical repository and actual release policy.
4. Add a release checklist that distinguishes tests passed, runtime paths exercised, security checks performed, and external integrations actually run.
5. Do not label v1.0 complete until every mandatory exit criterion below is met.

### Required evidence package for every item

For each of the nine items, attach or link:
- exact commit SHA and relevant source paths/functions;
- test names and reproducible commands;
- before/after behavior for defect fixes;
- integration trace or fixture demonstrating the real path;
- known limitations, residual risks, and explicit non-claims;
- status chosen only from IMPLEMENTED, PARTIAL, EXPERIMENTAL, HYPOTHESIS, or MISSING.

### Execution order and change-control rules

1. Address Gate A (P0 web-research transport security) before enabling arbitrary external research fetching.
2. Continue the existing nine-item sequence in order; use Gates B–G as cross-cutting acceptance requirements for their relevant items.
3. Resolve documentation/release metadata under Gate H after implementation facts are stable.
4. Keep changes minimal and within the existing architecture. No new features, modules, agents, or architecture expansion.
5. Prefer a focused branch and reviewable pull request for each logically independent correction. Do not merge unrelated open PRs as a shortcut.
6. Never weaken EvidenceGate, POV-GATE, fail-fast, AgencyGate, human approval, or authorization semantics to make a test pass.
7. A green CI run alone does not satisfy an integration or end-to-end acceptance criterion.

### V1.0 release decision

V1.0 may be considered only after:
- all nine items meet their measurable exit criteria;
- P0 security gate is closed with adversarial regression tests;
- canonical research and VITA paths are demonstrated end-to-end;
- hybrid-compute and ANLA claims accurately match their evidence;
- full regression CI passes on the release candidate;
- a real installation/run procedure is completed on the declared target environment;
- known limitations and residual risks are published.

**Current decision (2026-12-19): NOT ACCEPTED FOR V1.0. Keep the project labelled Research Preview until the above evidence exists.**


## Execution status record — 2026-12-19

This record supplements the acceptance criteria above; it does not mark v1.0 accepted.

| Gate | Status in open PR | Reproducible evidence | Remaining limitation |
|---|---|---|---|
| A — outbound research security | IMPLEMENTED for the built-in transport in PR #170 | 712 passed, 3 skipped; Ruff, mypy, integrity and Windows provider-safety checks green | Agent-Reach/Patchright are explicit opt-in external processes whose egress is not controlled by this transport. No external pentest. |
| B — FHM ingestion/freshness | IMPLEMENTED in PR #172 | 717 passed, 2 skipped | FHM evidence memory is still not unified with all canonical episodic/project memory stores. |
| C — canonical research route | IMPLEMENTATION IN PROGRESS in PR #175 | DecisionLoop, EvidenceGate, supplied evidence, trace and bounded follow-up are covered by regression tests; final CI pending | WebResearcher output is an extractive evidence summary, not a full generative research synthesis engine. |
| D — VITA runtime contract | PARTIAL in PR #174 | Actual VITA solar, TR ETS pre-check and Scope 2 engines: 4/4 Linux and 4/4 Windows; full ANNE suite 721 passed, 6 skipped | No POV-GATE implementation was found; contract integrity checks do not prove physical/mathematical/industrial correctness. Taxonomy screening is intentionally unsupported by the pinned VITA main snapshot. |
| E — hybrid compute | IMPLEMENTED as honest non-verification semantics in PR #170 | Tests assert input match/output hash and `verified is False` | No authenticated Kaggle worker, live remote execution or output-correctness proof. |
| F — ANLA efficacy | PARTIAL | Fixture and heuristic ablation run in CI; output is explicitly labelled a scaffold | No held-out model-generated evaluation or production hallucination-reduction metric. |
| G — cognitive/learning loop | PARTIAL | GÖR comparative attention is implemented in PR #172; MITOS trace path is in PR #175 | No measured strategy-learning gain or complete persisted end-to-end cycle across all memory stores. |
| H — documentation/release metadata | PARTIAL | Canonical repository URLs corrected; roadmap date and evidence snapshot updated | Package remains 0.1.0 Research Preview; no release is published and v1.0 criteria remain open. |

### Change-control and deployment facts

- PR #170, #172, #174 and #175 are stacked and unmerged; no change has been merged to `main` by this execution.
- PR #173 was closed as superseded by PR #172 to avoid parallel FHM implementations.
- The VITA cross-repository workflow uses pinned commit `9cc5f7ce9ff53cc410b475f53d02c4152b48b463`.
- GitHub Actions Linux/Windows success does not equal installation or acceptance on the user's workstation.
- No physical/industrial validation, legal compliance certification, external penetration test, or live Kaggle worker authentication is claimed.

**Release decision remains: NOT ACCEPTED FOR V1.0.**
