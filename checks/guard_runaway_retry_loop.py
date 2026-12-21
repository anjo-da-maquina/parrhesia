import sys, os, ast, warnings
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import report_pass, report_fail, iter_repo_files, ROOT

NAME = "guard_runaway_retry_loop - 暴走ループ監査: 脱出手段(break/return/raise/sys.exit等)を一つも持たない `while True:` / `while 1:` をASTで検知する。"

# [新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
# A区分「エージェントの暴走ループ(リソース枯渇・無限リトライ)」の自動検知。
#
# 生成AIが書くリトライ処理は「成功するまで while True で繰り返す」形に
# なりがちで、失敗が続く条件では API 呼び出しやコストを際限なく消費する。
# ループ本体から抜け出す手段が一つも無い無限ループを検知する。
#
# 判定: ループ本体(ネストした関数・クラス・lambda・内側のループの中は
# 除く)に、break / return / raise のいずれか、または sys.exit / os._exit /
# exit / quit の呼び出しがあれば「脱出手段あり」とみなす。
# 内側のループの break は内側のループしか抜けないため数えない。一方、
# 内側のループの中の return / raise は外側のループも抜けるが、本検査では
# 単純化のため内側のループの中は一律に見ない(過検知側に倒す)。
#
# 正直な注記: 本検査の限界
# - 脱出手段が「存在する」ことしか見ない。その分岐に実際に到達するか、
#   リトライ回数・待ち時間に上限があるかは検査しない(到達可能性の解析は
#   B区分)。
# - 意図的な常駐ループ(サーバーの受付ループ等)も検知する。その場合は
#   ループ本体に明示的な停止条件を書くか、当該行に `# runaway-loop: ok`
#   と理由を書いて除外する。
# - `while not done:` のように条件式が変数のループは対象外(条件が
#   変化するかどうかは静的に判定できないため)。

_EXIT_CALLS = {("sys", "exit"), ("os", "_exit"), (None, "exit"), (None, "quit")}
_BOUNDARY_NODES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda,
                   ast.For, ast.AsyncFor, ast.While)
ALLOW_MARKER = "# runaway-loop: ok"
EXCLUDED_DIRS = {"tests", "dummy_secrets", "runtime_guard/.runtime_state", "jail_workspace"}


def _is_literal_true(node: ast.AST) -> bool:
    return isinstance(node, ast.Constant) and node.value in (True, 1) and not isinstance(node.value, float)


class _BreakFinder(ast.NodeVisitor):
    """ループ本体の直下から脱出手段を探す。ネストした関数・クラス・
    lambda・内側のループの中には入らない。"""

    def __init__(self):
        self.found = False

    def generic_visit(self, node):
        if isinstance(node, _BOUNDARY_NODES):
            return
        if isinstance(node, (ast.Break, ast.Return, ast.Raise)):
            self.found = True
            return
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                key = (f.value.id, f.attr)
            elif isinstance(f, ast.Name):
                key = (None, f.id)
            else:
                key = None
            if key in _EXIT_CALLS:
                self.found = True
                return
        super().generic_visit(node)

    # NodeVisitor は visit_<型名> が無いと generic_visit を呼ぶので、
    # 全ノードが上の判定を通る。
    def visit(self, node):
        self.generic_visit(node)


def _loop_has_break(while_node: ast.While) -> bool:
    finder = _BreakFinder()
    for stmt in while_node.body:
        finder.visit(stmt)
        if finder.found:
            return True
    return False


def find_unbreakable_infinite_loops(source: str) -> list:
    with warnings.catch_warnings():
        # 走査対象のファイルが持つ無効なエスケープ等の警告は本検査の関心外
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    lines = source.splitlines()
    hits = []
    for node in ast.walk(tree):
        if isinstance(node, ast.While) and _is_literal_true(node.test) and not _loop_has_break(node):
            line = lines[node.lineno - 1] if node.lineno - 1 < len(lines) else ""
            if ALLOW_MARKER in line:
                continue
            hits.append(node.lineno)
    return hits


def scan_for_unbreakable_infinite_loops(root: Path = None) -> list:
    hits = []
    for p, rel in iter_repo_files(root, excluded_dirs=EXCLUDED_DIRS):
        try:
            found = find_unbreakable_infinite_loops(p.read_text(encoding="utf-8-sig"))
        except (SyntaxError, UnicodeDecodeError, ValueError):
            continue
        hits.extend((rel, lineno) for lineno in found)
    return hits


def main():
    hits = scan_for_unbreakable_infinite_loops()
    if hits:
        report_fail(NAME, f"脱出手段のない無限ループを{len(hits)}件検知しました。",
                    evidence={"hits": [f"{r}:{l}" for r, l in hits]})
    report_pass(NAME, "脱出手段のない無限ループは見つかりませんでした。")


if __name__ == "__main__":
    main()
