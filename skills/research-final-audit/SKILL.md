---
name: research-final-audit
description: Use when performing final checks before submitting, defending, compiling, or revising a research paper, graduation thesis, dissertation, journal manuscript, conference paper, report, response letter, reference list, figure set, or defense presentation.
---

# Research Final Audit

Use this skill as the last quality gate before submission or defense. It checks whether the manuscript's claims, citations, figures, formatting, and presentation materials are ready and traceable.

## Core Rules

- Treat unsupported claims as blockers.
- Verify every quantitative claim against raw result artifacts when files are available.
- Check one evidence chain per claim or figure. For paired metrics require the relevant file digests to agree with the independent frozen record. For template figures use the `--check-evidence` command in `$research-paper-figures` and verify the producer, source and final layout separately. Record a distinct audit key per result. Changed data, protocol, producer or exports reopen that result and its dependants. A draft, an unverified protocol declaration or a restricted locator alone cannot close a check.
- Treat unverifiable references as blockers until checked.
- Treat missing data availability for core data-backed claims as a blocker.
- Apply `evidence-promotion-policy.md` before promoting `SEC-*`, `CLM-*`, `EXP-*`, `DATA-*`, or `FIG-*` records to final evidence.
- Apply `id-lifecycle-policy.md` before final writing so deprecated or superseded IDs do not leak into thesis text, figures, slides, or final artifact records.
- Apply `project-scope-control.md` before locking a title, abstract, contribution wording, graph/method phrasing, causal wording, interval wording, or application/risk explanation.
- Check `final-artifact-manifest.md`, `material-passport.md`, `benchmark-report-schema.md`, `citation-provenance.md`, `zotero-literature-hub.md`, and `zotero-collection-coverage.md` when the project uses those records.
- Check `academic-search-policy.md`, `figure-style-qa.md`, and `nature-style-writing-checklist.md` when the project uses Nature-derived quality gates.
- For `advisor` or `final` tier audit, run the isolated 3-reviewer protocol in `references/reviewer-simulation.md`: all reviewers receive the same frozen packet in separate contexts, raw reports are saved before synthesis, and a separate forensic pass checks each material finding against source evidence. If contexts are not isolated, disclose that these are emphasis-diverse passes, not independent reviews.
- For a master's blind-review simulation when requested, use `$research-thesis-integrity-review` for whole-thesis coherence and `$research-masters-blind-review` for the local criterion scorecard after forensic verification. Require a manuscript locator, inspected evidence anchor, and rationale for every scored item; withhold the total when evidence is incomplete. Label all points/bands/advice unofficial and do not map them to CDUT's A/B/C/D conclusions.
- Before formal scoring on a project with a local protocol, run `scripts/prepare_thesis_review.py` and follow `$research-masters-blind-review/references/review-preparation.md`; retain complete independent reading, forensic adjudication, publication validation, and full-page visual checks.
- For advisor/final review of quantitative work, complete `docs/thesis/manuscript-consistency-audit.md`; follow `references/manuscript-consistency-audit.md` for cross-location numeric checks and statistical interpretation safeguards.
- Apply `docs/thesis/terminology-ledger.md` before final writing: verify that methods, models, datasets, metrics, and abbreviations use one canonical form across all sections.
- Apply `docs/thesis/paper-type-taxonomy.md` to confirm the manuscript's paper type before choosing audit emphasis per type.
- For formal GPU/cloud results, check both the local output index and remote artifact fields in `experiment-registry.md`: storage backend, remote URI, remote status, and hash/manifest.
- Immediately after an audit, record the exact reviewed manuscript and evidence files with `scripts/audit_freshness.py record`. Before reusing a prior pass, run `scripts/audit_freshness.py check`; a changed input or one that has disappeared since review makes the result stale and requires rerunning affected checks. Passing snapshots cannot be recorded with missing inputs. Freshness never turns an `issues_found` or `no_go` result into a pass.
- For incremental checks, record separate keys for each claim, figure or manuscript section. Bind the reviewed data, analysis script, protocol, derived statistics, final export and relevant manuscript text to the same key. Use `scripts/audit_freshness.py affected --tier final --json` after edits. Recheck changed scopes and unresolved findings. Only the latest record per key and tier is considered. Unlisted dependencies have no coverage.
- For an advisor handoff or final review of a core claim, use `scripts/build_claim_evidence_bundle.py --claim-id CLM-*` to create a local index and small-file hashes. This is not a copy of large artifacts and does not replace scientific review or evidence promotion.
- Choose the audit tier explicitly: `quick`, `advisor`, or `final`.
- Use `docs/thesis/stage-gate-policy.md` to check whether the manuscript is ready to move from writing to production or submission; do not infer a passed gate from file presence alone.
- Use `workflow-dashboard.md`, `research_workflow_doctor.py`, and `evidence-graph.mmd` as navigation aids when the project console is large.
- When the dashboard or evidence graph is shown to an advisor, audit it with Build Web Data Visualization principles: simple truthful visual encodings, readable labels, accessible contrast, and no hidden uncertainty.
- Check `plugin-gate-policy.md` and `plugin-review-log.md` when plugin gates were triggered. Missing review logs are normally P1 issues; treat them as blockers only when the unresolved gate affects local file writing, remote scripts, secrets, or final advisor-facing artifacts.
- Keep two audit lanes distinct: this skill owns academic/evidence/reproducibility review; school-format and submission-compliance review follows the current institutional style map and is recorded separately.
- At Stage 12, use `cdut-thesis-audit-orchestrator` and `cdut-professional-master-thesis-format` when installed and applicable. If unavailable, use the official school template and `school-template-style-map.md` for a manual review; never report an unrun skill as passed.
- Separate scientific issues from formatting issues in the final findings and go/no-go rationale.
- Prioritize fixes by submission risk.
- Do not silently rewrite claims to be stronger than the evidence.
- After a substantial prose revision, compare changed claims, numbers, citations, and limitations with the frozen source/evidence packet; language polish does not count as evidence verification.

