"""Synthetic receipts exercise the offline verifier. They are not Fabric evidence."""
import base64
import json
import time
from uuid import uuid4

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from pydantic import ValidationError

from builder import exit_code
from src.contract import design
from src import dev as module
from src.dev import Approval, Dev, Existing, Recheck, Run, Trust, authorize, bundle, prepare, signed_bytes, verify
from src.render import build


def uid():
    return str(uuid4())


@pytest.fixture
def built(project):
    ctx = design(project)
    build(project, ctx, ctx[-1]["design"], "DEMO-01")
    dev = Dev(environment="Dev", tenant=uid(), workspace=uid(), lakehouse=uid(), lakehouse_name="Demo",
              isolated_snapshot=True, sql=uid(), cluster=uid(), lake_connection=uid(), existing={},
              tools={}, scope="Synthetic test only")
    return project, ctx, dev


def test_missing_tools_deny_or_stale_approval(built):
    project, ctx, dev = built
    plan = prepare(project, ctx, dev)
    assert plan["status"] == "UNVERIFIED" and plan["approval"] is None
    assert {"create_item", "update_pipeline_definition", "save_dataflow_definition",
            "fabric-sqlendpoint.execute_query"} <= set(plan["missing"])
    with pytest.raises(ValueError, match="authorization"):
        bundle(project, ctx, dev, None, {})
    dev.tools = dict.fromkeys(plan["missing"], "c"*64)
    approval = prepare(project, ctx, dev)["approval"]
    with pytest.raises(ValueError, match="authorization"):
        bundle(project, ctx, dev, approval, {})
    dev.scope = "different data"
    with pytest.raises(ValueError, match="authorization"):
        bundle(project, ctx, dev, approval, {})
    for changes in ({"environment": "Prod"}, {"isolated_snapshot": False}):
        with pytest.raises(ValidationError):
            Dev.model_validate(dev.model_dump() | changes)


@pytest.fixture
def scenario(built, monkeypatch):
    project, ctx, dev = built
    dev.existing = {"DailyRevenue": Existing(id=uid(), before="3"*64)}
    dev.tools = dict.fromkeys(prepare(project, ctx, dev)["missing"], "c"*64)
    plan = prepare(project, ctx, dev)
    ids = {name: uid() for name in plan["items"] if name not in dev.existing}
    owner, collector = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    policy_file = project.parent / "test-trust.json"
    trust = Trust(tenant=dev.tenant, workspace=dev.workspace, lakehouse=dev.lakehouse, sql=dev.sql,
                  cluster=dev.cluster, lake_connection=dev.lake_connection,
                  approver_public_key=owner.public_key().public_bytes_raw().hex(),
                  collector_public_key=collector.public_key().public_bytes_raw().hex())
    policy_file.write_text(trust.model_dump_json(), encoding="utf-8")
    monkeypatch.setattr(module, "POLICY_PATH", policy_file)

    def sign(record):
        key = owner if isinstance(record, Approval) else collector
        record.signature = key.sign(signed_bytes(record)).hex()
        return record

    now = int(time.time())
    approval = sign(Approval(approval=plan["approval"], review_id=uid(), reviewer="synthetic-test",
                             issued_at=now-3600, expires_at=now+3600, signature="0"*128))
    sources = {n.id: dict(query_id=uid(), response_sha256="b"*64, actual=ctx[2].checks[n.id].model_dump())
               for n in ctx[3] if n.engine == "copy"}
    recheck = sign(Recheck(approval=plan["approval"], review_id=approval.review_id, observed_at=now,
                           existing=dev.existing, created=ids, sources=sources, tools=dev.tools, signature="0"*128))
    pkg = bundle(project, ctx, dev, approval, recheck)
    run_id = uid()
    signals, reads = [], []
    for n in ctx[3]:
        receipt = dict(step=n.id, batch="s001", target=ctx[-1]["snapshots"][n.id], run=run_id)
        check = ctx[2].checks[n.id]
        signals.append(dict(**receipt, design=ctx[-1]["design"], count=check.count, status="PASS"))
        reads.append(dict(**receipt, lakehouse=dev.lakehouse, wrong_batch=0, actual=check.model_dump(),
                          activity_id=uid(), query_id=uid(), response_sha256="a"*64))
    run = Run(workspace=dev.workspace, pipeline=dev.existing["DailyRevenue"].id, run=run_id, job="Completed",
              evidence="simulated", review_id=approval.review_id, started_at=now, bound_at=now,
              deployed_sha256=pkg["definitions_sha256"],
              copy_stats={k: dict(rows_read=v.actual.count, rows_copied=v.actual.count, rows_rejected=0)
                          for k, v in recheck.sources.items()},
              approval=plan["approval"], bound_digest=pkg["bound_digest"], signals=signals, readbacks=reads)
    return (project, ctx, dev, approval, recheck), pkg, run, plan, sign


