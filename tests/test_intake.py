import subprocess
from graphlib import CycleError

import openpyxl
import pytest
import yaml
from pydantic import ValidationError

from src.contract import design
from src.evidence import inspect, inventory, load, scoped
from src.render import build, render


def change(root, name, edit):
    path = root / "medallion" / (name + ".yaml")
    doc = load(path)
    edit(doc)
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")


def test_inventory_conflict_and_stale_decision(project):
    inv = inventory(project)
    assert inv["candidates"]["catalog"] == ["docs/catalog-v2.sql", "docs/catalog-v3.sql"]
    assert inspect(project, "docs/mappings.xlsx")["G_revenue"][4][1]["value"] == "Total"
    assert design(project)[2].checks["B_channel"].rows[0]["ChannelCode"] == " w "
    (project / "docs" / "Catalog-final.sql").write_text("a new candidate")
    with pytest.raises(ValueError, match="NEEDS_DECISION"):
        design(project)


def test_git_subtree_ignores_and_links(tmp_path):
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)
    sub = tmp_path / "domain"
    sub.mkdir()
    (tmp_path / ".gitignore").write_text("ignored.csv\n")
    for filename in ("visible.csv", "ignored.csv", ".hidden.sql"):
        (sub / filename).write_text("column")
    assert list(inventory(sub)["files"]) == ["visible.csv"]
    with pytest.raises(ValueError):
        inspect(sub, "ignored.csv")
    with pytest.raises(ValueError):
        scoped(sub, "../outside.md")
    try:
        (sub / "alias.csv").symlink_to(sub / "visible.csv")
    except OSError as exc:
        if getattr(exc, "winerror", None) != 1314:
            raise
        pytest.skip("Windows account cannot create symbolic links")
    assert "alias.csv" not in inventory(sub)["files"]
    with pytest.raises(ValueError):
        scoped(sub, "alias.csv")


def test_formula_not_executed_and_missing_sheet_blocks_its_branch(project):
    path = project / "docs" / "mappings.xlsx"
    book = openpyxl.load_workbook(path)
    book["S_channel"]["D2"] = '=UPPER("w")'
    book.save(path)
    cell = inspect(project, "docs/mappings.xlsx")["S_channel"][1][3]
    assert cell["value"].startswith("=") and cell["review_formula"] and cell["cached_unverified"] is None
    for remove in (False, True):
        if remove:
            del book["S_channel"]
            book.save(path)
        inv = inventory(project)
        change(project, "sources", lambda doc: doc.update(inventory=inv["inventory"], fingerprints=inv["fingerprints"]))
        ctx = design(project)
        assert set(ctx[-1]["blocked"]) == {"S_channel", "G_revenue"}
        with pytest.raises(ValueError, match="Unresolved"):
            render(ctx)
    book.close()


def test_missing_approval_and_mapping(project):
    change(project, "expected/controls", lambda doc: doc["checks"].pop("S_lines"))
    change(project, "sources", lambda doc: doc["refs"].pop("S_lines_Currency"))
    report = design(project)[-1]
    assert set(report["blocked"]) == {"S_lines", "G_revenue"}
    assert "Missing approved outcome" in report["blocked"]["S_lines"]
    assert "Currency: missing mapping location" in report["blocked"]["S_lines"]


def test_step_rules_cannot_replace_field_mapping(project):
    def use_step_rules(doc):
        lookup = next(n for n in doc["nodes"] if n["id"] == "S_channel")
        lookup["columns"]["ChannelCode"]["ref"] = lookup["rules"]

    change(project, "contract", use_step_rules)
    ctx = design(project)
    assert set(ctx[-1]["blocked"]) == {"S_channel", "G_revenue"}
    assert "ChannelCode: require a mapping-v1 or reviewed field mapping" in ctx[-1]["blocked"]["S_channel"]
    with pytest.raises(ValueError, match="Unresolved dependencies"):
        build(project, ctx, ctx[-1]["design"], "synthetic review")
    assert not (project / "fabric").exists()


def test_reviewed_field_mapping_preserves_its_citation(project):
    change(project, "sources", lambda doc: doc["refs"]["S_channel_ChannelCode"].update(
        path="docs/glossary.md", locator="Revenue v3, line 3", format="reviewed", review="DEMO-01"))
    _, lineage = render(design(project))
    citation = lineage["S_channel"]["fields"]["ChannelCode"]["evidence"]
    assert (citation["path"], citation["locator"], citation["review"]) == (
        "docs/glossary.md", "Revenue v3, line 3", "DEMO-01")


def test_rejects_cycle_and_disagreement_with_authoritative_graph(project):
    change(project, "contract", lambda doc: doc["nodes"][0].update(parents=["G_revenue"]))
    with pytest.raises(CycleError):
        design(project)
    change(project, "contract", lambda doc: doc["nodes"][0].update(parents=[]))
    change(project, "contract", lambda doc: doc["nodes"][-1].update(parents=["S_lines"]))
    with pytest.raises(ValueError, match="DAG differ"):
        design(project)


@pytest.mark.parametrize("entry", [{"target": "silver_lines"}, {"table": "dbo.x;DELETE"},
                                    {"filter": {"column": "Status", "equals": "X' OR 1=1"}}])
def test_rejects_producer_collision_and_untrusted_sql(project, entry):
    change(project, "contract", lambda doc: doc["nodes"][0].update(entry))
    with pytest.raises((ValueError, ValidationError)):
        design(project)


