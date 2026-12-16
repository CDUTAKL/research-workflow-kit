# Source Map

- Upstream inspiration: `YeyeQian/codex-thesis-review-skills` (MIT; checked 2026-10-07): <https://github.com/YeyeQian/codex-thesis-review-skills>.
- Adapted ideas: whole-thesis integrity review; structured blind-review report; separate scores for topic, literature, results, research capability, and writing/norms; consistency checks between score and recommendation.
- Local additions: master's-level engineering/professional-degree rubric, per-criterion manuscript/evidence locators, `N/A` and withheld-score behavior, forensic verification, and explicit separation from CDUT official conclusions.
- The local `scripts/prepare_thesis_review.py` helper provides hash-bound deterministic-check caching and change-to-claim routing; it does not provide a scoring model or replace source reading.
- No upstream implementation or report text is copied. Hardware/IC-specific supplementary criteria are not used for EV charging/load-forecasting work.
- Institutional basis consulted: CDUT, `成理校研〔2024〕41号`, effective 2024-09-01; public procedure lists A/B/C/D review conclusions and review handling, but does not provide a universal percentage conversion. See <https://energy.cdut.edu.cn/__local/2/E4/72/CEA8B4F56BF6B55F199D43D6BE7_A5B0F6F4_5056D.pdf>.
- Numeric weights and score bands in this local file are an explicitly unofficial simulation design, not a transcription of the CDUT form.
