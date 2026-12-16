import ast
import json
import re
import shutil
from decimal import Decimal
from pathlib import Path
from uuid import UUID

import duckdb
import pytest

from builder import MODELS, exit_code
from pilot import make
from src.contract import Filter, Range, design
from src.dev import audit_queries, source_queries
from src.render import build, copy_activity, render


def activities(files):
    data = json.loads(files["DailyRevenue.DataPipeline/pipeline-content.json"])
    return {a["name"]: a for a in data["properties"]["activities"]}


def test_copilot_marketplace_resolves_documented_plugin():
    root = Path(__file__).resolve().parents[1]
    catalog = json.loads((root / ".github" / "plugin" / "marketplace.json").read_bytes())
    entry = next(item for item in catalog["plugins"] if item["name"] == "fabric-medallion")
    plugin = root / entry["source"]
    manifest = json.loads((plugin / "plugin.json").read_bytes())
    assert (entry["name"], entry["version"]) == (manifest["name"], manifest["version"])
    readme = (root / "README.md").read_text(encoding="utf-8").splitlines()
    assert f'/plugin install {manifest["name"]}@{catalog["name"]}' in readme
    assert (plugin / "requirements.txt").is_file() and (plugin / "builder.py").is_file()
    agent = plugin / "com.github.copilot" / "agents" / "FabricMedallionBuilder.agent.md"
    skills = list((plugin / "skills").glob("*/SKILL.md"))
    assert {skill.parent.name for skill in skills} == {
        "fabric-medallion", "discover-data-specs", "design-medallion", "generate-fabric-items", "verify-fabric-dev"
    }
    for entrypoint in [agent, *skills]:
        text = entrypoint.read_text(encoding="utf-8")
        assert "../../run.py" in text and "-I -S" in text
        assert (entrypoint.parent / "../../run.py").samefile(plugin / "run.py")


def test_distributed_example_and_schemas_are_current(tmp_path):
    root = Path(__file__).resolve().parents[1]
    for name, model in MODELS.items():
        schema = root / "schemas" / "v2" / f"{name}.schema.json"
        assert json.loads(schema.read_bytes()) == model.model_json_schema(), name
    project = tmp_path / "worked"
    shutil.copytree(root / "examples" / "worked", project)
    ctx = design(project)
    manifest = json.loads((project / "medallion" / "generated.json").read_bytes())
    result = build(project, ctx, manifest["design"], manifest["decision"])
    assert result["changed"] == [] and exit_code(result) == 3
    assert json.loads((project / "medallion" / "generated.json").read_bytes()) == manifest


@pytest.mark.parametrize("adapter,source,dataset", [("sqlserver", "SqlServerSource", "SqlServerTable"),
                                                   ("azuresql", "AzureSqlSource", "AzureSqlTable")])
def test_native_definitions_and_edges(tmp_path, adapter, source, dataset):
    project = tmp_path / adapter
    make(project, adapter)
    ctx = design(project)
    files, lineage = render(ctx)
    physical = ctx[-1]["snapshots"]
    dag = activities(files)
    assert len(dag) == 10
    ids = set()
    for path, text in files.items():
        item, part = path.split("/")
        if part == ".platform":
            info = json.loads(text)
            assert item == info["metadata"]["displayName"] + "." + info["metadata"]["type"]
            ids.add(UUID(info["config"]["logicalId"]))
        if part == "notebook-content.py":
            ast.parse(text)
            assert "# CELL " in text and "default_lakehouse_workspace_id" in text
            if item.startswith("check_"):
                assert '# PARAMETERS CELL ' in text and "exceptAll" in text
                assert 'mode("errorifexists")' in text and '"overwrite"' not in text
    assert len(ids) == 9
    for n in ctx[3]:
        check = dag["check_" + n.id]
        assert check["dependsOn"] == [{"activity": n.id, "dependencyConditions": ["Succeeded"]}]
        assert check["typeProperties"]["parameters"]["mb_run"]["value"]["value"] == "@pipeline().RunId"
        assert dag[n.id]["dependsOn"] == [{"activity": "check_" + p, "dependencyConditions": ["Succeeded"]}
                                          for p in n.parents]
        assert lineage[n.id]["target"] == physical[n.id]
    copy = dag["B_lines"]["typeProperties"]
    assert copy["source"]["type"] == source and copy["source"]["datasetSettings"]["type"] == dataset
    assert copy["sink"]["tableActionOption"] == "OverwriteSchema"
    assert copy["sink"]["datasetSettings"]["typeProperties"]["table"] == physical["B_lines"] + "_candidate"
    assert "SELECT *" not in copy["source"]["sqlReaderQuery"]
    assert dag["S_channel"]["type"] == "RefreshDataFlow"
    m = files["S_channel.Dataflow/mashup.pq"]
    dest = physical["S_channel"] + "_candidate"
    assert f'Id = "{physical["B_channel"]}", ItemKind = "Table"]}}[Data]' in m
    assert f'QueryName = "{dest}_DataDestination", IsNewTarget = true' in m
    assert f'shared #"{dest}_DataDestination" =' in m
    assert f'Id = "{dest}", ItemKind = "Table"]}}?[Data]?' in m
    assert "Text.Upper(Text.Trim(" in m
    meta = json.loads(files["S_channel.Dataflow/queryMetadata.json"])
    assert meta["formatVersion"] == "202502"
    assert set(meta["queriesMetadata"]) == {dest, dest + "_DataDestination"}
    for name, hidden in [(dest, False), (dest + "_DataDestination", True)]:
        query = meta["queriesMetadata"][name]
        assert query["queryName"] == name and query["isHidden"] is hidden
        assert query["loadEnabled"] is (not hidden)
    assert lineage["G_revenue"]["fields"]["Total"]["evidence"]["locator"] == "G_revenue!A5:E5"