def test_decimal_and_bad_control(project):
    change(project, "contract", lambda doc: doc["nodes"][-1]["columns"]["Total"].update(dtype="decimal(39,4)"))
    change(project, "expected/controls", lambda doc: doc["checks"]["S_lines"].update(totals={"NetAmount": "NaN"}))
    blocked = design(project)[-1]["blocked"]
    assert "Total: invalid decimal" in blocked["G_revenue"]
    assert "NetAmount: non-finite control total" in blocked["S_lines"]


def test_stale_design_and_isolated_snapshot_names(project):
    old = design(project)[-1]
    change(project, "contract", lambda doc: doc["nodes"][2].update(distinct_rows=True))
    ctx = design(project)
    touched = {k for k, v in ctx[-1]["snapshots"].items() if old["snapshots"][k] != v}
    assert touched == {"S_lines", "G_revenue"}
    with pytest.raises(ValueError, match="stale"):
        build(project, ctx, old["design"], "DEMO-01")
    assert not (project / "fabric").exists()


def test_duplicate_yaml_keys_are_not_silently_accepted(project):
    path = project / "medallion" / "contract.yaml"
    with path.open("a", encoding="utf-8") as stream:
        stream.write("batch: another\n")
    with pytest.raises(ValueError, match="Duplicate"):
        design(project)


def test_role_fingerprints_ignore_unrelated_code_but_pin_authorities(project):
    baseline = design(project)[-1]["design"]
    (project / "unrelated.py").write_text("print('test')")
    assert design(project)[-1]["design"] == baseline
    (project / "docs/acceptance.md").write_text("new review needed")
    with pytest.raises(ValueError, match="docs/acceptance.md"):
        design(project)


def test_reordered_headers_and_second_header_row(project):
    path = project / "docs/mappings.xlsx"
    book = openpyxl.load_workbook(path)
    sheet = book["G_revenue"]
    sheet.insert_rows(1)
    for row in sheet.iter_rows(min_row=2):
        row[2].value, row[4].value = row[4].value, row[2].value
    sheet["E2"] = "Tipo"
    book.save(path)
    book.close()
    inv = inventory(project)

    def reselect(doc):
        doc.update(inventory=inv["inventory"], fingerprints=inv["fingerprints"])
        for ref in doc["refs"].values():
            if ref["locator"].startswith("G_revenue!"):
                i = int(ref["locator"].split("!A")[1].split(":")[0]) + 1
                ref.update(header_row=2, headers={"type": "Tipo"}, locator=f"G_revenue!A{i}:E{i}")

    change(project, "sources", reselect)
    assert not design(project)[-1]["blocked"]


def test_diagram_without_confirmed_edges(project):
    diagram = project / "docs/dag.svg"
    diagram.write_text('<svg xmlns="http://www.w3.org/2000/svg"><text>A to B?</text></svg>')
    inv = inventory(project)

    def replace(doc):
        doc.update(inventory=inv["inventory"], fingerprints=inv["fingerprints"])
        doc["refs"]["graph"].update(path="docs/dag.svg", format="reviewed", review="seen")

    change(project, "sources", replace)
    with pytest.raises(ValueError, match="machine-readable"):
        design(project)


def test_controls_cannot_be_rewritten_in_isolation(project):
    change(project, "expected/controls", lambda d: d["checks"]["G_revenue"]["rows"][0].update(Total="33.0000"))
    assert "independently approved" in str(design(project)[-1]["blocked"]["G_revenue"])


def test_missing_rules_and_wrong_grain(project):
    change(project, "contract", lambda d: d["nodes"][-1].update(keys=["Currency"], rules="absent"))
    problems = design(project)[-1]["blocked"]["G_revenue"]
    assert any("GROUP BY" in issue for issue in problems)
    assert any("Missing reference" in issue for issue in problems)


def test_filter_drift_and_trace_by_step(project):
    gold = design(project)[-1]["steps"][-1]
    assert gold["recommended_engine"] == "notebook"
    assert gold["evidence"]["G_revenue_rules"]["path"] == "docs/rules.yaml"
    change(project, "contract", lambda d: d["nodes"][-1].pop("filter"))
    assert design(project)[-1]["blocked"] == {"G_revenue": ["Contract differs from approved transformation rules"]}


def test_mismatched_catalog_blocks_only_affected_steps(project):
    change(project, "sources", lambda d: d["refs"]["schema"].update(path="docs/catalog-v2.sql"))
    report = design(project)[-1]
    assert set(report["blocked"]) == {"B_lines", "S_lines", "G_revenue"}
    assert "incompatible DDL type" in str(report["blocked"]["B_lines"])


@pytest.mark.parametrize("bad", [
    {"filter": {"column": "NoSuchColumn", "equals": "PAID"}},
    {"window": {"column": "Unknown", "after": 0, "through": 10}},
    {"window": {"column": "BusinessDate", "after": "2026-02-30", "through": "2026-03-01"}},
    {"window": {"column": "BusinessDate", "after": 1, "through": 2}},
    {"window": {"column": "LineId", "after": 5, "through": 4}},
])
def test_copy_checks_ddl_and_window(project, bad):
    change(project, "contract", lambda doc: doc["nodes"][0].update(bad))
    blocked = design(project)[-1]["blocked"]
    assert set(blocked) == {"B_lines", "S_lines", "G_revenue"}
    assert any("window column" in msg or "filter column" in msg or "Range must" in msg for msg in blocked["B_lines"])
