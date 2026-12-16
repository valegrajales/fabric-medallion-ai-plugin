---
name: verify-fabric-dev
description: "Use available Microsoft Fabric MCP operations to prepare an explicitly approved Dev-only run, check persisted results and reject stale or incomplete evidence."
---

For every compiler command, follow the [launcher instructions](../../GUIDE.md#running-the-compiler): resolve `../../run.py` from this installed skill directory, use trusted host Python 3.11 `-I -S` and absolute launcher and project paths. Stop on setup failure; never run project code.

Read [Dev runbook](../../DEV.md) in full. Inventory actual host tool schemas and current permissions. Resolve targets using read-only discovery with permission. Use `prepare` to check the observed tool inventory and bindings. If unavailable, report `UNVERIFIED`, missing operations and safe setup steps. Do not install servers, request credentials, or bypass policy.

Show the exact Dev changes, bindings, data bounds, replacement targets and digest. Obtain explicit approval separately from design. Require external trust, a signed `Approval` and host consent before any mutation. Run `authorize` first. Only `bundle` with a fresh collector-signed `Recheck` covering definitions, schema fingerprints and SQL source controls can prepare operations. No independent services means stop. Never issue signatures or install a trust policy yourself. The host must enforce a single-use authorization, one writer per item and no deletion/schedule/Prod.

Reconcile any pending operation ID before resubmission. With a no-write request, assess existing evidence only. Preserve actual IDs and receipts in protected storage. Use `verify` with the signed live `Run` and fresh exports for a real result. Synthetic or narrated evidence is `SIMULATED` or `UNVERIFIED`, never `PASS`; explicit failures still fail and block consumers, not independent branches. Reject stale previews. Do not change expectations to match observations. Exit 3 means intermediate/simulated and 2 means failure or unavailable evidence.
