# Sign-off Checklist

For the human signer. Work the pack top to bottom; any failed item means
reject the whole pack with the reason — never post a partial pack.

| # | Check | Pass when |
|---|---|---|
| K1 | Source pointers complete | Every entry carries a source pointer, and spot-checks resolve to the source record |
| K2 | Debits equal credits | Debit total equals credit total, per currency |
| K3 | Period attribution | Entry dates fall inside this closing period; cross-period entries are explicitly flagged |
| K4 | Account mapping | Every account exists in the chart of accounts; new accounts are named and separately approved, never silently created |
| K5 | Duplicate detection | No line duplicates a posted line or another line in this pack (same source, account, and amounts) |
| K6 | Anomaly amounts | Over-threshold or unusual entries are flagged, and you have confirmed each one individually |
| K7 | Tax consistency | Tax amounts agree with the rate table for each entry's tax code (amounts are tax-inclusive) |
| K8 | Snapshot freshness | The pack was prepared against a snapshot no older than the last close; ledger changes since then are surfaced |

Sign-off commands:

```
python -m gate.ledger_gate sign   <pack.json> --by <your-name> --log <gate-log.jsonl>
python -m gate.ledger_gate reject <pack.json> --by <your-name> --reason "<why>" --log <gate-log.jsonl>
python -m gate.ledger_gate rollback <pack_id> --ledger <ledger.json> --log <gate-log.jsonl>
```
