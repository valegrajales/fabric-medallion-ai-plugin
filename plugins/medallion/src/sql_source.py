"""Parse approved DDL, never execute it. Both connectors share the T-SQL subset."""
from dataclasses import dataclass
from datetime import date, datetime

import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError


def catalog(path):
    tables = {}
    try:
        statements = sqlglot.parse(path.read_text(encoding="utf-8-sig"), read="tsql")
    except SqlglotError as exc:
        raise ValueError("Catalog requires a reviewed CREATE TABLE export") from exc
    for stmt in statements:
        if not stmt:
            continue
        if not isinstance(stmt, exp.Create) or stmt.kind != "TABLE" or not isinstance(stmt.this, exp.Schema):
            raise ValueError("Provide a catalog containing only CREATE TABLE definitions")
        table = stmt.this.this
        key = f"{table.db}.{table.name}"
        if not table.db or table.catalog or key in tables:
            raise ValueError(f"Ambiguous catalog table: {key}")
        fields = tables[key] = {}
        for col in stmt.this.expressions:
            if isinstance(col, exp.ColumnDef):
                if not col.kind or col.name in fields:
                    raise ValueError(f"Missing type or duplicate column in {key}")
                fields[col.name] = col.kind.sql(dialect="tsql").lower().replace(" ", "")
    return tables


def lake_type(raw):
    base = raw.split("(")[0]
    if base in ("numeric", "decimal"):
        return raw.replace("numeric", "decimal")
    if base in ("nvarchar", "nchar", "varchar", "char"):
        return "string"
    if base == "datetime2" and raw not in {f"datetime2({n})" for n in range(7)}:
        return None
    return {"integer": "int", "int": "int", "tinyint": "int", "smallint": "int", "bigint": "bigint",
            "bit": "boolean", "date": "date", "datetime": "timestamp", "datetime2": "timestamp"}.get(base)


def bound(value, kind):
    if kind in ("int", "bigint") and type(value) is int:
        return value
    if isinstance(value, str):
        if kind == "date" and len(value) == 10:
            return date.fromisoformat(value)
        if kind == "timestamp" and 19 <= len(value) <= 26 and value[10] == "T":
            parsed = datetime.fromisoformat(value)
            if parsed.tzinfo is None and parsed.isoformat(timespec="microseconds").startswith(value):
                return parsed
    raise ValueError("Expected a typed integer or ISO date/time bound")


@dataclass(frozen=True)
class Adapter:
    source: str
    dataset: str

    def issues(self, step, tables):
        fields = tables.get(step.table)
        if not fields:
            yield f"Copy table absent from approved DDL: {step.table}"
            return
        for out, mapping in step.columns.items():
            if lake_type(fields.get(mapping.source, "")) != mapping.dtype:
                yield f"{out}: missing source field or incompatible DDL type for {mapping.source}"
        if step.filter and lake_type(fields.get(step.filter.column, "")) != "string":
            yield f"Unknown or non-text Copy filter column: {step.filter.column}"
        if step.window:
            w = step.window
            kind = lake_type(fields.get(w.column, ""))
            try:
                if bound(w.after, kind) >= bound(w.through, kind):
                    yield "Range must be (after, through]"
            except ValueError:
                yield f"Unknown window column or incompatible bounds: {w.column}"

    def query(self, step):
        schema, table = step.table.split(".")
        projection = []
        for out, mapping in step.columns.items():
            field = f"[{mapping.source}]"
            # Widen small integers; leave raw text and exact numerics untouched.
            if mapping.dtype == "int":
                field = f"CAST({field} AS int)"
            projection.append(f"{field} AS [{out}]")
        predicates = []
        if step.filter:
            predicates.append(f"[{step.filter.column}] = N'{step.filter.equals}'")
        if step.window:
            w = step.window
            predicates.append(f"[{w.column}] > {w.after!r} AND [{w.column}] <= {w.through!r}")
        suffix = f" FROM [{schema}].[{table}]"
        if predicates:
            suffix += " WHERE " + " AND ".join(predicates)
        return projection, suffix


ADAPTERS = {"sqlserver": Adapter("SqlServerSource", "SqlServerTable"),
            "azuresql": Adapter("AzureSqlSource", "AzureSqlTable")}
