---
name: drawio-academic-skills
version: "3.0.0"
description: "Use when creating, editing, or replicating a draw.io diagram for a paper, thesis, dissertation, journal, conference, IEEE/ACM submission, manuscript, camera-ready, Word/LaTeX figure, or other publication. Prefer it to drawio. Check venue, figure type, colors, captions, legends, formulas, and print readability for architecture, workflow, roadmap, network-topology, and paper replicas."
license: MIT
homepage: https://github.com/CDUTAKL/drawio-skills
compatibility: "Requires sibling ../drawio in the same skills directory. Node 20+ is required for the shared YAML/CLI workflow. draw.io Desktop produces the default 300dpi PNG (plus PDF/JPG or embedded .drawio.svg); without it, image exports fall back to a standalone SVG. No MCP server is required."
platforms: [macos, linux, windows]
metadata:
  category: visual-design
  tags:
    - drawio
    - academic
    - paper-figure
    - ieee
    - thesis
    - manuscript
    - workflow
    - math
    - svg
argument-hint: [figure-description-or-instruction]
---

# Draw.io Academic Overlay

Create, edit, replicate, validate, and export publication-ready draw.io figures by applying academic policy on top of the sibling Draw.io Base Skill. This overlay is intentionally thin: it owns academic policy/gates, academic docs, and paper examples; the sibling base at `../drawio` owns all shared execution (CLI, schema, renderer, themes including `academic`/`academic-color`, references, examples, style presets, Desktop export).

## Required Sibling Base

Resolve shared resources relative to this overlay directory:

- CLI `../drawio/scripts/cli.js`; URL fallback `../drawio/scripts/runtime/diagrams-net-url.js`
- Schema `../drawio/assets/schemas/spec.schema.json`; themes `../drawio/assets/themes/`; palettes `../drawio/assets/palettes/`
- References `../drawio/references/docs/`, `../drawio/references/official/`, `../drawio/references/workflows/`, `../drawio/references/examples/`; shared rework contract `../drawio/references/workflows/visual-review.md`; on-demand five-tool matrix `../drawio/references/docs/harness-compatibility.md` (do not copy into this overlay)
- Built-in style presets `../drawio/styles/built-in/`

Overlay-local assets: `references/docs/publication-overlay.md`, `academic-figure-playbook.md`, `academic-export-checklist.md`, `references/examples/`, `references/templates/`.

If `../drawio/scripts/cli.js` is missing, stop and report that the sibling base skill must be installed next to this overlay; never silently recreate or vendor-copy base resources into the overlay.

## Non-Negotiable Contract

- Keep academic authoring YAML-first and offline-first. Never create, require, or route through `.mcp.json`, MCP, or a live backend.
- Treat `.drawio` and a 300dpi `.png` (via draw.io Desktop) as the default academic final deliverables; SVG is the offline fallback without Desktop — report the fallback and never claim files that were not produced.
- Keep `.spec.yaml`, `.arch.json`, raw YAML, and diagnostics in a project-local work directory such as `.drawio-tmp/<name>/`, unless the user explicitly asks for a reproducible sidecar bundle beside the final output.
- Perform paper-readability and visual self-checks on the exported PNG (or the fallback SVG) first. Do not substitute browser or Playwright screenshots when an exported artifact exists.
- Use the sibling base `../drawio/references/workflows/visual-review.md` for preview structure, issue records, YAML-first rework, and stopping rules; this overlay adds only publication checks.
- Treat external image-generation previews as optional concept previews only. They never replace YAML, artifacts, sidecars, or exported-artifact verification.
- Do not create or modify scratch JS scripts under a user's project-local `.agents/skills/drawio`; port durable fixes to the sibling base skill source instead.

## Academic Preflight

