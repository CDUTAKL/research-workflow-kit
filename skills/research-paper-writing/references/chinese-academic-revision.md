# Chinese Academic Revision

## Purpose and Boundaries

Use this guide to make Chinese thesis prose more specific, readable, and recognizably academic while preserving the author's meaning and responsibility for the work. It adapts useful methods from `henmuc/codex-academic-humanizer`; it is a local guide, not a detector, authorship substitute, or detector-evasion method.

- Do not optimize for AI-detector scores or promise that text will be undetectable.
- Do not invent facts, citations, experiments, mechanisms, examples, personal experience, or authorial intent.
- Do not strengthen a claim, remove a meaningful caveat, or change the scope of a conclusion for stylistic effect.
- Preserve required disclosure and follow the university's applicable rules for AI-assisted writing.
- The author must review substantive edits and remain able to explain every claim and interpretation.

## Revision Setup

Before editing, identify:

1. The manuscript version and exact section or paragraph in scope.
2. The section's job and the paragraph's reader question.
3. The paragraph's claim, support, interpretation, and limitation, using `claim-evidence-map.md`, `section-citation-map.md`, or source records when available.
4. The requested intensity: **light** for local language cleanup, **medium** by default for clarity and flow, or **deep** for substantial rewriting while preserving the argument. Flag cross-paragraph or cross-section restructuring separately.
5. The author's target voice if a writing sample is supplied. Otherwise use restrained, direct Chinese academic prose; do not invent a distinctive persona.

## Diagnose Before Rewriting

Point to a concrete passage and explain its reader-facing effect. Possible patterns include:

- stock transitions or repeated paragraph openings that do not express a real relation;
- generic importance statements, empty praise, or summaries that add no information;
- mechanically balanced lists or repeated sentence frames where the ideas are not genuinely parallel;
- abstract-noun chains, vague subjects, or nominalizations that hide who did what;
- repeated caveats, defensive framing, or conclusion language that merely restates the heading;
- smooth wording that masks an unclear claim, missing evidence, or unresolved contradiction.

These are diagnostic prompts, not forbidden words or a detector checklist. A phrase is not a problem merely because it is common in AI-generated text; revise only when it weakens precision, clarity, flow, or the author's voice.

## Revision Method

1. State the paragraph's existing point in plain language before changing it.
2. Replace vague phrasing only with details already present in the manuscript or verified evidence.
3. Vary sentence structure where repetition harms readability; retain parallel structure when it accurately compares methods, conditions, or results.
4. Prefer concrete subjects and verbs when they make responsibility and method clearer; do not force first person or conversational tone.
5. Keep Results observations separate from Discussion interpretation. Do not add a mechanism or causal explanation that the evidence does not establish.
6. Keep citation markers attached to the claims they support, and keep terminology consistent with `terminology-ledger.md`.
7. If a paragraph cannot be repaired without new evidence or an author decision, leave a clear question rather than smoothing over the gap.

## Meaning-Preservation Check

Compare the revision with its source and verify:

- claim polarity, scope, comparison direction, population/site, and conditions are unchanged;
- certainty and modality (for example, “may”, “suggests”, and “under this protocol”) are preserved;
- numbers, units, dates, identifiers, equations, model/data names, table/figure numbers, and citations are unchanged unless explicitly verified and authorized;
- no new causal link, novelty claim, generalization, or practical promise has appeared;
- limitations and evidence gaps remain visible;
- edits still match the section job and the author's intended argument.

If any invariant cannot be confirmed from the available material, mark it for author verification and do not present the revision as evidence-checked.

## Output Contract

For a short passage, provide:

1. A clean revised version.
2. A compact original/revised comparison with the reason for material changes.
3. Unresolved evidence, citation, or author-confirmation questions.

For a long section, work in bounded subsections and provide a change summary; do not silently replace a full manuscript. Distinguish language-only edits from changes to argument structure or claim meaning. Never report an AI-likelihood score.
