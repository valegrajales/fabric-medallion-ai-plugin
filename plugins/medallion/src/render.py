import ast
import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from .sql_source import ADAPTERS
from .evidence import digest, dump, scoped

PLUGIN = Path(__file__).resolve().parents[1]
GATE = ((PLUGIN / "src" / "values.py").read_text(encoding="utf-8") + "\n" +
        (PLUGIN / "templates" / "gate.py.tmpl").read_text(encoding="utf-8"))


def logical(product, name):
    return str(uuid5(NAMESPACE_URL, f"fabric-medallion:{product}/{name}"))


def copy_activity(spec, n, binding):
    adapter = ADAPTERS[spec.adapter]
    schema, table = n.table.split(".")
    projection, suffix = adapter.query(n)
    projection.append(f"CAST('{spec.batch}' AS varchar(63)) AS [mb_batch]")
    projection.append(f"'{spec.database}.{n.table}' AS [mb_source]")
    projection.append("CAST(SYSUTCDATETIME() AS datetime2(6)) AS [mb_ingested_at]")
    sql = f"SELECT {', '.join(projection)}{suffix}"
    link = {"name": "Lakehouse", "properties": {"type": "Lakehouse", "typeProperties": {
        "workspaceId": binding["workspace"], "artifactId": binding["lakehouse"], "rootFolder": "Tables"}}}
    return {"source": {"type": adapter.source, "sqlReaderQuery": sql,
                       "datasetSettings": {"type": adapter.dataset, "schema": [],
                                           "typeProperties": {"schema": schema, "table": table, "database": spec.database},
                                           "externalReferences": {"connection": binding["sql"]}}},
            "sink": {"type": "LakehouseTableSink", "tableActionOption": "OverwriteSchema",
                     "datasetSettings": {"type": "LakehouseTable", "linkedService": link, "schema": [],
                                         "typeProperties": {"table": n.target + "_candidate"}}},
            "enableStaging": False}


def notebook(body, binding, parameters=False):
    def metadata(info):
        lines = ["# META " + s for s in dump(info).splitlines()]
        return "# METADATA ********************\n\n" + "\n".join(lines) + "\n\n"
    cell = metadata({"language": "python", "language_group": "synapse_pyspark"})
    header = metadata({"kernel_info": {"name": "synapse_pyspark"}, "dependencies": {"lakehouse": {
        "default_lakehouse": binding["lakehouse"], "default_lakehouse_name": binding["lakehouse_name"],
        "default_lakehouse_workspace_id": binding["workspace"]}}})
    text = "# Fabric notebook source\n\n" + header
    if parameters:
        text += '# PARAMETERS CELL ********************\n\nmb_run = ""\n\n' + cell
    text += "# CELL ********************\n\n" + body + "\n\n" + cell
    ast.parse(text)
    return {"notebook-content.py": text}


def spark_queries(n, parents, batch):
    src = f"FROM `{parents[0].target}` a"
    where = f" WHERE a.`mb_batch` = '{batch}'"
    if n.filter:
        where += f" AND a.`{n.filter.column}` = '{n.filter.equals}'"
    validations = []
    if n.join_keys:
        lookup = f"`{parents[1].target}`"
        keys = ", ".join(f"`{k}`" for k in n.join_keys)
        on = " AND ".join(f"a.`{k}` = b.`{k}`" for k in ["mb_batch", *n.join_keys])
        validations = [f"SELECT {keys} FROM {lookup} WHERE mb_batch = '{batch}' GROUP BY {keys} HAVING COUNT(*) > 1",
                       f"SELECT 1 {src} LEFT ANTI JOIN {lookup} b ON {on}{where}"]
        src += f" INNER JOIN {lookup} b ON {on}"
    cols, groups = [], []
    aggregate = any(m.op == "sum" for m in n.columns.values())
    for name, m in n.columns.items():
        x = f"{m.side}.`{m.source}`"
        if m.op == "upper_trim":
            x = f"UPPER(TRIM({x}))"
        elif m.op == "flag":
            x = f"({x} = '{m.equals}')"
        elif m.op == "sum":
            x = f"SUM({x})"
        expr = f"CAST({x} AS {m.dtype})"
        if aggregate and m.op != "sum":
            groups.append(expr)
        cols.append(f"{expr} AS `{name}`")
    cols.append(f"'{batch}' AS mb_batch")
    query = ("SELECT DISTINCT " if n.distinct_rows else "SELECT ") + ", ".join(cols) + " " + src + where
    if groups:
        query += " GROUP BY " + ", ".join(groups)
    return validations, query


def transform(n, parents, batch, binding):
    checks, query = spark_queries(n, parents, batch)
    code = ['spark.conf.set("spark.sql.ansi.enabled", "true")']
    for q in checks:
        code.extend([f"if spark.sql({q!r}).limit(1).count():", '    raise ValueError("Lookup cardinality or coverage failure")'])
    code.append(f"df = spark.sql({query!r})")
    code.append(f'df.write.format("delta").mode("overwrite").saveAsTable("{n.target}_candidate")')
    return notebook("\n".join(code), binding)