Before generating or editing, determine and state: venue/audience; figure type (`architecture`, `roadmap`, or `workflow`); color policy; caption/legend/title, formula, and text-fidelity needs; export expectations. Estimate the **node budget** (authoritative targets, thresholds, and split strategies: `references/docs/academic-figure-playbook.md § Node Budget Management`); over target, confirm a split/simplify strategy with the user and start from the compact patterns in `references/templates/`. Full decision detail: `references/docs/publication-overlay.md § Required Academic Decisions`.

### Palette Preflight

After the venue is known, if the user did not specify a palette, ask once as a single-select using the host's actual question tool if present; otherwise ask in ordinary text: venue recommendation first with `(Recommended)`, 3-4 choices, each palette's `displayName` as the label, and colorblind/grayscale safety plus venue rationale in each description. Venue map: `references/docs/academic-figure-playbook.md § Venue Palette Mapping`.

If the user already specified a palette or an unambiguous style, map it directly and do not ask. For academic replication, preserve the source palette and skip selection unless the user explicitly requests normalization. Record the chosen name in `meta.palette`. The completion report must name the palette and its colorblind/grayscale safety flags, including any print-gate downgrade.

## Source Understanding

Extract only what the figure needs from papers, reference images, or text-only prompts; keep uncertainties explicit. See `references/docs/publication-overlay.md § Source Understanding` and `references/docs/academic-figure-playbook.md § Scientific Figure Patterns`.

## Diagram Plan Gate

For complex paper-derived figures or academic image-replication work, present a concise diagram plan and wait for confirmation before rendering; simple academic diagrams may skip the gate. Template: `references/docs/publication-overlay.md § Diagram Plan Gate`.

## Optional Image Preview

Only after the diagram plan is confirmed, and only with privacy approval before sending unpublished or sensitive content; treat generated text as approximate and correct final labels/formulas/geometry in YAML. Full rules: `references/docs/publication-overlay.md § Optional Image Preview`.

## Task Routing

Choose one route, then load only its files. `overlay` = this directory; `base` = the sibling, resolved from this directory.

- `academic-create` — paper, thesis, IEEE, manuscript, journal, publication-ready figure → overlay `references/docs/publication-overlay.md`, `academic-figure-playbook.md`, `academic-export-checklist.md`; base `../drawio/references/workflows/create.md`
- `math-formula` — formula, equation, LaTeX, AsciiMath, MathJax, 公式 → base `../drawio/references/docs/math-typesetting.md`, `design-system/formulas.md`
- `edit` — modify an academic bundle or imported `.drawio` → base `../drawio/references/workflows/edit.md`, `../drawio/references/docs/migration-readiness.md`
- `replicate` — redraw screenshot, image, SVG, or reference paper figure → overlay `references/docs/publication-overlay.md`; base `../drawio/references/workflows/replicate.md`, `../drawio/references/docs/design-system/specification.md`, `color-guide.md`
- `base-capabilities` — code/config/live imports, raster extraction, local PNG/JPEG assets, multi-page bundles, AI/SysML/BPMN stencils, or offline postprocess before publication checks → base `../drawio/references/docs/upstream-capability-compatibility.md`, `local-image-assets.md`; overlay `references/docs/publication-overlay.md`
- `stencil-heavy` — academic cloud, network, AWS, Azure, GCP, Cisco, Kubernetes figure → base `../drawio/references/docs/stencil-library-guide.md`, `ieee-network-diagrams.md`, `../drawio/references/official/xml-reference.md`
- `style-preset` — learn/use/list/delete/rename visual style presets → base `../drawio/references/docs/style-extraction.md`, `style-presets.md`, `../drawio/styles/built-in/`
- `direct-xml-exception` — tiny handoff-only XML or exact mxGraph control → base `../drawio/references/upstream/pure-drawio-skill.md`, `../drawio/references/official/xml-reference.md`

## Academic Defaults

For academic-paper requests, set these before rendering:

```yaml
meta:
  profile: academic-paper
  figureType: architecture # architecture | roadmap | workflow
  theme: academic # or academic-color when color is acceptable
  palette: okabe-ito # from venue preflight; ieee-bw for IEEE print
  title: Caption-ready title
  description: One sentence explaining the figure intent
  legend: Required when symbols, colors, line styles, or icons need explanation
  print: { target: cn-thesis } # optional gate: cn-thesis | ieee-single | ieee-double
```

