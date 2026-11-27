#!/usr/bin/env python3
"""draft-ledger-gate: draft-only ledger gate for AI bookkeeping.

Every AI-prepared journal entry stays a sourced draft in quarantine until a
named human signs off. Unsigned write-back is physically blocked (recorded as
pending), rejection returns the whole pack, and posting is reversible through
an append-only, hash-chained log. Standard library only.

Usage:
  python -m gate.ledger_gate validate <pack.json> --snapshot <snapshot.json>
  python -m gate.ledger_gate post     <pack.json> --snapshot <snapshot.json> --ledger <ledger.json> --log <gate-log.jsonl>
  python -m gate.ledger_gate sign     <pack.json> --by <name> --log <gate-log.jsonl>
  python -m gate.ledger_gate reject   <pack.json> --by <name> --reason <text> --log <gate-log.jsonl>
  python -m gate.ledger_gate rollback <pack_id>   --ledger <ledger.json> --log <gate-log.jsonl>
  python -m gate.ledger_gate verify-log <gate-log.jsonl>
"""
import argparse
import hashlib
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

GENESIS = "0" * 64


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def pack_hash(pack):
    return hashlib.sha256(_canonical(pack).encode("utf-8")).hexdigest()


def _read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _write_json(path, obj):
    Path(path).write_text(json.dumps(obj, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ---------------------------------------------------------------- log chain
def log_events(log_path):
    p = Path(log_path)
    if not p.exists():
        return []
    return [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]


def append_log(log_path, event):
    events = log_events(log_path)
    prev = events[-1]["hash"] if events else GENESIS
    row = dict(event)
    row["prev_hash"] = prev
    row["hash"] = hashlib.sha256(_canonical({k: v for k, v in row.items() if k != "hash"}).encode("utf-8")).hexdigest()
    with Path(log_path).open("a", encoding="utf-8") as fh:
        fh.write(_canonical(row) + "\n")
    return row


def verify_log(log_path):
    prev = GENESIS
    for i, row in enumerate(log_events(log_path), start=1):
        if row.get("prev_hash") != prev:
            return False, f"line {i}: prev_hash mismatch"
        expect = hashlib.sha256(
            _canonical({k: v for k, v in row.items() if k != "hash"}).encode("utf-8")
        ).hexdigest()
        if row.get("hash") != expect:
            return False, f"line {i}: hash mismatch"
        prev = row["hash"]
    return True, "hash chain intact"


def _decision(log_path, pack_id, phash):
    """Latest sign/reject decision for this exact pack content, or None."""
    found = None
    for ev in log_events(log_path):
        if ev.get("pack_id") == pack_id and ev.get("pack_hash") == phash and ev.get("event") in ("sign", "reject"):
            found = ev
    return found


# ---------------------------------------------------------------- validation
def validate_pack(pack, snapshot):
    """Run machine-checkable K1-K8 checks. Returns (errors, flags)."""
    errors, flags = [], []
    chart = set(snapshot.get("chart_of_accounts", []))
    rates = snapshot.get("tax_rates", {})
    threshold = snapshot.get("anomaly_threshold")
    posted_keys = set(snapshot.get("posted_entry_keys", []))
    start, end = pack["period"]["start"], pack["period"]["end"]
    totals = {}
    seen_refs = set()
    for e in pack.get("entries", []):
        eid = e.get("id", "<no-id>")
        if not e.get("source_ref"):
            errors.append(f"K1 {eid}: missing source_ref (no entry enters a pack without a source pointer)")
        else:
            # K5 duplicate = the identical line (same source, account and amounts)
            # submitted twice; the debit and credit legs of one transaction
            # legitimately share a source document and are not duplicates.
            key = "|".join([e["source_ref"], str(e.get("account")),
                            str(float(e.get("debit", 0))), str(float(e.get("credit", 0)))])
            if key in seen_refs or key in posted_keys:
                errors.append(f"K5 {eid}: duplicate entry line {key}")
            seen_refs.add(key)
        cur = e.get("currency", "USD")
        totals[cur] = totals.get(cur, 0.0) + float(e.get("debit", 0)) - float(e.get("credit", 0))
        if not (start <= e.get("date", "") <= end) and not e.get("cross_period"):
            errors.append(f"K3 {eid}: date {e.get('date')} outside period {start}..{end} and not flagged cross_period")
        if e.get("cross_period"):
            flags.append(f"K3 {eid}: cross-period entry, flagged for the signer")
        if e.get("account") not in chart:
            errors.append(f"K4 {eid}: account {e.get('account')} not in chart of accounts")
        amount = max(float(e.get("debit", 0)), float(e.get("credit", 0)))
        if threshold is not None and amount > float(threshold) and not e.get("flagged"):
            errors.append(f"K6 {eid}: amount {amount} above anomaly threshold {threshold} and not flagged")
        if e.get("flagged"):
            flags.append(f"K6 {eid}: anomalous amount {amount}, flagged for the signer")
        code = e.get("tax_code")
        if code:
            if code not in rates:
                errors.append(f"K7 {eid}: tax_code {code} not in rate table")
            elif "tax_amount" in e:
                # Amounts are tax-inclusive: stated tax must equal
                # amount * rate / (1 + rate) for the entry's tax code.
                rate = float(rates[code])
                expect = round(amount * rate / (1 + rate), 2)
                if abs(float(e["tax_amount"]) - expect) > 0.01:
                    errors.append(f"K7 {eid}: tax_amount {e['tax_amount']} != expected {expect} (tax-inclusive at rate {rates[code]})")
    for cur, bal in totals.items():
        if abs(bal) > 0.005:
            errors.append(f"K2: pack does not balance in {cur} (net {bal:.2f})")
    if pack.get("snapshot_at", "") < snapshot.get("last_close_at", ""):
        errors.append(f"K8: pack snapshot_at {pack.get('snapshot_at')} predates last close {snapshot.get('last_close_at')}")
    return errors, flags


# ---------------------------------------------------------------- commands
def cmd_validate(args):
    pack, snap = _read_json(args.pack), _read_json(args.snapshot)
    errors, flags = validate_pack(pack, snap)
    for f in flags:
        print(f"flag: {f}")
    if errors:
        for e in errors:
            print(f"error: {e}")
        print(f"[invalid] pack {pack['pack_id']}: {len(errors)} check failure(s); pack refused")
        return 1
    print(f"[valid] pack {pack['pack_id']}: K1-K8 machine checks pass ({len(pack.get('entries', []))} entries, {len(flags)} flag(s))")
    return 0


def cmd_sign(args):
    pack = _read_json(args.pack)
    row = append_log(args.log, {"ts": _now(), "event": "sign", "pack_id": pack["pack_id"],
                                "pack_hash": pack_hash(pack), "actor": args.by, "reason": ""})
    print(f"[signed] pack {pack['pack_id']} by {args.by} (log hash {row['hash'][:12]})")
    return 0


def cmd_reject(args):
    pack = _read_json(args.pack)
    row = append_log(args.log, {"ts": _now(), "event": "reject", "pack_id": pack["pack_id"],
                                "pack_hash": pack_hash(pack), "actor": args.by, "reason": args.reason})
    print(f"[rejected] pack {pack['pack_id']} by {args.by}: {args.reason} (whole pack returned to drafter; nothing posted)")
    return 0


def cmd_post(args):
    pack, snap = _read_json(args.pack), _read_json(args.snapshot)
    errors, _flags = validate_pack(pack, snap)
    if errors:
        for e in errors:
            print(f"error: {e}")
        print(f"[invalid] pack {pack['pack_id']} refused before the sign-off gate")
        return 1
    ph = pack_hash(pack)
    decision = _decision(args.log, pack["pack_id"], ph)
    ledger_path = Path(args.ledger)
    ledger = _read_json(ledger_path) if ledger_path.exists() else {"posted_packs": [], "entries": []}
    if decision is None or decision["event"] != "sign":
        append_log(args.log, {"ts": _now(), "event": "pending", "pack_id": pack["pack_id"],
                              "pack_hash": ph, "actor": "", "reason": "write-back attempted without sign-off"})
        print(f"[pending] post blocked: pack {pack['pack_id']} has no human sign-off; recorded as pending, nothing written to the ledger")
        return 2
    if pack["pack_id"] in ledger["posted_packs"]:
        print(f"[denied] pack {pack['pack_id']} already posted; postings are single-use")
        return 3
    pre_state = hashlib.sha256(_canonical(ledger).encode("utf-8")).hexdigest()
    ledger["posted_packs"].append(pack["pack_id"])
    ledger["entries"].extend(pack["entries"])
    _write_json(ledger_path, ledger)
    append_log(args.log, {"ts": _now(), "event": "post", "pack_id": pack["pack_id"], "pack_hash": ph,
                          "actor": decision["actor"], "reason": "", "pre_state_hash": pre_state,
                          "entry_ids": [e["id"] for e in pack["entries"]]})
    print(f"[posted] pack {pack['pack_id']}: {len(pack['entries'])} entries written to the ledger (signed by {decision['actor']})")
    return 0


def cmd_rollback(args):
    ledger = _read_json(args.ledger)
    post_ev = None
    for ev in log_events(args.log):
        if ev.get("event") == "post" and ev.get("pack_id") == args.pack_id:
            post_ev = ev
    if post_ev is None or args.pack_id not in ledger.get("posted_packs", []):
        print(f"[denied] pack {args.pack_id} is not posted; nothing to roll back")
        return 3
    ids = set(post_ev["entry_ids"])
    ledger["entries"] = [e for e in ledger["entries"] if e["id"] not in ids]
    ledger["posted_packs"].remove(args.pack_id)
    _write_json(args.ledger, ledger)
    append_log(args.log, {"ts": _now(), "event": "rollback", "pack_id": args.pack_id,
                          "pack_hash": post_ev["pack_hash"], "actor": args.by or "", "reason": args.reason or ""})
    print(f"[rolled-back] pack {args.pack_id}: {len(ids)} entries removed; ledger restored to pre-post state {post_ev['pre_state_hash'][:12]}")
    return 0


def cmd_verify_log(args):
    ok, msg = verify_log(args.log)
    print(f"[{'ok' if ok else 'broken'}] {args.log}: {msg}")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="ledger_gate", description="Draft-only ledger gate for AI bookkeeping.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("validate", "post"):
        p = sub.add_parser(name)
        p.add_argument("pack")
        p.add_argument("--snapshot", required=True)
        if name == "post":
            p.add_argument("--ledger", required=True)
            p.add_argument("--log", required=True)
    p = sub.add_parser("sign"); p.add_argument("pack"); p.add_argument("--by", required=True); p.add_argument("--log", required=True)
    p = sub.add_parser("reject"); p.add_argument("pack"); p.add_argument("--by", required=True); p.add_argument("--reason", required=True); p.add_argument("--log", required=True)
    p = sub.add_parser("rollback"); p.add_argument("pack_id"); p.add_argument("--ledger", required=True); p.add_argument("--log", required=True); p.add_argument("--by", default=""); p.add_argument("--reason", default="")
    p = sub.add_parser("verify-log"); p.add_argument("log")
    args = ap.parse_args(argv)
    fn = {"validate": cmd_validate, "post": cmd_post, "sign": cmd_sign,
          "reject": cmd_reject, "rollback": cmd_rollback, "verify-log": cmd_verify_log}[args.cmd]
    return fn(args)


if __name__ == "__main__":
    sys.exit(main())
