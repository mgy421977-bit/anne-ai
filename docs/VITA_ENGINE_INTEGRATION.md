# ANNE ↔ VITA Engine — verified local integration boundary

## Implemented path

The guarded ANNE tool `vita_engine_assess` invokes existing local VITA modules
and wraps their unchanged results with `core.anne_contract_adapter`.

Configure a trusted VITA checkout with `VITA_ENGINE_PATH` or pass
`vita_engine_path` to `AnneAgent`. The integration does not download code,
start a service, or expose a network endpoint.

The cross-repository workflow checks out VITA at pinned commit
`9cc5f7ce9ff53cc410b475f53d02c4152b48b463` and tests the actual guarded ANNE
tool path on Linux and Windows. Tests verify input/result hashes and confirm
that tampering with a result causes contract evaluation to fail.

## Enabled operations from the pinned VITA main snapshot

- `solar_assess`: existing `energy.solar.SolarEngine.calculate_ges`.
- `compliance_assess`: existing `compliance.AssessmentService.assess`, including
  energy-manager threshold screening and the TR ETS readiness pre-check.
- `emission_scope2_electricity_assess`: existing
  `compliance.EmissionEngine.calculate_scope_2_electricity`. Only years and
  grid connections present in the VITA factor table are accepted.

## Explicitly unavailable

- `taxonomy_screen` is rejected. The pinned VITA main snapshot does not expose
  a green-taxonomy engine. Draft branches are not treated as production code.
- Scope 1 fuel emissions are not exposed by this bridge because the pinned
  default factor table does not contain validated factors for those fuels.
- TR ETS pre-check uses the user-supplied `emissions_capacity_tco2e`; it does
  not independently calculate that capacity or issue an official scope/permit
  decision.

## Authority and engineering boundary

Every result is preliminary. ANNE returns `human_review_required=true` and
`authorization=NOT_GRANTED`. The bridge does not issue engineering approval,
legal compliance certification, construction authorization, investment
approval, or execute an external action. Missing catalog/version metadata
remains visible as a review finding rather than being fabricated.

## Validation

- Unit tests cover local checkout validation and allow-list rejection.
- Cross-repository CI runs the real guarded-tool integration on Linux and Windows.
- This CI does not replace a run on the user's configured workstation or
  engineering/legal acceptance of real project data.
