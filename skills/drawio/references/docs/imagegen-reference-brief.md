# ImageGen Reference Brief for Scientific Draw.io Figures

Use this brief before native draw.io authoring whenever the user did not provide a reliable visual reference. The generated image is a visual contract, not the editable deliverable. Apply the quantitative defaults below unless the target journal, thesis template, or supplied reference overrides them.

## Quantitative Visual Contract

### 1. Canvas and Grid

- Default aspect ratio: `16:7` for a wide method or architecture figure.
- Print width: `8 cm` for single-column figures and `16 cm` for double-column figures; preserve the aspect ratio unless the venue specifies another size.
- Output: vector-first (`.drawio` + SVG/PDF); use `600 DPI` only for raster PNG/JPG exports.
- Safety margin: keep at least `5%` of the canvas width on every side; no node, arrowhead, legend, or label may touch the canvas boundary.
- Grid: use an `8 px` base grid and a `16 px` structural grid. Module bounds, arrow bends, and text baselines must snap to the base grid; major sections should align to the structural grid.
- Default reading direction: left-to-right. Allocate section widths according to actual information density, module count, label length, and connector topology. `25% / 45% / 30%` may be used only as an initial reference for a balanced three-zone layout, never as a fixed requirement.

### 2. Layout and Alignment

- Keep module edges, titles, repeated nodes, and baselines aligned to shared x/y guides.
- Use equal gaps within a repeated group; default gap is `24 px`, with `32-48 px` between major sections.
- Use stable repeated node sizes; do not resize one peer node to fit a single long label. Shorten labels or wrap at deliberate breakpoints.
- Reserve a dedicated bottom or right strip for the legend; do not squeeze it into the main information flow.

### 3. Connectors and Arrows

- Main information flow: `1.5 pt` solid line.
- Secondary information flow: `1.0 pt` solid line.
- Feedback/control: `0.75 pt` dashed line.
- Optional/auxiliary path: `0.75 pt` dotted line.
- Semantics: solid = forward data flow; dashed = feedback/control; dotted = optional or auxiliary.
- Route edges orthogonally with horizontal/vertical segments only; do not draw diagonal lines through modules.
- Keep at least one `8 px` grid interval between parallel corridors and avoid acute bends.
- Secondary paths must yield to primary paths. Put horizontal auxiliary corridors outside the main vertical corridor when they would cross.
- Attach edges at side midpoints or snapped grid ports. Never attach at arbitrary corner points.
- Select one arrowhead family for the whole figure: filled triangle or open triangle. Use line style, weight, or labels for semantic distinctions rather than mixing arrowhead families. Keep arrowhead size proportional to line weight.
- Keep the final straight segment before the target at least `20 px` long so the arrowhead does not collide with a bend.

### 4. Typography and Formulas

- Chinese: one sans-serif family, default `Source Han Sans SC` / `Noto Sans CJK SC`.
- English, numerals, and formulas: one family, default `Times New Roman` for publication figures or `Arial` when the venue requires sans-serif.
- Section title: `14 pt`, bold.
- Module title: `12 pt`, bold.
- Body label: `10 pt`, regular.
- Annotation, subscript, and superscript: `8 pt`, regular; target `70%` of body size for mathematical subscripts/superscripts.
- Use LaTeX/MathJax-compatible notation for formulas. Do not invent or paraphrase formulas in Image Gen.
- Use one alignment policy within repeated modules: centered for compact blocks or left-aligned for explanatory modules. Formulas are vertically centered.
- Define abbreviations on first use or in the legend; do not place unexplained acronyms in the final figure.

### 5. Color Tokens and Contrast

Use this default low-saturation, high-lightness palette unless the supplied reference or venue overrides it:

| Role | Dark | Mid fill | Light background |
|---|---|---|---|
| Context/input | `#3B6E8F` | `#8FB8CC` | `#EAF3F7` |
| Core method | `#5C7F5B` | `#A9C3A5` | `#EDF5EC` |
| Output/evaluation | `#9A6A4F` | `#D5AE91` | `#F8EFE9` |
| Warning/decision | `#8A6D3B` | `#D8BF82` | `#FAF5E6` |

