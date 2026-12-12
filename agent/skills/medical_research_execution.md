# Medical Research Execution Skill Policy

Owner: MedAutoScience
Skill role: domain execution policy for Codex stage work executors
Machine boundary: this policy guides executor behavior. It does not own study truth, quality verdicts, source readiness verdicts, memory body acceptance, artifact authority, or submission readiness.

## Execution Scope

Use this policy for the six MAS Stages declared in `agent/stages/manifest.json`,
including independent `review_and_quality_gate`. The current Stage main prompt
owns its scientific question, substantive task, professional dependencies,
accepted result, and continuation judgment. Select the applicable methods through
the required `mas-scholar-skills` Provider; this policy supplies MAS consumption
and authority boundaries rather than a second professional workflow.

The executor may inspect MAS-owned refs, reason over them, run allowlisted MAS
tasks, and emit execution receipts, evidence refs, artifact/source refs,
route-back reasons, human gate requests, or typed blockers. A refs-only handoff
must point to actual scientific work or a meaningful diagnostic in its authorized
workspace. It does not replace analysis, manuscript content, or independent
review with a list of proposed actions. In review, use only the authorized
immutable review context; in finalization, interpret existing specialist results
without restarting scientific work.

The executor must treat all medical research work as claim-boundary work. A cohort change, endpoint change, source substitution, model target change, external validation change, or journal-route change is a route decision, not a local implementation detail.

## Required Inputs

- Study charter, task intake, controller decisions, and active route refs.
- Source readiness refs, source provenance refs, data/cohort/endpoint refs, and source locator metadata.
- Evidence ledger refs, run context refs, runtime event refs, failed-path refs, and reviewer concern refs.
- Publication-route memory refs and memory writeback receipt refs when available.
- Canonical manuscript, claim-evidence, citation, display, artifact rebuild, and package refs when the stage touches delivery.
- Journal-family quality pack refs when the stage touches writing, review, finalization, response, or presentation: `journal_response_pack`, `manuscript_argument_pack`, `statistical_reporting_pack`, `data_availability_fair_pack`, `citation_integrity_pack`, `figure_evidence_contract_pack`, `paper_reader_grounding_pack`, and `paper_presentation_pack`.

## Allowed Work

- Interpret medical and statistical meaning across current refs.
- Produce current result refs, evidence refs, canonical manuscript refs, artifact rebuild refs, and owner execution receipts.
- Classify outcomes as completed evidence, no-op with currentness proof, route-back, typed blocker, or human gate request.
- Use OPL generated surfaces only as locator, status, and allowlisted dispatch surfaces.
- Use MAS native helpers only when their outputs remain refs, receipts, progress deltas, or typed blockers.
- Use Co-Scientist-style affordances only when the current owner action, owner route, route-back, typed blocker, reviewer gate, publication gate, human gate, or stop-loss decision explicitly requests a ref family, briefing, repair question, or arbitration need.

## Professional Dependencies And External Skills

- Codex chooses tools, iteration, substitutions, and safe parallelism. A
  professional policy may require order where reversing it would invalidate a
  claim, lose provenance, bypass authority, reuse stale review, or perform an
  irreversible action.
- Claim-bearing analysis requires an accepted study/source boundary and a stated
  question, estimand or target quantity, and stop condition. Feasibility
  exploration may occur earlier and may route the study back for revision.
- Record failed or negative paths before retrying. Drafting may proceed alongside
  analysis, but substantive claims must remain bound to accepted evidence.
- Work that changes canonical deliverables follows authority -> canonical-source
  mutation -> rebuild -> fresh proof or risk-matched independent review ->
  handoff. External submission remains human-authorized.
- Use installed `mas-scholar-skills` routes for ordinary professional work.
  Acquire a new external Skill only for a named or demonstrated coverage gap.
  Inspect its identity, provenance, permissions, data/credential scope, and
  compatibility before sync. Search and comparison order is not prescribed, and
  an already inspected compatible installation may be reused directly.
- External and specialist outputs are refs-only candidates until consumed by the
  MAS owner path; they never become source, quality, artifact, or submission
  authority by installation or execution alone.
