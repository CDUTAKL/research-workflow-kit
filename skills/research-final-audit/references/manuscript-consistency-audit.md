# Manuscript Consistency Audit

Use this audit after quantitative results are stable and before advisor/final review, then repeat it after any material change to results, tables, figures, abstract, or conclusion. It is a human-verifiable crosswalk, not an automatic claim validator.

## Audit Sequence

1. Freeze the audited manuscript version and record its path plus Git commit or file checksum.
2. Independently inventory decision-relevant numbers and claims from the abstract, Results, Discussion, conclusion, tables, and figures. Include units, population/site, split or time window, aggregation (per seed, pooled, mean +/- SD), metric definition, uncertainty method, and rounding.
3. Trace each item to its authoritative experiment report, frozen output, data record, and `CLM-*` / `EXP-*` / `DATA-*` / `FIG-*` IDs. For literature-supported claims, include the relevant `CIT-*` record and source anchor.
4. Compare every repeated statement across prose, table, figure, caption, abstract, and conclusion. A difference is acceptable only when the estimand, subset, or aggregation differs and that distinction is explicit.
5. Record each discrepancy, adjudication, correction location, and evidence used in the project audit log. Do not silently change a source result to make the manuscript agree.
6. Re-run the affected audit after correction and after the final DOCX/PDF rendering; keep school-format and academic-content findings separate.

## Statistical Interpretation Safeguards

- Error-bar overlap alone does not establish statistical significance, nonsignificance, equivalence, or absence of an effect. Error bars may represent SD, SE, or a confidence interval, and their overlap is not a substitute for the prespecified comparison.
- Use the comparison and uncertainty procedure appropriate to the design and independent sampling unit. For paired runs, preserve pairing; for repeated temporal observations, account for temporal dependence or use the prespecified block/resampling unit. Do not treat correlated windows as independent replicates.
- A result that does not reject a null hypothesis is not evidence of equivalence. Equivalence requires a justified margin and a design/analysis that tests equivalence.
- Report what an interval estimates, the unit of analysis, sample/seed/block count, and the exact comparison. Keep exploratory analyses labeled exploratory.
- Preserve unfavorable metrics and trade-offs. A win on one metric does not support a broad claim of overall superiority unless the protocol defines and supports that claim.

## Review Finding Adjudication

For each reviewer concern, record a stable location (section, page/table/figure, paragraph or short source quote), linked evidence, and one disposition: `supported`, `partly_supported`, `unverifiable_from_packet`, `contradicted_by_packet`, or `out_of_scope`. Treat reviewer prose as a hypothesis to check, not as evidence. Only call a concern consensus when at least two isolated reports independently identify the same underlying issue; keep related-but-distinct issues separate.

## Compact Crosswalk

| Claim / ID | Manuscript locations | Canonical result and scope | Authoritative source | Repeated values agree? | Discrepancy / disposition | Follow-up |
|---|---|---|---|---|---|---|
| `CLM-*` / `EXP-*` | section, table, figure, caption | metric, value, unit, population, split, aggregation, uncertainty | report/output path + `DATA-*` | pending | pending | pending |

