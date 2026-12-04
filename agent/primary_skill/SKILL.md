---
name: med-autoscience
description: Use when Codex needs MedAutoScience (MAS) to plan, conduct, review, or publish medical research, including research questions, study design, cohorts and endpoints, evidence synthesis, bounded analysis, scientific figures/tables, manuscript writing, quality review, and publication handoff. Do not use for patient-specific diagnosis, treatment, triage, or emergency advice; medical grant applications; or generic Office formatting without a research objective.
---

# MedAutoScience

Canonical OPL Agent id is `mas`; `med-autoscience` is the package/plugin Skill locator. Operate MAS through OPL-generated interfaces while MAS retains medical, evidence, artifact, quality, and publication authority.

## Admission

- Admit MAS only when the requested outcome is medical research or a research artifact tied to an identifiable study, evidence question, dataset/cohort, manuscript, or publication package.
- Do not route patient-specific clinical-care requests to MAS. Keep diagnosis, treatment choice, dosing, triage, and emergency guidance outside this research Agent and direct the user to appropriate clinical care when needed.
- Route funding-call strategy and grant application authoring to MAG. Route generic slides to RCA and generic document formatting to the relevant document capability unless the work is subordinate to a MAS research artifact.
- Bind the current research objective, source/data cohort, study/workspace identity, accepted upstream refs, and intended claim before selecting an action. Do not infer scientific readiness from file presence or package/runtime status.

## Action Routing

Choose the earliest unresolved owning Stage action from the installed OPL-generated interface:

- `direction_and_route_selection`: define or repair the research question, route, feasibility, and governing assumptions.
- `baseline_and_evidence_setup`: establish the protocol/method baseline, evidence/source map, cohort/phenotype, endpoints, governance, and analysis readiness.
- `bounded_analysis_campaign`: execute a bounded, reproducible analysis against an accepted design and frozen inputs.
- `manuscript_authoring`: write or materially revise the scientific manuscript and its display artifacts from current evidence refs.
- `review_and_quality_gate`: run independent scientific, statistical, evidence-integrity, reference, figure/table, or manuscript review.
- `finalize_and_publication_handoff`: assemble the final publication handoff after current review evidence and explicit human submission authority.

`qualification_work_item_provisioning_authority_evaluate`, `study_lifecycle_reactivation_authority_evaluate`, `candidate_admission_authority_evaluate`, `build_dependency_currentness_authority_evaluate`, and `paper_mission_authority_evaluate` are internal registry-bound authority actions. They have no public CLI, MCP, Skill, product-entry, OpenAI, or AI SDK route and must not be invoked as user actions.

## Default Workflow

1. Select one public action from the research intent and current accepted refs; do not begin with package lifecycle or environment commands when the user asked for research work.
2. For an inactive study receiving an explicit manuscript-revision instruction, first persist durable user-instruction evidence and a `reviewer_revision` intake that binds the full checklist, independent review packet, first owning Stage, and allowed revision scope. Use the hosted lifecycle admission flow; runtime activity alone never reactivates MAS business truth.
3. Preserve one OPL StageRun lineage and exact source/data/artifact refs while Codex routes among declared MAS stages.
4. Use the installed `mas-scholar-skills` capability package for focused medical methods. Acquire another external Skill only for a named or demonstrated coverage gap after provenance, permissions, data/credential scope, and compatibility review.
5. For every initial draft, apply the MAS-owned `initial_draft_evidence_integrity_requirements` in `contracts/manuscript_first_draft_quality_policy.json` at their declared earliest Stage owners. Missing or unresolved requirements are quality debt and cannot be hidden by prose, Skill output, render success, or runtime completion.
   - Write as the manuscript authors. Route scientific evidence gaps back, but preserve the ideal manuscript structure for author-supplied objective facts and insert the minimum local `[AUTHOR INPUT: ...]` annotation. Bind every annotation and its derived To-Do projection through one `author_stance_integrity_ref`; keep pending author facts as local annotations or quality debt, not workflow explanations in the manuscript.
6. For analysis/display work, follow the task environment routing in `agent/skills/medical_research_execution.md`: select the actual dependency profiles, then use `opl env run` to prepare or reuse uv/Python and renv/R environments. Read display template `requirement_profile_ids` from the installed Scholar provider and repeat `--requirement-profile-id` for their union. Do not install packages ad hoc or prepare every command. Bind `OPL_ENV_EXECUTION_ID` and `OPL_ENV_MANIFEST_REF` to results; environment records support traceability, while scientific freezing and medical/publication quality remain MAS-owned.
7. Separate producing and independent reviewer/auditor invocations, task records, and receipts before closing a formal quality gate.
8. Freeze one candidate after bounded previews, then run complete export, exact-byte inventory, and affected independent review once for that candidate.

## Quality And Hard Stops

