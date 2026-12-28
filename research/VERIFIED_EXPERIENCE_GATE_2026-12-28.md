# Verified Experience Gate — 2026-12-28

## Scope

This change closes the evidence-quality gap in `ContextualStrategySelector` only. It does not change experience extraction, MITOS status, persistence, action authorization, or cross-context transfer.

## Eligibility rule

A historical experience contributes to contextual strategy scoring only when both conditions hold:

1. `safe_to_reuse is True`
2. `factual_status.strip().upper() == "VERIFIED"`

The checks are conjunctive and fail closed. Exact context fingerprint and allowed-strategy matching remain unchanged. Non-eligible observations are omitted from candidate counts, success rates, failure rates, and source-cycle lists.

## Why both checks are required

- `factual_status == VERIFIED` alone is insufficient: the observation may be factually verified but still explicitly marked non-reusable.
- `safe_to_reuse is True` alone is insufficient: reuse permission must not turn an unverified outcome into evidence.
- Neither field grants execution authority or proves causal learning.

## Compatibility and operational consequence

Current `ExperienceLearner` and `MitosExperienceAdapter` construct observations with `safe_to_reuse=False`. Therefore, their records will not influence contextual selection under this gate, including records whose factual status is VERIFIED. This is an intentional fail-closed behavior until a separately governed component can explicitly mark an observation reusable. This PR does not invent that approval mechanism or change producers to set the flag.

Existing unit fixtures that represent eligible observations now explicitly default to VERIFIED and reusable; dedicated negative tests cover each half of the gate independently.

## Validation limits

- Unit tests verify eligibility filtering and unchanged exact-context behavior.
- This does not establish the correctness of the upstream verification process.
- This does not introduce human approval, cross-context transfer, or execution authority.
- A future reusable-experience promotion mechanism requires a separate design, explicit provenance, auditable approval, and tests.
