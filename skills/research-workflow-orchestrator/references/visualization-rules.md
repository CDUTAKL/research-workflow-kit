# Visualization Rules

Use these rules with `$research-paper-figures`. The full route and visual system live in `skills/research-paper-figures/references/visual-system.md`.

## Figure Principles

- Every figure or table must support a specific claim or clarify a necessary method detail.
- Prefer reproducible plots from data over screenshots.
- Tie every figure to input data and, when possible, a script or notebook.
- Use a figure-specific palette from the six-family visual system and preserve grayscale readability through shape, position, line style, or hatching. Do not force all thesis figures into one blue/teal scheme.
- Prefer vector formats for diagrams and final paper plots.
- Export high-DPI PNG only when raster output is necessary.

## Publication Style

- Use consistent font sizes, line widths, marker sizes, and panel labels.
- Use units in axis labels.
- Avoid chart decorations that do not encode information.
- Use error bars, confidence intervals, or seed variability when variation matters.
- Do not hide weak comparisons with selective axes or cropped scales.

## Common Figure Types

| Need | Recommended visual |
|---|---|
| Method flow | self-built PPTX with Presentations + artifact-tool |
| Model architecture | editable PPTX/SVG shapes; Graphviz/SVG for complex relation layers |
| Main comparison | table plus grouped bar or point plot |
| Ablation | table, bar plot, or line plot |
| Time/threshold trend | line plot with markers |
| Error structure | confusion matrix or error breakdown |
| Robustness | line, box, or violin plot with variability |

## Diagram backend route

- Research framework, data workflow, rule workflow, and conceptual mechanism: Presentations plugin + `@oai/artifact-tool`.
- Complex relationship network: Graphviz/DOT or hand-authored SVG, then PPTX composition.
- Interval, distribution, ablation, threshold, error, and multi-panel quantitative figures: matplotlib/Nature-style renderer.
- Decorative scientific illustrations: inspiration only; redraw scientific content in PPTX/SVG before manuscript use.
- Word/DOCX insertion: use PNG for WPS reliability; retain PPTX, SVG, and PDF as editable/traceable masters.

## Diversity gate

For a package of 12 or more figures, require at least four figure grammars, five palette families, and three layout silhouettes. A repeated box-chain composition may not exceed three figures without a documented scientific reason.

## Caption Claim Template

```text
Figure X. [What is shown]. The figure compares [conditions] using [metric/data]. The key observation is [supported claim]. Higher/lower values indicate [meaning] where relevant.
```
