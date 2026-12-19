# ANNE ↔ VITA Engine — verified local integration boundary

## Implemented path

The guarded ANNE tool `vita_engine_assess` invokes the real local VITA
`energy.solar.SolarEngine.calculate_ges` implementation and wraps its unchanged
result with `core.anne_contract_adapter`.

Configure a trusted VITA Engine checkout with `VITA_ENGINE_PATH` or pass
`vita_engine_path` to `AnneAgent`. The integration does not download code,
start a service, or expose a network endpoint.

The current stable VITA main snapshot is pinned in the cross-repository CI
workflow. The integration test calls the guarded ANNE tool, checks the real
calculation output and both SHA-256 hashes, then tampers with the result and
confirms that VITA contract evaluation fails closed.

## Current operation scope

Only `solar_assess` is enabled because this is the deterministic operation
available in the pinned VITA main snapshot. Carbon, TR ETS and taxonomy
operations are intentionally rejected by this bridge until their corresponding
VITA implementation and callable adapter are merged and tested. Do not infer
that those operations are connected merely because draft branches exist.

## Authority and engineering boundary

Every result is a preliminary estimate. ANNE returns
`human_review_required=true` and `authorization=NOT_GRANTED`. The bridge
does not issue engineering approval, authorize construction, approve an
investment, or execute an external action. Missing catalog/version metadata
remains visible as a review finding rather than being fabricated.

## Validation

- Unit tests cover local checkout validation and allow-list rejection.
- Cross-repository CI checks out a pinned VITA commit and runs the actual ANNE
  guarded-tool path on Linux and Windows.
- This CI does not replace a run on the user's configured Windows workstation
  or engineering acceptance of a real project input.
