---
name: research-paper-figures
description: Use when planning, designing, reviewing, or generating research-paper figures, thesis figures, experiment plots, result tables, model diagrams, method pipelines, architecture schematics, Mermaid diagrams, captions, or publication-quality visualizations.
---

# Research Paper Figures

Use this skill to plan and produce figures and tables that support paper claims. Figures should explain evidence, not decorate the paper.

## Core Rules

- Every figure/table must support a specific claim or clarify a necessary method detail.
- Use manuscript-facing `FIG-*` IDs for final figures, tables, and architecture visuals; map legacy `Fig-*`, `Table-*`, or `Arch-*` labels before final audit.
- Prefer reproducible plots from data over screenshots.
- For data-backed figures, confirm source data or data-availability status when `docs/thesis/data-availability.md` exists.
- For route diagrams, method architecture diagrams, mechanism diagrams, workflow diagrams, and system-structure figures, prefer the local `drawio-academic-skills` overlay backed by the sibling `drawio` skill. Use its YAML-first, offline, editable `.drawio` + SVG workflow as the default formal route.
- For a new academic figure with no user-supplied reference image, Image Gen is a required visual-baseline stage: `Image Gen -> content/topology/palette/layout check -> native draw.io redraw`. If the user provides a reliable reference image, use that image instead. Never treat the generated bitmap as the final manuscript figure.
- Use an academic PPT template as a secondary route when a suitable template exists and PPTX editability or defense-slide packaging is more valuable. Use Presentations/PPTX for packaging, not as a prerequisite for every schematic.
- Use Python or the Nature-style renderer for data-backed plots. Use Figma or BioRender only as optional polish/refinement tools when draw.io/Python output needs a stronger visual finish.
- Use Build Web Data Visualization rules for chart choice, dashboard charts, evidence graphs, interaction design, accessible contrast, label readability, responsive layout, and visual regression/QA planning.
- Use `docs/thesis/figure-style-qa.md` before advisor-facing or final thesis figures are marked ready.
- Use Product Design for advisor-facing readability, information hierarchy, and visual comprehension review; record the decision in `docs/thesis/visual-design-review.md` when a figure, Dashboard view, or defense slide will be shown to humans for feedback.
- Do not insert Image Gen outputs directly into a thesis or manuscript as final figures unless the user explicitly accepts AI-generated bitmap provenance. Formal figures should be redrawn, source-traceable, and free of generated-image metadata when possible.
- Keep visual style consistent across figures.
- Use accessible contrast, readable labels, and publication-ready export formats.
- Do not use chart types that hide uncertainty or exaggerate small differences.

## Workflow

Read `references/workflow.md` for figure planning, plotting conventions, Nature-derived figure-readiness rules, and caption templates. Read `references/dual-platform-diagram-replica.md` when adapting reference images into Mac draw.io or Windows Visio redraw workflows. Read `references/nature-figure-controlled-port.md` when generating Nature-style bar, line, heatmap, scatter, radar, distribution, forest, log-scale, ablation, threshold, confusion-matrix, image-plate, or multi-panel figures. Read `references/nature-figure-template-roadmap.md` when extending the local template library. Read `references/figure-audit-standard.md` when reviewing publication-ready, thesis-ready, Nature-style, or final submission figures. Read `references/network-architecture-figure.md` when drawing CNN, ResNet, U-Net, Transformer, attention, feature-fusion, or other neural-network architecture figures. Read `references/source-map.md` for source provenance.

