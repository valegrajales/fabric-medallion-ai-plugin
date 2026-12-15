# Fabric notebook source

# METADATA ********************

# META {
# META   "kernel_info": {
# META     "name": "synapse_pyspark"
# META   },
# META   "dependencies": {
# META     "lakehouse": {
# META       "default_lakehouse": "{{lakehouse}}",
# META       "default_lakehouse_name": "{{lakehouse_name}}",
# META       "default_lakehouse_workspace_id": "{{workspace}}"
# META     }
# META   }
# META }

# PARAMETERS CELL ********************

mb_run = ""

# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

# CELL ********************

step = 'B_lines'
batch = 's001'
target = 'mb_bronze_lines_1d1b5486bf3d7a09'
keys = ['LineId']
origin = 'MedallionDemo.dbo.OrderLines'
types = {'LineId': 'int', 'ChannelCode': 'string', 'NetAmount': 'decimal(19,4)', 'Currency': 'string', 'Status': 'string', 'BusinessDate': 'date'}
required = ['BusinessDate', 'ChannelCode', 'Currency', 'LineId', 'NetAmount', 'Status']
design = '603036ffc0d184edb1bbf31a9fcc2d5ec6e9d76c065f282df18bd024036935fb'
expected = {'count': 4, 'rows': [{'LineId': 100, 'ChannelCode': ' w ', 'NetAmount': '19.9000', 'Currency': 'USD', 'Status': 'PAID', 'BusinessDate': '2026-01-05'}, {'LineId': 101, 'ChannelCode': 'W', 'NetAmount': '5.0000', 'Currency': 'USD', 'Status': 'CANCELLED', 'BusinessDate': '2026-01-05'}, {'LineId': 102, 'ChannelCode': 'W', 'NetAmount': '8.1000', 'Currency': 'USD', 'Status': 'PAID', 'BusinessDate': '2026-01-05'}, {'LineId': 103, 'ChannelCode': 'W', 'NetAmount': '7.5000', 'Currency': 'EUR', 'Status': 'PAID', 'BusinessDate': '2026-01-05'}], 'totals': {'NetAmount': '40.5000'}}
"""Shared by the local checker and the generated Spark gate; standard library only."""
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
import re


def typed_value(value, kind):
    if value is None:
        return None
    if kind == "string" and type(value) is str:
        return value
    if kind == "boolean" and type(value) in (int, bool) and value in (0, 1):
        return bool(value)
    if kind in ("int", "bigint") and type(value) is int:
        limit = 2 ** (31 if kind == "int" else 63)
        if -limit <= value < limit:
            return value
    if kind == "date":
        if type(value) is date:
            return value
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d", value):
            return date.fromisoformat(value)
    if kind == "timestamp":
        if isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d(?:\.\d{1,6})?", value):
            value = datetime.fromisoformat(value)
        if isinstance(value, datetime) and value.tzinfo is None:
            return value
    if kind.startswith("decimal(") and isinstance(value, (str, Decimal)):
        precision, scale = map(int, kind[8:-1].split(","))
        try:
            number = Decimal(value)
        except InvalidOperation as exc:
            raise ValueError("Invalid exact decimal") from exc
        if (number.is_finite() and number.as_tuple().exponent == -scale
                and len(number.as_tuple().digits) <= precision):
            return number
    raise ValueError("Expected a value with type and precision " + kind)


def typed_row(row, types):
    return tuple(typed_value(row[k], kind) for k, kind in types.items())

from collections import Counter
import json
from uuid import UUID
from pyspark.sql import functions as F

def check(df):
    schema = dict(types, mb_batch="string")
    if origin:
        schema.update(mb_source="string", mb_ingested_at="timestamp")
    if len(df.dtypes) != len(schema) or dict(df.dtypes) != schema:
        raise ValueError("Unexpected persisted schema: " + str(df.dtypes))
    count = df.count()
    if count != expected["count"]:
        raise ValueError(f"Count mismatch: {count} vs {expected['count']}")
    bad = F.col("mb_batch").isNull() | (F.col("mb_batch") != batch)
    if origin:
        bad = bad | F.col("mb_source").isNull() | (F.col("mb_source") != origin) | F.col("mb_ingested_at").isNull()
    for key in required:
        bad = bad | F.col(key).isNull()
    if df.where(bad).limit(1).count():
        raise ValueError("Wrong batch or null in a required field")
    if df.select(*keys).distinct().count() != count:
        raise ValueError("Duplicate business key")
    if expected["rows"] is not None:
        wanted = Counter(typed_row(r, types) for r in expected["rows"])
        if Counter(typed_row(r, types) for r in df.toLocalIterator()) != wanted:
            raise ValueError("Approved fixture mismatch")
    for key, total in expected["totals"].items():
        actual = 0 if count == 0 else df.agg(F.sum(key)).first()[0]
        if actual is None or Decimal(str(actual)) != Decimal(total):
            raise ValueError("Control total mismatch: " + key)
    return count

if not UUID(mb_run).int:
    raise ValueError("Require a pipeline run ID")
spark.conf.set("spark.sql.ansi.enabled", "true")
candidate = spark.table(target + "_candidate")
check(candidate)
if not spark.catalog.tableExists(target):
    candidate.write.format("delta").mode("errorifexists").saveAsTable(target)
persisted = spark.table(target)
observed = check(persisted)
# Equal counts plus a multiset difference test also protect unchanged-total replays.
if candidate.select(*types).exceptAll(persisted.select(*types)).limit(1).count():
    raise ValueError("Replay or publication differs from the immutable snapshot")
notebookutils.notebook.exit(json.dumps(dict(step=step, batch=batch, design=design,
    run=mb_run, count=observed, status="PASS", target=target)))


# METADATA ********************

# META {
# META   "language": "python",
# META   "language_group": "synapse_pyspark"
# META }

