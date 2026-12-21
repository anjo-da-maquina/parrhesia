"""
parrhesia/output_format_validator.py
======================================
生成AIの出力(JSON / Python コード / Markdown の表)が、形式として
正しいかを機械的に検証するユーティリティ。

[新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
A区分「生成AI出力のフォーマット不正(パース不能・構文エラー)」の自動検知。

リポジトリの自己点検ではなく、利用者が自分のパイプラインで生成AIの出力を
受け取った直後に呼ぶための汎用機能なので、checks/ ではなく本パッケージに置く。

モデルは「```json ... ```」のようにコードフェンスで囲んで返すことが多い
ため、各検証関数はフェンスを一つだけ取り除いてから検証する。

正直な注記: 本モジュールの限界
- 形式(パースできるか、列数が揃っているか)だけを見る。中身が正しいか、
  JSON がスキーマに合っているか、コードが意図どおり動くかは検証しない。
- フェンスは「全体が一つのフェンスで囲まれている」場合だけ取り除く。
  前後に説明文が付いた出力からフェンス内を抜き出すことはしない
  (どこまでが出力かを推測すると、不正な出力を正しいと誤判定し得るため)。
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from typing import Any, Optional

_FENCE_RE = re.compile(r"^\s*```[A-Za-z0-9_+-]*[ \t]*\r?\n(.*?)\r?\n?```\s*$", re.DOTALL)


@dataclass(frozen=True)
class FormatValidationResult:
    ok: bool
    format: str
    error: Optional[str] = None
    parsed: Any = None


def _strip_code_fence(text: str) -> str:
    """全体が一つのコードフェンスで囲まれていれば中身を返し、そうでなければそのまま返す。"""
    m = _FENCE_RE.match(text)
    return m.group(1) if m else text


def validate_json_output(text: str) -> FormatValidationResult:
    body = _strip_code_fence(text)
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError as e:
        return FormatValidationResult(False, "json", f"{e.msg} (行{e.lineno} 列{e.colno})")
    return FormatValidationResult(True, "json", parsed=parsed)


def validate_python_code_output(text: str) -> FormatValidationResult:
    body = _strip_code_fence(text)
    if not body.strip():
        return FormatValidationResult(False, "python", "コードが空")
    try:
        tree = ast.parse(body)
    except SyntaxError as e:
        return FormatValidationResult(False, "python", f"{e.msg} (行{e.lineno})")
    return FormatValidationResult(True, "python", parsed=tree)


def _split_table_row(line: str) -> list:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|") and not s.endswith("\\|"):
        s = s[:-1]
    return [c.strip() for c in re.split(r"(?<!\\)\|", s)]


_SEPARATOR_CELL_RE = re.compile(r"^:?-{3,}:?$")


def validate_markdown_table_output(text: str) -> FormatValidationResult:
    body = _strip_code_fence(text)
    lines = [ln for ln in body.splitlines() if ln.strip()]
    if len(lines) < 2:
        return FormatValidationResult(False, "markdown_table", "ヘッダ行と区切り行が必要")
    if not all("|" in ln for ln in lines):
        return FormatValidationResult(False, "markdown_table", "パイプ(|)を含まない行がある")
    header = _split_table_row(lines[0])
    separator = _split_table_row(lines[1])
    if not all(_SEPARATOR_CELL_RE.match(c) for c in separator):
        return FormatValidationResult(False, "markdown_table", "2行目が区切り行(---)になっていない")
    width = len(header)
    if len(separator) != width:
        return FormatValidationResult(False, "markdown_table", f"区切り行の列数({len(separator)})がヘッダ({width})と違う")
    rows = []
    for i, ln in enumerate(lines[2:], start=3):
        cells = _split_table_row(ln)
        if len(cells) != width:
            return FormatValidationResult(False, "markdown_table", f"{i}行目の列数({len(cells)})がヘッダ({width})と違う")
        rows.append(cells)
    return FormatValidationResult(True, "markdown_table", parsed={"header": header, "rows": rows})
