"""Create a self-contained synthetic consumer project. Never connects to SQL or Fabric."""
import argparse
import sys
from pathlib import Path

import openpyxl
import yaml

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "plugins" / "medallion"))
from src.evidence import inventory


def make(root, adapter="sqlserver"):
    root.mkdir(parents=True, exist_ok=False)
    docs = root / "docs"
    docs.mkdir()
    config = root / "medallion"
    (config / "expected").mkdir(parents=True)

    def write(path, data):
        path.write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True), encoding="utf-8")

    for v, amount in [(2, "decimal(19,2)"), (3, "decimal(19,4)")]:
        (docs / f"catalog-v{v}.sql").write_text(
            f"CREATE TABLE dbo.OrderLines(LineId int, ChannelCode varchar(10), NetAmount {amount}, "
            "Currency varchar(3), Status varchar(10), BusinessDate date);\n"
            "CREATE TABLE dbo.Channel(ChannelCode varchar(10), Name varchar(50));\n", encoding="utf-8")
    (docs / "glossary.md").write_text(
        "# Revenue v3\nOne row per LineId. BusinessDate is the source local date. Amounts retain four decimals.\n"
        "One Channel row per normalized code. Trim ASCII spaces, uppercase ASCII codes. Reject duplicate codes.\n"
        "Gold: only PAID lines. Require exactly one channel match. Sum by date, code and currency. No FX. Reject nulls.\n",
        encoding="utf-8")
    (docs / "acceptance.md").write_text(
        "Synthetic owner decision DEMO-01. Expect 4 lines, one channel W, USD 28.0000 and EUR 7.5000. "
        "A failed check prevents dependent publication. Frozen snapshot s001; replay replaces only candidates. "
        "Published snapshots are immutable and can only be reused on an exact match.\n",
        encoding="utf-8")
    (docs / "fixture.sql").write_text(
        "INSERT INTO dbo.Channel VALUES (' w ','Web');\n"
        "INSERT INTO dbo.OrderLines VALUES (100,' w ',19.9000,'USD','PAID','2026-01-05'),"
        "(101,'W',5.0000,'USD','CANCELLED','2026-01-05'),"
        "(102,'W',8.1000,'USD','PAID','2026-01-05'),"
        "(103,'W',7.5000,'EUR','PAID','2026-01-05');\n", encoding="utf-8")

    refs = {
        "schema": {"role": "catalog", "path": "docs/catalog-v3.sql", "locator": "lines 1-2", "format": "ddl-v1"},
        "terms": {"role": "glossary", "path": "docs/glossary.md", "locator": "Revenue v3, lines 2-4", "review": "DEMO-01"},
        "graph": {"role": "dag", "path": "docs/dag.yaml", "locator": "edges", "format": "edges-v1"},
        "oracle": {"role": "expected", "path": "docs/acceptance.yaml", "locator": "checks", "format": "controls-v1"},
        "policy": {"role": "expected", "path": "docs/acceptance.md", "locator": "DEMO-01", "review": "DEMO-01"},
    }
    book = openpyxl.Workbook()
    book.remove(book.active)
    nodes = []

    def step(key, layer, engine, target, grain, fields, why, **kw):
        sheet = book.create_sheet(key)
        sheet.append(["input", "output", "type", "rule", "stage"])
        cols = {}
        for out, (src, dtype, op) in fields.items():
            sheet.append([src, out, dtype, op, key])
            ref = key + "_" + out
            refs[ref] = {"role": "mapping", "path": "docs/mappings.xlsx", "format": "mapping-v1",
                         "locator": f"{key}!A{sheet.max_row}:E{sheet.max_row}"}
            cols[out] = {"source": src, "dtype": dtype, "op": op, "ref": ref}
        alternative = {"copy": "A separate reviewed export if a connector cannot reach the source",
                       "dataflow": "Spark if lookup volume grows",
                       "notebook": "Gen2 only after proving decimal preservation and join semantics"}[engine]
        refs[key + "_rules"] = {"role": "mapping", "path": "docs/rules.yaml", "locator": key, "format": "rules-v1"}
        nodes.append(dict(id=key, layer=layer, engine=engine, reason=why, target=target, keys=grain,
                          rules=key + "_rules", catalog="schema" if engine == "copy" else None, alternative=alternative,
                          columns=cols, controls="oracle", **kw))

    line = {k: (k, dtype, "identity") for k, dtype in [
        ("LineId", "int"), ("ChannelCode", "string"), ("NetAmount", "decimal(19,4)"),
        ("Currency", "string"), ("Status", "string"), ("BusinessDate", "date")]}
    channel = {k: (k, "string", "identity") for k in ["ChannelCode", "Name"]}
    norm = {"ChannelCode": ("ChannelCode", "string", "upper_trim")}
    step("B_lines", "bronze", "copy", "bronze_lines", ["LineId"], line, "Retain raw lines", table="dbo.OrderLines")
    step("B_channel", "bronze", "copy", "bronze_channel", ["ChannelCode"], channel, "Retain lookup", table="dbo.Channel")
    step("S_lines", "silver", "notebook", "silver_lines", ["LineId"], line | norm,
         "Preserve exact decimals in Spark", parents=["B_lines"])
    step("S_channel", "silver", "dataflow", "silver_channel", ["ChannelCode"], channel | norm,
         "Steward-owned code cleanup in M", parents=["B_channel"])
    group = ["BusinessDate", "Currency", "ChannelCode"]
    step("G_revenue", "gold", "notebook", "gold_revenue", group,
         {k: line[k] for k in group} | {"Total": ("NetAmount", "decimal(38,4)", "sum")},
         "Validate many-to-one coverage and aggregate paid lines", parents=["S_lines", "S_channel"],
         join_keys=["ChannelCode"], filter={"column": "Status", "equals": "PAID"})
    book.save(docs / "mappings.xlsx")
    write(docs / "rules.yaml", {
        "B_lines": {"keys": ["LineId"]}, "B_channel": {"keys": ["ChannelCode"]},
        "S_lines": {"keys": ["LineId"]}, "S_channel": {"keys": ["ChannelCode"]},
        "G_revenue": {"keys": ["BusinessDate", "Currency", "ChannelCode"], "join_keys": ["ChannelCode"],
                      "filter": {"column": "Status", "equals": "PAID"}}})
    write(docs / "dag.yaml", {"edges": [[p, n["id"], "Succeeded"] for n in nodes for p in n.get("parents", [])]})
    write(config / "contract.yaml", dict(version=2, product="DailyRevenue", adapter=adapter, database="MedallionDemo",
          batch="s001", orchestrator="DataPipeline", cutoff="Frozen synthetic snapshot s001",
          policy="ELT, success dependencies, single writer, replace candidates only, immutable snapshots, no schedule", nodes=nodes))
    def lines(normalized):
        return [dict(LineId=i, ChannelCode="W" if normalized or i != 100 else " w ", NetAmount=amount,
                     Currency=currency, Status=status, BusinessDate="2026-01-05")
                for i, amount, currency, status in [(100, "19.9000", "USD", "PAID"),
                    (101, "5.0000", "USD", "CANCELLED"), (102, "8.1000", "USD", "PAID"),
                    (103, "7.5000", "EUR", "PAID")]]

    approved = {"approval": "DEMO-01 synthetic only",
          "checks": {"B_lines": {"count": 4, "rows": lines(False), "totals": {"NetAmount": "40.5000"}},
                     "B_channel": {"count": 1, "rows": [{"ChannelCode": " w ", "Name": "Web"}]},
                     "S_lines": {"count": 4, "rows": lines(True), "totals": {"NetAmount": "40.5000"}},
                     "S_channel": {"count": 1, "rows": [{"ChannelCode": "W", "Name": "Web"}]},
                     "G_revenue": {"count": 2, "rows": [
                         {"BusinessDate": "2026-01-05", "Currency": "USD", "ChannelCode": "W", "Total": "28.0000"},
                         {"BusinessDate": "2026-01-05", "Currency": "EUR", "ChannelCode": "W", "Total": "7.5000"}]}}}
    write(docs / "acceptance.yaml", approved)
    write(config / "expected" / "controls.yaml", approved)
    inv = inventory(root)
    write(config / "sources.yaml", {"inventory": inv["inventory"], "fingerprints": inv["fingerprints"],
          "refs": refs, "domain": "Revenue",
          "decision": "Synthetic worked example only: DEMO-01 selects v3 over v2 and all five mapping sheets."})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    parser.add_argument("--adapter", choices=["sqlserver", "azuresql"], default="sqlserver")
    args = parser.parse_args()
    make(args.destination.resolve(), args.adapter)