def test_incremental_source_predicates(project):
    ctx = design(project)
    step = ctx[3][0].model_copy(update={"filter": Filter(column="Status", equals="PAID"),
                                        "window": Range(column="LineId", after=99, through=101)})
    props = copy_activity(ctx[0], step, dict(workspace="w", lakehouse="l", sql="s"))
    sql = props["source"]["sqlReaderQuery"]
    assert sql.endswith("WHERE [Status] = N'PAID' AND [LineId] > 99 AND [LineId] <= 101")


def translate_tsql(query):
    query = query.replace("SYSUTCDATETIME() AS datetime2(6)", "current_timestamp AS timestamp")
    return re.sub(r"\[(\w+)\]", r'"\1"', query.replace("COUNT_BIG", "COUNT"))


def test_source_etl_and_control_queries_cover_the_same_slice(project):
    ctx = design(project)
    step = ctx[3][0]
    step.filter = Filter(column="Status", equals="PAID")
    step.window = Range(column="BusinessDate", after="2026-01-04", through="2026-01-05")
    sql = copy_activity(ctx[0], step, dict(workspace="w", lakehouse="l", sql="s"))["source"]["sqlReaderQuery"]
    control = source_queries(ctx)["B_lines"][0]
    assert sql.split(" WHERE ")[1] == control.split(" WHERE ")[1]
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE SCHEMA dbo")
        for name in ("catalog-v3.sql", "fixture.sql"):
            db.execute((project / "docs" / name).read_text(encoding="utf-8"))
        rows = db.sql(translate_tsql(sql)).fetchall()
        assert {row[0] for row in rows} == {100, 102, 103}
        assert db.sql(translate_tsql(control)).fetchone() == (3, Decimal("35.5000"))


@pytest.mark.parametrize("dtype,amount", [("int", 2_000_000_000), ("bigint", 5_000_000_000_000_000_000)])
def test_control_queries_widen_integers_before_sum(project, dtype, amount):
    ctx = design(project)
    columns = ctx[3][0].columns
    columns["Amount"] = columns["LineId"].model_copy(update={"source": "RawAmount", "dtype": dtype})
    ctx[2].checks["B_lines"].totals = {"Amount": str(2 * amount), "NetAmount": "1.2345"}
    source = source_queries(ctx)["B_lines"][0]
    readback = audit_queries(ctx)["B_lines"][0]
    # DuckDB widens SUM(int) implicitly, unlike SQL Server. Check the T-SQL operand too.
    assert "SUM(CAST([RawAmount] AS decimal(38,0)))" in source
    assert "SUM(CAST([Amount] AS decimal(38,0)))" in readback
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE SCHEMA dbo")
        db.execute(f"CREATE TABLE dbo.OrderLines (RawAmount {dtype}, NetAmount decimal(19,4))")
        db.execute(f"INSERT INTO dbo.OrderLines VALUES ({amount}, 1.2344), ({amount}, 0.0001)")
        db.execute(f"CREATE VIEW dbo.{ctx[-1]['snapshots']['B_lines']} AS "
                   "SELECT RawAmount AS Amount, NetAmount, 's001' AS mb_batch FROM dbo.OrderLines")
        for query in (source, readback):
            assert db.sql(translate_tsql(query)).fetchone()[-2:] == (2 * amount, Decimal("1.2345"))


