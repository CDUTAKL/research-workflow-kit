# Source Map

This skill is a lightweight Codex-native synthesis for final paper and thesis checks.

## Primary MIT Sources

- `external-skill-candidates/wanshuiyin-auto-research-skills/skills/citation-audit`
  - Used as inspiration for reference verification and citation-support checks.
- `external-skill-candidates/wanshuiyin-auto-research-skills/skills/paper-claim-audit`
  - Used as inspiration for paper-to-evidence auditing, number matching, best-seed checks, config mismatch checks, delta checks, caption-table checks, and scope overclaim checks.
- `external-skill-candidates/wanshuiyin-auto-research-skills/skills/paper-compile`
  - Used as inspiration for final compilation checks.
- `external-skill-candidates/k-dense-scientific-agent-skills/scientific-skills/peer-review`
  - Used as inspiration for reviewer-style final evaluation.
- `external-skill-candidates/nousresearch-hermes-agent/skills/research/research-paper-writing`
  - Used as inspiration for iterative feedback between analysis, writing, review, and submission.
- `external-skill-candidates/nature-skills/skills/nature-figure`
  - MIT licensed. Used as inspiration for final publication-grade figure QA.
- `external-skill-candidates/nature-skills/skills/nature-polishing`
  - MIT licensed. Used as inspiration for final prose-polish audit and overclaim checks.
- `external-skill-candidates/nature-skills/skills/nature-writing`
  - MIT licensed. Used as inspiration for advisor-tier thesis writing checks.
- `external-skill-candidates/nature-skills/skills/nature-reviewer`
  - Upstream refreshed at `6655831b8270e0bb48cbcdec22220a56c561de58` (2026-10-05; Apache-2.0 at refreshed HEAD; older `8990143` snapshot was MIT). Used as inspiration for isolated reviewer contexts, frozen shared inputs, three emphasis-weighted reports, cross-review synthesis, and a separate forensic consistency audit. Local adaptation in `reviewer-simulation.md`; no upstream code is copied.
- Updated reviewer/writing audit ideas also informed `manuscript-consistency-audit.md`: cross-location number/claim/table reconciliation, scope and metric checks, and statistical reporting safeguards. Local rules reject error-bar-overlap heuristics and distinguish null-hypothesis testing from equivalence testing.
- `external-skill-candidates/nature-skills/skills/nature-paper2ppt`
  - MIT licensed. Used as inspiration for paper-to-PPT evidence routing and Chinese academic presentation QA.
- `external-skill-candidates/nature-skills/skills/nature-data`
  - MIT licensed. Used as inspiration for data availability statements, access restrictions, data dictionaries, and provenance checks.
- `external-skill-candidates/nature-skills/skills/_shared/core/terminology-ledger.md`
  - MIT licensed. Used as inspiration for terminology consistency checks across manuscript sections. Local adaptation in `docs/thesis/terminology-ledger.md`.
- `external-skill-candidates/nature-skills/skills/_shared/core/paper-type-taxonomy.md`
  - MIT licensed. Used as inspiration for paper-type classification before audit emphasis selection. Local adaptation in `docs/thesis/paper-type-taxonomy.md`.
- `external-skill-candidates/codex-autoresearch`
  - MIT licensed. Used as inspiration for iteration logs, state snapshots, and verify/guard audit records.
- `external-skill-candidates/PaperOrchestra`
  - MIT licensed. Used as inspiration for research-material aggregation and paper-quality handoff checks.

## Local Tooling to Prefer

- LaTeX plugin for doctor-first checks and compilation only when a TeX runtime is available.
- Documents plugin for DOCX inspection and editing when applicable.
- Presentations plugin for defense PPT/PPTX work.
- Scite, Zotero, Semantic Scholar, and web search for citation verification.
- `$research-data-availability`, `$research-autoresearch-loop`, and `$research-code-quality` for the new local audit gates.

## Excluded or Reference-Only Sources

- CC BY-NC and unclear-license sources were not copied.