- Use no more than `3-4` semantic accent colors and at most `3` shades per accent; neutrals do not count as semantic accents.
- Default neutrals: border `#53616B`, divider `#B8C2C8`, body text `#1F2933`, annotation text `#5B6770`, canvas `#FFFFFF`.
- Text/background contrast must be at least `4.5:1`; large text should target `3:1` or higher, but do not rely on the exception for paper-scale labels.
- Never encode the only distinction with red versus green. Add line style, shape, label, or pattern semantics.
- Avoid gradients, neon colors, and saturated fills unless they are explicitly required by the source reference.

### 6. Legend and Special Markers

- The legend must cover every non-default visual encoding: arrow type, module type, color role, icon meaning, and special border.
- Place the legend in the reserved bottom or right strip. Align symbols and labels to the same baseline; use `10 pt` body text and `8 pt` notes.
- Frozen or fixed parameters: lock icon plus dashed border, fixed at the module's top-right corner.
- Branch-only content: gray `8 pt` annotation at the branch origin or module top-right, never floating between unrelated nodes.
- Calculation/formula module: rounded rectangle with the same corner radius and border family throughout the figure.

### 7. Embedded Insets and Negative Constraints

- Embedded network/model mini-diagrams must use the same minimal line style, node radius, line weights, and palette as the parent figure.
- Repeated insets must share identical outer dimensions and internal spacing; default inset gap is `16 px`.
- Prohibit shadows, gradients, glows, 3D perspective, decorative textures, watermarks, arbitrary font mixing, mixed corner radii, mixed arrow families, clipped labels, overlapping elements, diagonal arrows through modules, unexplained abbreviations, and unlegendized colors or line styles.
- Prohibit automatic line wrapping that changes a repeated module's geometry. Insert deliberate line breaks in the source labels instead.

## Prompt Contract

Specify all of the following in the Image Gen prompt:

- **Purpose**: method workflow, network architecture, model structure, mechanism, or experiment pipeline.
- **Reading direction**: left-to-right, top-to-bottom, or central hub with radial branches.
- **Sections**: named modules and their order; identify inputs, transformations, fusion points, outputs, and feedback loops.
- **Topology**: every arrow direction, branch, merge, skip connection, and edge label that must appear.
- **Text policy**: use short English labels or exact user-provided labels; never invent paper claims, equations, metrics, or module names.
- **Color policy**: white background; 3-4 semantic accent colors with at most 3 shades each; one color role per semantic category; grayscale-safe contrast; no gradients unless explicitly requested.
- **Layout policy**: balanced whitespace, aligned columns/rows, stable module widths, no decorative clutter, no overlapping arrows, no tiny labels.
- **Academic style**: clean vector-like schematic, restrained line weights, consistent rounded rectangles/containers, publication-safe typography.
- **Negative constraints**: no photorealism, no 3D perspective, no illegible pseudo-text, no watermark, no extra modules, no ambiguous arrows.

## Mandatory Follow-up

1. Inspect the generated preview for module count, topology, label intent, color roles, and layout.
2. Treat generated text as provisional. Copy exact labels from the source plan into the YAML spec.
3. Redraw the figure natively with draw.io cells. Do not embed the preview as the final figure.
4. Record the preview path beside the work directory when reproducibility matters.
5. After native SVG export, run the typography/contrast QA script. A visually plausible reference does not prove that the exported font is installed or that paper-scale text meets the contrast threshold.

## Reference-to-Spec Reconciliation

Before native redraw, create a small reconciliation table in the work directory. Every visible item in the reference must be assigned one status:

| Item | Required record |
|---|---|
| Node/module | stable ID, exact label, semantic type, section, source confidence |
| Connector | source ID, target ID, direction, semantic type, label, routing corridor |
| Layout anchor | x/y or bounds, alignment group, frozen/manual flag |
| Visual token | fill, border, line width, font, icon, legend entry |
| Uncertainty | missing/ambiguous content, proposed resolution, approval status |

Do not redraw until every arrow and every reference-critical module has an ID. Mark uncertain content explicitly rather than inventing a visually plausible substitute.

## ImageGen Replication Principles

### 1. Treat the ImageGen image as a visual hypothesis

The generated image is a proposal for composition, hierarchy, spacing, and visual grammar. It is never the scientific source of truth. Papers, code, experiment records, user-provided labels, and the approved figure contract override the image whenever they disagree.