def test_bound_parts_and_queries(scenario):
    params, pkg, run, plan, _ = scenario
    dev = params[2]
    assert pkg["status"] == "PREPARED_NOT_RUN"
    assert pkg["operations"][-1]["type"] == "DataPipeline"
    ids = {item["name"]: item["itemId"] for item in pkg["operations"]}
    for item in pkg["operations"]:
        for part in item["definition"]["parts"]:
            content = base64.b64decode(part["payload"], validate=True).decode()
            assert "{{workspace}}" not in content and "{{item:" not in content and "{{lakehouse}}" not in content
            if part["path"] == "notebook-content.py":
                header = content.split("# METADATA ********************\n\n", 1)[1].split("\n\n", 1)[0]
                metadata = json.loads("\n".join(line.removeprefix("# META ") for line in header.splitlines()))
                assert metadata["dependencies"]["lakehouse"] == {
                    "default_lakehouse": dev.lakehouse, "default_lakehouse_name": dev.lakehouse_name,
                    "default_lakehouse_workspace_id": dev.workspace}
            elif part["path"] == "queryMetadata.json":
                connection = json.loads(content)["connections"][0]
                assert json.loads(connection["connectionId"]) == {
                    "ClusterId": dev.cluster, "DatasourceId": dev.lake_connection}
            elif part["path"] == "pipeline-content.json":
                for act in json.loads(content)["properties"]["activities"]:
                    props = act["typeProperties"]
                    if act["type"] != "Copy":
                        assert props.get("notebookId", props.get("dataflowId")) == ids[act["name"]]
                        assert props["workspaceId"] == run.workspace
    assert "TOP (3)" in plan["readback_sql"]["G_revenue"][1]
    assert "SUM([NetAmount])" in plan["readback_sql"]["B_lines"][0]
    report = verify(*params, run)
    assert report["status"] == "SIMULATED" and exit_code(report) == 3
    assert {v["status"] for v in report["steps"].values()} == {"SIMULATED"}
    assert exit_code(pkg) == exit_code(plan) == 3


def test_only_attested_live_evidence_can_pass(scenario):
    params, _, run, _, sign = scenario
    run.evidence = "live"
    with pytest.raises(ValueError, match="signed collector"):
        verify(*params, run)
    assert verify(*params, Run.model_validate_json(sign(run).model_dump_json()))["status"] == "PASS"
    run.readbacks[0].actual.count = 99
    with pytest.raises(ValueError, match="attestation"):
        verify(*params, run)
    run.readbacks[0].actual.count = 4
    run.readbacks[0].query_id = None
    assert verify(*params, sign(run))["status"] == "UNVERIFIED"


def test_bundle_binds_receipt_contents_not_nested_key_order(scenario):
    params, pkg, run, _, sign = scenario
    recheck = params[-1]
    data = recheck.model_dump()
    data["tools"] = dict(reversed(data["tools"].items()))
    rows = data["sources"]["B_lines"]["actual"]["rows"]
    rows[0] = dict(reversed(rows[0].items()))
    reordered = Recheck.model_validate_json(json.dumps(data))
    assert bundle(*params[:-1], reordered)["bound_digest"] == pkg["bound_digest"]
    run.evidence = "live"
    assert verify(*params[:-1], reordered, sign(run))["status"] == "PASS"
    reordered.sources["B_lines"].query_id = uid()
    with pytest.raises(ValueError, match="bundle"):
        verify(*params[:-1], sign(reordered), run)


def test_collector_cannot_confirm_changed_tools_or_definitions(scenario):
    params, _, run, _, sign = scenario
    recheck = params[-1]
    for change in ({"tools": {}}, {"review_id": uid()},
                   {"existing": {"DailyRevenue": Existing(id=run.pipeline, before="a"*64)}}):
        with pytest.raises(ValueError, match="drift"):
            bundle(*params[:-1], sign(recheck.model_copy(update=change)))
    run.evidence = "live"
    run.deployed_sha256 = "b"*64
    with pytest.raises(ValueError, match="definition export"):
        verify(*params, sign(run))
    run.bound_at -= 301
    with pytest.raises(ValueError, match="binding"):
        verify(*params, sign(run))


def test_live_copy_must_reconcile_with_source_and_reject_nothing(scenario):
    params, _, run, _, sign = scenario
    run.evidence = "live"
    run.copy_stats["B_lines"].rows_rejected = 1
    report = verify(*params, sign(run))
    assert report["steps"]["B_lines"]["status"] == "FAIL"
    assert report["steps"]["S_channel"]["status"] == "PASS"
    assert report["steps"]["G_revenue"]["status"] == "BLOCKED"
    del run.copy_stats["B_lines"]
    assert verify(*params, sign(run))["status"] == "UNVERIFIED"


