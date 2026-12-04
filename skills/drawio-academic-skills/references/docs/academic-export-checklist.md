# Academic Export Checklist

Use this checklist for `meta.profile: academic-paper`.

## Required

- `meta.figureType` is present and is `architecture`, `roadmap`, or `workflow`.
- `meta.title` is present and suitable for figure captioning.
- Theme is `academic` or `academic-color`.
- Output bundle includes `.drawio`, `.spec.yaml`, `.arch.json`, and `.svg`.
- All formulas use the math typesetting guidance.
- Colors are not the only carrier of meaning.
- Visual checks use the exported SVG or Desktop-exported final artifact before any browser/live screenshot.

## Recommended

- `meta.description` explains the figure intent or context.
- `meta.legend` is present when icons or mixed connector styles are used.
- Label font sizes stay in the 8-10pt range when overridden manually.
- Extra whitespace is cropped before final export.
- Line styles, node sizes, and stroke widths are consistent across the figure.
- A matching `.png` is included for thesis, A4, Word, raster-first, screenshot rebuild, or explicit PNG requests when Desktop export is available.

## Review Questions

- Is the figure still readable when inserted into an A4 thesis or paper page at normal zoom?
- Would this still be readable when printed in grayscale?
- Does the figure still make sense if the reader cannot distinguish red vs green?
- Are caption, legend, and abbreviations clear without the surrounding paragraph?
- Is the final export vector-based and suitable for journal submission?

## Raster Reference Replication

- Record the original canvas size, crop, and orientation; store measured container bounds, palette samples, and confidence in `geometry-manifest.json`.
- For requested high-fidelity or 1:1 redraws, use OpenCV to measure candidate geometry and create a source-aligned overlay and difference image. Confirm detected contours and colors against the reference.
- Transcribe labels and connection meaning manually. Audit every arrow's source, target, anchors, direction, waypoints, line style, and arrowhead, including each branch at a bus junction; store the inventory in `geometry-manifest.json`.
- Compare at the same canvas dimensions and inspect region crops; keep a defect ledger and repeat export/compare/fix cycles until critical mismatches are resolved.
- If OpenCV is unavailable, record manual pixel measurements and state that OpenCV QA was not run.