Default deliverables:

- `<name>.drawio`
- `<name>.png` (300dpi, via draw.io Desktop; falls back to `<name>.svg` without Desktop)

Intermediate work directory:

- `<name>.spec.yaml`, `<name>.arch.json`, raw or normalized YAML, diagnostics

**For journal / IEEE vector submission, explicitly export `<name>.pdf` (or `.svg`)** — vector required, not raster PNG. Other formats only on request.

## Create Flow

1. Classify the figure as `architecture`, `roadmap`, or `workflow`; complex paper-derived requests confirm the diagram plan first (preview only after confirmation).
2. Draft or normalize the YAML spec as the canonical source; shorten labels before shrinking fonts.
3. Validate and render through the sibling base CLI, then self-check the exported artifact before reporting:

```bash
node ../drawio/scripts/cli.js input.yaml figure.drawio --validate --write-sidecars --sidecar-dir .drawio-tmp/figure --strict-warnings
node ../drawio/scripts/cli.js input.yaml figure.png --validate --use-desktop
```

Figure-type patterns: `references/docs/academic-figure-playbook.md`.

## Edit and Replicate Flow

- Edit the `.spec.yaml` sidecar first; if only `.drawio` exists, import via the base CLI (`--input-format drawio --export-spec`).
- For image/SVG replication, preserve text boxes, captions, legends, formulas, edge labels, baseline/offset, font family/size/italic state, alignment, and spacing when visible; use explicit `bounds` for standalone text/formula blocks and `labelOffset` for connector labels off the line.
- Keep regenerated files on the same basename for round-trippable artifacts and sidecars.

### Reference replication acceptance

