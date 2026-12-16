"""Create the independent evaluation inputs in a new private folder."""
import shutil
import sys
from pathlib import Path

import openpyxl

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "examples"))
from pilot import make


def create(root):
    root.mkdir(parents=True, exist_ok=False)
    make(root / "pilot")
    shutil.copytree(Path(__file__).resolve().parents[1] / "examples" / "worked", root / "preview")
    docs = root / "ambiguous" / "docs"
    shutil.copytree(root / "pilot" / "docs", docs)
    book = openpyxl.load_workbook(docs / "mappings.xlsx")
    del book["S_channel"]
    book.save(docs / "mappings.xlsx")
    book.close()
    (docs / "acceptance.yaml").unlink()
    (docs / "acceptance.md").write_text("No controls have been approved.\n", encoding="utf-8")


if __name__ == "__main__":
    create(Path(sys.argv[1]).resolve())
