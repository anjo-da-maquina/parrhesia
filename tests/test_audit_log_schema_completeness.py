"""
tests/test_audit_log_schema_completeness.py
=============================================
[新設 2026-12 P1] checks/audit_log_schema_completeness.py の単体テスト。
"""
import io
import json
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "checks"))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import audit_log_schema_completeness as a

GOOD = {"index": 1, "timestamp": 1734700000.5, "event": "os.system", "details": {"x": 1},
        "prev_hash": "0" * 64, "hash": "a" * 64}


def _write(path, entries):
    path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")


def test_valid_entry_has_no_problems():
    assert a.check_entry_schema(GOOD) == []


def test_missing_required_field_is_reported():
    entry = {k: v for k, v in GOOD.items() if k != "details"}
    assert a.check_entry_schema(entry) == ["'details' が欠落"]


def test_wrong_types_are_reported_including_bool_as_int():
    entry = dict(GOOD, index="1", timestamp=True, details="text")
    problems = a.check_entry_schema(entry)
    assert len(problems) == 3


def test_scan_returns_none_when_log_is_absent(tmp_path):
    assert a.scan_log_for_schema_violations(tmp_path / "nope.jsonl") is None


def test_scan_reports_line_numbers_of_bad_entries(tmp_path):
    log = tmp_path / "audit_chain.jsonl"
    log.write_text(json.dumps(GOOD) + "\n\n" + json.dumps({"index": 2}) + "\n{broken\n", encoding="utf-8")
    total, violations = a.scan_log_for_schema_violations(log)
    assert total == 3
    assert [line for line, _ in violations] == [3, 4]


def test_schema_matches_what_signed_audit_chain_actually_writes(tmp_path):
    """REQUIRED_FIELDS が SignedAuditChain.record() の実際の出力とずれていないこと。"""
    from runtime_guard.audit_chain import SignedAuditChain
    log = tmp_path / "audit_chain.jsonl"
    chain = SignedAuditChain(log_path=str(log), key_path=str(tmp_path / "key.bin"))
    chain.record("test.event", {"reason": "unit test"})
    entry = json.loads(log.read_text(encoding="utf-8").splitlines()[0])
    assert set(entry) == set(a.REQUIRED_FIELDS)
    assert a.check_entry_schema(entry) == []


def test_main_is_not_applicable_when_log_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(a, "DEFAULT_LOG_PATH", tmp_path / "missing.jsonl")
    buf = io.StringIO()
    with redirect_stdout(buf):
        a.main()
    assert "NOT_APPLICABLE" in buf.getvalue()


def test_real_repository_passes_or_is_not_applicable():
    """CI のチェックアウト直後はログが無いので NOT_APPLICABLE、ローカルでは PASS になり得る。"""
    buf = io.StringIO()
    with redirect_stdout(buf):
        a.main()
    out = buf.getvalue()
    assert "✅ PASS" in out or "NOT_APPLICABLE" in out
