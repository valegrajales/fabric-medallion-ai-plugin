import csv
import hashlib
import json
import os
import re
import stat
import subprocess
import unicodedata
from pathlib import Path

import yaml


class UniqueLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError(f"Duplicate mapping key near line {node.start_mark.line + 1}")
        return result


def load(path):
    return yaml.load(path.read_text(encoding="utf-8-sig"), Loader=UniqueLoader)


def dump(value):
    return json.dumps(value, indent=2, ensure_ascii=False, allow_nan=False) + "\n"


def digest(value):
    data = value if isinstance(value, bytes) else dump(value).encode()
    return hashlib.sha256(data).hexdigest()


SKIP = {".git", ".venv", "__pycache__", "node_modules", "dist", "build", ".medallion-runs"}
SUFFIXES = {".md", ".txt", ".csv", ".json", ".yaml", ".yml", ".xlsx", ".pdf",
            ".docx", ".sql", ".mmd", ".mermaid", ".graphml", ".drawio", ".svg", ".png",
            ".jpg", ".jpeg", ".vsdx", ".py", ".ipynb", ".pq", ".bim", ".xlsm"}
ROLES = {
    "catalog": r"catalog|diccionario|dictionary|esquema|schema|ddl",
    "glossary": r"glossar|glosario|business.term|definicion",
    "dag": r"dag|pipeline|flujo|dependenc|orquesta|workflow|graph",
    "mapping": r"mapping|mapeo|transform|regla|rules?|source.to.target|s2t",
    "expected": r"expected|esperado|aceptacion|acceptance|reconcil|control.total",
}


def linked(path):
    return path.is_symlink() or (os.name == "nt" and path.exists() and
                                 path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def scoped(root, relative):
    path = root / relative
    if Path(relative).is_absolute() or ".." in Path(relative).parts or not path.resolve().is_relative_to(root):
        raise ValueError(f"Path outside project: {relative}")
    for part in path.relative_to(root).parts:
        root = root / part
        if part.lower() in SKIP or linked(root):
            raise ValueError(f"Excluded path: {relative}")
    return path


def candidates(root):
    if any((folder / ".git").exists() for folder in (root, *root.parents)):
        raw = subprocess.check_output(["git", "-C", str(root), "ls-files", "-z",
                                       "--cached", "--others", "--exclude-standard"])
        yield from (Path(os.fsdecode(s)) for s in raw.split(b"\0") if s)
    else:
        for folder, sub, names in os.walk(root, followlinks=False):
            sub[:] = [d for d in sub if d.lower() not in SKIP and not d.startswith(".")
                      and not linked(Path(folder) / d) and (Path(folder) / d).resolve().is_relative_to(root)]
            for name in names:
                yield (Path(folder) / name).relative_to(root)


def inventory(root):
    result = {}
    for rel in sorted(set(candidates(root)), key=Path.as_posix):
        if (rel.suffix.lower() not in SUFFIXES or rel.parts[0].lower() == "medallion"
                or rel.as_posix().lower().startswith("fabric/generated/")
                or any(s.startswith((".", "~$")) or s.lower() in SKIP for s in rel.parts)):
            continue
        if any(linked(root / p) for p in (*reversed(rel.parents), rel) if p != Path(".")):
            continue
        path = scoped(root, rel)
        if not path.is_file():
            continue
        with path.open("rb") as stream:
            sha = hashlib.file_digest(stream, "sha256").hexdigest()
        text = rel.as_posix()
        if rel.suffix.lower() in {".md", ".txt", ".csv", ".sql", ".yaml", ".yml", ".json"}:
            with path.open("rb") as stream:
                text += " " + stream.read(8192).decode("utf-8", "replace")
        text = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
        result[rel.as_posix()] = {"sha256": sha, "roles": [k for k, v in ROLES.items() if re.search(v, text)]}
    fingerprints = {p: f["sha256"] for p, f in result.items() if f["roles"]}
    return {"inventory": digest(fingerprints), "fingerprints": fingerprints, "files": result,
            "candidates": {k: [p for p, f in result.items() if k in f["roles"]] for k in ROLES}}


def inspect(root, filename):
    if filename not in inventory(root)["files"]:
        raise ValueError("Choose a path returned by scan, respecting repository exclusions.")
    path = scoped(root, filename)
    ext = path.suffix.lower()
    if ext == ".xlsx":
        import openpyxl
        from contextlib import closing
        with closing(openpyxl.load_workbook(path, read_only=True, keep_links=False)) as wb, \
                closing(openpyxl.load_workbook(path, read_only=True, data_only=True, keep_links=False)) as cached:
            result = {}
            for sheet in wb:
                rows = result[sheet.title] = []
                for row, values in zip(sheet.rows, cached[sheet.title].rows, strict=True):
                    cells = []
                    for cell, value in zip(row, values, strict=True):
                        if cell.value is None:
                            continue
                        entry = {"cell": cell.coordinate, "value": str(cell.value), "review_formula": cell.data_type == "f"}
                        if entry["review_formula"]:
                            entry["cached_unverified"] = None if value.value is None else str(value.value)
                        cells.append(entry)
                    rows.append(cells)
            return result
    if ext == ".csv":
        with path.open(encoding="utf-8-sig", newline="") as stream:
            return list(csv.reader(stream))
    if ext == ".docx":
        from docx import Document
        doc = Document(path)
        return {"paragraphs": [p.text for p in doc.paragraphs],
                "tables": [[[c.text for c in row.cells] for row in t.rows] for t in doc.tables]}
    if ext == ".pdf":
        from pypdf import PdfReader
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise ValueError("Protected PDF: request an approved, accessible source.")
        return {str(i): p.extract_text() or "NEEDS_REVIEW: no text" for i, p in enumerate(reader.pages, 1)}
    if ext == ".graphml":
        from defusedxml import ElementTree
        graph = ElementTree.parse(path)
        return {k: [dict(n.attrib, labels=list(n.itertext())) for n in graph.findall(".//{*}" + k)]
                for k in ("node", "edge")}
    if ext in {".json", ".yaml", ".yml", ".sql", ".md", ".txt", ".mermaid", ".mmd", ".pq", ".py", ".ipynb"}:
        return dict(enumerate(path.read_text(encoding="utf-8-sig").splitlines(), 1))
    raise ValueError("Needs a reviewed text/graph export. No macros, diagrams or scripts were executed.")
