# Cognitive Gear Review — ANNE / CGL

**Date:** 2026-12-27
**Target baseline:** `main` at `6762d918691880ac47c016a21cdea9127e6a9318`
**Review branch:** `research/cognitive-gear-review-20261227`
**Purpose:** Independent technical review and bounded integration plan. This document does not modify runtime behavior.

## 1. Repository authority

The canonical research platform is `mgy421977-bit/anne-ai`. The repository README identifies:
- `anne-ai`: canonical research platform;
- `anne-core`: installable core library;
- `anne`: frozen legacy line;
- `mother-gpt`: separate application scaffold.

Do not transplant a standalone prototype over the existing platform or rewrite existing cognitive components.

## 2. Existing implementation found

Relevant components already exist:
- `src/anne/core/cognitive_cycle.py`: typed cycle, observations, predictions, outcomes, prediction errors, learning updates and action authorization state.
- `src/anne/core/global_workspace.py`: bounded competitive workspace with salience, confidence, novelty and risk scoring.
- `src/anne/core/cognitive_orchestrator.py`: guarded executive pipeline, bounded recovery and explicit safety/agency checks.
- `src/anne/core/decision_loop.py`: canonical entry point, contextual memory retrieval, experience history and adaptive learning handoff.
- `src/anne/core/fractal_loop.py`: bounded recursive/reframing loop with depth/iteration budgets.
- `src/anne/learning/adaptive_learning.py`: gap detection, experience extraction, metacognition, strategy adaptation/recovery, exact-context strategy selection.
- `src/anne/learning/contextual_strategy.py`: exact explicit-context selection; historical success does not infer truth, causality or authority.
- `src/anne/learning/mitos_experience.py`: only completed MITOS outcomes become non-authoritative experience.
- `src/anne/memory/fractal_memory.py`: persistent contextual and experience records; a separate FHM v2 API handles tiered evidence-governed memory.
- Tests already cover second-cycle learning handoff, exact-context isolation, MITOS outcome boundary, memory persistence, critic loop and metacognitive feedback.

Architecture document `docs/architecture/ANNE_SYSTEM_DESIGN_V1.md` already states that subsystems may operate concurrently and publish candidate states into the Global Cognitive Workspace. It also describes the experience loop:
HYPOTHESIS → PREDICTION → TEST → OBSERVATION → PREDICTION ERROR → EXPERIENCE RECORD → RULE/BELIEF/STRATEGY UPDATE → TRANSFER TEST.

## 3. Actual gap to examine (do not assume)

The current workspace primitive is a bounded scored list, not yet a demonstrated event-driven bidirectional scheduler. The cognitive architecture describes concurrent subsystem proposals, but the available workspace file alone does not demonstrate:
- event subscriptions / selective wake-up;
- conflict-triggered reverse activation;
- dependency-targeted re-evaluation;
- convergence / oscillation control beyond existing budgets;
- measurable cross-gear benefit versus existing serial/linear orchestration.

Do not label these gaps as absent across the entire repository until you have searched the full source and tests at the pinned commit.

## 4. Review questions

1. Map the actual call graph for GlobalWorkspace, FractalThinkingLoop, DecisionLoop, AdaptiveLearningCoordinator, MITOS handoff, FractalMemory and CycleTrace.
2. Determine which stages/subsystems already run concurrently and which only exchange sequential return values.
3. Identify whether GlobalWorkspace is consumed by the live runtime or only tested as a standalone primitive.
4. Trace a failed verification from source to targeted re-evaluation; determine whether it selectively reactivates dependencies or restarts a broader loop.
5. Demonstrate persistent second-cycle learning after constructing a fresh DecisionLoop instance (process-restart simulation).
6. Check whether learned strategy guidance affects future behavior only within exact explicit context, and whether facts/evidence/authority remain independent.
7. Find missing tests for opposing feedback, repeated conflict, loop termination, resource bounds, ordering determinism, stale observations, and rollback.
8. Check existing test/CI status from GitHub Actions; do not infer full CI success from a workflow that runs only Dependabot.