Before drawing, inventory the original by region. Record every text block, formula, shape, repeated motif, and connector. Give junctions, endpoints, waypoints, and arrow directions explicit entries or references. For each row, record how the original should look and what must pass in the final export. Follow the [reference image checklist](references/docs/academic-export-checklist.md#reference-image-replication-acceptance).

For precise raster replication, use OpenCV measurements in source coordinates for visible boundaries and line centerlines. Check the detections against the source and use the measured coordinates ahead of grid snapping, auto layout, or style defaults. Read the source visually to establish topology, lettering, and ambiguous connections. For vector references, prefer native geometry when available. Record manual measurements and their uncertainty when OpenCV is unavailable or a detection is ambiguous.

Before assembling a dense figure, render a representative sample with the delivery renderer. Calibrate each distinct text class, a complete connector with its endpoints, and one of each repeated compound shape. Sample each material face at multiple clean points before choosing its fill. Base acceptance on observed source geometry and appearance, including any visible gap at arrow landings. Record unresolved features before copying the samples across the page.

Before committing to a sample, check a second instance that was kept out of calibration, when the reference permits. Inspect preflight exports and close known sample defects before drawing the full page. Record individual gridline offsets for nonuniform grids, and verify that the renderer actually draws the selected font style. Use the same observed measurements and fixed thresholds in the source, preflight and full export.

For formulas with superscripts, fit the main glyph and script as separate typographic elements when shared settings fail. For compound shapes, inspect the complete exemplar with labels, face colors, and projected lines present together. The [specialized acceptance checks](references/docs/academic-export-checklist.md#specialized-type-fill-and-compound-shape-checks) cover font fallback, clean face-interior sampling, and face-specific line treatment.

Keep the reference crops, acceptance tolerances, and first full export fixed across revisions. Work through the failing rows on each full export, and recheck nearby and previously passing regions. Use local evidence to clear each row, including clean fill samples, ink profiles, or measured line cross-sections.

Include dimension captions and axis labels in typography preflight. Freeze measured styles only after the delivery renderer reproduces the individual labels and the complete representative compound shape within the recorded tolerances. Resolve failing sample rows before assembling the first full export where the source supports a correction.

After every edit, regenerate the actual delivery artifact. Compare registered, same-scale crops against the source, following the inventory from source to export so omissions are visible. Record the source and export crop paths and pass/fail evidence per item. Reopen failed rows, re-export, and recheck the affected and neighboring rows. An unverified critical item keeps the fidelity claim open. Source code and intermediate previews do not establish visual acceptance.

## Export Policy

Vector submission (journal/IEEE) exports PDF (or SVG) explicitly. Without Desktop, generate a diagrams.net URL and report the missing export honestly:

```bash
node ../drawio/scripts/cli.js input.yaml figure.pdf --validate --use-desktop
node ../drawio/scripts/runtime/diagrams-net-url.js figure.drawio
```

## Style Presets

Use overlay-specific user presets first (`~/.drawio-academic-skills/styles/`), then sibling base bundled presets (`../drawio/styles/built-in/`). Never mutate bundled base presets; copy into the user preset directory before editing or defaulting.

## Final export measurements

Before drawing, record the mode, reference revision, target width, exact editable labels (including duplicates), critical regions, font faces and tolerances. Explicit source typography overrides default font choices. Read the measurement section in `references/docs/academic-export-checklist.md`. From this skill directory run `python3 ../drawio/scripts/qa/figure_qa.py manifest.json` on the final exports. Keep the report with the revision.

- `replicate` compares the frozen reference at identical scale. Do not silently improve it.
- `refine` records authorized changes and compares changed regions against the approved new target. Recheck unchanged regions against the previous version.
- `publication` additionally requires physical width, font size, stroke, contrast and a page-size proof. Report assumed widths explicitly.

Inspect Chinese, Latin, formulas, dashed frames, dividers, arrow junctions and dense labels separately. Verify draw.io text after reopening and export SVG/PDF/PNG from the same revision. A failing, missing or unmeasured required check blocks a full pass. Correct the source and repeat the entire affected set. Never relax a threshold after seeing the result to claim success.

### Editable Desktop compensation

For editable flat replicas, follow the compensation procedure in `references/docs/academic-export-checklist.md`. Run `compensate.py` for bounded native baseline, canvas and matrix trials. Check retained exports and report direct Desktop results separately from optional reference-assisted `register-desktop.py` results. Preserve editable objects and all original files.

## Quality Gate

Do not claim completion until:

- final `.drawio` and `.png` (or fallback `.svg`) align with work-dir `.spec.yaml`/`.arch.json`; `meta.profile` is `academic-paper` and `meta.figureType` is `architecture`, `roadmap`, or `workflow`
- node count satisfies the playbook budget (`references/docs/academic-figure-playbook.md § Node Budget Management`); split or simplify when exceeded
- labels readable at paper/A4 scale; formulas use official delimiters (`$$...$$`, `\(...\)`, AsciiMath backticks); font classes follow the ladder with no label-fit overflow warnings
- mixed CJK/Latin labels resolve to the Times New Roman + SimSun stack (theme `cjk` stack or `meta.font`)
- captions, legends, callouts, formulas, and edge labels are not clipped or placed on connector lines; legends compact (single multi-line text node)
- colors are not the only carrier of meaning; `meta.palette` matches the venue decision; `PALETTE_PRINT_GATE` is clear — offer `ieee-bw`/`tol-high-contrast` when strict print safety fails
- the visual self-check followed sibling base `../drawio/references/workflows/visual-review.md` on the exported PNG (or fallback SVG) before any live/browser preview; academic checks additionally cover A4 readability, caption/legend, formulas, print meaning, and venue constraints
- requested Desktop exports were attempted or reported unavailable; no MCP config, server, or live backend required
- referenced local image assets declare a non-empty `raster_reason`, `atomic_raster_unit: true`, and `contains_reconstructable_content: false`

## Completion Report

End with a concise report: deliverables with paths; intermediate work directory when sidecars were generated; sibling base CLI commands run; the selected palette, its colorblind/grayscale safety flags, and any print-gate downgrade; unavailable Desktop exports and the fallback provided; remaining venue-specific manual checks.

## Editable PowerPoint export

For 可编辑PPT、在PPT里修改论文图、PowerPoint or PPTX editing, use the approved source revision. Keep the original files. Run the following from this skill directory. The first command creates an unchecked working deck. The second creates a new deck, renders each slide in LibreOffice and checks it against the approved PNGs.

```sh
python3 ../drawio/scripts/academic/editable_pptx.py working.pptx figure.svg other.drawio
python3 ../drawio/scripts/academic/pptx_loop.py new-review figure.svg other.drawio
```

Read [native PPTX export and acceptance](../drawio/references/docs/editable-pptx.md) for dependencies, supported geometry and limits. Use one reference per page, such as `figure.png` or `other.p1.png` and `other.p2.png`. Preserve ordinary text, superscript and subscript runs, translated groups, straight connectors and both arrow ends. Open, solid, unfilled SVG Béziers stay editable. Prepare special stencils, implicit routes, HTML math, clips, elliptical arcs and other curve styles separately. Declare a font family and size directly or by inheritance. Check fixed source label and script crops, native text and positioned PDF characters. Withhold automatic selection for uncertain text evidence. Never flatten a slide into a picture.

### Rendered PPTX QA v3

Require unique object IDs per slide. Regenerate an older deck with duplicate IDs from its source. Text adjustments must preserve characters, object order and non-text artwork. On rotated axis labels, verify the reading direction and script offsets in the rendered PDF.

Before fitting SVG labels, run `python3 ../drawio/scripts/academic/pptx_source_probe.py source-check.json figure.svg` with the approved PNG on the target machine. Recheck font rendering if the unchanged source already differs. Keep the reference and native scores fixed.

Inspect the one optional stroke pass in `strokeVerification` before calibrating mixed Chinese and Latin text. Keep all fixed source boxes, including failed ones. Use `DRAWIO_FREEZE_STROKES=1` to lock every connector from the start. For SVG inputs, `pptx_control.py` reports the independent SVG-to-PDF baseline, glyph displacement and symbol substitutions. Read whole-page and all-checks results separately.

For persistent spacing at unspaced CJK and Latin boundaries, `pptx_phrases.py` can create a separate, editable word group diagnostic from an unselected SVG review. Use it only when word-level editing is acceptable. Recheck its actual PDF. Keep the original single-label score.

For publication files after editing, use `pptx_print.py` with its paired `canvas.json`, then `pptx_print_check.py` against approved references. This separate native-object readback cannot certify how PowerPoint or LibreOffice displays the deck. See the native PPTX guide above for commands, supported edits and manual checks.

Read `qa.json`. A failed page, endpoint, bend, junction or line interior blocks that candidate. Inspect the paired reference and PDF crops. Resolve each `manualReview` entry from the source semantics before delivery. Crossings alone do not establish connectivity. Never deliver a diagnostic round as an accepted file. Inspect the selected PDF and reopen the matching PPTX on the intended platform. Check fonts, script offsets, shadows, colorbars, edge labels and arrow directions. Retain the PNG crops used to check branches and compact formulas. Disclose the renderer, missing checks and differences. The normalized RGB difference is not a percent fidelity score.

### Mixed-script and formula calibration

For academic replication with editable draw.io and PPTX, check 中英文混排、公式上下标、字体回退 on final exports. For matched flat sources run [editable typography calibration](references/docs/editable-type-calibration.md) before delivery. Record expected mixed labels, paired bases and scripts, actual fonts and reference bounds before editing. Inspect coverage before interpreting aggregate scores. Measure with OpenCV, lock the anchors, compare native renderers separately, retain each better label, then export the selected documents again. Reopen and verify editability and typography. Flag skipped labels, glyph substitutions, line collisions and target platforms still needing visual review.
