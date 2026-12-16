# Results–Discussion Evidence Flow

## Section Boundary

| Section | Main job | Appropriate interpretation |
|---|---|---|
| Results | Report study-specific observations and measured contrasts under stated data, protocol, and metric conditions. Point to the table, figure, or analysis that supports each statement. | Brief, local interpretation is useful when it helps readers understand a particular result. Keep it calibrated to that result; do not turn a measured association into a causal mechanism. |
| Discussion | Synthesize what the findings mean across experiments and in relation to relevant literature. Explain the supported contribution, consider possible mechanisms, identify boundary conditions and limitations, and draw proportionate implications. | Integrate evidence across results and prior work. Separate tested explanations from plausible interpretations, and explain where evidence agrees, differs, or remains incomplete. |

Results should not become a list of numbers without orientation, but interpretation there should remain close to the observation. Discussion should do more than repeat the Results: it should show how multiple findings jointly support, qualify, or fail to support the paper's broader claims.

## Mixed Outcomes

- Report improvements, regressions, and inconclusive or unchanged outcomes together when they bear on the same claim. Name the metric, comparison, and evaluation condition for each.
- Preserve meaningful differences across datasets, sites, forecast horizons, event types, or other evaluated slices. Do not hide a weaker slice behind a favorable aggregate.
- Describe trade-offs directly. A gain on one metric does not imply overall superiority when other relevant metrics are flat or worse, unless a justified aggregate criterion was defined and applied.
- Give uncertainty, run-to-run variation, and sample limitations where available. Distinguish a measured difference from a reliable or practically meaningful one.
- In Discussion, synthesize the pattern across experiments and offer explanations only as strongly as the design supports. If evidence is mixed, state which conditions support the claim and which do not.

## External-Site and JPL Framing

“External site” is relative to the training and evaluation protocol, not an intrinsic label for JPL. State which site supplied training data, which site supplied test data, and whether any target-site information was used in fitting or model selection.

- Training and testing on separate JPL partitions is a within-JPL evaluation. It is not zero-shot transfer merely because JPL is described as an external or distinct site elsewhere in the study.
- Training on a source site and evaluating on held-out JPL data without using JPL examples for training, fine-tuning, target-informed preprocessing, or model selection can be described as zero-shot cross-site evaluation. Specify the source site and the safeguards against target-data leakage.
- Retraining or fine-tuning with JPL training data is target-site adaptation, site-specific training, or fine-tuned transfer, depending on the protocol. It is not zero-shot transfer. Keep the JPL test partition separate when reporting adapted performance.
- If sites are pooled for training, or target-site labels/statistics inform preprocessing or selection, describe that setting explicitly rather than calling it zero-shot.

Use “external-site” only with a stated reference point, such as “JPL was held out as the target site after training on Caltech.” Report any in-site JPL result separately from cross-site and adapted results so the contrast remains legible.

## Paragraph Pattern

Build a results paragraph around:

**Claim → result/evidence → limitation → bounded inference**

1. **Claim:** State one narrow, testable observation and its evaluation setting.
2. **Result/evidence:** Give the measured contrast, relevant values or direction, comparator, and a precise table/figure reference.
3. **Limitation:** Name the condition that constrains interpretation, such as metric scope, site, sample, variability, or an untested comparison.
4. **Bounded inference:** Say what the observation supports in that setting, and no more.

For example: “On the held-out JPL test partition, method A reduced MAE relative to baseline B (Table X). The comparison uses one site and does not establish performance after transfer to other locations. This supports a lower-error claim for this JPL protocol, not a general claim of cross-site robustness.”

Do not make a paper-wide claim from a single metric, site, split, seed, or favorable comparison. Broader claims belong in the Discussion and require converging evidence across the experiments and conditions relevant to that claim; otherwise, narrow the claim to the evidence actually measured.
