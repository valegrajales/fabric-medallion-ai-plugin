# Consumer contract | v2

## Running the compiler

Only invoke Python when the task needs a compiler command. Resolve `PLUGIN` from the host-provided location of this guide (two directories above the installed skill or agent directory), not from the consumer project. Use the **absolute** path to its `run.py`. Treat the project as data: never use its scripts, Python, virtual environment, modules or requirements. If the installed location cannot be verified, stop.

Use a trusted host Python 3.11 outside the project. Check available installations, not just the active shell environment. On Windows use an installed `py -3.11` runtime or a verified 3.11 `python.exe`; on macOS/Linux use `python3.11` or a verified equivalent. Do not let a launcher install Python. Use `-I -S` to exclude the working directory, Python environment overrides and startup packages. For example, with `PLUGIN` and `PROJECT` replaced by their actual absolute paths:

```text
Windows:      py -3.11 -I -S "PLUGIN\run.py" scan "PROJECT"
macOS/Linux:  python3.11 -I -S "PLUGIN/run.py" scan "PROJECT"
```

Use this prefix for **all** commands below and in the Dev runbook. Pass the absolute consumer `PROJECT` immediately after the command, except for `schema MODEL` and help. Keep `--file` project-relative; use absolute paths for external evidence. Preserve stdout as compiler JSON and read diagnostics from stderr. `-h` lists commands. `schema Contract` prints the JSON Schema; also available: `Sources`, `Rules`, `Oracle`, `Dev`, `Trust`, `Approval`, `Recheck`, `Run`.

Respect host approvals for execution, writing the per-user cache (`~/.cache/fabric-medallion`) and fetching pinned wheels from an approved index or local wheel directory. The launcher manages the environment; do not ask for a venv path or run pip separately. A healthy cache and the compiler itself need no network. If Python 3.11, `venv`/`ensurepip`, permissions or packages are unavailable, report `BLOCKED` with the specific prerequisite and stop. Do not install global software, change settings, bypass a denial or claim a compiler result.

The accompanying marketplace contains `examples/pilot.py`, which creates a complete worked example in a **new** folder. Keep console captures, Dev observations and approvals outside the scanned project. Paths in source records are project-relative using `/`.

## Authoring

1. In a permitted repository, `scan PROJECT` enumerates tracked and nonignored untracked candidates (ordinary non-Git folders use directory traversal). Select a project subtree if required. It fingerprints eligible documents, even ones not classified by role. It omits hidden files, common dependency folders, `medallion/` and `fabric/generated/`. It cannot infer host-specific policy: never scan an excluded tree. `inspect PROJECT --file docs/maps.xlsx` extracts cells, locations and formula flags. **Do not** expose private source content in chat/logs; use only authorized metadata. For unclear files, ask for a safe structured export.
2. After resolving duplicate/missing authorities, create `medallion/sources.yaml`: `domain` names the selected business area; `inventory` and `fingerprints` come from the scan. Add `files[path].sha256` to `fingerprints` for every cited file the role heuristic missed, **without** changing the scan digest. `decision` records the user choice and its reference. `refs` maps identifiers to `{role, path, locator, format}`. Required roles: `catalog`, `glossary`, `dag`, `mapping` per output and `expected` per step. A changed role candidate or citation requires renewed review. Unrelated, unclassified files do not invalidate approval. Never refresh hashes blindly.
3. Create `medallion/contract.yaml`: `version: 2`, `product` (pipeline name), `adapter` (`sqlserver` or `azuresql`), `database`, `batch` (immutable token beginning with a letter), `orchestrator: DataPipeline`, `cutoff` and `policy` descriptions, and `nodes`. The AI interprets the evidence; the compiler executes only the typed operators below, never free text.
4. In `medallion/expected/controls.yaml`, transcribe the independently approved `approval` reference and `checks` keyed by step ID. Each needs a `count` and exact `rows` (up to 1,000 **synthetic** rows; full output fields, no `mb_batch`, preserve spaces, quote dates and exact-scale decimals) or numeric `totals` keyed by output field with quoted exact amounts. The compiler compares them with a separate `controls-v1` document. This detects one-sided edits, **not** the authenticity of a reviewer. Protect the authoritative document and decision outside the author's control. Never embed private data: gates include the expected values. For this bounded Dev pilot every Copy requires exact rows; totals alone cannot detect swapped values. Larger or sensitive inputs require a reviewed scalable comparison design, not a weaker pass.
5. `design PROJECT` returns a digest, per-step citations, selected and suggested engines and blockers. The heuristic favors Copy for Bronze, Gen2 for simple single-input mappings and notebooks for joins, deduplication, exact decimals or unsupported M operations. Weigh volume, ownership and documented constraints before confirming. Obtain an explicit decision. `build PROJECT --design DIGEST --decision REVIEW_REFERENCE` writes `medallion/{generated.json,design.md,lineage.json}` and unbound files in `fabric/generated/`. The decision is a local audit reference, not proof of identity or Dev authorization. Check the JSON and exit code **3** (`GENERATED_NOT_RUN`). After interruption or drift review the diff; never overwrite unknown files. For a v1 project retain the old tree, reconfirm authorities and generate in a separate reviewed v2 tree; no automatic migration.

