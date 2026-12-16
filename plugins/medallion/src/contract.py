import re
from decimal import Decimal, InvalidOperation
from graphlib import TopologicalSorter
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from .evidence import digest, inspect, inventory, load, scoped
from .sql_source import ADAPTERS, catalog
from .values import typed_row

Name = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]{0,62}$")]
Text = Annotated[str, Field(pattern=r"\S")]
Value = Annotated[str, Field(pattern=r"^[A-Za-z0-9_. :+-]{1,100}$")]
Kind = Literal["copy", "dataflow", "notebook"]
Bound = int | Annotated[str, Field(pattern=r"^\d{4}-\d\d-\d\d(T\d\d:\d\d:\d\d(\.\d{1,6})?)?$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Selection(Strict):
    role: Literal["catalog", "glossary", "dag", "mapping", "expected"]
    path: Text
    locator: Text
    format: Literal["reviewed", "edges-v1", "mapping-v1", "ddl-v1", "controls-v1", "rules-v1"] = "reviewed"
    review: Text | None = None
    header_row: int = Field(default=1, ge=1)
    headers: dict[Literal["input", "output", "type", "rule", "stage"], Text] = {}


class Sources(Strict):
    inventory: Text
    fingerprints: dict[Text, Text]
    domain: Text
    decision: Text
    refs: dict[Name, Selection]


class Mapping(Strict):
    source: Name
    side: Literal["a", "b"] = "a"
    op: Literal["identity", "upper_trim", "sum", "cast", "flag"] = "identity"
    equals: Value | None = None
    dtype: Annotated[str, Field(pattern=r"^(string|int|bigint|boolean|date|timestamp|decimal\([1-9][0-9]?,[0-9]{1,2}\))$")]
    ref: Name
    nullable: bool = False


class Filter(Strict):
    column: Name
    equals: Value


class Range(Strict):
    column: Name
    after: Bound
    through: Bound


class Rules(Strict):
    keys: list[Name] = Field(min_length=1)
    filter: Filter | None = None
    window: Range | None = None
    join_keys: list[Name] = []
    distinct_rows: bool = False
    flags: dict[Name, Value] = {}


class Step(Strict):
    id: Annotated[Name, Field(max_length=57)]
    layer: Literal["bronze", "silver", "gold"]
    engine: Kind
    reason: Text
    alternative: Text
    rules: Name
    catalog: Name | None = None
    target: Name
    parents: list[Name] = []
    table: Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9_]*\.[A-Za-z][A-Za-z0-9_]*$")] | None = None
    columns: dict[Name, Mapping] = Field(min_length=1)
    keys: list[Name] = Field(min_length=1)
    filter: Filter | None = None
    window: Range | None = None
    join_keys: list[Name] = []
    distinct_rows: bool = False
    controls: Name
    unresolved: list[Text] = []


class Contract(Strict):
    version: Literal[2]
    product: Name
    adapter: Literal["sqlserver", "azuresql"]
    database: Name
    batch: Name
    orchestrator: Literal["DataPipeline"]
    cutoff: Text
    policy: Text
    nodes: list[Step] = Field(min_length=1)


class Check(Strict):
    count: int = Field(ge=0)
    rows: list[dict[Name, str | int | bool | None]] | None = Field(default=None, max_length=1000)
    totals: dict[Name, str] = {}


class Oracle(Strict):
    approval: Text
    checks: dict[Name, Check]


def issues(n, nodes, refs, expected):
    if n.unresolved:
        yield from n.unresolved
    if n.controls not in refs or refs[n.controls].role != "expected":
        yield "Missing independent acceptance reference"
    if (n.rules not in refs or refs[n.rules].role not in ("mapping", "glossary")
            or refs[n.rules].format not in ("reviewed", "rules-v1")):
        yield "Missing reference for grain, join, filter and window rules"
    c = expected.get(n.id)
    if not c:
        yield "Missing approved outcome"
    elif c.rows is None and (not c.totals or not set(c.totals) <= n.columns.keys()):
        yield "Require full expected rows or control totals with valid fields"
    else:
        if c.rows is not None and (len(c.rows) != c.count or any(row.keys() != n.columns.keys() for row in c.rows)):
            yield "Expected row shape/count mismatch"
        elif c.rows is not None:
            grain = set()
            for row in c.rows:
                try:
                    typed_row(row, {k: m.dtype for k, m in n.columns.items()})
                except ValueError:
                    yield "Invalid field type or precision in expected rows"
                    break
                if any(row[k] is None and (not m.nullable or k in n.keys) for k, m in n.columns.items()):
                    yield "Null required field in expected rows"
                    break
                if set(n.keys) <= row.keys():
                    key = typed_row(row, {k: n.columns[k].dtype for k in n.keys})
                    if key in grain:
                        yield "Duplicate grain in expected rows"
                        break
                    grain.add(key)
        for key, value in c.totals.items():
            if key not in n.columns or not n.columns[key].dtype.startswith(("int", "bigint", "decimal")):
                yield f"{key}: require a numeric control column"
            try:
                if not Decimal(value).is_finite():
                    yield f"{key}: non-finite control total"
            except InvalidOperation:
                yield f"{key}: invalid control total"
    if not set(n.keys) <= n.columns.keys() or len(set(n.keys)) != len(n.keys):
        yield "Invalid grain keys"
    if any(m.op == "sum" for m in n.columns.values()):
        if set(n.keys) != {k for k, m in n.columns.items() if m.op != "sum"}:
            yield "Aggregate grain must equal the GROUP BY fields"
    if len(n.parents) != len(set(n.parents)) or len(n.parents) > 2:
        yield "Use unique parents; split larger joins into explicit steps"
    parents = [nodes[p] for p in n.parents if p in nodes]
    if len(parents) != len(n.parents):
        yield "Unknown upstream step"
        return
    if n.engine == "copy":
        if not n.table or parents or n.layer != "bronze" or n.distinct_rows or n.join_keys:
            yield "Copy requires a Bronze source table and no transform parents"
    elif n.table or n.window or n.catalog or not parents or n.layer == "bronze":
        yield "A transform requires prior stages; source ranges belong on Copy"
    if n.layer == "silver" and any(p.layer == "gold" for p in parents):
        yield "Gold cannot feed Silver"
    if n.layer == "gold" and any(p.layer == "bronze" for p in parents):
        yield "Conform Bronze inputs in Silver first"
    if n.engine == "dataflow" and (len(parents) != 1 or n.distinct_rows):
        yield "Gen2 template supports single-input mappings; use a notebook for this operation"
    if bool(n.join_keys) != (len(parents) == 2) or any(not set(n.join_keys) <= p.columns.keys() for p in parents):
        yield "Two inputs require explicit common many-to-one join keys"
    if n.join_keys and len(parents) == 2 and any(
        parents[0].columns[k].dtype != parents[1].columns[k].dtype
        for k in n.join_keys if all(k in p.columns for p in parents)
    ):
        yield "Join key types differ"
    if n.filter and parents and n.filter.column not in parents[0].columns:
        yield "Filter field absent from first input"
    elif n.filter and parents and parents[0].columns[n.filter.column].dtype != "string":
        yield "Equality filter requires a text input; use a reviewed numeric/date template"
    if {"mb_batch", "mb_source", "mb_ingested_at"} & {s.casefold() for s in n.columns}:
        yield "mb_batch, mb_source and mb_ingested_at are reserved"
    if len({s.casefold() for s in n.columns}) != len(n.columns):
        yield "Ambiguous case-insensitive columns"
    for name, m in n.columns.items():
        if m.ref not in refs or refs[m.ref].role != "mapping":
            yield f"{name}: missing mapping location"
        elif refs[m.ref].format not in ("mapping-v1", "reviewed"):
            yield f"{name}: require a mapping-v1 or reviewed field mapping"
        if m.dtype.startswith("decimal"):
            precision, scale = map(int, m.dtype[8:-1].split(","))
            if scale > precision or precision > 38:
                yield f"{name}: invalid decimal"
        if (m.op == "flag") != (m.equals is not None) or (m.op == "flag" and m.dtype != "boolean"):
            yield f"{name}: flag requires an equality value and boolean output"
        if m.op == "upper_trim" and m.dtype != "string":
            yield f"{name}: normalization requires a string"
        if m.side == "b" and len(parents) != 2:
            yield f"{name}: second input missing"
        if parents:
            col = parents[0 if m.side == "a" else -1].columns.get(m.source)
            if not col:
                yield f"{name}: unmapped input {m.source}"
            elif m.op == "identity" and m.dtype != col.dtype:
                yield f"{name}: type change requires an explicit cast"
            elif m.op in ("upper_trim", "flag") and col.dtype != "string":
                yield f"{name}: operation requires a text input"
            elif m.op == "sum" and not (col.dtype.startswith(("decimal", "int", "bigint"))
                                         and m.dtype.startswith(("decimal", "int", "bigint"))):
                yield f"{name}: sum requires numeric input and output"
        if n.engine == "copy" and m.op != "identity":
            yield f"{name}: only source projection/filter supported in Copy"
        if n.engine == "dataflow" and m.op not in ("identity", "upper_trim"):
            yield f"{name}: use notebook for {m.op}"
        if n.engine == "dataflow" and m.dtype.startswith("decimal"):
            yield f"{name}: use Spark for exact decimal preservation"


def check_sources(root, sources, nodes):
    books, tables, controls, rules = {}, {}, {}, {}
    edges = sorted([p, n.id, "Succeeded"] for n in nodes.values() for p in n.parents)
    for key, ref in sources.refs.items():
        if ref.format == "reviewed" and not ref.review:
            raise ValueError(f"NEEDS_DECISION: missing manual review reference for {key}")
        if ref.format == "ddl-v1":
            if ref.role != "catalog":
                raise ValueError(f"Invalid DDL authority {key}")
            tables[key] = catalog(scoped(root, ref.path))
        if ref.format == "controls-v1":
            if ref.role != "expected" or ref.locator != "checks":
                raise ValueError(f"Invalid independent control reference {key}")
            controls[key] = Oracle.model_validate(load(scoped(root, ref.path)))
        if ref.format == "rules-v1":
            doc = load(scoped(root, ref.path))
            if ref.role != "mapping" or not isinstance(doc, dict) or ref.locator not in doc:
                raise ValueError(f"Invalid transformation rules reference {key}")
            rules[key] = Rules.model_validate(doc[ref.locator])
        if ref.format == "edges-v1":
            doc = load(scoped(root, ref.path))
            if (ref.role != "dag" or ref.locator != "edges" or not isinstance(doc, dict)
                    or not isinstance(doc.get("edges"), list)
                    or any(not isinstance(e, list) or not all(isinstance(v, str) for v in e) for e in doc["edges"])
                    or sorted(doc["edges"]) != edges):
                raise ValueError(f"NEEDS_DECISION: contract and approved DAG differ: {key}")
        if ref.format == "mapping-v1":
            if ref.role != "mapping" or not ref.path.lower().endswith(".xlsx"):
                raise ValueError(f"Expected mapping workbook for {key}")
            if ref.path not in books:
                books[ref.path] = inspect(root, ref.path)
    return books, tables, controls, rules


def recommended_engine(n):
    if n.layer == "bronze":
        return "copy"
    if (len(n.parents) != 1 or n.distinct_rows or any(
            m.op not in ("identity", "upper_trim") or m.dtype.startswith("decimal") for m in n.columns.values())):
        return "notebook"
    return "dataflow"


def mapping_issues(n, sources, books):
    for name, field in n.columns.items():
        ref = sources.refs.get(field.ref)
        if not ref or ref.format != "mapping-v1":
            continue
        match = re.fullmatch(r"([^!]+)!([A-Z]+)([1-9]\d*):([A-Z]+)\3", ref.locator)
        if not match:
            yield f"{name}: invalid mapping locator {ref.locator}"
            continue
        from openpyxl.utils import column_index_from_string, get_column_letter
        sheet, left, number, right = match.groups()
        rows = books[ref.path].get(sheet, [])
        row = rows[int(number)-1] if int(number) <= len(rows) else []
        header = rows[ref.header_row-1] if ref.header_row <= len(rows) else []
        labels = {c["cell"]: c["value"].strip().casefold() for c in header if not c["review_formula"]}
        names = [ref.headers.get(k, k).strip().casefold() for k in ("input", "output", "type", "rule", "stage")]
        cols = [get_column_letter(i) for i in range(column_index_from_string(left), column_index_from_string(right)+1)]
        header_values = [labels.get(col + str(ref.header_row)) for col in cols]
        if int(number) <= ref.header_row or len(set(names)) != 5 or any(header_values.count(k) != 1 for k in names):
            yield f"{name}: missing or ambiguous mapping headers at {ref.locator}"
            continue
        expected = [field.source, name, field.dtype, field.op, n.id]
        cells = {c["cell"]: c["value"] for c in row if not c["review_formula"]}
        if [cells.get(cols[header_values.index(k)] + number) for k in names] != expected:
            yield f"{name}: mapping mismatch or missing literal at {ref.path}#{ref.locator}"


def design(root):
    spec = lambda name: load(scoped(root, f"medallion/{name}.yaml"))
    contract = Contract.model_validate(spec("contract"))
    sources = Sources.model_validate(spec("sources"))
    oracle = Oracle.model_validate(spec("expected/controls"))
    inv = inventory(root)
    current = dict(inv["fingerprints"])
    for ref in sources.refs.values():
        if ref.path in inv["files"]:
            current[ref.path] = inv["files"][ref.path]["sha256"]
    changed = sorted(p for p in current.keys() | sources.fingerprints.keys()
                     if current.get(p) != sources.fingerprints.get(p))
    if changed or inv["inventory"] != sources.inventory:
        raise ValueError(f"NEEDS_DECISION: source candidates changed. Reconfirm authority: {changed}")
    for key, ref in sources.refs.items():
        if ref.path not in inv["files"]:
            raise ValueError(f"Unknown or excluded source {key}: {ref.path}")
    missing = {"catalog", "glossary", "dag"} - {r.role for r in sources.refs.values()}
    if missing:
        raise ValueError(f"NEEDS_DECISION: missing project sources: {sorted(missing)}")
    if not any(r.role == "dag" and r.format == "edges-v1" for r in sources.refs.values()):
        raise ValueError("NEEDS_DECISION: confirm a machine-readable edge list before compiling a diagram")
    nodes = {n.id: n for n in contract.nodes}
    names = [v.casefold() for n in nodes.values() for v in (n.id, "check_" + n.id)]
    tables = [v.casefold() for n in nodes.values() for v in (n.target, n.target + "_candidate")]
    if (len(nodes) != len(contract.nodes) or len(set(names)) != len(names)
            or len(set(tables)) != len(tables) or contract.product.casefold() in names):
        raise ValueError("Duplicate node, generated name or table producer")
    if oracle.checks.keys() - nodes.keys():
        raise ValueError("Unknown step in acceptance controls")
    graph = TopologicalSorter({k: n.parents for k, n in nodes.items()})
    ordered = [nodes[k] for k in graph.static_order() if k in nodes]
    books, tables, controls, rules = check_sources(root, sources, nodes)
    blocked = {}
    for n in ordered:
        problems = list(issues(n, nodes, sources.refs, oracle.checks))
        problems.extend(mapping_issues(n, sources, books))
        if n.rules in rules:
            actual = Rules(keys=n.keys, filter=n.filter, window=n.window, join_keys=n.join_keys,
                           distinct_rows=n.distinct_rows,
                           flags={k: m.equals for k, m in n.columns.items() if m.op == "flag" and m.equals})
            if sources.refs[n.rules].locator != n.id or actual != rules[n.rules]:
                problems.append("Contract differs from approved transformation rules")
        if n.engine == "copy":
            problems.extend(ADAPTERS[contract.adapter].issues(n, tables.get(n.catalog, {})))
        independent = controls.get(n.controls)
        if (not independent or independent.approval != oracle.approval or n.id not in independent.checks
                or n.id not in oracle.checks
                or digest(independent.checks[n.id].model_dump()) != digest(oracle.checks[n.id].model_dump())):
            problems.append("Control does not match the independently approved source")
        problems.extend(f"Blocked by {p}" for p in n.parents if p in blocked)
        if problems:
            blocked[n.id] = problems
    if {n.layer for n in ordered} != {"bronze", "silver", "gold"}:
        blocked["project"] = ["Require Bronze, Silver and Gold"]
    sha = digest([x.model_dump() for x in (contract, sources, oracle)])
    # Keep logical names in the contract, but never publish into a shared serving table.
    snapshots = {}
    for n in ordered:
        fingerprint = digest([contract.product, contract.adapter, contract.database, contract.batch,
                              contract.cutoff, n.model_dump(), [snapshots.get(p) for p in n.parents],
                              oracle.checks[n.id].model_dump() if n.id in oracle.checks else None])
        snapshots[n.id] = f"mb_{n.target}_{fingerprint[:16]}"
    return contract, sources, oracle, ordered, {"design": sha, "blocked": blocked, "snapshots": snapshots,
        "orchestrator": contract.orchestrator, "source_decision": sources.decision,
        "steps": [{"id": n.id, "after_checks": n.parents, "engine": n.engine, "alternative": n.alternative,
                   "recommended_engine": recommended_engine(n),
                   "evidence": {ref: {"path": sources.refs[ref].path, "locator": sources.refs[ref].locator,
                                      "sha256": sources.fingerprints[sources.refs[ref].path]}
                                for ref in sorted({n.rules, n.controls, n.catalog, *(m.ref for m in n.columns.values())}
                                                  & sources.refs.keys())},
                   "rules": n.rules, "catalog": n.catalog, "domain": sources.domain,
                   "target": n.target, "reason": n.reason, "layer": n.layer,
                   "controls": n.controls, "keys": n.keys,
                   "placement": "source ETL" if (n.filter or n.window) and n.engine == "copy" else
                                "landing" if n.engine == "copy" else "lakehouse ELT",
                   "status": "BLOCKED" if n.id in blocked else "NOT_RUN"} for n in ordered]}
