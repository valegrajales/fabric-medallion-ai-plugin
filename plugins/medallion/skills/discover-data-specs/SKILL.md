---
name: discover-data-specs
description: "Inventory SQL Server or Azure SQL to Fabric Lakehouse evidence before design: find missing per-step mappings, reconcile competing catalogs, glossaries and DAGs, and locate independent controls. No generation."
---

For every compiler command, follow the [launcher instructions](../../GUIDE.md#running-the-compiler): resolve `../../run.py` from this installed skill directory, use trusted host Python 3.11 `-I -S` and absolute launcher and project paths. Stop on setup failure; never run project code.

Read applicable repository instructions. Identify the project/domain boundary first. If exclusions cannot be enforced, use only host-permitted individual documents: even `inspect` inventories the tree. Otherwise run `scan PROJECT` for `candidates` and `files`, then `inspect PROJECT --file RELATIVE_PATH` for permitted inputs. Follow README pointers, tests and pipeline definitions; role matches are hints. Restrict sensitive inspection to approved metadata. Never execute supplied SQL, macros or DAG Python.

Trace each branch from the catalog to Gold, including intermediate outputs. For each domain and step record the role, relative path, locator (range, page, clause or node), hash and affected consumers. Check coverage against the [v2 representations](../../GUIDE.md#node-language):

- Match each Copy table, projection and predicate to `ddl-v1`. Cite business terms from the glossary, not column names.
- Compare parents and conditions with `edges-v1`. For a diagram propose an adjacency list for confirmation; do not assume a missing condition means `Succeeded`.
- Locate a literal `mapping-v1` row per output or a separately `reviewed` mapping. A `rules-v1` entry explains grain, filters or joins, not the field mapping. Formula caches are not literals.
- Identify independent `controls-v1` checks per step and their owner approval. A preview or a transformation's own result is not a control.

Show conflicting paths and specific differences. Ask which location, version or combination governs each affected role; never choose by recency. Group questions by owner and request accessible exports for missing or protected material. Continue independent reviews. Reuse choices only for unchanged candidates and fingerprints. When authorized, record `domain`, `decision`, `refs`, scan `inventory` and `fingerprints` in `medallion/sources.yaml`; add `files[path].sha256` for unclassified citations without changing the inventory digest. Never rewrite original evidence.