def test_expiry_drift_and_changed_source_are_denied(scenario):
    params, _, _, plan, sign = scenario
    root, ctx, dev, approval, recheck = params
    with pytest.raises(ValueError, match="Expired"):
        authorize(plan, dev, approval, at=approval.expires_at)
    with pytest.raises(ValueError, match="drift"):
        bundle(root, ctx, dev, approval, sign(recheck.model_copy(update={"existing": {}})))
    with pytest.raises(ValueError, match="Stale"):
        bundle(root, ctx, dev, approval, sign(recheck.model_copy(update={"observed_at": recheck.observed_at-301})))
    rows = recheck.sources["B_lines"].actual.rows
    rows[0]["NetAmount"], rows[1]["NetAmount"] = rows[1]["NetAmount"], rows[0]["NetAmount"]
    with pytest.raises(ValueError, match="Source controls"):
        bundle(*params[:-1], sign(recheck))
    approval.reviewer = "unapproved"
    with pytest.raises(ValueError, match="attestation"):
        bundle(*params)


def test_unapproved_workspace_or_no_trust_is_blocked(scenario, monkeypatch):
    params, _, _, plan, _ = scenario
    root, _, dev, approval, _ = params
    for field in ("tenant", "workspace", "sql", "lakehouse", "cluster", "lake_connection"):
        with pytest.raises(ValueError, match="trust policy"):
            authorize(plan, dev.model_copy(update={field: uid()}), approval)
    monkeypatch.setattr(module, "POLICY_PATH", root.parent / "absent.json")
    with pytest.raises(ValueError, match="No administrator"):
        bundle(*params)


def test_matching_count_wrong_currency_total(scenario):
    params, _, run, _, _ = scenario
    run.readbacks[-1].actual.rows[0]["Total"] = "33.0000"
    result = verify(*params, run)
    assert result["status"] == "FAIL"
    assert result["steps"]["G_revenue"]["status"] == "FAIL"


@pytest.mark.parametrize("failure", ["partial", "duplicate", "lag", "stale", "wrong_batch", "missing_totals"])
def test_branch_isolation(scenario, failure):
    params, _, run, _, _ = scenario
    if failure == "partial":
        run.signals[1].count = 0
    if failure == "duplicate":
        run.failed_activities = ["check_S_channel"]
        run.signals.pop(3)
    if failure == "lag":
        run.readbacks.pop(1)
    if failure == "stale":
        run.readbacks[1].run = uid()
    if failure == "wrong_batch":
        run.readbacks[1].wrong_batch = 1
    if failure == "missing_totals":
        run.readbacks[0].actual.totals = {}
    result = verify(*params, run)
    steps = result["steps"]
    assert result["status"] == ("UNVERIFIED" if failure in ("lag", "stale", "missing_totals") else "FAIL")
    assert steps["G_revenue"]["status"] == "BLOCKED"
    assert steps["G_revenue"]["unexpected_signal"]
    assert steps["S_channel" if failure == "missing_totals" else "S_lines"]["status"] == "SIMULATED"


def test_interrupted_run_and_mismatched_package(scenario):
    params, _, run, _, _ = scenario
    run.job = "InProgress"
    assert verify(*params, run)["status"] == "UNVERIFIED"
    run.job = "Completed"
    run.readbacks = []
    assert verify(*params, run)["status"] == "UNVERIFIED"
    run.bound_digest = "f" * 64
    with pytest.raises(ValueError, match="bundle"):
        verify(*params, run)


def test_no_operation_on_local_drift(built):
    project, ctx, dev = built
    path = project / "fabric/generated/S_channel.Dataflow/mashup.pq"
    path.write_text("hand-authored extra query")
    with pytest.raises(ValueError, match="Drift"):
        prepare(project, ctx, dev)


def test_modified_report_with_rewritten_manifest_is_not_trusted(built):
    from src.evidence import digest
    project, ctx, dev = built
    report = project / "medallion/lineage.json"
    manifest = project / "medallion/generated.json"
    report.write_bytes(b"{}")
    saved = json.loads(manifest.read_bytes())
    saved["reports"]["medallion/lineage.json"] = digest(report.read_bytes())
    manifest.write_text(json.dumps(saved), encoding="utf-8")
    with pytest.raises(ValueError, match="modified"):
        prepare(project, ctx, dev)


def test_totals_alone_cannot_authorize_copy(built):
    root, ctx, dev = built
    ctx[2].checks["B_lines"].rows = None
    build(root, ctx, ctx[-1]["design"], "TEST-TOTALS")
    dev.tools = dict.fromkeys(prepare(root, ctx, dev)["missing"], "c"*64)
    plan = prepare(root, ctx, dev)
    assert plan["approval"] is None and plan["status"] == "UNVERIFIED"
    assert plan["needs_exact_source_controls"] == ["B_lines"]
