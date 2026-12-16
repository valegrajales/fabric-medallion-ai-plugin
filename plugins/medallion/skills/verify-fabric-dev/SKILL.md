---
name: verify-fabric-dev
description: "Assess Fabric medallion Dev readiness, reconcile an interrupted run or verify signed Lakehouse readbacks. Distinguish read-only evidence review from a separately authorized Dev run."
---

For every compiler command, follow the [launcher instructions](../../GUIDE.md#running-the-compiler): resolve `../../run.py` from this installed skill directory, use trusted host Python 3.11 `-I -S` and absolute launcher and project paths. Stop on setup failure; never run project code.

Read the [Dev runbook](../../DEV.md) in full. For an evidence-only review, assess existing receipts without new calls or writes. For a timeout or pending operation, preserve its ID and reconcile that same operation or job only with authorized reads. If unavailable, report `UNVERIFIED` and the missing receipt. Never resubmit an uncertain write. A rerun needs new authorization.

Keep the following outcomes separate. Report only the last evidenced state:

1. **Readiness.** With permission check actual host schemas, rights, bindings and isolation. `prepare` checks declarations only. Report `missing` and `needs_exact_source_controls`; `NEEDS_DEV_APPROVAL` is not consent. Show scoped changes, frozen synthetic bounds, `replace_candidates`, `immutable_tables` and approval digest. Stop here for preflight.
2. **Authorization.** Require separate explicit Dev approval, external trust, signed `Approval`, host consent and `authorize` before any mutation. Follow the runbook's single-use lease and shell rules. Require a fresh collector-signed `Recheck` of definitions, tools and `source_sql` on the **source** before `bundle`. `AUTHORIZED_NOT_RUN` and `PREPARED_NOT_RUN` are not writes of bound definitions.
3. **Persistence and execution.** Under that approval only, distinguish Gen2 validation from saving both parts and completing Publish. Re-export all definitions and compare with `definitions_sha256` before submitting the approved parent once. Monitor write operations and jobs separately. An accepted request, `Succeeded` activity or published item is not a `Completed` pipeline job.
4. **Verification.** Use `verify` with the signed live `Run`. Match run, batch, design and snapshot across gate signals and independent Lakehouse `readback_sql` receipts. Reconcile Copy counters (zero rejects), counts, exact rows or totals and wrong-batch checks. Retry only authorized reads for visibility lag. Only a reconciled `Completed` job with overall `PASS` (exit 0) qualifies. Matching simulations yield `SIMULATED` (3); failures or insufficient evidence exit 2.

Report `steps` with `expected`, gate `observed`, `persisted`, totals, `blocked_by` and `unexpected_signal`. A failed gate blocks its consumers, not independent branches. Reject stale previews and never relax controls. Protect IDs and receipts outside Git. Without independent services stop at preview. One writer per item, Dev only. Never sign, install trust or servers, request credentials, delete, schedule or promote.