def dataflow(product, n, parent, batch, binding):
    query = n.target + "_candidate"
    dest = query + "_DataDestination"
    nav = ('Lakehouse.Contents([HierarchicalNavigation = null, CreateNavigationProperties = false, EnableFolding = false])'
           f'{{[workspaceId = "{binding["workspace"]}"]}}[Data]{{[lakehouseId = "{binding["lakehouse"]}"]}}[Data]')
    condition = f'[mb_batch] = "{batch}"'
    if n.filter:
        condition += f' and [#"{n.filter.column}"] = "{n.filter.equals}"'
    names = [*n.columns, "mb_batch"]
    # Build from the original row so projection and rename order cannot collide.
    fields = []
    for name, col in n.columns.items():
        expr = f'r[#"{col.source}"]'
        if col.op == "upper_trim":
            expr = f'Text.Upper(Text.Trim({expr}, " "), "en-US")'
        fields.append(f'#"{name}" = {expr}')
    fields.append("mb_batch = r[mb_batch]")
    kinds = {"string": "type text", "int": "Int32.Type", "bigint": "Int64.Type",
             "date": "type date", "timestamp": "type datetime", "boolean": "type logical"}
    types = [f'{{"{key}", {kinds[m.dtype]}}}' for key, m in n.columns.items()]
    types.append('{"mb_batch", type text}')
    m = f'''section Section1;
[DataDestinations = {{[Definition = [Kind = "Reference", QueryName = "{dest}", IsNewTarget = true],
 Settings = [Kind = "Automatic", TypeSettings = [Kind = "Table"]]]}}]
shared #"{query}" = let
    Raw = {nav}{{[Id = "{parent.target}", ItemKind = "Table"]}}[Data],
    Filtered = Table.SelectRows(Raw, each {condition}),
    Mapped = Table.FromRecords(List.Transform(Table.ToRecords(Filtered), (r) => [{", ".join(fields)}]), {{{", ".join(json.dumps(k) for k in names)}}}),
    Typed = Table.TransformColumnTypes(Mapped, {{{", ".join(types)}}})
in Typed;
shared #"{dest}" = {nav}{{[Id = "{query}", ItemKind = "Table"]}}?[Data]?;
'''
    qm = {k: {"queryName": k, "queryId": logical(product, n.id + "/" + k),
              "isHidden": k == dest, "loadEnabled": k != dest} for k in (query, dest)}
    conn = json.dumps({"ClusterId": binding["cluster"], "DatasourceId": binding["lake_connection"]})
    meta = {"formatVersion": "202502", "name": n.id, "allowNativeQueries": False,
            "queriesMetadata": qm, "connections": [{"connectionId": conn, "kind": "Lakehouse", "path": "Lakehouse"}]}
    return {"mashup.pq": m, "queryMetadata.json": dump(meta)}


def render(context, binding=None):
    spec, sources, oracle, ordered, report = context
    if report["blocked"]:
        raise ValueError(f"Unresolved dependencies: {report['blocked']}")
    b = binding or {k: "{{" + k + "}}" for k in ("workspace", "lakehouse", "lakehouse_name",
                                                   "sql", "cluster", "lake_connection")}
    nodes = {n.id: n.model_copy(update={"target": report["snapshots"][n.id]}) for n in ordered}
    files, activities, lineage = {}, [], {}

    def item(name, kind, parts):
        platform = {"$schema": "https://developer.microsoft.com/json-schemas/fabric/gitIntegration/platformProperties/2.0.0/schema.json",
                    "metadata": {"type": kind, "displayName": name},
                    "config": {"version": "2.0", "logicalId": logical(spec.product, name)}}
        for path, content in {".platform": dump(platform), **parts}.items():
            files[f"{name}.{kind}/{path}"] = content

    def activity(name, kind, deps, props):
        activities.append({"name": name, "type": kind, "typeProperties": props,
                           "dependsOn": [{"activity": d, "dependencyConditions": ["Succeeded"]} for d in deps],
                           "policy": {"retry": 0, "secureInput": True, "secureOutput": False}})

    def reference(name, key):
        identifier = b["items"][name] if binding else "{{item:" + name + "}}"
        return {key: identifier, "workspaceId": b["workspace"]}

    for logical_node in ordered:
        n = nodes[logical_node.id]
        parents = [nodes[p] for p in n.parents]
        deps = ["check_" + p for p in n.parents]
        if n.engine == "copy":
            activity(n.id, "Copy", deps, copy_activity(spec, n, b))
        elif n.engine == "notebook":
            item(n.id, "Notebook", transform(n, parents, spec.batch, b))
            activity(n.id, "TridentNotebook", deps, reference(n.id, "notebookId"))
        else:
            item(n.id, "Dataflow", dataflow(spec.product, n, parents[0], spec.batch, b))
            activity(n.id, "RefreshDataFlow", deps, reference(n.id, "dataflowId"))
        gate = "check_" + n.id
        params = {"step": n.id, "batch": spec.batch, "target": n.target, "keys": n.keys,
                  "origin": f"{spec.database}.{n.table}" if n.table else None,
                  "types": {k: m.dtype for k, m in n.columns.items()},
                  "required": sorted(set(n.keys) | {k for k, m in n.columns.items() if not m.nullable}),
                  "design": report["design"], "expected": oracle.checks[n.id].model_dump()}
        body = "\n".join(f"{k} = {v!r}" for k, v in params.items()) + "\n" + GATE
        item(gate, "Notebook", notebook(body, b, parameters=True))
        props = reference(gate, "notebookId")
        props["parameters"] = {"mb_run": {"value": {"value": "@pipeline().RunId", "type": "Expression"}, "type": "string"}}
        activity(gate, "TridentNotebook", [n.id], props)
        lineage[n.id] = {"producer": spec.product if n.engine == "copy" else n.id, "target": n.target,
                         "domain": sources.domain, "rules": sources.refs[n.rules].model_dump(),
                         "catalog": sources.refs[n.catalog].model_dump() if n.catalog else None,
                         "logical_target": logical_node.target, "inputs": [p.target for p in parents],
                         "source_table": n.table, "parents": n.parents, "keys": n.keys,
                         "filter": n.filter.model_dump() if n.filter else None, "join_keys": n.join_keys,
                         "window": n.window.model_dump() if n.window else None, "distinct_rows": n.distinct_rows,
                         "gate": gate, "controls": sources.refs[n.controls].model_dump() | {"step": n.id},
                         "fields": {k: {**m.model_dump(), "evidence": sources.refs[m.ref].model_dump()}
                                    for k, m in n.columns.items()}}
    item(spec.product, "DataPipeline", {"pipeline-content.json": dump({"properties": {"activities": activities}})})
    return files, lineage


