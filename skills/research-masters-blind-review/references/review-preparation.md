# Review Preparation: Preflight, Cache, and Impact Index

Use the project's existing rubric and protocol as the source of truth. This helper prepares a review; it does not score the thesis or publish a score.

## Before a Formal Review

Run `scripts/prepare_thesis_review.py` with a project-local configuration. The configuration must bind:

- the selected baseline scorecard and its SHA-256;
- the current manuscript, rubric, anchors, protocol, and reviewer instructions;
- each reviewer-safe evidence file, its prior evidence ID, and any material dependencies;
- critical citation reading scope and comparison disposition, bound to the exact evidence SHA-256;
- claim IDs, manuscript section selectors, evidence/source IDs, criteria, and dependent claims;
- deterministic local checks, their complete input/dependency closure, outputs, runtime conditions, and explicitly reviewed scope.

The evidence inventory declaration applies only to the exact packet described in the configuration. Add every newly supplied evidence item before relying on the impact index. List each baseline item intentionally omitted with a reason. The helper cannot discover every relevant file elsewhere on a computer.

## Cache Boundary

The helper hashes file bytes on every run, including when file size and modification time are unchanged. A successful deterministic check is reusable only when its script and declared dependency hashes, arguments, declared inputs, rubric/anchors/protocol/instructions, runtime, selected environment-variable hashes, and prior outputs still match. A changed output, failed/timed-out run, changed input during execution, or missing declared dependency invalidates reuse. Declare imported project files and other transitive inputs explicitly; the helper cannot infer arbitrary runtime dependencies.

Cache reuse means only that the same deterministic check succeeded for the same hashed closure. It does not mean that a person reread a source, that a scientific number is correct, or that a claim is supported. Reading attestations must be rebound to the exact evidence snapshot. The helper rejects scorecards and selected governance files from isolated reviewer packets.

Cache entries are authenticated with a per-user key stored outside the project in a private state directory. Copied or edited project cache files become misses; if the key cannot be read with private permissions, the helper does not reuse cache entries. `--run-checks` executes configured local Python code with the caller's privileges, so inspect the config, scripts, and dependency closure before enabling it. Do not enable it for an untrusted project.

## Impact Index and Fallback

Section selectors match heading paths with numeric boundaries (`3.1` does not select `3.10`). Changed sections, changed evidence/dependencies, stale source attestations, known literature gaps, and non-current checks route claims to reread. Dependencies propagate that route to dependent claims.

Any changed section without a claim mapping, an unconfirmed evidence inventory, removed/unmapped baseline evidence, or an explicit policy recalibration forces a full-criteria reread. The index never marks a claim scientifically passed. A claim outside the declared inventory is unknown.

## Frozen Reviewer Packet

`--freeze` writes a new packet only after all configured preflight blockers are resolved and the inputs remain unchanged. It records byte hashes in `manifest.json`, omits scorecards/reviewer reports, and never overwrites an earlier packet. Figure scope is caption-only; images, Word layout, and full-page visual review remain pending unless separately checked.

Example:

```bash
python3 scripts/prepare_thesis_review.py \
  --project . \
  --config docs/thesis/scoring/review-preparation.json \
  --out docs/thesis/review-preparation/run-YYYYMMDD-HHMM \
  --cache-dir .cache/thesis-review \
  --run-checks --freeze
```

Use a new output directory for every run. `--run-checks` runs only checks with a cache miss; `--rerun-checks` deliberately ignores successful computation entries. A blocked preparation still writes its preflight and review plan, but does not freeze a reviewer packet.

Formal scoring still requires the protocol's three isolated reviewer contexts, complete criterion-level reading, forensic adjudication, and the official scorecard publication validator. Incremental preparation does not waive those requirements.
