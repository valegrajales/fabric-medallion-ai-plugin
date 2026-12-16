---
name: generate-fabric-items
description: "Compile approved Fabric integration contracts to native pipeline, Gen2 and notebook definitions and inspect transformation gates."
---

For every compiler command, follow the [launcher instructions](../../GUIDE.md#running-the-compiler): resolve `../../run.py` from this installed skill directory, use trusted host Python 3.11 `-I -S` and absolute launcher and project paths. Stop on setup failure; never run project code.

Use `build PROJECT --design DIGEST --decision REVIEW_REFERENCE` only after explicit user confirmation. Supply the actual reference, not a guessed approval or the digest itself. `GENERATED_NOT_RUN` (exit 3) means a local preview only. Review the path list, diff and lineage. Do not edit generated files directly or force past drift. Compare every edge to the approved graph, including checks between stages. Preserve existing Fabric identities; require a reviewed migration for collisions. Never import unbound files as live definitions. Microsoft `dataflows-cli` and `spark-cli` guidance may assist with format and runtime checks, not grant deployment permission.

If a pattern is unsupported, propose a small, tested addition to the trusted renderer and a separate acceptance case. Do not execute workbook text or dynamically load plugins from consumer files. A render or offline fixture success is not live validation. Provide the proposed preview and nonsecret bindings to the Dev skill only on request; promotion belongs to CI/CD.
