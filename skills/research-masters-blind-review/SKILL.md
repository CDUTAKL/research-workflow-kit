---
name: research-masters-blind-review
description: Use when simulating a Chinese master's thesis blind review, assigning a requested evidence-grounded percentage score, or preparing an advisor-facing defense-readiness assessment; produce a traceable scorecard and clearly separate simulation from the institution's official decision.
---

# Research Master's Blind Review

This is a local, unofficial simulation layer for master's theses. It combines the thesis-level review structure inspired by `YeyeQian/codex-thesis-review-skills`, the multi-perspective review pattern in `nature-reviewer`, and the evidence verification rules in `research-final-audit`.

## Non-Official Status

- Always label the score, grade band, and defense recommendation **simulation only; not an institutional score or decision**.
- For Chengdu University of Technology (CDUT), the 2024 public review procedure describes master's outcomes as A/B/C/D and the review process; it does not define a universal percentage conversion. Do not convert a simulated numeric score to an official A/B/C/D result or predict the actual blind-review outcome.
- Keep academic/evidence review separate from CDUT format/compliance review.

## Required Procedure

Before assembling a formal packet for a project with a local scoring protocol, run its `scripts/prepare_thesis_review.py` preflight and read `references/review-preparation.md`. Treat its cache as exact-hash reuse for declared deterministic checks and its impact index as reread routing only; it does not certify evidence, assign points, or replace a reviewer pass.

1. Freeze and identify the manuscript and evidence packet. Record filename/version or SHA-256, review date, coverage boundary, and whether tables/figures/source records were available.
2. Run `research-thesis-integrity-review` for whole-thesis coherence when the complete thesis or a sufficiently complete outline is available.
3. At advisor/final tier, follow `research-final-audit/references/reviewer-simulation.md`: use three emphasis-diverse reviewer reports on the same packet, isolate contexts when available, save raw reports before synthesis, and disclose when the views were not genuinely isolated.
4. Run a separate forensic pass. Verify material allegations against manuscript locations and linked evidence; reviewer prose is not evidence. Preserve disagreements and unsupported findings.
5. Complete `docs/thesis/blind-review-scorecard.md` only after the evidence pass. Each scored criterion must have a precise manuscript locator, an evidence anchor, and a concise rationale. Do not award points based on expected effort, unpublished experiments, or conversation-only claims.
6. If a criterion cannot be assessed from the packet, mark it `N/A`, explain the missing material, and withhold the overall score rather than silently treating missing information as zero or guessing.
7. Apply the local simulated band and revision recommendation from `references/scoring-rubric.md`. Identify any critical evidence/integrity blocker separately; a high arithmetic score cannot cancel a blocker.
8. Return the scorecard, major findings, simulated grade band, simulated revision/defense recommendation, confidence, and exact assessment limits.

## Scoring Rules

- Use the fixed 12-row rubric and weights in `references/scoring-rubric.md`; do not change weights mid-review.
- Score each criterion from 0 to its listed maximum using the rubric anchors. The score is a judgment, not a measured probability.
- Required row fields: manuscript location, evidence anchor, and score rationale. Use direct evidence such as a section/table/figure, experiment ID, data record, or verified citation.
- The weighted total is the sum of criterion points because the maxima sum to 100. If any criterion is N/A or lacks adequate evidence, label the total `withheld / partial packet`; do not renormalize unless the report explicitly declares and justifies a revised rubric.
- Validate a completed scorecard with:

  ```bash
  python scripts/audit_masters_blind_review.py docs/thesis/blind-review-scorecard.md
  ```

## Relationship to Other Reviewers

- `nature-reviewer` contributes three perspective-weighted narrative reviews and cross-review synthesis; it does not own the numeric rubric.
- `research-final-audit` verifies claims, results, citations, reproducibility, and each reviewer finding.
- This skill applies the numeric score only after forensic checks. Do not average unverified reviewer impressions or claim three independent reviews unless the contexts were isolated.
- `cdut-thesis-audit-orchestrator` and `cdut-professional-master-thesis-format` review institutional formatting/compliance; they do not establish scientific merit or supply this simulated percentage score.

Read `references/scoring-rubric.md` and `references/source-map.md` before scoring.