1. Build a figure/table inventory tied to paper claims.
2. Identify required input data for every visual, including experiment runbook, registry, output paths, claim-evidence map, section-citation map, and data availability records when available.
3. Choose chart or diagram types based on the evidence.
4. Specify caption claims, labels, units, scales, uncertainty display, accessibility constraints, and export formats.
5. For publication-level or "Nature-style" figures, establish the figure contract before plotting: core conclusion, evidence chain, panel hierarchy, backend, dimensions, editable text, source-data traceability, and export formats.
6. For final or advisor-facing figures, run `figure-style-qa.md` and the figure audit standard before presenting them as ready.
7. For advisor-facing visuals, record a Product Design readability review separately from scientific figure QA; Product Design checks whether people can understand the artifact, while Build Web Data Visualization checks whether data encodings are truthful.
8. For schematic figures, run the local academic draw.io route before formal delivery:
   - freeze the figure contract: conclusion, source records, module list, arrows, labels, and caption wording;
   - generate a visual reference when no reliable source image exists, or inspect the supplied reference, then check scientific content, topology, labels, palette, spacing, and unsupported modules before redraw;
   - create a reference-to-spec reconciliation table with stable node IDs, edge IDs, layout anchors, visual tokens, and explicit uncertainties;
   - author the canonical YAML/spec and render native draw.io cells through `drawio-academic-skills` and its sibling `drawio` CLI;
   - use Graphviz/ELK for first-pass placement, then freeze reference-critical modules, formulas, legends, and section anchors before manual refinement;
   - inspect exported SVG/PNG for text overflow, broken arrows, inconsistent borders, clipped formulas, and node-budget problems;
   - run the local icon catalog validator when custom SVG icons are used and record source/license provenance;
   - export editable `.drawio` + SVG by default, with PNG/PDF/JPG when requested or available;
   - use an academic PPT template as a secondary route when a suitable template exists, and package the final figure into PPTX when needed for defense.
9. For common result figures, prefer the local Nature-style template renderer in `skills/research-paper-figures/scripts/nature_plot_templates.py` or the installed equivalent under `~/.codex/skills/research-paper-figures/scripts/`: write or inspect a figure spec JSON, render SVG/PDF/PNG, and review the QA report.
10. For network architecture diagrams, prefer editable vector shapes, feature-map stacks, module grouping, and clean hierarchy over generic rectangular flowcharts.
11. For network architecture diagrams, record the source of truth (`model.py`, paper, `.network.json`, or manual architecture spec), create a visual reference with Image Gen when no reliable image is supplied, then redraw formally through `drawio-academic-skills` by default. Use SVG/PDF/PNG exports for the thesis and PPTX packaging for defense. Figma/BioRender remain optional polish tools; legacy renderers may remain structure helpers.
12. When asked to generate plots, inspect available data and use project-standard Python tooling if present unless the user explicitly requests R.
13. For web dashboard or interactive evidence visuals, keep the source record in `docs/thesis/`, use the local dashboard only as a rendering/action layer, and verify that the chart remains legible on desktop and mobile.

## Output Contract

Always include:

- figure/table list
- purpose of each visual
- required input data
- experiment/runbook source for data-backed figures when applicable
- data availability or section citation source when the figure supports a data-backed or literature-backed claim
- recommended visual type
- Build Web Data Visualization QA notes for chart/dashboard/evidence graph work
- Product Design readability review status for advisor-facing visuals
- caption draft
- plotting/style rules
- publication-grade figure contract when relevant
- draw.io spec/source paths, Image Gen or other reference path when used, and PPT template path/PPTX edit notes only when the secondary PPT route is chosen
- reference-to-spec reconciliation path, layout engine used, frozen-anchor record, and icon-catalog validation result when applicable
- Nature-style figure audit findings when reviewing final figures
- figure-style QA status for advisor-facing or final visuals
- Nature-style figure spec, template type, generated files, and QA report when a common result figure is produced
- network-architecture visual grammar when relevant
- formal drawing/editing tool, PPTX/draw.io source/export paths, source-of-truth record, generated files, metadata/provenance check, and QA report when a network architecture or method figure is produced
- platform route: `local_mac_drawio` or `windows_visio` when a reference image is replicated
- LaTeX or Word insertion advice

If data is missing, return a figure specification and data requirements instead of inventing values.
