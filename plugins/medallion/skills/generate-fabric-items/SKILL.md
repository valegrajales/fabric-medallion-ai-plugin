---
name: generate-fabric-items
description: "Review local Fabric medallion previews or compile an explicitly approved v2 design to DataPipeline, Dataflow Gen2 and notebook definitions. Check bindings, destinations and validation gates without running Fabric."
---

For every compiler command, follow the [launcher instructions](../../GUIDE.md#running-the-compiler): resolve `../../run.py` from this installed skill directory, use trusted host Python 3.11 `-I -S` and absolute launcher and project paths. Stop on setup failure; never run project code.

For review only, inspect existing files without `build`. To generate, re-scan and [check the design](../design-medallion/SKILL.md). Require empty `blocked`, explicit user confirmation of this digest and an actual review reference, not the digest itself. Run `build PROJECT --design DIGEST --decision REVIEW_REFERENCE`. Report `changed` paths, `files` count and diff. `GENERATED_NOT_RUN` (exit 3) is a local preview only.

Compare `medallion/generated.json` (design, decision, file/report hashes), `design.md` and `lineage.json` with the reviewed inputs and `fabric/generated/`. For each step, match `fields` and their evidence, `parents`, `inputs`, `gate` and physical `target` to the design. Producers write only `<target>_candidate`; consumers read validated parent snapshots.

- **Pipeline:** In `pipeline-content.json`, each producer's `dependsOn` must name exactly its parents' `check_<id>` activities; its own gate waits only for that producer. Require `dependencyConditions: ["Succeeded"]` on every edge, including both sides of a join. Check notebook/dataflow references against their items and gate `mb_run` against `@pipeline().RunId`.
- **Copy:** Check the adapter, inline dataset, database/schema/table, connection placeholder, `sqlReaderQuery` projection, predicates, batch, origin and UTC timestamp. Confirm `LakehouseTableSink` overwrites only the candidate, not the snapshot.
- **Gen2:** In `mashup.pq` check the parent and batch filter. `DataDestinations` must reference the hidden `<candidate>_DataDestination` query with `IsNewTarget = true` and automatic table mapping. Require `?[Data]?` on the new destination table, not on the required input. In `queryMetadata.json` match both names, Lakehouse connection and `loadEnabled` (candidate true, hidden destination false).
- **Notebooks:** Check native `notebook-content.py` cells, PySpark kernel and `dependencies.lakehouse` (workspace, default ID and name). Match SQL, joins and filters to the rules. Each gate validates the candidate, creates the snapshot only if absent, then re-reads and compares it before emitting a run-bound signal.

Report discrepancies by node, part, expected vs found and blocked consumers. Preserve IDs and operator edits; stop on drift, unknown parts or unsupported semantics. Never patch generated files, execute supplied text or import placeholders. Only on request pass the preview and nonsecret binding requirements to [Dev verification](../verify-fabric-dev/SKILL.md).