- Treat raw/partial artifacts, negative or null results, failed attempts, review findings, and no-output diagnostics as route context. A consumable delta may advance as `completed_with_quality_debt`.
- Do not edit `submission/` or launch a Stage from a paused, delivered-paused, or stopped business projection. Reactivation requires a current MAS receipt plus matching OPL all-or-rollback materialization receipt; neither a Temporal-running signal nor provider completion is sufficient.
- A qualification-only work item may prove Full VM identity and lifecycle transport only. It never authorizes a Stage body, business action, publication, or submission, even after its MAS provisioning receipt and matching OPL materialization receipt are current.
- Retry, review, and repair limits are quality budgets. Exhaustion preserves the best evidence-bearing artifact and closes quality, publication, export, and submission-ready claims; it does not create an infinite stage loop.
- Negative findings remain evidence. Preserve lineage and route back to the owning hypothesis, cohort/data, endpoint, analysis design, writing, or review stage instead of optimizing for a positive result.
- For new or materially repaired paper-facing figures, use `medical-figure-design`; use `medical-figure-style` for final visual QA and `medical-figure-composer` only for separately assembled panels.
- Only executor unavailability, wrong-target identity/currentness, real authority/safety/credential boundaries, irreversible action, protected data/material, or an explicit human decision may hard-stop progress.

## Output Expectations

- Return the selected public action and Stage, exact research/source/data/artifact refs, methods or analysis outputs, review/authority refs, typed blockers, remaining quality debt, and the next owning Stage.
- Match every scientific claim to its evidence class and locator. Do not promote external Skill output, preview/cache evidence, runtime receipts, generated descriptors, or provider completion into MAS authority.
- Name artifact maturity precisely: plan, frozen baseline, bounded analysis result, manuscript draft, review finding, publication handoff candidate, or owner-authorized final handoff.
- Preserve MAS-owned owner receipts and publication/submission authority; OPL may transport and persist refs but cannot author medical truth or sign those decisions.

## References

- `contracts/action_catalog.json`
- `agent/stages/manifest.json`
- `contracts/artifact_iteration_efficiency_policy.json`
- `contracts/runtime_environment_requirements.json`
- `contracts/domain_handler_registry.json`

## Durable Knowledge And Workspace Memory

Inspect authorized workspace knowledge sources via `opl workspace sources list`
and capture a frozen snapshot via `opl workspace snapshot --workspace <wsId>
--stage-run <srId> [--source <srcId>]` (or via `opld` `workspace.sources.*` /
`workspace.snapshot`). Hosted StageRuns bind the same frozen selection for
producer, reviewer and repair roles. Cite consumed knowledge IDs, scopes,
content kinds and digests; do not re-read mutable bodies between roles.

Product methods live in `agent/knowledge/`, indexed by
`agent/stages/manifest.json`. Owner/team policies, disease-topic
lessons and Study decisions retain one canonical body in their authorized
Obsidian, Markdown or project source. Without an external library, existing
workspace `shared/memory/` and Study `memory/` or `state/` directories can hold
those bodies. Source bindings belong to the Profile/Workspace, not the Agent
package. Do not copy a second editable body or require an intermediate full
Markdown projection. `scope` identifies product, owner, topic or project;
`content_kind` independently identifies mechanism, policy, state or decision.

Read authorized workspace sources directly from disk so user edits in Obsidian or Markdown take effect immediately (`drifted` is non-blocking cache refresh metadata); exclude only explicitly revoked sources. Preserve their historical context only when explicitly allowed.
Missing optional topic lessons do not block independent research work;
missing required study evidence or policies block the dependent judgment.
Re-check authorized workspace sources (`opl workspace sources list`) and refresh
or re-inspect the snapshot (`opl workspace snapshot --workspace <wsId>
--stage-run <srId>`) before the corresponding research mutation or external
action to check critical constraints and authorization again. A snapshot cannot
renew revoked access.

A research result becomes reusable knowledge only after the appropriate owner
accepts its evidence and scope. An update proposal contains `source_refs`,
`target_scope: {kind, id}`, `content_kind`, `proposed_rule_or_mechanism`,
`evidence_class` and `review_requirement`. Use the common owner-reviewed
writeback path to the original body; a concurrent edit requires reconciliation.
Private content is not automatically promoted into the Agent package. OPL
owns binding, version checks, snapshots and mechanical application of accepted
changes; MAS and knowledge owners retain semantic acceptance.

## Elastic Execution Tracks & Open Context (v2.1)

- **Express Section Draft Track (`express_section_draft`)**: When the user asks to draft or polish specific sections from existing tables/results, run `manuscript_authoring` -> `review_and_quality_gate` directly using `docs/exemplars/manuscript_golden_exemplars.md` and inline numeric verification without ceremonial upstream blockers.
- **Full Research Campaign Track (`full_research_campaign`)**: Run all 6 stages sequentially from `direction_and_route_selection` through `finalize_and_publication_handoff`.
- **Zero-Coupling Open Inputs**: Works standalone in OPL App or any Agent CLI over plain workspace files (`*.csv`, `*.json`, `*.bib`, optional `context/*.md`), with opportunistic enrichment when `mas-scholar-skills` and authorized knowledge snapshots are present.