def test_control_queries_only_zero_empty_sums(project):
    ctx = design(project)
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE SCHEMA dbo")
        db.execute("CREATE TABLE dbo.OrderLines (NetAmount decimal(19,4))")
        db.execute(f"CREATE VIEW dbo.{ctx[-1]['snapshots']['B_lines']} AS "
                   "SELECT NetAmount, 's001' AS mb_batch FROM dbo.OrderLines")
        source = translate_tsql(source_queries(ctx)["B_lines"][0])
        readback = translate_tsql(audit_queries(ctx)["B_lines"][0])
        for query in (source, readback):
            row = db.sql(query).fetchone()
            assert row[0] == 0 and str(row[-1]) == "0.0000"
        db.execute("INSERT INTO dbo.OrderLines VALUES (NULL)")
        assert db.sql(source).fetchone() == (1, None)
        assert db.sql(readback).fetchone() == (1, 0, None)


def test_idempotence_and_conflict(project):
    ctx = design(project)
    first = build(project, ctx, ctx[-1]["design"], "DEMO-01")
    assert len(first["changed"]) == 19
    assert build(project, design(project), ctx[-1]["design"], "DEMO-01")["changed"] == []
    folder = project / "fabric" / "generated" / "S_channel.Dataflow"
    unknown = folder / "extra.mdf"
    unknown.write_text("operator work")
    with pytest.raises(ValueError, match="Unknown definition"):
        build(project, ctx, ctx[-1]["design"], "DEMO-01")
    assert unknown.read_text() == "operator work"
    m = folder / "mashup.pq"
    m.write_text("operator query")
    with pytest.raises(ValueError, match="externally changed"):
        build(project, ctx, ctx[-1]["design"], "DEMO-01")
    assert m.read_text() == "operator query"


def test_design_digest_is_not_a_review_reference(project):
    ctx = design(project)
    sha = ctx[-1]["design"]
    with pytest.raises(ValueError, match="review reference"):
        build(project, ctx, sha, sha)
    assert not (project / "fabric").exists()


def test_preexisting_design_is_not_overwritten(project):
    ctx = design(project)
    report = project / "medallion" / "design.md"
    report.write_text("manual design")
    with pytest.raises(ValueError, match="report"):
        build(project, ctx, ctx[-1]["design"], "DEMO-01")
    assert report.read_text() == "manual design" and not (project / "fabric").exists()


def notebook_sql(files, name):
    tree = ast.parse(files[f"{name}.Notebook/notebook-content.py"])
    calls = sorted((node for node in ast.walk(tree) if isinstance(node, ast.Call)
                    and ast.unparse(node.func) == "spark.sql"), key=lambda x: x.lineno)
    return [ast.literal_eval(node.args[0]).replace("`", '"').replace("LEFT ANTI JOIN", "ANTI JOIN")
            for node in calls]


def test_sql_semantics_and_negative_controls(project):
    # Only this test's freshly created synthetic DDL and values are executed.
    ctx = design(project)
    files, _ = render(ctx)
    tables = ctx[-1]["snapshots"]
    with duckdb.connect(":memory:") as db:
        db.execute("CREATE SCHEMA dbo")
        for name in ("catalog-v3.sql", "fixture.sql"):
            db.execute((project / "docs" / name).read_text(encoding="utf-8"))
        for name in ("B_lines", "B_channel"):
            sql = activities(files)[name]["typeProperties"]["source"]["sqlReaderQuery"]
            db.execute(f"CREATE TABLE {tables[name]} AS " + translate_tsql(sql))
        assert db.sql(f"SELECT DISTINCT mb_source, mb_ingested_at IS NOT NULL FROM {tables['B_lines']}").fetchall() == [
            ("MedallionDemo.dbo.OrderLines", True)]
        db.execute(f"CREATE TABLE {tables['S_lines']} AS " + notebook_sql(files, "S_lines")[0])
        # This equivalent projection is a stand-in for Gen2, not an execution of M.
        db.execute(f"CREATE TABLE {tables['S_channel']} AS SELECT upper(trim(ChannelCode)) AS ChannelCode, "
                   f"Name, mb_batch FROM {tables['B_channel']}")
        duplicate, unmatched, gold = notebook_sql(files, "G_revenue")
        assert not db.sql(duplicate).fetchall() and not db.sql(unmatched).fetchall()
        totals = lambda sql: {r[1]: r[3] for r in db.sql(sql).fetchall()}
        assert totals(gold) == {"USD": Decimal("28.0000"), "EUR": Decimal("7.5000")}
        wrong = totals(gold.replace(" AND a.\"Status\" = 'PAID'", ""))
        assert len(wrong) == 2 and wrong["USD"] == Decimal("33.0000")
        db.execute(f"INSERT INTO {tables['S_channel']} SELECT * FROM {tables['S_channel']}")
        assert db.sql(duplicate).fetchall() == [("W",)]
        db.execute(f"UPDATE {tables['S_channel']} SET ChannelCode = 'X'")
        assert len(db.sql(unmatched).fetchall()) == 3
