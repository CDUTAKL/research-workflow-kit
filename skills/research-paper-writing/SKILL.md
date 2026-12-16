---
name: research-paper-writing
description: Use when drafting, rewriting, translating, polishing, or restructuring sections of a research paper, graduation thesis, dissertation, journal manuscript, conference paper, abstract, introduction, related work, methods, experiments, discussion, conclusion, or reviewer-facing revision.
---

# Research Paper Writing

Use this skill to produce clear, evidence-backed academic prose. It supports Chinese graduation theses and English research manuscripts. The writing should make the research problem, method, evidence, and contribution easy to evaluate.

## Core Rules

- Write from evidence: do not create results, citations, or claims that are not supported.
- Put the main point early in paragraphs and sections.
- Use concrete claims over vague importance statements.
- Keep contribution, method, and result claims distinct.
- Preserve the user's meaning when rewriting, but strengthen logic, flow, and academic tone.
- Mark missing citations or evidence explicitly.
- Check `evidence-promotion-policy.md` before moving `CLM-*` content into final prose; section IDs should use `SEC-*`.
- Before final polish, check section citation coverage and data-backed claim traceability when thesis console files exist.
- Before advisor-facing or final polish, use `docs/thesis/nature-style-writing-checklist.md` to check Introduction gap, related-work grouping, method reproducibility, results discipline, discussion boundaries, and overclaim risk.
- For Chinese thesis prose, read `references/chinese-academic-revision.md` before a naturalness/style pass. Diagnose concrete clarity or voice issues instead of applying a banned-word list; preserve evidence, claim strength, author voice, and required disclosures. Do not optimize for AI-detector scores.
- Before drafting or polishing, build a terminology ledger per `docs/thesis/terminology-ledger.md`: extract all recurring domain terms (methods, models, datasets, metrics, abbreviations), record canonical forms and variants, present to user, then lock and enforce across all sections.
- Use `docs/thesis/paper-type-taxonomy.md` to classify the manuscript (research/methods/hypothesis/algorithmic/review) before choosing section structure, argument chain, and drafting order.

## Workflow

Read `references/workflow.md` for section templates, paragraph patterns, Nature-derived polishing checks, and revision checklists. Read `references/chinese-academic-revision.md` for Chinese naturalness edits. Read `references/results-discussion-evidence-flow.md` when drafting or revising Results and Discussion so observations, interpretation, cross-study synthesis, and limitations remain distinct. Read `references/source-map.md` for source provenance.

1. Identify the target section, language, audience, and available evidence.
2. Classify the paper type using `docs/thesis/paper-type-taxonomy.md` to determine argument structure and drafting order.
3. Build the terminology ledger before drafting: extract recurring terms, present canonical forms, lock for the job.
4. Determine the section's job in the paper. Results reports study-specific observations and measured contrasts with calibrated local interpretation; Discussion synthesizes across experiments and literature, explains contribution and mechanisms cautiously, and states boundary conditions and limitations.
5. Draft or rewrite with a clear claim-evidence structure.
6. Check each paragraph for topic sentence, evidence, transition, and overclaiming.
7. For citation-heavy sections, consult `section-citation-map.md`; for data-backed claims, consult `data-availability.md`; for final/advisor text, consult `nature-style-writing-checklist.md`.
8. For Chinese final polish, apply the Chinese Academic Revision pass; for English or explicitly Nature-leaning prose, use the relevant Nature-style guidance. Check paper type, section job, reader question, hedging, sentence clarity, citation integrity, and overclaim risk.
9. Verify terminology consistency against the ledger; flag drift.
10. Return text plus unresolved evidence/citation gaps.

## Output Contract

For drafting, include:

- revised or drafted section
- rationale for major structure choices
- missing citations or evidence
- optional shorter/stronger alternatives when useful
- final-polish notes when Nature-derived style checks are applied
- for Chinese style revisions, a concise original/revised comparison and any author-confirmation items
- unresolved items from `nature-style-writing-checklist.md` when relevant
- Results/Discussion boundary and claim-evidence-limitation checks when those sections are edited

For thesis-wide writing, prefer this order unless the user provides a template:

1. method
2. experiments
3. result analysis
4. related work
5. introduction
6. abstract
7. conclusion

Do not overwrite a user's document unless they explicitly ask for file edits.
