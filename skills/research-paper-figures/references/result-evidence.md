# Reproducible result figures

Render measured quantities with a script from reviewed data. Image Gen can guide the layout of a schematic. In a combined figure, export its numerical panels directly from the analysis and keep their original scales, samples, uncertainty and labels.

## One figure at a time

Run from the kit root, or set `renderer` to the installed renderer. The following names illustrate one experiment. Substitute its reviewed spec and output basename.

```bash
renderer=skills/research-paper-figures/scripts/nature_plot_templates.py
python "$renderer" --spec results/FIG-007/spec.json --out previews/FIG-007 --qa-report
python "$renderer" --spec results/FIG-007/spec.json --out figures/FIG-007 --final
python "$renderer" --check-evidence figures/FIG-007.evidence.json
```

- A preview may use a demo, inline values or an unavailable source. Its QA explicitly records the draft status. A final check rejects a draft manifest.
- `--final` (alias `--strict`) checks the inputs before plotting, stages all requested exports, and rechecks the inputs before publication. It writes a reviewable `.qa.md` and machine-readable `.evidence.json` beside the figure. Default formats are SVG, PDF and PNG.
- `--check-evidence` re-reads the figure spec and compares the source, producer, optional upstream files, renderer, evidence checker, exports and QA report. A missing file, changed bytes, malformed or incomplete inventory, or failed evidence check returns nonzero. Recheck just the affected figures. An unrelated source has no effect.
- The renderer reads local files only. It never executes declared producers, fetches remote data or certifies a scientific claim. Review the transformation and run the authorized analysis separately. Keep the evidence and QA files local when their paths, claim or caption are private.

## Figure specification

Paths in `audit` are relative to the **spec file**, independent of the command's working directory. Use a stable `FIG-*` identifier, template, claim, caption and `data` (or `panels`). Include an evidence block such as the one below. The identifiers and filenames illustrate the schema and must correspond to actual experiment records before use.

```json
{
  "audit": {
    "experiment_id": "EXP-007",
    "metric_definition": "Node-level MAE in kWh per 15 min, held-out test split",
    "source_kind": "file",
    "source_data": "plot-values.json",
    "script_or_notebook": "prepare_plot.py",
    "upstream_files": ["protocol.json", "independent-metrics.json"]
  }
}
```

`script_or_notebook` must identify a nonempty Python script with parseable code or a notebook containing a code cell. A producer that passes this structural check still needs a human or authorized execution review. Add every dependency that can change the result, including input tables, split definitions, frozen protocols and metric reports, to `upstream_files`.

| Input | Required evidence for final rendering | Scope |
|---|---|---|
| Frozen JSON | A nonempty `source_data` file with the exact `data` or `panels` payload, optionally wrapped under the corresponding key. Optional `source_data_sha256`, `plot_data_sha256` and `script_sha256` are compared when supplied. | Equality of canonical values. Include all panels in order. |
| Derived CSV or TSV | A valid table with distinct headers and rows. Pin the reviewed `source_data_sha256`, `script_sha256` and `plot_data_sha256`. | Identity of three reviewed artifacts. Independently rerun the transformation to check their scientific relationship. |
| Approved inline extract | Set `source_kind` to `inline`, use `source_data` for the reviewed record ID, and set `source_data_sha256` to the canonical digest of the inline values. | Only the reviewed extract is bound. Any raw sources remain separate audit items. |
| Restricted or remote | Set `source_kind` to `restricted` or `remote`, use a non-secret locator for `source_data`, and provide an authorized local `source_snapshot` plus its `source_data_sha256`. The JSON or table rules also apply. | Only the approved snapshot is verified. A locator alone permits a preview. |

Use raw file bytes for file hashes. For the plot data digest, use SHA-256 over UTF-8 JSON with sorted keys, no pretty-printing, non-ASCII characters preserved and nonfinite numbers rejected. A draft manifest shows the computed values. Compare them with the independent frozen record before approving them. Updating a stored digest solely because the check failed defeats the audit.

Image plates require one local image per slot and a reviewed scale label or a disabled scale bar. Each source image is tracked. Demo data, unsupported panel types, dropped series and truncated layouts require correction. No synthetic stand-ins should enter a formal results figure.

## Series and panel checks

For `line_trend` and `threshold_curve`, supply a visible name for each series and one value per x coordinate. For repeated runs, supply one row per run with the same x coordinates. The curve shows the mean at each coordinate and the band shows one population standard deviation on either side. Explicit `errors` arrays on these curves are unsupported. Review this aggregation against the experiment protocol.

Each series is drawn even when the palette is shorter than the series list. Before saving a final export, the renderer compares each curve's label, visibility and x/y coordinates with the specification. This covers standalone curves, trends in the regular grid, and trends or threshold curves in either asymmetric layout. Check the exported layout separately for overlapping curves, ambiguous shared legends and readability at manuscript size.

Forest estimates and both interval limits must have one entry per label. Bar heights must match the categories or row labels. Use a standalone `grouped_bar` for multiple series. The compact bar panel accepts one series. If a previous renderer produced an incomplete export, regenerate it from the reviewed inputs and recheck the new manifest.

## Record the scientific decision separately

After reviewing the transformation, final-size visual output and manuscript claim, record the actual decision with `scripts/audit_freshness.py`. Include every reviewed project-relative file. The following example assumes the reviewer approved the specific evidence for FIG-007.

```bash
python scripts/audit_freshness.py --project . record --audit-key FIG-007 --tier final --result pass --files \
  results/FIG-007/spec.json results/FIG-007/plot-values.json results/FIG-007/prepare_plot.py \
  results/FIG-007/protocol.json results/FIG-007/independent-metrics.json \
  figures/FIG-007.evidence.json figures/FIG-007.qa.md figures/FIG-007.svg figures/FIG-007.pdf figures/FIG-007.png
python scripts/audit_freshness.py --project . check --audit-key FIG-007 --tier final
```

Keep a trusted copy of the reviewed manifest with the project record. Per-file hashes detect drift but cannot authenticate an untrusted manifest. If a dependency changes, rerun the affected analysis, review any new values, regenerate the figure, and record the revised review decision. `FRESH` only states that the recorded inputs still match.

## Regression checks

Run `python -m unittest tests.test_series_rendering tests.test_figure_evidence tests.test_recompute_prediction_metrics -v` in the kit. Tests create local temporary fixtures, including short palettes, deliberately dropped curves, mismatched rows, missing paths, unsupported files, blocked overwrites, restricted snapshots and independent changes to individual files.