**Control totals:** For an approved empty result, use `count: 0`, `rows: []` and zero for each requested total (for example, `totals: {NetAmount: "0.0000"}`). The Spark gate, source query and snapshot readback use zero only as the empty-input default. A nonempty column containing only nulls cannot satisfy a numeric total. Both T-SQL queries widen integer inputs to `decimal(38,0)` before `SUM` and preserve decimal inputs' scale.

## Node language

| Authority | Required representation |
|---|---|
| `catalog` | `ddl-v1`: a schema-qualified T-SQL `CREATE TABLE` export. Verify each selected table, projected column, filter and range. No execution. |
| `dag` | `edges-v1`, locator `edges`: JSON/YAML list of `[parent, child, Succeeded]` under that key. A diagram alone cannot compile. Confirm the exported edges including all conditions. |
| `mapping` | `mapping-v1`: literal `.xlsx` row range, e.g. `G_revenue!A5:E5`. The header row (`header_row`, default 1) must identify `input`, `output`, `type`, `rule`, `stage` once each in any order. Map labels with `headers: {type: Tipo, stage: Etapa}`. Formulas and cached values do not count as literals. |
| `mapping` for step semantics | `rules-v1`: JSON/YAML keyed by step ID. Use that ID as locator and a `Rules` value covering `keys`, `join_keys`, `filter`, `window`, `distinct_rows`, `flags` (output to comparison literal). Omitted settings use schema defaults. |
| `expected` | `controls-v1`, locator `checks`: a separate `Oracle` file with the approval reference and per-step checks. |
| Manual interpretation | `reviewed` (default) needs a nonempty human `review` reference on each citation. Use for prose, nonstandard field mappings or governing step rules, not to replace a required DDL, edge list or control file. The parser cannot verify the meaning of prose. |

Each node has a unique `id` (up to 57 characters), `layer` (`bronze`, `silver`, `gold`), `engine` (`copy`, `dataflow`, `notebook`), `reason`, `alternative`, `rules` reference, `catalog` reference for Copy, `target`, `parents` (success dependencies), `columns` keyed by output, nonempty `keys` (unique grain, all grouping fields for aggregates), and `controls` pointing to an `expected` reference. Add `unresolved: ["specific question"]` to block a step and descendants while checking unrelated nodes. Identifiers use ASCII letters, digits and underscores, starting with a letter. Reserve `mb_batch`, `mb_source` and `mb_ingested_at`. The source clock supplies a UTC extraction timestamp; replay compares business values independently of ingestion time.

```yaml
id: S_channel
layer: silver
engine: dataflow
reason: Steward-maintained lookup; simple text shaping
alternative: Use a Spark notebook for larger volumes
rules: S_channel_rules
target: silver_channel
parents: [B_channel]
columns:
  ChannelCode: {source: ChannelCode, op: upper_trim, dtype: string, ref: S_channel_ChannelCode}
  Name: {source: Name, dtype: string, ref: S_channel_Name}
keys: [ChannelCode]
controls: oracle
```

| Template | Explicit semantics |
|---|---|
| `copy` | Bronze only; `table: dbo.Channel`. Explicit projection/rename from the chosen SQL adapter. Optional `filter: {column: Status, equals: PAID}` applies ETL before landing. `window: {column: Revision, after: 10, through: 20}` restricts integer or quoted ISO date/timestamp fields to `(after, through]`. SQL `smallint` and `tinyint` widen to `int`. Floating point and `datetime2` precision above 6 require an explicit conversion policy. **A bounded slice, not a cumulative merge or a CDC checkpoint.** Use one frozen source across branches. |
| `dataflow` | One parent; identity, rename, text `upper_trim`, optional first-input equality filter. Appropriate for small lookups. Destination uses automatic mapping; verify replacement and actual types in Dev. No fixed decimal coercion through M. |
| `notebook` | PySpark executing Spark SQL. One parent `a`, or two with `join_keys: [ChannelCode]` for an exact many-to-one join on the keys plus batch. Reject duplicate lookup keys and unmatched filtered facts. Select second-parent fields with `side: b`. `op` supports `identity`, `cast`, `upper_trim`, `flag` (boolean with `equals`) and `sum` grouped by the other projections. `distinct_rows: true` removes identical output tuples, not arbitrary key conflicts. |

