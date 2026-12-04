# Medical Manuscript Golden Calibration Exemplars & Anti-AI-Slop Guide

## 1. Contrastive Exemplars (Bad AI-Slop vs. Publication-Grade Prose)

### A. Results Section Opening (Primary Finding First, Display Second)
- **Bad (Table-Narrating / Meta-Log AI Prose)**:
  > It is worth noting that we conducted a comprehensive analysis of the analytic surface across 4,820 patients, as shown in Table 1 and Figure 2. Interestingly, the results delve into a significant difference between the two groups, underscoring that Group A had a higher event rate.
- **Good (Direct Clinical Finding + Exact Effect Size + Display Support)**:
  > Among 4,820 eligible adults followed for a median of 4.2 years (IQR, 2.8–5.6), 312 primary composite renal events occurred (6.5%). Patients with persistent burden-medication discordance had a higher 5-year cumulative incidence than concordantly treated peers (11.4% vs 4.8%; adjusted HR, 1.86; 95% CI, 1.42–2.44; Table 2, Figure 2A).

### B. Discussion Opening & Clinical Limitation Framing
- **Bad (Grandiose Claim + Controller Disclaimer Dump)**:
  > Our study represents a paradigm shift in understanding chronic kidney disease landscapes. Due to claim-boundary controller rules and missing longitudinal prescription fields, causality cannot be established and all findings are strictly exploratory signals.
- **Good (Anchored Summary + Mechanistic Clinical Limitation)**:
  > In this multicenter cohort, nearly one in four high-risk patients lacked recorded guideline-directed renoprotective therapy despite documented proteinuria, and this discordance tracked closely with subsequent renal decline. Because outpatient prescription capture reflects dispensed hospital orders rather than external pharmacy fills, observed gaps represent documentation-sensitive care-review signals rather than confirmed nonadherence.

## 2. Bilingual Anti-AI-Slop Lexicon (Ban in Manuscript Body)
- **English Blacklist**: `delve into`, `underscore`, `pivotal`, `tapestry`, `testament to`, `paradigm shift`, `it is worth noting that`, `in the realm of`, `comprehensive landscape`, internal system terms (`analytic surface`, `data surface`, `claim gate`, `receipt`).
- **Chinese Blacklist**: `值得注意的是`, `总而言之`, `不难发现`, `不是……而是……`（连续排比滥用）, `赋能`, `抓手`, `闭环生态`, `全方位多维度`.

## 3. Author-Time 3-Step Micro-Protocol (L0 Guaranteed Floor)
1. **Best-of-3 Spine Selection**: Draft 3 candidate 2-sentence thesis arcs (clinical burden angle, care-gap discordance angle, methodological robustness angle), pick the sharpest evidence-backed arc, then write full prose.
2. **Elastic Open Context**: Read verified study tables/JSON, `.bib`, and any optional workspace `context/*.md` or Runway `knowledge_snapshot_refs`. Never depend on external persona packages; mark author-only institutional facts locally as `[AUTHOR INPUT: exact item needed]`.
3. **Pre-Handoff Inline Numeric & Citation Check**: Run `verify_manuscript_numbers.py` (when `mas-scholar-skills` is present or in sibling workspace) against analysis JSON/CSV and manuscript prose so every n, %, HR/OR, CI, and p-value matches before finishing the stage.