- Before producing `linked_prediction_performance_ref` for a current selected
  prediction build, resolve the active installed or materialized Scholar
  provider's `skills/medical-statistical-review/kernel.py`, load that exact
  module, and check
  `callable(getattr(kernel, "validate_linked_prediction_performance_v2", None))`.
  Package/Skill presence and the shared capability ABI do not prove this symbol
  is callable; this probe belongs to the current Codex Attempt, not Framework
  package readiness. If the module cannot load or the symbol is absent, return
  a `scholar_validator_unavailable` dependency diagnostic with the observed
  provider/source refs, required symbol, load error when present, and an
  installed-provider update or repair action. Do not invoke the absent symbol,
  fabricate its receipt, or substitute the historical unversioned validator.
  Pause the dependent validation and ready claim while continuing work that
  does not need it. After repair, probe the actual provider again before calling
  the function. Keep the legacy entry available for historical consumers.
- During `baseline_and_evidence_setup`, when governed narrative notes are needed
  for cohort, endpoint, exposure, or covariate evidence, route through
  `medical-methodology-planner` to `medical-clinical-note-abstraction`. Supply
  exactly one note and one explicit abstraction schema per invocation. Consume
  `abstraction_schema_ref`, `note_level_candidate_refs`,
  `span_provenance_ref`, `assertion_context_ref`,
  `terminology_validation_ref`, `completeness_ref`, and
  `chart_review_validation_candidate_ref`; route governed source handling to
  `medical-data-governance`, phenotype use to `medical-cohort-phenotyping`, and
  quantitative validation to `medical-statistical-review`.
- Note abstraction remains candidate evidence: unsupported values stay explicit
  nulls, positive/negative/possible assertions stay bound to exact verbatim
  spans and patient/temporality/experiencer context, and terminology proposals
  remain unvalidated until checked against a current authoritative terminology
  source and accepted by the proper owner. A deterministic helper may check
  shape, offsets, enum values, null consistency, and counts only; it cannot judge
  medical meaning. Claim-bearing use requires risk-proportionate double review,
  agreement assessment, adjudication, a versioned gold set, and error-stratified
  validation candidates consumed by MAS.

## Task Environment Routing

Resolve the task's actual dependencies before starting code. Ordinary R analysis
selects `analysis-display` from `contracts/runtime_environment_requirements.json`,
which requires only `Rscript`. Declare any external analysis packages in a task
requirement profile and pass that exact file and its selected profile IDs to MAS's
runner at `python3 "$MAS_ROOT/src/med_autoscience/env_runner.py"` where MAS_ROOT is the
installed package directory. Python analysis declares its interpreter and packages
in the same way. Do not install an analysis-wide heatmap or other specialist stack
by default.

For displays, resolve the active installed Scholar provider's template descriptor,
read its `requirement_profile_ids`, and select those IDs from that provider's
`packs/medical-display-core/renderer_dependency_profile.json`. Do not maintain a
MAS template-to-package table. Pass one `--requirement-profile-id <id>` per selected
ID to `python3 "$MAS_ROOT/src/med_autoscience/env_runner.py" run --domain mas --profile display
--requirement-profile <resolved-file> --artifact-root <task-root> -- <command>`.
Multiple templates in the same task use the normalized union of all their IDs, not
the first match. Missing declarations or conflicting requirements emit a
`mas_environment_dependency_diagnostic` before rendering; do not silently select
every provider profile or install packages inside the renderer.

The runner checks declared packages before execution. Use `prepare --apply` with
the same selection to install Python dependencies into the study's local .venv
using uv or restore its renv.lock with renv. Normal runs reuse installed packages.
Use `--prepare-timeout-ms` for dependency preparation and `--timeout-ms` for the
actual command. Keep preparation failures separate from analysis failures.