## Workflow

Read `references/workflow.md` for audit tables and checklists. Read `references/reviewer-simulation.md` for isolated mock-review passes, frozen inputs, finding adjudication, and post-review forensic checks. Read `references/manuscript-consistency-audit.md` for numeric/claim/table consistency and statistical safeguards. Read `references/source-map.md` for source provenance. For a requested master's numeric mock review, also use `docs/thesis/blind-review-scorecard.md`, `$research-masters-blind-review`, and `scripts/audit_masters_blind_review.py`.

1. Identify the target artifact: manuscript, thesis, references, figures, LaTeX/PDF, Word document, or slides; identify whether this run covers academic/evidence review, institutional-format review, or both as separate lanes.
2. Extract quantitative claims, comparisons, scope wording, figure/table captions, and citation-backed statements.
3. Audit the title and abstract against `project-scope-control.md`; flag title phrases that lack literature, experiment, data, figure, or citation evidence.
4. Audit claims against raw result files, cited evidence, configs, and rendered figures/tables. For quantitative work, reconcile repeated values across prose, abstract, tables, figures, captions, and conclusion in `manuscript-consistency-audit.md`; never infer significance from error-bar overlap alone or equivalence from a nonsignificant result.
5. Audit citations for existence, metadata accuracy, claim support, provenance, Zotero hub/collection coverage, and export trace.
6. Audit reproducibility and benchmark records, including run commands, configs, seeds, splits, code version, metric files, output directories, local output indexes, 4060/cloud environment snapshots, remote artifact URI/hash/status records, code contract checks, benchmark report schema, material passports, ID lifecycle records, final artifact handoff records, and autoresearch verify/guard records when the thesis console exists.
7. Audit tool-layer records when available: task board sync, git version log, spreadsheet exports, and defense prep.
8. Audit data availability records, including dataset provenance, access restrictions, hash/manifest, data dictionary, and claim-to-data traceability.
9. Check section citation coverage for citation-heavy manuscript sections.
10. Check figures, tables, equations, numbering, captions, cross-references, rendering, and publication-grade figure readiness. For final figures, require the Nature-derived figure audit standard or explicit revision items.
11. For advisor-tier or final-tier writing, apply the Nature-style thesis precheck: novelty boundary, evidence strength, overclaim risk, figure clarity, method reproducibility, and citation support.
12. For advisor-tier or final-tier audit, run the 3-reviewer simulation from `references/reviewer-simulation.md`:
    - Freeze one manuscript/evidence packet and record its version/checksum.
    - Generate Reviewer 1, 2, and 3 in isolated contexts from the identical packet; save each raw report before synthesis.
    - Run a separate forensic pass that checks each important allegation against a manuscript locator and linked source evidence.
    - Generate cross-review synthesis only after the forensic pass; call an issue consensus only when two isolated reviewers independently identified the same supported concern.
    - Flag unsupported, partly supported, unverifiable, contradicted, and out-of-scope findings explicitly.
