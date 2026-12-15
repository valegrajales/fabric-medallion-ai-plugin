"""Execute the rendered check cell with a small Spark test double, not a Fabric runtime."""
import json
import sys
from unittest.mock import MagicMock
from uuid import uuid4

import pytest

from src.contract import Check, design
from src.render import render
from src.values import typed_value


def test_canonical_temporal_and_boolean_values():
    assert typed_value("2026-01-05T10:00:00", "timestamp") == typed_value("2026-01-05 10:00:00", "timestamp")
    assert typed_value(1, "boolean") is True
    assert typed_value(0, "boolean") is False
    assert typed_value(" w ", "string") == " w "


@pytest.mark.parametrize("value,kind", [("1", "int"), (True, "int"), (2, "boolean"),
                                        ("1.2", "decimal(19,4)"), ("123.40", "decimal(4,2)"),
                                        ("2026-01-05T00:00:00+02:00", "timestamp")])
def test_mismatched_types_are_rejected(value, kind):
    with pytest.raises(ValueError):
        typed_value(value, kind)


@pytest.fixture
def gate(project, monkeypatch):
    ctx = design(project)
    table = ctx[-1]["snapshots"]["G_revenue"]
    rows = ctx[2].checks["G_revenue"].rows
    spark, utils = MagicMock(), MagicMock()
    monkeypatch.setitem(sys.modules, "pyspark", MagicMock())
    monkeypatch.setitem(sys.modules, "pyspark.sql", MagicMock())
    candidate, persisted = MagicMock(), MagicMock()
    for frame in (candidate, persisted):
        frame.dtypes = [("Currency", "string"), ("ChannelCode", "string"), ("Total", "decimal(38,4)"),
                        ("BusinessDate", "date"), ("mb_batch", "string")]
        frame.count.return_value = 2
        frame.where.return_value.limit.return_value.count.return_value = 0
        frame.select.return_value.distinct.return_value.count.return_value = 2
        frame.toLocalIterator.return_value = rows
    delta = candidate.select.return_value.exceptAll.return_value.limit.return_value
    delta.count.return_value = 0
    spark.table.side_effect = {table + "_candidate": candidate, table: persisted}.__getitem__
    spark.catalog.tableExists.return_value = True

    def run(expected=None):
        if expected is not None:
            ctx[2].checks["G_revenue"] = expected
        files, _ = render(ctx)
        code = files["check_G_revenue.Notebook/notebook-content.py"].split("# CELL ********************\n", 1)[1]
        exec(code, {"spark": spark, "notebookutils": utils, "mb_run": str(uuid4())})
        return json.loads(utils.notebook.exit.call_args.args[0])

    return run, spark, utils, candidate, persisted, delta, rows


def test_empty_gate_checks_zero_total_on_candidate_and_snapshot(gate):
    run, _, utils, candidate, persisted, _, _ = gate
    for frame in (candidate, persisted):
        frame.count.return_value = frame.select.return_value.distinct.return_value.count.return_value = 0
        frame.toLocalIterator.return_value = []
        frame.agg.return_value.first.return_value = (None,)
    assert run(Check(count=0, rows=[], totals={"Total": "0.0000"}))["count"] == 0
    with pytest.raises(ValueError, match="Control total mismatch"):
        run(Check(count=0, rows=[], totals={"Total": "0.0001"}))
    assert utils.notebook.exit.call_count == 1


@pytest.mark.parametrize("actual", [None, 1])
def test_nonempty_gate_does_not_substitute_zero(gate, actual):
    run, _, utils, candidate, _, _, _ = gate
    candidate.agg.return_value.first.return_value = (actual,)
    with pytest.raises(ValueError, match="Control total mismatch"):
        run(Check(count=2, totals={"Total": "0.0000"}))
    utils.notebook.exit.assert_not_called()


def test_replay_checks_existing_snapshot_without_replacing_it(gate):
    run, _, utils, candidate, _, delta, _ = gate
    assert run()["status"] == "PASS"
    candidate.write.format.assert_not_called()
    delta.count.return_value = 1
    with pytest.raises(ValueError, match="immutable snapshot"):
        run()
    candidate.write.format.assert_not_called()
    assert utils.notebook.exit.call_count == 1


def test_bad_candidate_never_publishes(gate):
    run, spark, utils, candidate, _, _, rows = gate
    spark.catalog.tableExists.return_value = False
    candidate.toLocalIterator.return_value = [rows[0] | {"Total": "33.0000"}, rows[1]]
    with pytest.raises(ValueError, match="fixture mismatch"):
        run()
    candidate.write.format.assert_not_called()
    utils.notebook.exit.assert_not_called()


def test_persisted_mismatch_never_emits_pass(gate):
    run, spark, utils, candidate, persisted, _, _ = gate
    spark.catalog.tableExists.return_value = False
    persisted.count.return_value = 1
    with pytest.raises(ValueError, match="Count mismatch"):
        run()
    candidate.write.format.return_value.mode.assert_called_once_with("errorifexists")
    utils.notebook.exit.assert_not_called()
