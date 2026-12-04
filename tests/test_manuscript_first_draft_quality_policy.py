from __future__ import annotations

import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
POLICY_REF = "contracts/manuscript_first_draft_quality_policy.json"


def _load(relative_path: str) -> dict[str, object]:
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


def test_prediction_model_first_draft_contract_preserves_current_semantics() -> None:
    policy = _load(POLICY_REF)
    prediction = policy["prediction_model_first_draft"]

    assert policy["version"] == "mas-manuscript-first-draft-quality-policy.v5"
    assert set(prediction["supported_validation_designs"]) == {
        "development_only",
        "internal_validation",
        "internal_external",
        "external_validation",
    }
    assert prediction[
        "external_transportability_skill_may_be_required_for_internal_validation"
    ] is False
    assert prediction[
        "external_transportability_skill_may_be_required_for_internal_external"
    ] is False
    assert "linked_prediction_performance_ref" in prediction["required_candidate_refs"]
    assert "active_reference_currentness_ref" in policy["base_first_draft_contract"][
        "required_upstream_candidate_refs"
    ]
    assert "author_stance_integrity_ref" in policy["base_first_draft_contract"][
        "required_authoring_candidate_refs"
    ]
    assert set(
        policy["base_first_draft_contract"]["conditional_authoring_candidate_refs"][
            "reader_pdf"
        ]
    ) == {
        "document_display_scope_coverage_ref",
        "display_render_integrity_ref",
    }

    adequacy = prediction["model_complexity_and_sparse_event_adequacy"]
    ph_contract = adequacy["conditional_evidence"]["ph_assessment_ref"]
    nonlinearity = adequacy["conditional_evidence"][
        "nonlinearity_assessment_ref"
    ]
    assert "ph_assessment_applicability" in adequacy["must_bind"]
    assert ph_contract["applicability_field"] == "ph_assessment_applicability"
    assert ph_contract["applicability_values"] == [
        "required",
        "not_applicable_with_reason",
    ]
    assert ph_contract["required_when"] == (
        "ph_assessment_applicability_is_required"
    )
    assert ph_contract["model_family_text_inference_allowed"] is False
    assert nonlinearity["required_when"] == "continuous_predictor_count_is_positive"

    horizon = prediction["fixed_horizon_risk_semantics"]
    assert horizon["recorded_event_count_fraction_role"] == (
        "descriptive_count_fraction_not_risk_estimate"
    )
    assert horizon[
        "binary_event_fraction_may_be_called_observed_risk_with_early_censoring"
    ] is False
    assert {
        "censored_before_horizon_count",
        "independent_censoring_assumption",
        "survey_weighting_boundary",
    }.issubset(horizon["must_bind"])

    decision_curve = prediction["decision_curve_validity"]
    assert {
        "calibration_basis_ref",
        "calibration_basis_status",
        "uncertainty_method",
        "uncertainty_interval_ref",
        "analysis_set_policy",
        "clinical_action_scenarios",
    }.issubset(decision_curve["must_bind"])
    assert decision_curve["clinical_action_scenarios_required_count"] == 1
    assert decision_curve["unverified_calibration_basis_disposition"] == (
        "route_back_required"
    )

    table_one = prediction["baseline_table_traceability"]
    assert {
        "variable_level_denominator",
        "missingness_count_and_percent",
        "standardized_mean_difference",
        "source_numeric_trace",
    }.issubset(table_one["must_bind"])
    display = prediction["document_display_scope_coverage"]
    assert {
        "composed_paper_pdf_exact_ref",
        "page_render_or_page_hash_evidence",
    }.issubset(display["must_bind"])
    assert display["successful_render_exit_proves_display_quality"] is False


def test_v2_application_and_skill_policy_bindings_stay_aligned_with_manifest() -> None:
    policy = _load(POLICY_REF)
    manifest = _load("agent/stages/manifest.json")
    authoring = next(
        stage for stage in manifest["stages"] if stage["stage_id"] == "manuscript_authoring"
    )
    routing = authoring["stage_contract_extension"][
        "first_draft_professional_skill_routing"
    ]

    base = policy["base_first_draft_contract"]
    assert base["current_application_schema_version"] == 2
    assert base["candidate_disposition_statuses"] == routing[
        "candidate_disposition_statuses"
    ]
    assert policy["progress_and_quality"]["route_priority"] == routing["route_priority"]
    assert policy["cross_stage_generation_invariants"][
        "professional_payloads_remain_owned_by"
    ] == "mas-scholar-skills"

    invocation_contract = policy["professional_invocation_contract"]
    assert invocation_contract["external_skill_receipt_is_candidate_not_authority"] is True
    assert (ROOT / authoring["policy_ref"]).is_file()
    assert (ROOT / authoring["prompt_ref"]).is_file()