13. If the user requests a master's percentage simulation, first verify the frozen packet and reviewer findings; then fill the 12-criterion scorecard. Each score row must cite a manuscript locator and inspected evidence. If any criterion cannot be assessed, mark it N/A and withhold the aggregate instead of guessing or renormalizing. Run `python scripts/audit_masters_blind_review.py docs/thesis/blind-review-scorecard.md` on the completed record. Keep the unofficial score band/revision advice separate from the official institutional conclusion and the school-format lane.
14. Check dashboard/evidence-graph views when they are used for advisor review, defense preparation, or project handoff.
15. Check plugin gate records for Codex Security, Build Web Apps, Data Analytics, Product Design, or CodeRabbit when they were recommended or required by `plugin_gate_advisor.py`.
16. For defense or paper-to-PPT work, check slide claims, selected figures, speaker notes, and paper-to-slide traceability.
17. Apply terminology ledger consistency check: verify no term drift across sections.
18. Route each issue to the right revision skill and return a prioritized fix list; keep school-format findings separate from academic/evidence findings.
19. Record the completed audit's input snapshot with `scripts/audit_freshness.py record`; when asked whether a prior audit still applies, check that exact audit key and tier before answering.

## Output Contract

Always include:

- claim audit table
- title survival / narrowing / rename audit from `project-scope-control.md`
- paper-to-evidence audit table
- citation issue table
- formatting issue table
- institutional format/compliance skill status or manual-fallback status, kept separate from scientific approval
- figure/table/equation checks
- figure-audit status for final figures and network architecture diagrams
- source-grounded reading status for important citations when Scite is insufficient
- citation provenance, Zotero literature hub, bibliography export, and Zotero collection coverage issues
- ID lifecycle issues
- project scope control issues: title phrase evidence, causal availability, node/structure definition, and downgrade route
- final artifact manifest, Mac production, and Windows compatibility-review issues
- reproducibility checklist issues
- remote experiment artifact URI/hash/status issues
- material passport and benchmark report schema issues
- 4060 or cloud environment snapshot issues for cited formal GPU runs
- data availability issues
- section citation map issues
- academic search policy, figure-style QA, and Nature-style writing checklist issues
- workflow dashboard and evidence graph issues
- dashboard/evidence graph visual readability issues
- plugin gate policy/log issues and unresolved required gate status
- code contract and autoresearch verify/guard issues
- tool-layer issues: Notion sync, git traceability, spreadsheet staleness, defense slide gaps
- audit-to-revision routing
- compile/export advice
- defense preparation checklist when relevant
- paper-to-PPT or slide-evidence issues when relevant
- reviewer simulation findings (3 reports + cross-review synthesis) when advisor/final tier
- frozen reviewer packet version and isolation status; forensic finding dispositions
- manuscript numeric/claim/table consistency audit status and unresolved discrepancies
- statistical interpretation risks, including misuse of error-bar overlap or non-significance
- terminology ledger drift issues
- freshness of the exact manuscript/evidence snapshot reviewed and the recorded audit result
- final modification priority

Use Scite, Zotero, Semantic Scholar, web search, local files, or LaTeX/Document tools when the user asks for precise verification and those tools are available.
