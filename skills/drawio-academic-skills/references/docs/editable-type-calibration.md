# Editable typography calibration

Use this for trusted local documents after the structural replication and arrow review. Preserve originals. The input stems must be unique and contain no dots. For each stem supply the following four files.

- A simple zero-origin SVG with explicit x, y, font-family, font-size, plain single-line text and a matching page.
- An approved PNG at the same aspect and crop, preferably 3×. Supply a separate approved directory with `--reference` if needed.
- Uncompressed single-page draw.io with absolute native text cells on layer 1. Do not split labels that own shapes or connect edges.
- Single-slide PPTX with the same canvas ratio, native unrotated one-run text boxes and the same label order and contents as the editable SVG and draw.io.

Do not feed a 16:9 letterboxed slide, rich text, Office Math, compressed XML, transformed text or an already split deck back through this route. Create a compatible working copy or use native visual review for unsupported elements. Never replace editability with a raster. The tool does not infer formula semantics, typeset LaTeX or install fonts.

## Procedure

Use Python 3.10 or newer with numpy, opencv-python-headless, pillow, lxml, python-pptx 1.x and PyMuPDF. Check that rsvg-convert, drawio Desktop CLI and soffice resolve on PATH. Check all reference fonts on the rendering machine, including CJK and mathematical symbols. Run from the academic overlay directory.

```sh
tool=../drawio/scripts/academic/calibrate_type.py
python3 "$tool" anchors source/diagram.svg --reference approved --measure-only
python3 "$tool" results source/diagram.svg --reference approved --measurements anchors
```

1. List the expected labels and scripts manually, then inspect the measurement JSON and compare its boxes with the approved PNG. Coordinates use reference pixels. The script compares rendered glyphs, handles white text and can try a Unicode superscript for an editable standalone digit. It detects a small following label offset vertically from a nearby math base. Check both omitted and incorrectly paired labels. Fix missing fonts and repeat measurements in a new directory if needed.
2. Use only trusted measurement files. A digest binds the SVG, grayscale reference and dimensions. Low-confidence target matches halt export. Ordinary labels marked for review still require inspection. Separate the measurement environment from the Desktop environment if their available font faces differ.
3. The candidate generator can split Chinese, alphanumeric and punctuation segments into separate editable objects, preserving non-space characters and visual gaps. It compensates for fullwidth bracket side bearings, compares upright and italic superscripts by shape, and tests bounded letter spacing for Latin and numeric PPT runs whose two ends drift apart. It checks math face mapping across Latin, East Asian and complex-script font slots. Review font family availability in the resulting PDF. The document inventory cannot prove the correct font for every glyph. A native editable superscript consists of positioned text, not an equation object.
4. The two renderers independently export a baseline, two bounded candidates and a recombined final. Each label uses a fixed reference crop. A lower mean absolute grayscale difference is preferable. Ties keep the original. Regressions over 0.01 gray levels trigger rollback and re-export. Scores are neither fidelity percentages nor proof of correctness. Up to two extra right or bottom pixels from draw.io are trimmed without rescaling.
5. Read the JSON report, compare final `-draw.png` and `-ppt.png` against the original at print size and zoom, and verify superscripts, accents, baseline pairs, date ranges, arrow clearance and missing characters. Inspect actual output fonts and replacement characters. Review every entry in glyph_review at high magnification. Fixed-position correlation below 0.50 flags a segment even when the whole line improved. Never count warnings as automatically accepted. Reopen both sources and test editing on copies. The `-ppt.pdf` is the LibreOffice render. Verify on the target PowerPoint installation before making PowerPoint-specific claims.

Keep the better previous revision if a new result is worse. Deliver the selected sources and the matching final exports, disclosing renderer differences and any unresolved checks. Keep the original geometry, mathematical definitions and data unchanged.
