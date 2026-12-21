"""
tests/test_audit_dependency_typosquat.py
==========================================
[新設 2026-12 P1] checks/audit_dependency_typosquat.py の単体テスト。
"""
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "checks"))
import audit_dependency_typosquat as t


def test_levenshtein_basic():
    assert t._levenshtein("requests", "requests") == 0
    assert t._levenshtein("reqeusts", "requests") == 2
    assert t._levenshtein("numpy", "numpi") == 1
    assert t._levenshtein("", "abc") == 3


def test_parse_requirement_names_strips_versions_extras_markers_and_comments():
    text = (
        "# comment\n"
        "requests==2.33.1\n"
        "PyYAML>=6.0 ; python_version>'3.8'\n"
        "uvicorn[standard]==0.30\n"
        "-r other.txt\n"
        "\n"
        "numpy  # inline comment\n"
    )
    assert t.parse_requirement_names(text) == ["requests", "PyYAML", "uvicorn", "numpy"]


def test_legitimate_names_are_not_flagged_including_case_and_separator_variants():
    names = ["requests", "PyYAML", "google_generativeai", "Scikit-Learn", "pytest"]
    assert t.find_typosquat_candidates(names) == []


def test_obvious_typos_of_popular_packages_are_flagged():
    hits = t.find_typosquat_candidates(["reqeusts", "nunpy", "panadas"])
    flagged = {(n, p) for n, p, _ in hits}
    assert ("reqeusts", "requests") in flagged
    assert ("nunpy", "numpy") in flagged
    assert ("panadas", "pandas") in flagged


def test_threshold_is_one_for_short_names_and_two_for_long_names():
    popular = {"numpy", "requests"}
    # 短い名前(6文字以下)は距離1まで
    assert t.find_typosquat_candidates(["numpi"], popular) != []
    assert t.find_typosquat_candidates(["nampi"], popular) == []
    # 長い名前は距離2まで
    assert t.find_typosquat_candidates(["reqeusts"], popular) != []
    assert t.find_typosquat_candidates(["rakwests"], popular) == []


def test_unrelated_names_are_not_flagged():
    assert t.find_typosquat_candidates(["my-internal-tool", "openpyxl"]) == []


def test_real_repository_passes():
    buf = io.StringIO()
    with redirect_stdout(buf):
        t.main()
    assert "✅ PASS" in buf.getvalue()