def design_reports(ctx, lineage, decision):
    if not decision.strip() or decision.strip().lower() == ctx[-1]["design"]:
        raise ValueError("Record the operator's design review reference")
    md = ["# " + ctx[0].product, "", f"Design: `{ctx[-1]['design']}`", f"Local review: {decision}", "", "```mermaid", "flowchart TD"]
    for n in ctx[3]:
        md.append(f"  {n.id}[{n.id}: {n.engine}] --> check_{n.id}")
        md.extend(f"  check_{p} --> {n.id}" for p in n.parents)
    md.extend(["```", ""] + [f"- **{n.id}** → `{ctx[-1]['snapshots'][n.id]}`: {n.reason}. "
                             f"Alternative: {n.alternative}. Rules: `{n.rules}`." for n in ctx[3]])
    return {"medallion/lineage.json": dump(lineage).encode(),
            "medallion/design.md": ("\n".join(md) + "\n").encode()}


def build(root, ctx, approved, decision):
    if ctx[-1]["design"] != approved:
        raise ValueError("Design confirmation missing or stale")
    files, lineage = render(ctx)
    reports = design_reports(ctx, lineage, decision)
    base = "fabric/generated/"
    manifest = scoped(root, "medallion/generated.json")
    saved = json.loads(manifest.read_text("utf-8")) if manifest.exists() else {}
    if manifest.exists() and (not isinstance(saved, dict) or set(saved) != {"design", "files", "reports", "decision"}
                              or not isinstance(saved["files"], dict) or not isinstance(saved["reports"], dict)):
        raise ValueError("Unrecognized build manifest; review before migration")
    old = saved.get("files", {})
    hashes = {p: digest(v.encode()) for p, v in files.items()}
    if set(old) - set(files):
        raise ValueError("Artifact removal requires a reviewed migration; no files deleted")
    changed = []
    for name in files:
        path = scoped(root, base + name)
        if path.exists() and digest(path.read_bytes()) != old.get(name):
            raise ValueError(f"Unmanaged or externally changed artifact: {name}")
        if not path.exists() or hashes[name] != old.get(name):
            changed.append(name)
    for folder in {k.split("/")[0] for k in files}:
        directory = scoped(root, base + folder)
        if directory.exists() and any(folder + "/" + p.name not in files for p in directory.iterdir()):
            raise ValueError(f"Unknown definition parts in {folder}; preserve and review")
    for name in reports:
        path = scoped(root, name)
        if path.exists() and digest(path.read_bytes()) != saved.get("reports", {}).get(name):
            raise ValueError(f"Unmanaged or externally changed report: {name}")
    for name in changed:
        path = scoped(root, base + name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(files[name].encode())
    for name, data in reports.items():
        scoped(root, name).write_bytes(data)
    manifest.write_bytes(dump({"design": approved, "decision": decision, "files": hashes,
                               "reports": {k: digest(v) for k, v in reports.items()}}).encode())
    return {"status": "GENERATED_NOT_RUN", "changed": changed, "files": len(files)}
