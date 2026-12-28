# Experience Promotion Governance — Design Proposal

**Date:** 2026-12-28  
**Status:** DESIGN ONLY — NOT IMPLEMENTED  
**Depends on:** PR #202 (Verified Experience Gate)  
**Baseline:** `main` at `6762d918691880ac47c016a21cdea9127e6a9318`, with the selector gate from PR #202 layered on top.

## 1. Purpose

Define a narrow, auditable process for deciding whether an existing experience observation may be reused by exact-context strategy selection.

This proposal does not implement promotion, change producers, alter factual verification, enable cross-context transfer, or grant action authority. Its purpose is to specify the contract before any runtime code is written.

## 2. Existing verified facts

Repository inspection confirms:

- `ExperienceLearner.from_trace` constructs observations with `safe_to_reuse=False`.
- `MitosExperienceAdapter.to_experience` also constructs observations with `safe_to_reuse=False`.
- `Experience` carries source cycle ID, outcome, failure class, strategy, lesson, factual status, explicit context, parent cycle and lineage, plus language-corroboration metadata.
- SQLite `experience_observations` persists these fields, but has no first-class promotion decision/provenance record.
- PR #202 adds a fail-closed selector condition requiring both `safe_to_reuse is True` and normalized `factual_status == VERIFIED`.

Consequently, current producers cannot make their own observations reusable. This is intentional.

## 3. Core invariants

1. **Observation is immutable evidence history.** Promotion must not rewrite the original outcome, factual status, source cycle, or evidence.
2. **Verification and reuse permission are separate.** A VERIFIED status is necessary but not sufficient for reuse.
3. **Promotion is explicit and attributable.** Only a designated human approval event may authorize reuse.
4. **Fail closed.** Missing, malformed, revoked, stale, or mismatched approval means non-reusable.
5. **Exact-context only.** Initial scope is the original exact context fingerprint; no semantic similarity or cross-context transfer.
6. **No authority escalation.** Promotion cannot authorize tools, external actions, execution, spending, communications, or policy overrides.
7. **No model self-approval.** Model confidence, repeated success, popularity, or automated scoring cannot create approval.
8. **Revocable and auditable.** Revocation must take effect on subsequent selection and preserve the historical decision trail.

## 4. Proposed lifecycle

`OBSERVED → EVIDENCE_REVIEW → APPROVAL_PENDING → PROMOTED`

Alternative terminal/holding states:

- `REJECTED`
- `REVOKED`
- `EXPIRED`
- `INELIGIBLE`

Only `PROMOTED` with a valid, current approval record can produce an effective reusable view. The underlying observation remains unchanged.

### Eligibility checks before approval

- factual status is exactly VERIFIED after normalization;
- source observation and source cycle can be resolved;
- evidence references/provenance are present and reviewable;
- outcome and prediction/observation distinction are retained;
- context fingerprint is explicit and non-empty;
- no unresolved contradiction or known invalidation is attached;
- the reviewer is authorized for the relevant scope.

An eligibility pass only permits a human review request. It does not itself promote.

## 5. Approval record contract

Proposed logical record (field names are illustrative, not a committed schema):

| Field | Meaning |
|---|---|
| promotion_id | Unique immutable decision ID |
| source_cycle_id | Exact observation being reviewed |
| observation_digest | Stable digest of reviewed observation/evidence snapshot |
| context_fingerprint | Exact context approved for |
| factual_status_at_review | Snapshot; must be VERIFIED |
| evidence_refs | Source identifiers, URLs or artifact references |
| evidence_digest | Digest/version of reviewed evidence bundle |
| reviewer_id | Authenticated human identity |
| reviewer_role | Authorization scope at decision time |
| decision | APPROVE / REJECT / REVOKE |
| rationale | Human-readable reason |
| decided_at | Trusted timestamp |
| expires_at | Optional expiry |
| supersedes_promotion_id | Prior decision being superseded, if any |

The record should be append-only. Corrections create a superseding event; they do not erase history.

## 6. Effective reuse predicate

A record is reusable only when every condition is true:

- source observation exists and its digest matches the reviewed snapshot;
- source factual status remains VERIFIED;
- explicit context fingerprint matches exactly;
- a valid APPROVE event exists for that observation and context;
- reviewer identity and role were authorized at decision time;
- approval is not expired or revoked;
- no superseding rejection/revocation exists;
- all required provenance fields are present.

The selector must consume an effective read-only view. It must not trust a writable boolean supplied by a producer or model.

## 7. Revocation and invalidation

Revoke or invalidate reuse when:

- evidence is withdrawn, superseded, or found unreliable;
- factual status is downgraded;
- observation/evidence digest no longer matches;
- approval expires;
- reviewer authorization is invalidated under the governing policy;
- a material context change is detected;
- a contradiction materially undermines the lesson.

Revocation disables future reuse but does not delete the observation or audit events. Historical decisions should remain explainable against the approval state that existed at that time.

## 8. Security and abuse cases

Tests must cover:

- producer attempts to set `safe_to_reuse=True` without approval;
- model-generated or fabricated reviewer identity;
- missing/empty evidence references;
- approval for one observation replayed against another;
- approval for one context replayed against another;
- changed observation after approval;
- duplicate/replayed approval event;
- expired approval;
- revocation after promotion;
- factual status downgrade after promotion;
- conflicting approvals and superseding events;
- unauthorized reviewer role;
- malformed or unavailable audit store.

All failure cases must resolve to non-reusable.

## 9. Minimal integration proposal (future implementation only)

Prefer a small promotion service and append-only approval store over modifying the cognitive architecture.

- Producers continue to create non-reusable observations.
- A review interface/service reads an observation and assembles provenance.
- An authenticated human submits APPROVE/REJECT/REVOKE.
- The promotion service validates authorization and writes an immutable event.
- A read-only resolver computes effective reuse eligibility.
- The existing selector remains the final exact-context gate and requires VERIFIED plus effective reuse permission.

Do not introduce a generic event bus, autonomous agent, new cognitive stage, or broad memory rewrite for this feature.

## 10. Acceptance criteria for a future implementation PR

- No producer can self-promote.
- No model output can serve as human approval.
- Approval binds to immutable observation/evidence digests and exact context.
- Audit events are append-only and attributable.
- Revocation and expiry are enforced on reads.
- All failure paths fail closed.
- Factual status and action authorization remain independent.
- Existing exact-context and bounded-selection behavior remains unchanged.
- Tests demonstrate zero unauthorized promotions and zero cross-context reuse.
- End-to-end tests cover approval, selection, revocation, restart persistence and audit reconstruction.

## 11. Open policy decisions

These must be settled before implementation:

1. Which authenticated identities/roles may approve?
2. Is one reviewer sufficient, or is dual approval required for selected domains?
3. Which evidence types are acceptable, and what minimum provenance is mandatory?
4. Should approval expire by default, and what is the default validity period?
5. Who may revoke, and what is the appeal/re-review path?
6. Is the first release strictly local/operator-only, or does it require a multi-user authorization model?

Until these are decided, no runtime promotion implementation should be started.

## 12. Explicit non-goals

- Automatically upgrading UNVERIFIED to VERIFIED.
- Inferring truth from repeated success or model confidence.
- Cross-context or semantic transfer.
- Updating beliefs/rules as facts without separate verification.
- Tool execution or external action authorization.
- Self-modifying code or architecture expansion.

**Decision requested:** review this design and settle the open policy questions before authorizing a separate implementation proposal.