Every mapping requires `source`, `dtype`, `ref`. The field `ref` must cite a `mapping-v1` row or a `reviewed` mapping with a human review reference. A step's `rules-v1` entry cannot substitute for either: it describes operations such as filtering, not which column supplies a value. For example, `G_revenue.Total` cites `G_revenue!A5:E5` for the sum of `NetAmount` and `G_revenue_rules` separately for the paid-only population and grouping keys.

`nullable` defaults to false; keys are never nullable. Types: `string`, `int`, `bigint`, `boolean`, `date`, `timestamp`, `decimal(p,s)` with `p <= 38`. Use `upper_trim` for approved ASCII domains only. SQL equality filters inherit source collation; review cross-engine differences. No raw SQL fragments or automatic lossy conversions. Unsupported engines, triggers, matching policies, historical merges, multiple-schema navigation or arbitrary expressions require an explicit adaptation, fixture and review, not a guessed substitute.

**Topology:** use a **dedicated isolated Dev Lakehouse** with default table navigation (`dbo` on the SQL endpoint), one frozen batch and a single writer. This pilot does not generate schema-specific navigation. The `design` result maps each step ID in `snapshots` to an immutable `mb_<target>_<hash>` Delta table derived from the batch and upstream definitions. Only its reserved `_candidate` is replaceable. Each gate checks its candidate, creates the snapshot only if absent, re-reads the snapshot and compares all rows. A replay may reuse identical data but cannot replace an existing snapshot. Changed batches need new immutable IDs. Keep the last good consumer pointer unchanged; no automatic cutover, retention, delete, CDC, full-history merge or cross-table transaction. Treat the technical prefix as reserved; never use a shared serving table or run concurrent refreshes.

**Extensions:** add a discriminator in `src/contract.py` and an adapter in `src/sql_source.py`; ensure Copy and source controls use the same predicate. Add a golden connector example and negative test. Add operations as typed choices with renderer-specific checks, provenance, independent controls and failure tests. Do not dynamically execute project-supplied extensions.

## Review references

The bundled skills adapt these Microsoft [Skills for Fabric](https://github.com/microsoft/skills-for-fabric/tree/8f482d7765591d86cdcdd295a55a1de1a4c74710) practices to v2. They are background references, not runtime dependencies or permission to execute external workflows.

| Microsoft guidance | Application here |
|---|---|
| [Medallion architecture](https://github.com/microsoft/skills-for-fabric/blob/8f482d7765591d86cdcdd295a55a1de1a4c74710/skills/e2e-medallion-architecture/SKILL.md) | Check each layer before consumption, using the approved grain and controls on one frozen batch. |
| [Pipeline validation](https://github.com/microsoft/skills-for-fabric/blob/8f482d7765591d86cdcdd295a55a1de1a4c74710/skills/pipeline-migration/resources/validation-testing.md) | Compare Copy settings and success edges with the DAG; distinguish activity `Succeeded` from job `Completed`. |
| [Gen2 destinations](https://github.com/microsoft/skills-for-fabric/blob/8f482d7765591d86cdcdd295a55a1de1a4c74710/skills/dataflows-cli/references/authoring/output-destinations.md) and [M components](https://github.com/microsoft/skills-for-fabric/blob/8f482d7765591d86cdcdd295a55a1de1a4c74710/skills/dataflows-cli/references/authoring/output-destinations-required-m-components.md) | Cross-check M and metadata; allow a missing candidate on first refresh, not a missing upstream snapshot. |
| [Spark notebook authoring](https://github.com/microsoft/skills-for-fabric/blob/8f482d7765591d86cdcdd295a55a1de1a4c74710/skills/spark-cli/references/authoring/resources/notebook-api-operations.md) | Check the default Lakehouse binding in native notebook source. The [Dev runbook](DEV.md) additionally requires re-export and independent readback. |