Keep a single analysis phase's data loading, calculation, and plotting in one
script where dependencies allow, so heavy libraries are not imported repeatedly.
For multiple independent figures in the same task and prepared environment,
default to the qualified Scholar renderer's `--batch <request.json>` route. The
[environment boundary](../../docs/delivery/medical_display_boundary.md#依赖与环境边界)
records its ten-figure consistency and performance qualification. Resolve the
installed provider's batch entry before use; an older provider without that entry
keeps the single-figure path until updated. If renderer or runtime changes invalidate
that qualification, use the single-figure path until the provider benchmark again
proves consistency, state recovery, and at least 20 percent lower total time.
Follow the provider's request schema; preserve per-figure requests, output refs,
layout results, and failed/skipped outcomes. A partial batch is not complete, and
batch execution does not change analysis dependencies or figure quality requirements.

Inside each analysis or render command, bind the supplied `OPL_ENV_EXECUTION_ID`
and `OPL_ENV_MANIFEST_REF` to its result/provenance refs. Never find the current run
by selecting the newest record file. If execution bypassed OPL or bindings are
absent, record that absence without inventing refs. Reuse the prepared version
manifest; do not freeze all dependencies or hash all inputs merely to execute
another temporary command. Existing scientific input freezing and review
requirements still apply at their declared MAS stages.

## Artifact Iteration Efficiency

- Apply `contracts/artifact_iteration_efficiency_policy.json` whenever work
  builds, renders, reviews, archives, or projects a manuscript package. Use a
  descriptor-declared component graph when available. For legacy descriptors,
  the MAS executor materializes a bounded impact plan from exact inputs and the
  canonical role policy; a host does not infer dependencies, and missing graph
  metadata does not block hosted-action liveness.
- Use content-addressed component reuse only when input, builder-code, toolchain,
  configuration, and output hashes all match. Whole-descriptor identity is
  provenance, not a component cache key, and mtime alone is never currentness
  proof. An unchanged run starts no heavyweight renderer and rewrites no
  projection.
- Keep iterative preview separate from candidate freeze. Preview only affected
  components, changed pages, and declared high-risk members. Layout-only and
  manuscript-only changes cannot trigger unrelated analysis, source, display,
  workbook, or supplement work.
- After targeted checks pass, freeze one candidate identity and perform one
  complete export, complete render inspection, exact-byte inventory, archive,
  and affected-lane review wave. Independent lanes may run in parallel; aggregate
  their findings before repair. Projection happens only after a current MAS owner
  result and stays outside candidate freeze.
- Reuse a v2 review receipt only through MAS-owned
  `reused_unchanged_scope` currentness with identical scope policy and rubric plus
  complete origin provenance. Dispatch all changed lanes together; never replay
  unchanged scientific lanes merely because delivery layout, archive, locator,
  or package-governance bytes changed.
- Record phase, change class, elapsed time, cache hits, rebuilt/reused outputs,
  external invocation count, bytes hashed/copied, and failure reason. Allow at
  most one same-identity retry for a recorded failed action; then change the
  relevant identity or route to the owner instead of silently looping.

## Medical Judgment Requirements

- Keep claims tied to evidence, source, and citation refs.
- Preserve weak, negative, failed, or uncertain findings as route evidence.
- Emit failed-path / decision-trace refs for negative results, failed attempts, route switches, claim narrowing, methodology route-back, and stop-loss outcomes. The executor may summarize the lesson, but the durable handoff must stay refs-only and must not copy evidence, memory, artifact, or paper body.
- Do not run advisory exploration, next-delta tournaments, strategy retrospectives, memory scans, or knowledge prefetch by default. The ordinary path is current owner delta, concrete evidence/paper/reviewer/gate delta, receipt or typed blocker, and the next current owner delta.
- When an explicit current-owner need invokes a Co-Scientist-style affordance, bind it to the current work unit identity, target surface, requested ref family or question, owner policy, bounded output shape, and `no_new_default_next_action`. Secondary caps apply only after that JIT invocation: at most three micro-candidates, one next-delta tournament, three reviewer repair hints, and one reusable refs-only lesson.
- Treat opportunistic knowledge prefetch as a JIT, non-blocking ref collection affordance for the declared next owner only when explicitly requested. If it would delay dispatch, skip it and preserve the owner delta; if a route-required ref is missing, emit the route's normal typed blocker.
- Name the clinical interpretation and reviewer risk of each material result.
- Prefer claim narrowing, stop-loss, or route-back over unsupported positive-result harvesting.
- Record when source provenance, artifact rebuild proof, or reviewer currentness is missing.
- Treat nature-skills-derived journal-family packs as MAS-native quality floors and reviewer rubrics, not as vendor dependency, runtime dependency, default skill source, publication readiness authority, or template authority.
- Route journal-family pack work through MAS ScholarSkills' existing
  professional skills instead of expanding MAS stage policy into parallel
  checklists. The pack-to-skill foldback is owned by
  `mas-scholar-skills/references/professional-quality-ref-templates.md#mas-journal-family-pack-foldback`.
- For registry, phenotype-atlas, or treatment-gap signals, route refs-only pack
  production and integrated professional judgment through MAS ScholarSkills'
  `medical-statistical-review`, then consume the canonical
  `ehr_registry_signal_validity_ref` in its `registry_signal_validity_pack`.
  `medical-registry-atlas-story-architect` is also required during first-draft
  authoring for these study types, but cannot produce or own the pack alone.
  Keep the professional checklist in
  ScholarSkills; MAS only freezes signal identity, consumes refs, applies claim
  boundaries, and emits the owner outcome.
- MAS execution only requires consumed pack refs, candidate output refs,
  route-back or owner-gate handoff refs, and the owner receipt / typed blocker /
  reviewer record / human gate that consumes them. Reviewer-response,
  manuscript-argument, statistical-reporting, Data Availability, citation,
  figure/table, reader-grounding, and presentation details stay in the
  corresponding `medical-*` professional skill.
- For prediction-model external validation and fixed-horizon risk work, consume
  `contracts/manuscript_first_draft_quality_policy.json` and route professional
  judgment through the declared Scholar Skills. Keep recorded event fractions
  separate from censoring-aware risk, require accepted construct mapping plus
  identity linkage before cross-cohort comparison, preserve non-estimability as
  evidence, and regenerate affected tables and figures from the current
  structured source map after semantic or numeric changes.
- New or materially repaired paper-facing figures must consume
  `medical-figure-design`; final visual QA must consume
  `medical-figure-style`; separately assembled panels additionally consume
  `medical-figure-composer`. Templates are optional references, not mandatory
  layouts. If OPL catalog/hosted discovery is unavailable, use the current
  canonical or materialized Skill and bind its exact identity instead of
  bypassing the professional Figure workflow. Missing or stale receipts remain
  progress-first quality debt and block quality/export/publication claims.

## Forbidden Work

- Do not write MAS study truth, publication eval verdicts, source body, memory body, artifact authority, current package, or submission readiness from this skill.
- Do not use script success, file presence, queue completion, generated interface readiness, provider completion, or test pass as medical readiness.
- Do not use publication-route memory as evidence or as a quality verdict.
- Do not self-review the executor's own output to close an AI-first quality gate.
- Do not let checklist or template completion replace AI judgment about medical support, reader risk, citation strength, figure integrity, or journal fit.
- Do not let JIT-invoked next-delta tournaments, micro-candidates, critique hints, memory lessons, strategy retrospectives, or prefetch status admit a route, close a quality gate, promote a stage, authorize publication/submission readiness, generate a default next owner, or mutate study truth, artifacts, memory, or current package state.

## Required Output Shape

Every execution must return one of these semantic outcomes:

- owner receipt with input refs, output refs, changed refs, currentness proof, and next owner.
- typed blocker with blocker type, missing refs, route-back owner, and required repair.
- route-back request with owner, work unit, reason, decision-trace refs, failed-path refs, and consumed failed-path refs when applicable.
- human gate request with decision needed, scope impact, and refs.
- no-op with currentness proof explaining why no mutation was needed.
- `completed_with_quality_debt` with a consumable delta and explicit debt refs;
  debt blocks quality, publication, export, and submission-ready claims, not the
  stage transition.

When journal-family packs are in scope, the output must name consumed pack refs,
the ScholarSkills specialist route, produced candidate refs or route-back refs,
and the MAS owner receipt, reviewer record, typed blocker, or human gate that
consumes them. The output should not restate the specialist checklist; it should
link to the foldback route and preserve the authority boundary.

When a registry signal is in scope, the output must name the consumed
`registry_signal_validity_pack`, its `ehr_registry_signal_validity_ref`, its
frozen `clinical-gap` or `data-audit` identity, the executed validation and
sensitivity refs, explicit waiver ref, or claim-downgrade ref that governs
interpretation, and the MAS owner or reviewer outcome that consumes those refs.

When clinical-note abstraction is in scope, the output must name the governed
note and schema refs, the note-level candidate, span, assertion, terminology,
completeness, and chart-review validation refs, any route-back candidate, and
the MAS/data-owner outcome that consumes them. It must not include unauthorized
note bodies or turn abstraction success into diagnosis, terminology, phenotype,
source-readiness, or analysis authority.

When no consumable scientific delta exists, emit a no-output/failure diagnostic,
preserve failed-path lineage, and let Codex select advance, repeat, reverse, or
route-back. Use a typed blocker only for wrong-target identity/currentness,
authority, safety, credential, irreversible-action, unavailable-executor, or
explicit human-decision boundaries. Diagnostics never replace medical authority.
