"""
tests/test_guard_pii_in_source.py
===================================
[新設 2026-12 P1] checks/guard_pii_in_source.py の単体テスト。
本ファイルは tests/ 配下にあるため、実リポジトリ走査の対象外になる
(下記のフィクスチャ文字列自身が自己検知されないようにするため)。
"""
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "checks"))
import guard_pii_in_source as g


def _kinds(text):
    return [k for k, _, _ in g.find_pii(text)]


def test_detects_real_looking_email_address():
    assert _kinds('owner = "taro.yamada@corp-mail.co.jp"\n') == ["email"]


def test_detects_card_like_numbers_with_and_without_separators():
    assert _kinds("card = '4111 1111 1111 1111'\n") == ["card_like"]
    assert _kinds("card = '4111-1111-1111-1111'\n") == ["card_like"]
    assert _kinds("card = 4111111111111111\n") == ["card_like"]


def test_detects_my_number_like_twelve_digits():
    assert _kinds("mynumber = '1234 5678 9012'\n") == ["my_number_like"]
    assert _kinds("mynumber = 123456789012\n") == ["my_number_like"]


def test_floats_hashes_and_longer_digit_runs_are_not_flagged():
    text = (
        "ratio = 0.9166666666666666\n"
        "x = 3.141592653589793238\n"
        "digest = 'a3f1123456789012345678bc'\n"
        "big = 12345678901234567890\n"
        "ts = 1734700000.123456\n"
    )
    assert _kinds(text) == []


def test_decorator_fragments_are_not_mistaken_for_emails():
    text = '-@pytest.mark.skip\n"\\n@contextlib.contextmanager"\n'
    assert _kinds(text) == []


def test_reserved_and_noreply_domains_are_not_flagged():
    text = (
        "a = 'demo@example.com'\n"
        "b = 'builder@example.invalid'\n"
        "c = 'someone@mail.example.org'\n"
        "d = '12345+bot@users.noreply.github.com'\n"
    )
    assert _kinds(text) == []


def test_scan_skips_tests_dir_and_scans_other_text_files(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "fixture.py").write_text("x = 'hanako@corp-mail.co.jp'\n", encoding="utf-8")
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "notes.md").write_text("連絡先\n\nhanako@corp-mail.co.jp\n", encoding="utf-8")
    hits = g.scan_for_pii(tmp_path)
    assert [(r, k, l) for r, k, _, l in hits] == [("docs/notes.md", "email", 3)]


def test_evidence_masks_detected_values():
    assert g._mask("4111111111111111") == "41************11"


def test_real_repository_passes():
    buf = io.StringIO()
    with redirect_stdout(buf):
        g.main()
    assert "✅ PASS" in buf.getvalue()


def test_card_number_is_not_double_counted_as_my_number():
    """[実装中に発見した欠陥の回帰ガード] 区切り付き16桁の後半12桁が
    マイナンバー様として二重に検知されていた。"""
    assert _kinds("card = '4111 1111 1111 1111'\n") == ["card_like"]
    assert _kinds("phone_like = '0120-1234-5678-9012-3456'\n") == []
