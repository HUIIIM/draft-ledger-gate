# draft-ledger-gate

**The AI drafts. The human signs. Nothing posts itself.**

Every journal entry an AI prepares for your books first lands in a draft
quarantine — each entry carrying a pointer to its source document — and can
only be written to the ledger after a named human signs off. Unsigned
write-backs are physically blocked and logged as pending; a rejection
returns the whole pack; a posting can be rolled back. Every decision is
kept in an append-only, hash-chained log.

From `examples/demo-output.txt` (real run, fictional data):

```
[valid] pack MC-2026-11-DEMO: K1-K8 machine checks pass (5 entries, 0 flag(s))
[pending] post blocked: pack MC-2026-11-DEMO has no human sign-off; recorded as pending, nothing written to the ledger
[signed] pack MC-2026-11-DEMO by a.reviewer
[posted] pack MC-2026-11-DEMO: 5 entries written to the ledger (signed by a.reviewer)
```

## The three human commands

```
python -m gate.ledger_gate sign     <pack.json> --by <name> --log <gate-log.jsonl>
python -m gate.ledger_gate reject   <pack.json> --by <name> --reason "<why>" --log <gate-log.jsonl>
python -m gate.ledger_gate rollback <pack_id>   --ledger <ledger.json> --log <gate-log.jsonl>
```

Plus `validate` (K1–K8 machine checks: source pointers, balance, period,
account mapping, duplicates, anomaly flags, tax consistency, snapshot
freshness) and `verify-log` (recompute the sign-off hash chain).

## Layout

- `SPEC.md` — the draft-package manifest and the gate's state machine
- `gate/ledger_gate.py` — the gate itself (Python standard library only)
- `schema/draft-package.schema.json` — pack format
- `examples/month-close/` — a fictional month-close pack and ledger snapshot
- `examples/demo-output.txt` — a real run: blocked, signed, posted, rejected
- `CHECKLIST.md` — the signer's K1–K8 checklist
- `tests/` — block, sign-off, rejection, rollback, and source-pointer tests

## Not in this version

Real ledger integrations (QuickBooks, Xero, local accounting packages),
VAT return filing, multi-currency conversion, and user/permission systems
are v2 candidates — listed here, not implied.

## License

MIT

---

Jiahui Miao — Participates in 3GPP working on 6G core network standards; founder of vertciti, building [N=1 personal AI infrastructure](https://vertciti.com/en/answers/n1-personal-ai/).
