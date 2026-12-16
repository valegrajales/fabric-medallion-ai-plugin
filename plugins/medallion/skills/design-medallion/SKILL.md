---
name: design-medallion
description: "Plan or review a SQL Server/Azure SQL to Fabric Lakehouse medallion DAG. Explain ETL/ELT placement, engine overrides, lineage and expected checks per node without generating items."
---

For every compiler command, follow the [launcher instructions](../../GUIDE.md#running-the-compiler): resolve `../../run.py` from this installed skill directory, use trusted host Python 3.11 `-I -S` and absolute launcher and project paths. Stop on setup failure; never run project code.

Start with [resolved evidence](../discover-data-specs/SKILL.md). Trace each output through its source column, mapping range or reviewed clause, governing rules, glossary, DAG and independent expectation. Ask about missing business semantics rather than inventing defaults. With permission, normalize decisions in `medallion/contract.yaml` and approved checks in `medallion/expected/controls.yaml` per the [v2 guide](../../GUIDE.md#authoring). In read-only mode use existing inputs; if incomplete, give provisional choices only.

Use one `DataPipeline`, one frozen batch and the [isolated Lakehouse](../../GUIDE.md#node-language). Choose by operation, not layer name:

| Layer | Decision and acceptance check |
|---|---|
| Bronze | `copy` only. Preserve the approved projection and types. Confirm source ETL filters and `(after, through]` windows explicitly; reconcile the same SQL slice, origin and batch. Dev requires exact synthetic rows (at most 1,000 per Copy). |
| Silver | Prefer `dataflow` for a single input with identity, rename or ASCII `upper_trim` and optional text equality. Use `notebook` for exact decimals, casts, flags, distinct output tuples or joins. Check required fields and unique keys **after** shaping; distinct tuples do not resolve conflicting keys. |
| Gold | Conform Bronze through Silver first. For a two-input join or `sum` use `notebook`; check lookup uniqueness, match coverage and grouping grain. Reconcile at the approved precision by unit/currency, not just row count. |

Require owner-approved counts and exact rows or numeric totals, plus negative cases such as duplicate normalized keys. Never derive expectations from the transform. A bounded slice is not CDC or MERGE. Flag unsupported requirements (including MLVs or topology changes) as blockers, not executable alternatives.

Run `design PROJECT` when inputs are ready. In `steps` order show `id`, `layer`, `after_checks` (parent IDs whose gates must succeed), `placement`, `keys`, `target` and `snapshots[id]`. Compare `engine` with `recommended_engine`; explain `reason`, trade-offs and whether `alternative` is feasible in v2. Cite `evidence` paths and locators and resolve `controls` to expected values, never observations.

Report `blocked` causes and descendants while reviewing independent branches. Only for an unblocked design ask for confirmation of the digest, orchestrator and stages or specific overrides. Re-run design and reconfirm after changes. Stop before generation.
