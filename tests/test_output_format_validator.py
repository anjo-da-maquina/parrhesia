"""
tests/test_output_format_validator.py
=======================================
[新設 2026-12 P1] parrhesia/output_format_validator.py の単体テスト。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from parrhesia.output_format_validator import (
    _strip_code_fence,
    validate_json_output,
    validate_markdown_table_output,
    validate_python_code_output,
)


def test_strip_code_fence_removes_single_enclosing_fence():
    assert _strip_code_fence("```json\n{\"a\": 1}\n```") == '{"a": 1}'
    assert _strip_code_fence("```\nx = 1\n```\n") == "x = 1"


def test_strip_code_fence_leaves_text_with_surrounding_prose_untouched():
    text = "結果です:\n```json\n{}\n```"
    assert _strip_code_fence(text) == text


def test_json_valid_with_and_without_fence():
    assert validate_json_output('{"a": [1, 2]}').parsed == {"a": [1, 2]}
    assert validate_json_output('```json\n{"a": 1}\n```').ok


def test_json_invalid_reports_error():
    r = validate_json_output('{"a": 1,}')
    assert not r.ok and r.error


def test_json_with_prose_around_fence_is_invalid():
    assert not validate_json_output("こちらです\n```json\n{}\n```").ok


def test_python_valid_with_and_without_fence():
    assert validate_python_code_output("def f():\n    return 1\n").ok
    assert validate_python_code_output("```python\nprint('hi')\n```").ok


def test_python_syntax_error_and_empty_are_invalid():
    assert not validate_python_code_output("def f(:\n    pass\n").ok
    assert not validate_python_code_output("```python\n\n```").ok


def test_markdown_table_valid():
    r = validate_markdown_table_output("| a | b |\n|---|:---:|\n| 1 | 2 |\n| 3 | 4 |\n")
    assert r.ok and r.parsed == {"header": ["a", "b"], "rows": [["1", "2"], ["3", "4"]]}


def test_markdown_table_with_escaped_pipe_in_cell_is_valid():
    assert validate_markdown_table_output("| a | b |\n|---|---|\n| x \\| y | 2 |\n").ok


def test_markdown_table_column_mismatch_is_invalid():
    r = validate_markdown_table_output("| a | b |\n|---|---|\n| 1 | 2 | 3 |\n")
    assert not r.ok and "3行目" in r.error


def test_markdown_table_missing_separator_is_invalid():
    assert not validate_markdown_table_output("| a | b |\n| 1 | 2 |\n").ok
    assert not validate_markdown_table_output("| a | b |\n").ok
