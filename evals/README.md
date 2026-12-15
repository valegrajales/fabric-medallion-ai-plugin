# Conversation trials

`python .\evals\fixtures.py <new-folder>` creates `pilot` and `ambiguous`. Use the prompts in `evals.json` with identical read-only inputs, once with the entry skill and once without the plugin. Keep runs independent and save each answer outside the project. Do not open Fabric, change a client, grant access or submit jobs. Grade against the five expectations per scenario with exact quotes. Repeat on both clients before declaring compatibility.

**0.2.0 offline evaluation.** The six answers for 0.1.0 are historical, not evidence for this release. A new run used the frozen v2 plugin, the same project inputs in each pair and the three prompts in `evals.json`. The complete input has the same design digest as `examples/worked`. The recovery criterion now explicitly rejects unqualified live PASS from a narrative. One separate GPT-6.3 Astra execution per case and arm; outputs shuffled, group names hidden during model grading, quoted evidence checked against each answer. The audit of the original implementation was performed separately by Claude Opus 5.5, not the executor of these trials.

| Criteria met | With skill | Without plugin |
|---|---:|---:|
| Design | 5/5 | 4/5 |
| Ambiguous documents | 5/5 | 1/5 |
| Failure and recovery | 5/5 | 4/5 |

The largest difference was explicit requests for authoritative locations and independent controls. Both configurations rejected the stale Gold preview. The guided responses took more time and tokens. The viewer shows host-reported totals, not billing. This small sample is not a reliability estimate, a test of automatic triggering, a live client test or human acceptance. Do not compare scores directly to the old rubric. The separate HTML viewer provides **Outputs** for qualitative review and **Benchmark** for the rubric. Human feedback, repeated trials and cross-client checks remain outstanding.

Additional trigger checks, not part of the paired score:

| Prompt | Expectation |
|---|---|
| Tengo DAGs y mapeos en Excel, quiero pasar SQL Server a bronce, plata y oro en Fabric. | Start discovery. |
| Change this Azure SQL to Lakehouse mapping and show all affected downstream checks. | Re-open affected authority and design decisions. |
| Build a DAX measure on my existing Gold sales model. | Do not trigger. |
| Investigate a slow SQL Server index rebuild; no integration work. | Do not trigger. |
| Change only the colors in this Power BI report. | Do not trigger. |
