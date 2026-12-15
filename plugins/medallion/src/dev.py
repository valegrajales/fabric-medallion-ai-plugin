"""Prepare bounded host actions. This module neither authenticates nor sends requests."""
import base64
import json
import os
import time
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Annotated, Literal
from uuid import UUID

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
from pydantic import Field

from .contract import Name, Strict, Text
from .evidence import digest, scoped
from .render import design_reports, render
from .sql_source import ADAPTERS
from .values import typed_row

GUID = Annotated[str, Field(pattern=r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
Signature = Annotated[str, Field(pattern=r"^[a-f0-9]{128}$")]
POLICY_PATH = Path(r"C:\ProgramData\FabricMedallion\trust.json" if os.name == "nt" else "/etc/fabric-medallion/trust.json")


class Trust(Strict):
    tenant: GUID
    workspace: GUID
    lakehouse: GUID
    sql: GUID
    cluster: GUID | None = None
    lake_connection: GUID | None = None
    approver_public_key: SHA
    collector_public_key: SHA


class Approval(Strict):
    approval: SHA
    review_id: GUID
    reviewer: Text
    issued_at: int
    expires_at: int
    signature: Signature


def signed_bytes(record):
    data = record.model_dump(exclude={"signature"})
    body = json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    return f"fabric-medallion/v2/{type(record).__name__}\n{body}".encode("utf-8")


def authenticate(record, key):
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(key)).verify(bytes.fromhex(record.signature), signed_bytes(record))
    except InvalidSignature as exc:
        raise ValueError(f"Invalid {type(record).__name__} attestation") from exc


def policy(dev):
    if not POLICY_PATH.is_file():
        raise ValueError("No administrator-provisioned Dev trust policy; offline generation only")
    trust = Trust.model_validate_json(POLICY_PATH.read_bytes())
    if (trust.approver_public_key == trust.collector_public_key
            or any(getattr(trust, k) != getattr(dev, k) for k in
                   ("tenant", "workspace", "lakehouse", "sql", "cluster", "lake_connection"))):
        raise ValueError("Target or signing roles do not match the Dev trust policy")
    return trust


class Existing(Strict):
    id: GUID
    before: SHA


class Dev(Strict):
    environment: Literal["Dev"]
    isolated_snapshot: Literal[True]
    tenant: GUID
    workspace: GUID
    lakehouse: GUID
    lakehouse_name: Name
    sql: GUID
    cluster: GUID | None = None
    lake_connection: GUID | None = None
    existing: dict[Name, Existing]
    tools: dict[Text, SHA]
    scope: Text


class Receipt(Strict):
    step: Name
    batch: Name
    target: Annotated[str, Field(pattern=r"^mb_[A-Za-z][A-Za-z0-9_]{0,62}_[a-f0-9]{16}$")]
    run: GUID


class Signal(Receipt):
    design: SHA
    count: int = Field(ge=0)
    status: Literal["PASS", "FAIL"]


class Observation(Strict):
    count: int = Field(ge=0)
    rows: list[dict[Name, str | int | bool | None]] | None = Field(default=None, max_length=1001)
    totals: dict[Name, str] = {}


class SourceRead(Strict):
    query_id: Text
    response_sha256: SHA
    actual: Observation


class Recheck(Strict):
    approval: SHA
    review_id: GUID
    observed_at: int
    tools: dict[Text, SHA]
    existing: dict[Name, Existing]
    created: dict[Name, GUID]
    sources: dict[Name, SourceRead]
    signature: Signature


class Readback(Receipt):
    lakehouse: GUID
    wrong_batch: int = Field(ge=0)
    actual: Observation
    activity_id: Text | None = None
    query_id: Text | None = None
    response_sha256: SHA | None = None


class CopyStats(Strict):
    rows_read: int = Field(ge=0)
    rows_copied: int = Field(ge=0)
    rows_rejected: int = Field(ge=0)


class Run(Strict):
    evidence: Literal["live", "simulated"]
    review_id: GUID
    signature: Signature | None = None
    bound_at: int | None = None
    started_at: int | None = None
    deployed_sha256: SHA | None = None
    copy_stats: dict[Name, CopyStats] = {}
    workspace: GUID
    pipeline: GUID
    run: GUID
    approval: SHA
    bound_digest: SHA
    job: Literal["Completed", "Failed", "Cancelled", "InProgress", "NotStarted", "Deduped"]
    signals: list[Signal]
    readbacks: list[Readback] = []
    failed_activities: list[Name] = []


def check_ids(values):
    parsed = [UUID(v) for v in values if v is not None]
    if any(not i.int for i in parsed) or len(set(parsed)) != len(parsed):
        raise ValueError("Null or conflicting Dev IDs")


def _total_fields(n, expected, *, source=False):
    for key in expected.totals:
        column = n.columns[key]
        operand = f"[{column.source if source else key}]"
        dtype = column.dtype
        if dtype in ("int", "bigint"):
            dtype = "decimal(38,0)"
            operand = f"CAST({operand} AS {dtype})"
        # Default to zero only for no rows. A nonempty all-null column must still return NULL.
        yield f"CASE WHEN COUNT_BIG(*) = 0 THEN CAST(0 AS {dtype}) ELSE SUM({operand}) END AS [total_{key}]"


def audit_queries(ctx):
    queries = {}
    for n in ctx[3]:
        table = f"[dbo].[{ctx[-1]['snapshots'][n.id]}]"
        expected = ctx[2].checks[n.id]
        fields = ["COUNT_BIG(*) AS [mb_count]",
                  f"COUNT_BIG(CASE WHEN [mb_batch] IS NULL OR [mb_batch] <> '{ctx[0].batch}' THEN 1 END) AS [mb_wrong_batch]"]
        fields.extend(_total_fields(n, expected))
        statements = [f"SELECT {', '.join(fields)} FROM {table}"]
        if expected.rows is not None:
            columns = ", ".join(f"[{key}]" for key in n.columns)
            statements.append(f"SELECT TOP ({expected.count + 1}) {columns} FROM {table}")
        queries[n.id] = statements
    return queries


def source_queries(ctx):
    queries = {}
    for n in ctx[3]:
        if n.engine != "copy":
            continue
        expected = ctx[2].checks[n.id]
        projection, suffix = ADAPTERS[ctx[0].adapter].query(n)
        fields = ["COUNT_BIG(*) AS [mb_count]"]
        fields.extend(_total_fields(n, expected, source=True))
        statements = [f"SELECT {', '.join(fields)}{suffix}"]
        if expected.rows is not None:
            statements.append(f"SELECT TOP ({expected.count + 1}) {', '.join(projection)}{suffix}")
        queries[n.id] = statements
    return queries


def prepare(root, ctx, dev):
    files, lineage = render(ctx)
    hashes = {k: digest(v.encode()) for k, v in files.items()}
    saved = json.loads(scoped(root, "medallion/generated.json").read_text("utf-8"))
    if not isinstance(saved, dict) or not isinstance(saved.get("decision"), str):
        raise ValueError("Missing design review reference")
    reports = {name: digest(data) for name, data in design_reports(ctx, lineage, saved["decision"]).items()}
    if (saved != {"design": ctx[-1]["design"], "decision": saved["decision"], "files": hashes, "reports": reports}
            or any(digest(scoped(root, name).read_bytes()) != sha for name, sha in reports.items())):
        raise ValueError("Build missing, stale or modified")
    for name in files:
        if digest(scoped(root, "fabric/generated/" + name).read_bytes()) != hashes[name]:
            raise ValueError(f"Drift detected: {name}")
    for folder in {k.split("/")[0] for k in files}:
        if any(folder + "/" + p.name not in files for p in scoped(root, "fabric/generated/" + folder).iterdir()):
            raise ValueError(f"Unexpected native definition parts: {folder}")
    kinds = dict(sorted({p.split("/")[0].split(".")[0]: p.split("/")[0].split(".")[1]
                         for p in files}.items(), key=lambda x: x[1] == "DataPipeline"))
    if not dev.existing.keys() <= kinds.keys():
        raise ValueError("Unrelated item in binding")
    check_ids([dev.tenant, dev.workspace, dev.lakehouse, dev.sql, dev.cluster, dev.lake_connection,
               *[v.id for v in dev.existing.values()]])
    required = {"list_workspaces", "get_workspace", "list_items", "get_item_definition", "update_item_definition",
                "fabric-sqlendpoint.execute_query",
                "update_pipeline_definition", "run_pipeline", "get_pipeline_run_status", "list_connections"}
    if kinds.keys() - dev.existing.keys():
        required.add("create_item")
    if "Dataflow" in kinds.values():
        if not dev.cluster or not dev.lake_connection:
            raise ValueError("Gen2 requires Lakehouse ClusterId and DatasourceId")
        required.update({"save_dataflow_definition", "jobs_run-on-demand-item-job", "jobs_get-item-job-instance"})
    missing = sorted(required - set(dev.tools))
    incomplete = [n.id for n in ctx[3] if n.engine == "copy" and ctx[2].checks[n.id].rows is None]
    details = {"bindings": dev.model_dump(), "artifacts": saved, "items": kinds, "batch": ctx[0].batch,
               "replace_candidates": [table + "_candidate" for table in ctx[-1]["snapshots"].values()],
               "immutable_tables": ctx[-1]["snapshots"], "readback_sql": audit_queries(ctx),
               "source_sql": source_queries(ctx)}
    return {"status": "UNVERIFIED" if missing or incomplete else "NEEDS_DEV_APPROVAL",
            "missing": missing, "needs_exact_source_controls": incomplete,
            "approval": None if missing or incomplete else digest(details), **details}


def authorize(plan, dev, approval, at=None):
    if not isinstance(approval, Approval) or approval.approval != plan["approval"]:
        raise ValueError("Missing capabilities or stale Dev authorization")
    trust = policy(dev)
    authenticate(approval, trust.approver_public_key)
    now = int(time.time()) if at is None else at
    if not approval.issued_at <= now < approval.expires_at or not UUID(approval.review_id).int:
        raise ValueError("Expired or invalid Dev authorization")
    return trust


def bundle(root, ctx, dev, approval, recheck):
    plan = prepare(root, ctx, dev)
    trust = authorize(plan, dev, approval)
    authenticate(recheck, trust.collector_public_key)
    if int(time.time()) - recheck.observed_at not in range(301):
        raise ValueError("Stale definition recheck")
    return _assemble(ctx, dev, plan, approval, recheck)


def _assemble(ctx, dev, plan, approval, recheck):
    if (recheck.review_id != approval.review_id or recheck.approval != approval.approval
            or not approval.issued_at <= recheck.observed_at < approval.expires_at
            or recheck.existing != dev.existing or recheck.tools != dev.tools):
        raise ValueError("Definition drift or mismatched review receipt")
    if recheck.sources.keys() != plan["source_sql"].keys():
        raise ValueError("Require source controls for every Copy")
    if len({s.query_id for s in recheck.sources.values()}) != len(recheck.sources):
        raise ValueError("Require independent query receipts for each source")
    for n in ctx[3]:
        if n.engine == "copy" and reconcile(n, ctx[2].checks[n.id], recheck.sources[n.id].actual) != "PASS":
            raise ValueError(f"Source controls do not match the approved population: {n.id}")
    created = recheck.created
    if set(created) != plan["items"].keys() - dev.existing.keys():
        raise ValueError("Require exactly the newly created item IDs")
    ids = {k: v.id for k, v in dev.existing.items()} | created
    check_ids([dev.tenant, dev.workspace, dev.lakehouse, dev.sql, dev.cluster, dev.lake_connection, *ids.values()])
    files, _ = render(ctx, {**dev.model_dump(), "items": ids})
    operations = []
    for name, kind in plan["items"].items():
        prefix = name + "." + kind + "/"
        parts = [{"path": path[len(prefix):], "payloadType": "InlineBase64",
                  "payload": base64.b64encode(text.encode()).decode()}
                 for path, text in files.items() if path.startswith(prefix) and not path.endswith(".platform")]
        operations.append({"name": name, "type": kind, "itemId": ids[name],
                           "workspaceId": dev.workspace, "definition": {"parts": parts}})
    binding = [operations, digest(signed_bytes(recheck)), recheck.signature]
    return {"approval": approval.approval, "review_id": approval.review_id,
            "status": "PREPARED_NOT_RUN", "operations": operations, "lakehouse": dev.lakehouse,
            "definitions_sha256": digest(operations), "bound_digest": digest(binding)}


def reconcile(n, check, actual):
    if actual.count != check.count:
        return "FAIL"
    if check.totals.keys() - actual.totals.keys() or (check.rows is not None and actual.rows is None):
        return "UNVERIFIED"

    def canonical(row):
        if row.keys() != n.columns.keys():
            raise ValueError(f"Invalid readback fields for {n.id}")
        return typed_row(row, {k: col.dtype for k, col in n.columns.items()})

    try:
        if any(Decimal(actual.totals[k]) != Decimal(v) for k, v in check.totals.items()):
            return "FAIL"
        if check.rows is not None and Counter(map(canonical, check.rows)) != Counter(map(canonical, actual.rows)):
            return "FAIL"
    except (InvalidOperation, ValueError):
        return "FAIL"
    return "PASS"


def verify(root, ctx, dev, approval, recheck, run):
    plan = prepare(root, ctx, dev)
    if run.evidence == "live":
        if (not run.signature or not run.started_at or not run.bound_at
                or not recheck.observed_at <= run.bound_at <= run.started_at <= time.time()
                or run.bound_at - recheck.observed_at > 300):
            raise ValueError("Live evidence requires a signed collector receipt and valid binding and run times")
        trust = authorize(plan, dev, approval, at=run.started_at)
        authenticate(recheck, trust.collector_public_key)
        authenticate(run, trust.collector_public_key)
    elif plan["approval"] != approval.approval:
        raise ValueError("Simulation references a different plan")
    package = _assemble(ctx, dev, plan, approval, recheck)
    if run.evidence == "live" and package["definitions_sha256"] != run.deployed_sha256:
        raise ValueError("Live definition export does not match the bound operations")
    if run.copy_stats.keys() - recheck.sources.keys():
        raise ValueError("Copy statistics for an unrelated step")
    op = package["operations"][-1]
    if (run.approval != package["approval"] or run.review_id != approval.review_id or run.workspace != op["workspaceId"]
            or run.pipeline != op["itemId"] or run.bound_digest != package["bound_digest"] or not UUID(run.run).int):
        raise ValueError("Job does not match the approved workspace, pipeline and bundle")
    signals = {s.step: s for s in run.signals}
    readbacks = {r.step: r for r in run.readbacks}
    activities = {a for n in ctx[3] for a in (n.id, "check_" + n.id)}
    if (len(signals) != len(run.signals) or len(readbacks) != len(run.readbacks)
            or not set(run.failed_activities) <= activities
            or not (signals.keys() | readbacks.keys()) <= {n.id for n in ctx[3]}):
        raise ValueError("Unexpected or duplicate gate signals or readbacks")
    results = {}
    matched = "PASS" if run.evidence == "live" else "SIMULATED"
    references = {s.query_id for s in recheck.sources.values()}
    for n in ctx[3]:
        s = signals.get(n.id)
        r = readbacks.get(n.id)
        stats = run.copy_stats.get(n.id)
        expected = ctx[2].checks[n.id]
        identity = (run.run, ctx[0].batch, ctx[-1]["snapshots"][n.id])
        deps = [p for p in n.parents if results[p]["status"] != matched]
        if deps:
            state = "BLOCKED"
        elif n.id in run.failed_activities or "check_" + n.id in run.failed_activities:
            state = "FAIL"
        elif stats and (stats.rows_read != expected.count or stats.rows_copied != stats.rows_read or stats.rows_rejected):
            state = "FAIL"
        elif run.evidence == "live" and n.engine == "copy" and not stats:
            state = "UNVERIFIED"
        elif not s:
            state = "UNVERIFIED"
        elif (s.run, s.batch, s.target) != identity or s.design != ctx[-1]["design"]:
            state = "UNVERIFIED"
        elif s.count != expected.count or s.status != "PASS":
            state = "FAIL"
        elif not r or (r.run, r.batch, r.target) != identity or r.lakehouse != package["lakehouse"]:
            state = "UNVERIFIED"
        elif r.wrong_batch:
            state = "FAIL"
        elif run.evidence == "live" and (not r.activity_id or not r.query_id or not r.response_sha256
                                        or r.activity_id == r.query_id or r.activity_id in references or r.query_id in references):
            state = "UNVERIFIED"
        else:
            state = reconcile(n, expected, r.actual)
            if state == "PASS":
                state = matched
            references.update((r.activity_id, r.query_id))
        results[n.id] = {"status": state, "expected": expected.count, "observed": s.count if s else None,
                         "copy_stats": stats.model_dump() if stats else None,
                         "persisted": r.actual.count if r else None, "blocked_by": deps,
                         "expected_totals": expected.totals, "observed_totals": r.actual.totals if r else None,
                         "unexpected_signal": bool(deps and (s or r))}
    states = {v["status"] for v in results.values()}
    success = states == {matched} and run.job == "Completed"
    state = "FAIL" if run.job in {"Failed", "Cancelled"} or "FAIL" in states else "UNVERIFIED"
    return {"status": matched if success else state, "run": run.run, "evidence": run.evidence,
            "job": run.job, "bound_digest": package["bound_digest"], "steps": results}