## 5. Proposed bounded first experiment: CGL-01

Use existing components only. A first deterministic regression fixture has now been added in `tests/test_decision_loop_learning_handoff.py` (`test_decision_loop_reuses_persisted_learning_after_fresh_runtime`). It writes an exact-context observation through one `DecisionLoop`, constructs a second instance against the same SQLite file, and checks that the second instance changes the strategy to `seek_fresh_independent_evidence` while the experience remains non-authoritative (`safe_to_reuse=False`). This is a process-restart simulation using stubbed orchestration/critic components, not a live model or production-process experiment.

The first paired retrieval-control regression is now implemented in `tests/test_decision_loop_learning_handoff.py` (`test_decision_loop_persisted_learning_beats_retrieval_disabled_control`). Both arms seed the same synthetic evidence-gap observation, then construct a fresh runtime against the same SQLite database. The control arm disables only `get_experience_observations`; the enabled arm changes strategy to `seek_fresh_independent_evidence` and hands off to bounded research, while the control retains the baseline strategy and REVIEW decision. A second regression (`test_decision_loop_persisted_learning_remains_isolated_after_restart`) verifies exact-context isolation across fresh runtime instances.

These are deterministic, stubbed regression tests. An additional five-replica test checks identical bounded handoff outcomes across independent SQLite databases, while asserting that the experience remains UNVERIFIED, non-reusable, and does not execute the enclosing REVIEW result. A related-context test changes freshness and source-count conditions under the same task key and confirms exact-condition mismatch blocks transfer. These are reproducibility and transfer-boundary regressions—not stochastic multi-seed benchmarks, live-model experiments, or proof of general learning. The following broader evaluation remains open:
- Repeat across multiple deterministic fixtures/seeds and record reproducibility.
- Measure correct experience recall and strategy adaptation accuracy.
- Keep cross-context leakage, false VERIFIED promotion, and unauthorized action acceptance at zero.
- Measure conflict resolution, redundant reactivation, mean/max iterations, latency, and activated subsystem counts.
- Add a related-task transfer test before describing the behavior as generalizable learning.

Metrics:
- correct experience recall;
- strategy adaptation correctness;
- cross-context leakage (must be zero);
- false promotion to VERIFIED (must be zero);
- unauthorized action acceptance (must be zero);
- conflict resolution rate;
- redundant reactivation count;
- mean/max iterations and latency;
- reproducibility across fresh runtime instances.

A stored observation alone is not proof of learning. Require a measurable future behavior change and a related-task transfer test before calling it learning.

## 6. Design constraints

- Preserve the current six-stage cognitive protocol and existing interfaces.
- Do not create a replacement architecture or rename ANNE/NOEMA in code as part of this task.
- Do not add a generic message bus if existing components can satisfy the required interaction.
- Do not allow MITOS, memory, or a model to grant external action authority.
- Keep predictions, observations, simulations, verified facts and hypotheses distinct.
- Keep exact-context isolation and human approval boundaries.
- Bound every feedback cycle by iteration, time and resource budgets.
- Make all changes in this review branch; never push to `main`.
- Prefer tests and an evidence-backed gap report before implementation.
- If implementation is justified, make the smallest additive change and submit a draft PR for human review. Do not merge.

## 7. Required deliverables from independent reviewer

A. Architecture/call-graph map with source paths and line references.
B. Verified implemented-vs-experimental-vs-missing matrix.
C. Test gap list, ranked by risk.
D. Reproducible CGL-01 test proposal and initial fresh-runtime persistence regression test (synthetic/stubbed).
E. If code changes are made: branch diff, test commands/output, known limitations and draft PR URL.

## 8. Baseline cautions

The README and roadmap describe a research platform, not AGI or proven general learning. The strategy adaptation benchmark is synthetic/deterministic and does not demonstrate causal understanding or transfer to unseen tasks. Maintain these limitations in all reports.
