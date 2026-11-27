"""Gate tests: block, sign-off post, reject, rollback, source-pointer refusal."""
import importlib.util
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ledger_gate", ROOT / "gate" / "ledger_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)

SNAP = {
    "ledger_id": "test",
    "last_close_at": "2026-10-31T23:59:59Z",
    "chart_of_accounts": ["Cash", "Revenue"],
    "tax_rates": {},
    "anomaly_threshold": 10000,
    "posted_entry_keys": [],
}


def make_pack(pack_id="P1", entries=None):
    return {
        "pack_id": pack_id,
        "period": {"start": "2026-11-01", "end": "2026-11-30"},
        "snapshot_at": "2026-11-30T18:00:00Z",
        "prepared_by": "agent:test",
        "created_at": "2026-11-30T18:05:00Z",
        "entries": entries if entries is not None else [
            {"id": "E1", "date": "2026-11-05", "account": "Cash", "debit": 100, "credit": 0, "currency": "USD", "source_ref": "SRC-1"},
            {"id": "E2", "date": "2026-11-05", "account": "Revenue", "debit": 0, "credit": 100, "currency": "USD", "source_ref": "SRC-1"},
        ],
    }


def run_cli(*argv):
    return subprocess.run(
        [sys.executable, str(ROOT / "gate" / "ledger_gate.py"), *argv],
        capture_output=True, text=True,
    )


def write(tmp, name, obj):
    p = tmp / name
    p.write_text(json.dumps(obj), encoding="utf-8")
    return str(p)


def test_validate_ok():
    errors, _ = gate.validate_pack(make_pack(), SNAP)
    assert errors == []


def test_missing_source_pointer_refused():
    pack = make_pack(entries=[
        {"id": "E1", "date": "2026-11-05", "account": "Cash", "debit": 100, "credit": 0, "currency": "USD"},
        {"id": "E2", "date": "2026-11-05", "account": "Revenue", "debit": 0, "credit": 100, "currency": "USD", "source_ref": "SRC-1"},
    ])
    errors, _ = gate.validate_pack(pack, SNAP)
    assert any(e.startswith("K1") for e in errors)


def test_unbalanced_refused():
    pack = make_pack(entries=[
        {"id": "E1", "date": "2026-11-05", "account": "Cash", "debit": 100, "credit": 0, "currency": "USD", "source_ref": "SRC-1"},
        {"id": "E2", "date": "2026-11-05", "account": "Revenue", "debit": 0, "credit": 90, "currency": "USD", "source_ref": "SRC-1"},
    ])
    errors, _ = gate.validate_pack(pack, SNAP)
    assert any(e.startswith("K2") for e in errors)


def test_unsigned_post_blocked_as_pending(tmp_path):
    pack_f = write(tmp_path, "pack.json", make_pack())
    snap_f = write(tmp_path, "snap.json", SNAP)
    ledger_f, log_f = str(tmp_path / "ledger.json"), str(tmp_path / "log.jsonl")
    r = run_cli("post", pack_f, "--snapshot", snap_f, "--ledger", ledger_f, "--log", log_f)
    assert r.returncode == 2 and "[pending]" in r.stdout
    assert not Path(ledger_f).exists()
    events = gate.log_events(log_f)
    assert events[-1]["event"] == "pending"


def test_signed_post_then_rollback(tmp_path):
    pack_f = write(tmp_path, "pack.json", make_pack())
    snap_f = write(tmp_path, "snap.json", SNAP)
    ledger_f, log_f = str(tmp_path / "ledger.json"), str(tmp_path / "log.jsonl")
    assert run_cli("sign", pack_f, "--by", "reviewer", "--log", log_f).returncode == 0
    r = run_cli("post", pack_f, "--snapshot", snap_f, "--ledger", ledger_f, "--log", log_f)
    assert r.returncode == 0 and "[posted]" in r.stdout
    ledger = json.loads(Path(ledger_f).read_text())
    assert ledger["posted_packs"] == ["P1"] and len(ledger["entries"]) == 2
    # second post is single-use denied
    r2 = run_cli("post", pack_f, "--snapshot", snap_f, "--ledger", ledger_f, "--log", log_f)
    assert r2.returncode == 3
    r3 = run_cli("rollback", "P1", "--ledger", ledger_f, "--log", log_f, "--by", "reviewer", "--reason", "wrong period")
    assert r3.returncode == 0 and "[rolled-back]" in r3.stdout
    ledger = json.loads(Path(ledger_f).read_text())
    assert ledger["posted_packs"] == [] and ledger["entries"] == []
    ok, _ = gate.verify_log(log_f)
    assert ok


def test_reject_returns_whole_pack(tmp_path):
    pack_f = write(tmp_path, "pack.json", make_pack())
    snap_f = write(tmp_path, "snap.json", SNAP)
    ledger_f, log_f = str(tmp_path / "ledger.json"), str(tmp_path / "log.jsonl")
    r = run_cli("reject", pack_f, "--by", "reviewer", "--reason", "source documents incomplete", "--log", log_f)
    assert r.returncode == 0 and "[rejected]" in r.stdout
    r2 = run_cli("post", pack_f, "--snapshot", snap_f, "--ledger", ledger_f, "--log", log_f)
    assert r2.returncode == 2  # a rejection is not a sign-off; post stays blocked
    assert not Path(ledger_f).exists()
