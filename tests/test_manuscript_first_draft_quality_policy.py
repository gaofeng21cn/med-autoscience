from __future__ import annotations

import json
from pathlib import Path

from med_autoscience.authority_handlers._generation_manifest import (
    FIRST_DRAFT_QUALITY_DISPOSITION_STATUSES,
    FIRST_DRAFT_QUALITY_ROUTE_PRIORITY,
    FIRST_DRAFT_VALIDATION_DESIGNS,
    PROFESSIONAL_MANUSCRIPT_SKILL_ROLES,
)


ROOT = Path(__file__).resolve().parents[1]
POLICY_REF = "contracts/manuscript_first_draft_quality_policy.json"


def _load(relative_path: str) -> dict[str, object]:
    return json.loads((ROOT / relative_path).read_text(encoding="utf-8"))


def _read(relative_path: str) -> str:
    return (ROOT / relative_path).read_text(encoding="utf-8")


def test_prediction_model_first_draft_contract_preserves_current_semantics() -> None:
    policy = _load(POLICY_REF)
    prediction = policy["prediction_model_first_draft"]
    generation_schema = _load(
        "contracts/schemas/v2/mas-evidence-generation-manifest.schema.json"
    )
    application_schema = generation_schema["$defs"][
        "first_draft_quality_application"
    ]

    assert policy["version"] == "mas-manuscript-first-draft-quality-policy.v5"
    assert set(prediction["supported_validation_designs"]) == (
        set(FIRST_DRAFT_VALIDATION_DESIGNS) - {"not_applicable"}
    )
    assert set(
        application_schema["properties"]["validation_design"]["enum"]
    ) == set(FIRST_DRAFT_VALIDATION_DESIGNS)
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


def test_v2_application_and_skill_receipts_are_exact_and_readback_visible() -> None:
    policy = _load(POLICY_REF)
    generation_schema = _load(
        "contracts/schemas/v2/mas-evidence-generation-manifest.schema.json"
    )
    output_schema = _load(
        "contracts/schemas/v2/mas-paper-mission-authority.output.schema.json"
    )

    base = policy["base_first_draft_contract"]
    assert base["current_application_schema_version"] == 2
    assert base["legacy_application_schema_version_read_compatible"] is True
    assert base["legacy_application_cannot_satisfy_current_first_draft_ready"] is True
    assert base[
        "current_selected_build_requires_scholar_v2_semantic_policy_bindings"
    ] is True
    assert base[
        "legacy_v2_without_selected_build_preserves_exact_owner_receipt_abi"
    ] is True
    assert set(base["candidate_disposition_statuses"]) == set(
        FIRST_DRAFT_QUALITY_DISPOSITION_STATUSES
    )
    assert base["candidate_disposition_requires_exact_ref_when"] == [
        "satisfied",
        "route_back_required",
    ]
    assert base["current_applicable_candidate_ref_minimum_size_bytes"] == 1
    assert policy["progress_and_quality"]["route_priority"] == list(
        FIRST_DRAFT_QUALITY_ROUTE_PRIORITY
    )
    invariants = policy["cross_stage_generation_invariants"]
    assert invariants["candidate_adjudicator_acceptance_required_for_clinical_identity"] is True
    assert invariants[
        "selected_build_dependency_currentness_requires_expanded_sealed_owner_receipt"
    ] is True
    assert invariants[
        "selected_build_currentness_applies_to_every_paper_mission_request"
    ] is True
    assert invariants[
        "frozen_reviewer_response_replacement_requires_new_revision_generation"
    ] is True
    assert invariants[
        "external_synthesis_must_bind_original_frozen_response_bytes"
    ] is True
    assert invariants[
        "independently_reviewed_response_requires_current_manifest_independent_reviewer_receipt"
    ] is True
    assert invariants["professional_payloads_remain_owned_by"] == "mas-scholar-skills"

    source_authority = policy["professional_skill_source_authority"]
    assert source_authority == {
        "package_id": "mas-scholar-skills",
        "package_version": "0.2.22",
        "source_commit": "0c7f523c36222a9a3f08572dcead58e7b2953686",
        "content_lock": {
            "algorithm": "sha256",
            "canonicalization": "ordered_path_length_file_length_bytes",
            "digest": (
                "sha256:89234c47e7663fad4313fd5171cac7e7763fbbe0ec13d5dff"
                "0ae0b7ff3a04f21"
            ),
        },
        "bound_quality_contract_sections": [
            "cross_stage_generation_invariants",
            "initial_draft_evidence_integrity_requirements",
        ],
        "source_can_issue_mas_authority": False,
    }

    invocation_schema = generation_schema["$defs"][
        "professional_manuscript_skill_invocation"
    ]
    disposition_schema = generation_schema["$defs"][
        "first_draft_candidate_disposition"
    ]
    assert set(
        disposition_schema["properties"]["earliest_route_back_owner"]["enum"]
    ) == {None, *FIRST_DRAFT_QUALITY_ROUTE_PRIORITY}
    assert set(invocation_schema["properties"]["skill_id"]["enum"]) == set(
        PROFESSIONAL_MANUSCRIPT_SKILL_ROLES
    )
    v2_invocation_rule = next(
        rule
        for rule in invocation_schema["allOf"]
        if rule["if"]["properties"]["schema_version"]["const"] == 2
    )
    assert set(v2_invocation_rule["then"]["required"]) == {
        "invocation_ref",
        "receipt_ref",
        "input_artifact_bindings",
    }

    invocation_contract = policy["professional_invocation_contract"]
    assert invocation_contract[
        "missing_duplicate_legacy_or_orphan_semantic_invocation_fails_closed"
    ] is True
    assert set(invocation_contract["semantic_policy_ids"]) == {
        "scholarskills_medical_initial_draft_preflight.v3",
        "scholarskills_medical_initial_draft_preflight.v2",
        "scholarskills_linked_prediction_performance.v3",
    }
    assert invocation_contract["umbrella_policy_validators"] == {
        "active_reference_currentness": "audit_active_reference_currentness",
        "display_render_integrity": "validate_display_render_integrity",
    }
    assert invocation_contract["external_skill_receipt_is_candidate_not_authority"] is True

    owner_receipt = output_schema["$defs"]["owner_receipt"]
    assert "professional_skill_receipt_projection" in owner_receipt["required"]
    projection = owner_receipt["properties"]["professional_skill_receipt_projection"]
    assert set(projection["items"]["required"]) == {
        "skill_id",
        "target_id",
        "invocation_ref",
        "receipt_ref",
    }


def test_effective_authoring_surfaces_consume_current_first_draft_contract() -> None:
    manifest = _load("agent/stages/manifest.json")
    authoring = next(
        stage for stage in manifest["stages"] if stage["stage_id"] == "manuscript_authoring"
    )
    assert (ROOT / authoring["policy_ref"]).is_file()
    assert (ROOT / authoring["prompt_ref"]).is_file()
