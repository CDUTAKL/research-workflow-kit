# Source Map

This skill is a lightweight Codex-native synthesis for academic writing.

## Primary MIT Sources

- `external-skill-candidates/master-cai-research-paper-writing-skills/research-paper-writing`
  - Used as inspiration for section-level writing logic, claim-evidence alignment, and reviewer mindset.
- `external-skill-candidates/wanshuiyin-auto-research-skills/skills/paper-write`
  - Used as inspiration for paper section drafting.
- `external-skill-candidates/nousresearch-hermes-agent/skills/research/research-paper-writing`
  - Used as inspiration for ML/AI paper lifecycle and evidence-first writing rules.
- `external-skill-candidates/hanlulong-econ-writing-skill/.claude/skills/econ-write`
  - Used as inspiration for claim-first, reader-first academic prose.
- `external-skill-candidates/nature-skills/skills/nature-polishing`
  - MIT licensed. Used as inspiration for section-aware polishing, hourglass logic, hedging calibration, citation integrity, and overclaim checks.
- `external-skill-candidates/nature-skills/skills/nature-writing`
  - MIT licensed (commit 8990143). Used as inspiration for Introduction gap logic, related-work grouping, methods reproducibility, results discipline, discussion boundary checks, and voice calibration in `nature-style-writing-checklist.md`.
- The refreshed `nature-writing` / `nature-reviewer` guidance at `6655831b8270e0bb48cbcdec22220a56c561de58` (2026-10-05; Apache-2.0 at refreshed HEAD) informed `results-discussion-evidence-flow.md`. The local guide adds explicit site-protocol wording safeguards and does not copy upstream code or prose.
- `external-skill-candidates/nature-skills/skills/_shared/core/terminology-ledger.md`
  - MIT licensed. Used as inspiration for one-name-for-one-thing discipline across manuscript sections. Local adaptation in `docs/thesis/terminology-ledger.md`.
- `external-skill-candidates/nature-skills/skills/_shared/core/paper-type-taxonomy.md`
  - MIT licensed. Used as inspiration for paper-type classification (research/methods/hypothesis/algorithmic/review) before choosing section structure and drafting order. Local adaptation in `docs/thesis/paper-type-taxonomy.md`.
- `https://github.com/henmuc/codex-academic-humanizer`
  - MIT licensed; web-reviewed 2026-10-16, upstream commit not pinned. Its Chinese-specific diagnosis, revision-intensity control, factual preservation, and paired clean/comparison output informed `chinese-academic-revision.md`. The local guide is independently phrased and explicitly excludes detector-evasion goals.

## Excluded or Reference-Only Sources

- CC BY-NC and unclear-license sources were not copied.
- This skill does not include venue templates or LaTeX class files.

## Local Adaptation Notes

- Removed agent-specific commands and platform assumptions.
- Supports Chinese and English writing without embedding a fixed school or venue style.
- Nature-derived polishing is applied only after claims, evidence, and citations are stable.
- Nature Skills upstream was refreshed at `6655831b8270e0bb48cbcdec22220a56c561de58` on 2026-10-05 (Apache-2.0 at HEAD; older `8990143` was MIT). The Results/Discussion workflow is locally rewritten; verify exact source version and assets before separate reuse.
- The Chinese Academic Revision reference is a lightweight local adaptation; it does not add runtime dependencies, an AI detector, or automatic manuscript rewriting.