### 2. Preserve three kinds of fidelity separately

- **Semantic fidelity**: preserve the correct modules, labels, inputs, outputs, branches, merges, loops, and direction of information flow.
- **Geometric fidelity**: preserve relative section order, hierarchy, alignment, spacing rhythm, anchor positions, and inset proportions after snapping to the draw.io grid.
- **Stylistic fidelity**: preserve palette roles, line-weight hierarchy, corner-radius family, typography hierarchy, icon treatment, and legend grammar.

Semantic fidelity has priority over geometric fidelity; geometric fidelity has priority over decorative resemblance.

### 3. Never copy uncertain AI content literally

- Do not copy pseudo-text, invented abbreviations, fabricated equations, invented metrics, or ambiguous arrows from the image.
- Replace every visible label with the exact approved label from the reconciliation table.
- Reconstruct small network/model insets from an explicit node-edge specification. Do not trace an ambiguous AI-generated inset as if it were verified architecture.
- If a visual element cannot be verified, mark it as `uncertain`, omit it, or ask for clarification; do not silently convert uncertainty into a factual claim.

### 4. Redraw natively, do not embed the reference

- Use native draw.io rectangles, containers, text, formulas, connectors, ports, and registered icons.
- Do not place the generated PNG/JPG inside the final `.drawio` as a background or screenshot layer.
- Do not use OCR output as the canonical text source.
- Preserve the reference image separately as provenance: `reference-image`, `reference-contract`, and `reconciliation` files should remain outside the final figure canvas.

### 5. Extract visual tokens before drawing

Before creating cells, record the reference's effective tokens: canvas ratio, margin, grid rhythm, section bounds, node dimensions, gap sizes, fill/border colors, line widths, arrow family, font hierarchy, corner radius, icon scale, and legend position. Quantize these values to the approved contract instead of copying noisy pixel variations.

### 6. Correct impossible or misleading composition

Do not preserve a reference feature if it creates overlapping labels, arrows through modules, unreadable paper-scale text, unexplained color semantics, or a false causal relationship. Keep the intended hierarchy and meaning, then repair the geometry using grid alignment, orthogonal routing, explicit ports, and frozen anchors.

### 7. Use a two-pass review

1. **Content pass**: compare node/edge inventory, labels, direction, branches, formulas, and evidence claims against the source contract.
2. **Visual pass**: compare hierarchy, section proportions, spacing, palette, line weights, font availability, contrast, legend completeness, and paper-scale readability against the reference and quantitative contract.

Report any deliberate deviation from the ImageGen image, especially omitted decorative elements, corrected labels, corrected topology, or resized sections.

## Unit and Font Conversion

The brief uses print points while draw.io styles use CSS pixels. At the default 96 DPI working scale, use `1 pt = 1.333 px` as the conversion reference:

| Print target | Draw.io working size |
|---:|---:|
| 14 pt | 19 px |
| 12 pt | 16 px |
| 10 pt | 13 px |
| 8 pt | 11 px |

Check actual installed fonts before rendering. If `Source Han Sans SC`, `Noto Sans CJK SC`, or `Times New Roman` is unavailable, record the selected fallback in the figure QA note and use one fallback consistently.

## Layout Freeze Policy

Use automatic layout only for the first structured placement or for a deliberately reset layout. After the reference-to-spec reconciliation:

1. Freeze reference-critical modules, repeated insets, formulas, legends, and major section anchors.
2. Run Graphviz/ELK only on the remaining flexible nodes or before manual refinement.
3. Do not run full `--force` auto-layout after manual alignment unless the user explicitly requests a reset.
4. Re-run overlap, edge-crossing, label-clearance, and canvas-margin checks after every layout-engine change.

## Reference Prompt Skeleton

```text
Create a clean academic vector-style schematic for [figure purpose].
Canvas: white background, [LR/TB] reading direction, balanced margins.
Sections in order: [section 1] -> [section 2] -> [section 3].
Nodes: [exact short labels]. Edges: [exact arrow topology and labels].
Use [palette roles], maximum [N] colors, grayscale-safe contrast.
Use aligned rows/columns, consistent node sizes, generous whitespace,
no overlapping arrows, no invented text, no decorative icons unless listed.
This image is a reference for a later editable draw.io redraw.
```
