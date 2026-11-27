# Draft Package Specification

A **draft package** is the only form in which AI-prepared bookkeeping may
approach a ledger. It is a JSON document (schema:
`schema/draft-package.schema.json`) with these parts:

| Field | Meaning |
|---|---|
| `pack_id` | Unique identifier of the pack (e.g. one month-close). |
| `period` | `{start, end}` — the accounting period the entries belong to. |
| `snapshot_at` | Timestamp of the ledger snapshot the draft was prepared against. |
| `prepared_by` | The drafting agent/model identifier. |
| `created_at` | Pack creation timestamp. |
| `entries[]` | The draft journal entries (below). |

Each entry carries: `id`, `date`, `account`, `debit`, `credit`, `currency`,
and a **mandatory `source_ref`** — a pointer to the source transaction or
document (source-system record ID, document pointer, or hash). An entry
without a source pointer may not enter a pack (check K1). Optional fields:
`tax_code` + `tax_amount` (amounts are tax-inclusive), `cross_period`
(K3 flag), `flagged` (K6 anomaly acknowledgement).

## Ledger snapshot

Validation runs against a snapshot describing the target ledger:
`chart_of_accounts`, `tax_rates`, `anomaly_threshold`, `last_close_at`, and
`posted_entry_keys` — the already-posted entry lines in the form
`source_ref|account|debit|credit`, used by the duplicate check (K5). The
debit and credit legs of one transaction share a source document and are
**not** duplicates; a duplicate is the identical line submitted twice.

## State machine

```
draft ──validate──▶ valid ──post without sign-off──▶ pending (blocked, logged)
valid ──sign──▶ signed ──post──▶ posted ──rollback──▶ rolled-back
valid ──reject──▶ rejected (whole pack returned to the drafter; nothing posts)
```

Rules of the gate:

- **Quarantine.** A draft is not a ledger fact. Nothing downstream may treat
  pack contents as posted data.
- **Sign-off is the authorization.** A sign or reject decision binds to the
  pack's content hash; editing the pack after sign-off invalidates the
  decision and the write-back blocks again.
- **Whole-pack decisions.** Rejection returns the entire pack with a reason.
  There is no partial posting.
- **Single use.** A posted pack cannot post twice.
- **Rollback.** A posted pack can be rolled back; the gate removes exactly
  the entries that pack posted and logs the pre-post state hash.

## Sign-off log

Every gate event (sign, reject, pending, post, rollback) appends one JSON
line to an append-only log. Each line carries the previous line's hash, so
the chain is tamper-evident; `verify-log` recomputes it. A decision line
records: pack ID, pack content hash, signer, timestamp, decision, and the
reason (mandatory on rejection).

## Checks (K1–K8)

Machine-checked at validation: K1 source pointers present · K2 debits equal
credits per currency · K3 dates inside the period (or flagged cross-period)
· K4 accounts exist in the chart · K5 no duplicate lines, in-pack or against
posted keys · K6 over-threshold amounts flagged · K7 tax amounts consistent
with the rate table (tax-inclusive) · K8 pack snapshot not older than the
last close. The human-facing version is `CHECKLIST.md`.
