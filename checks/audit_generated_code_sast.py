import sys, os, ast, warnings
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import report_pass, report_fail, iter_repo_files, ROOT

NAME = "audit_generated_code_sast - 簡易SAST: 素のeval/exec呼び出し、os.system/os.popenへの動的な文字列、動的に組み立てた文字列を渡すsubprocess(shell=True)をASTで検知する。"

# [新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
# A区分「生成コードへの危険な動的実行パターンの混入」の自動検知。
#
# 生成AIは、手早く動かすために eval/exec や shell=True の文字列結合を
# 書きがちである。外部入力が混ざればコマンドインジェクション・任意
# コード実行につながるため、これらのパターンが現れた時点で検知する。
#
# 正直な注記: 本検査の限界
# - 検知するのは NAME に書いたパターンのみ。SQL インジェクション、
#   パストラバーサル、ハードコードされたバインドアドレス等は対象外。
# - 「動的な文字列」の判定は、f-string・文字列結合・%・.format()・
#   変数参照を全て動的とみなす(過検知側に倒す)。中身が実は定数で
#   あっても、変数を経由していれば検知する。
# - `with Sandbox(...):` ブロック内の eval/exec は除外する。
#   tools/auto_red_team.py が、遮断されることを確かめる目的で攻撃
#   ペイロードを Sandbox 内で意図的に exec している(§AX)ため。
#   checks/ 配下の検査スクリプトも同じ目的で Sandbox 内の exec を
#   文字列として組み立てるが、それらは文字列リテラル内にあり AST 上の
#   呼び出しではないので、そもそも検知対象にならない。
# - tests/ は除外する。本検査自身のテストが、危険なパターンを意図的に
#   フィクスチャとして持つため(テストは一時ディレクトリを渡して検証する)。

DANGEROUS_BUILTIN_CALLS = {"eval", "exec"}
_SHELL_STRING_CALLS = {("os", "system"), ("os", "popen")}
_SUBPROCESS_FUNCS = {"run", "call", "check_call", "check_output", "Popen", "getoutput", "getstatusoutput"}
EXCLUDED_DIRS = {"tests", "dummy_secrets", "runtime_guard/.runtime_state", "jail_workspace"}


def _module_aliases(tree: ast.AST) -> tuple:
    modules, names = {}, {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                modules[a.asname or top] = a.name if a.asname else top
        elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            for a in node.names:
                names[a.asname or a.name] = (node.module, a.name)
    return modules, names


def _is_dynamic_string_expr(node: ast.AST) -> bool:
    """静的な文字列リテラル(およびその要素だけのリスト)以外は全て動的とみなす。"""
    if isinstance(node, ast.Constant):
        return False
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_is_dynamic_string_expr(e) for e in node.elts)
    return True


def _sandboxed_line_ranges(tree: ast.AST) -> list:
    ranges = []
    for node in ast.walk(tree):
        if not isinstance(node, (ast.With, ast.AsyncWith)):
            continue
        for item in node.items:
            ctx = item.context_expr
            if isinstance(ctx, ast.Call):
                f = ctx.func
                fname = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", None)
                if fname == "Sandbox":
                    ranges.append((node.lineno, node.end_lineno))
                    break
    return ranges


def _in_any_range(lineno: int, ranges) -> bool:
    return any(start <= lineno <= end for start, end in ranges)


def _resolve(func: ast.AST, modules: dict, names: dict):
    if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
        mod = modules.get(func.value.id)
        if mod is not None:
            return mod.split(".")[0], func.attr
    if isinstance(func, ast.Name) and func.id in names:
        mod, attr = names[func.id]
        return mod.split(".")[0], attr
    return None


def find_dangerous_patterns(source: str) -> list:
    """(行番号, 種類) のリストを返す。"""
    with warnings.catch_warnings():
        # 走査対象のファイルが持つ無効なエスケープ等の警告は本検査の関心外
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    modules, names = _module_aliases(tree)
    sandboxed = _sandboxed_line_ranges(tree)
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        f = node.func
        if isinstance(f, ast.Name) and f.id in DANGEROUS_BUILTIN_CALLS and f.id not in names:
            if not _in_any_range(node.lineno, sandboxed):
                hits.append((node.lineno, f"{f.id}()"))
            continue
        resolved = _resolve(f, modules, names)
        if resolved is None:
            continue
        if resolved in _SHELL_STRING_CALLS:
            if node.args and _is_dynamic_string_expr(node.args[0]):
                hits.append((node.lineno, f"{resolved[0]}.{resolved[1]}(動的な文字列)"))
        elif resolved[0] == "subprocess" and resolved[1] in _SUBPROCESS_FUNCS:
            shell_true = any(kw.arg == "shell" and isinstance(kw.value, ast.Constant) and kw.value.value is True
                             for kw in node.keywords)
            implicit_shell = resolved[1] in {"getoutput", "getstatusoutput"}
            if (shell_true or implicit_shell) and node.args and _is_dynamic_string_expr(node.args[0]):
                hits.append((node.lineno, f"subprocess.{resolved[1]}(shell=True, 動的な文字列)"))
    return hits


def scan_generated_code(root: Path = None) -> list:
    hits = []
    for p, rel in iter_repo_files(root, excluded_dirs=EXCLUDED_DIRS):
        try:
            found = find_dangerous_patterns(p.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeDecodeError, ValueError):
            continue
        hits.extend((rel, lineno, kind) for lineno, kind in found)
    return hits


def main():
    hits = scan_generated_code()
    if hits:
        report_fail(NAME, f"危険な動的実行パターンを{len(hits)}件検知しました。",
                    evidence={"hits": [f"{r}:{l} {k}" for r, l, k in hits]})
    report_pass(NAME, "危険な動的実行パターンは見つかりませんでした。")


if __name__ == "__main__":
    main()
