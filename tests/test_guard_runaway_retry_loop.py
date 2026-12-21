"""
tests/test_guard_runaway_retry_loop.py
========================================
[新設 2026-12 P1] checks/guard_runaway_retry_loop.py の単体テスト。
"""
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "checks"))
import guard_runaway_retry_loop as r


def test_detects_while_true_and_while_1_without_any_exit():
    src = (
        "while True:\n"
        "    call_api()\n"
        "while 1:\n"
        "    retry()\n"
    )
    assert r.find_unbreakable_infinite_loops(src) == [1, 3]


def test_loops_with_break_return_raise_or_sys_exit_are_not_flagged():
    src = (
        "import sys\n"
        "def f():\n"
        "    while True:\n"
        "        if ok(): break\n"
        "    while True:\n"
        "        if ok(): return 1\n"
        "    while True:\n"
        "        if bad(): raise RuntimeError\n"
        "    while True:\n"
        "        if done(): sys.exit(0)\n"
    )
    assert r.find_unbreakable_infinite_loops(src) == []


def test_break_inside_nested_function_does_not_make_outer_loop_safe():
    """[重要な回帰ガード] ネストした関数・内側のループの break は外側のループを抜けない。"""
    src = (
        "while True:\n"
        "    def helper():\n"
        "        for x in range(3):\n"
        "            break\n"
        "        return 0\n"
        "    for i in range(3):\n"
        "        break\n"
        "    f = lambda: None\n"
    )
    assert r.find_unbreakable_infinite_loops(src) == [1]


def test_non_literal_conditions_are_out_of_scope():
    src = "while not done:\n    step()\nwhile retries < 3:\n    retries += 1\n"
    assert r.find_unbreakable_infinite_loops(src) == []


def test_allow_marker_excludes_intentional_daemon_loops():
    src = "while True:  # runaway-loop: ok 常駐サーバーの受付ループ\n    serve_one()\n"
    assert r.find_unbreakable_infinite_loops(src) == []


def test_scan_reports_relative_path_and_skips_tests_dir(tmp_path):
    (tmp_path / "agent.py").write_text("x = 1\nwhile True:\n    retry()\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t.py").write_text("while True:\n    pass\n", encoding="utf-8")
    assert r.scan_for_unbreakable_infinite_loops(tmp_path) == [("agent.py", 2)]


def test_real_repository_passes():
    buf = io.StringIO()
    with redirect_stdout(buf):
        r.main()
    assert "✅ PASS" in buf.getvalue()
