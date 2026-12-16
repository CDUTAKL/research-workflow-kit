# Reviewer Simulation — Pre-Submission Mock Review

Locally rewritten from ideas reviewed in `Yuan1z0825/nature-skills` (upstream commit `6655831b8270e0bb48cbcdec22220a56c561de58`, checked 2026-10-05). The older `8990143` snapshot was MIT; the refreshed upstream HEAD is Apache-2.0. This file is local workflow guidance, not copied reviewer-skill code.

## When to Use

Activate during `advisor` or `final` audit tier when the manuscript is structurally complete. Do not use for early drafts where the evidence chain is still being built.

## Review Axes

These five axes are derived from Nature editorial criteria and adapted for general academic audit:

| Axis | Key Question |
|---|---|
| **Originality** | Is the claimed advance genuinely new and distinguishable from prior work? |
| **Scientific importance** | Does the work carry outstanding importance, or only competent incremental progress? |
| **Interdisciplinary readership** | Who outside the immediate area would care, and why? |
| **Technical soundness** | Is the authors' case technically established from the evidence shown? |
| **Readability** | Can a nonspecialist understand the background, what was done, and the impact? |

## The Three-Reviewer Pattern

Generate three reviewer reports from the same manuscript facts, differing only in emphasis:

- **Reviewer 1** — foregrounds **technical soundness / technical failings**
- **Reviewer 2** — foregrounds **originality + scientific importance**
- **Reviewer 3** — foregrounds **interdisciplinary readership + readability**

All three reviewers cover all five axes; the difference is weight, not scope omission.

## Isolation and Frozen Inputs

The reports are independent only if prior reports cannot anchor later reviewers. Before review, freeze one evidence packet containing the same manuscript version, supporting tables/figures, and source records for all three reviewers. Record the manuscript checksum or Git commit and packet contents.

- Run each reviewer in a separate agent/session or otherwise isolated context.
- Give each reviewer the same frozen packet and the same review instructions; do not expose another reviewer's output, synthesis, or suggested findings.
- Save each raw report unchanged before synthesis. If genuinely separate contexts are unavailable, disclose that the reports are emphasis-diverse passes in one context, not independent reviews.
- Do not revise the manuscript or packet between reviewer passes. If the packet must change, restart all three reviews against the new frozen version.

## Post-Review Forensic Consistency Audit

After all three reports are frozen, a separate audit pass checks review findings against the frozen packet. The auditor may see the reports but must verify each factual allegation from the manuscript or its linked evidence; reviewer text is not itself evidence.

For every major concern, record a stable manuscript locator, a concise paraphrase, evidence examined, and disposition: `supported`, `partly_supported`, `unverifiable_from_packet`, `contradicted_by_packet`, or `out_of_scope`. Check especially quantitative values across abstract/body/tables/figures/captions/conclusion, units and metric definitions, population/split/aggregation, seed or block counts, uncertainty methods, and whether the claim exceeds the result. Link the project record `docs/thesis/manuscript-consistency-audit.md` and follow `references/manuscript-consistency-audit.md`.

Call a concern a consensus only when at least two isolated reviewers independently identify the same underlying issue and the forensic pass confirms it is supported or partly supported. Do not merge different concerns merely because they share a topic. Preserve disagreements and unsupported allegations in the synthesis with their dispositions.

## Rule: No Invented Identities

Do not invent reviewer names, disciplines, specialties, institutions, or biographies. The reviewers differ only in emphasis weighting. Use phrasing like:

- "Reviewer 1 places greatest weight on technical failings that currently weaken the authors' case."
- "Reviewer 2 places greatest weight on originality and scientific importance."

Avoid:

- "Reviewer 2 is a senior expert in X field."
- "Reviewer 3 was selected because they recently reviewed a competing submission."

## Per-Reviewer Output Structure

Each reviewer report uses the same skeleton:

1. **Overall assessment** — one-paragraph summary judgment
2. **Who would be interested, and why** — readership analysis
3. **Major strengths** — what the manuscript does well
4. **Major concerns** — what weakens the authors' case
5. **Technical failings** — what must be addressed before the case is established
6. **Assessment against criteria** — explicit coverage of all five axes
7. **Recommendation posture** — supportive-if-resolved / promising-but-underdeveloped / not-yet-established

## Cross-Review Synthesis

After the three reports, synthesize:

- **Consensus strengths** — what all reviewers agree on
- **Consensus technical risks** — shared concerns
- **Emphasis differences** — where reviewers disagree on weight
- **Significance readout** — broad-interest assessment
- **Most important issues** — what to resolve before a strong case is established

## Risk / Unsupported Claims

Flag explicitly:

- Unsupported novelty claims
- Significance claims not established by evidence
- Missing controls, validations, or comparisons
- Claims that cannot be assessed from provided material
- Places where review relied on partial material

## Domain-Specific Stress Tests (Optional)

When the manuscript has a clear technical domain, apply domain-specific diagnostic questions as supporting checks. Keep the output inside the same 3-reviewer structure. Key domains:

- **Engineering/CS systems**: design requirements defined before performance interpretation? Independent validation from training data? Baselines current, tuned, fair?
- **Data/ML**: train/test separation valid? Out-of-sample evaluation? Metric interpretation correct? Ablation supports claimed contribution?
- **Experiment-driven**: controls adequate? Replicates reported? Uncertainty quantified? Alternative explanations ruled out?

## Red Lines

- Do not invent experiments, validations, controls, citations, figure details, or prior-work distinctions not present in the input.
- Do not silently turn reviewer assessment into author rebuttal drafting.
- Do not present the review as an editorial decision letter.
- Do not state that the manuscript belongs in a specific venue as a settled fact.
- Do not omit technical failings when evidence does not establish the authors' case.
