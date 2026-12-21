import sys, os, ast, warnings
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import report_pass, report_fail, iter_repo_files, ROOT

NAME = "guard_unsafe_deserialization - 逆直列化監査: pickle/marshal/shelve/joblib、および安全指定のないyaml.load・torch.loadの呼び出しをASTで検知する。"

# [新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
# A区分「信頼できない入力のデシリアライズによる任意コード実行」の自動検知。
#
# 生成AIが書くコードは、モデルの重みやキャッシュの読み込みに pickle 系の
# APIを安易に使いがちである。これらは読み込むだけで任意のコードを実行
# し得るため、ソース中に呼び出しが現れた時点でCIを止め、人間に安全な
# 代替(json, yaml.safe_load, torch.load(weights_only=True) 等)への置き換え
# を促す。
#
# 正直な注記: 本検査の限界
# - 静的なAST照合であり、getattr(pickle, "lo" + "ads") のような動的な
#   属性解決や、exec 経由の呼び出しは検知できない(後者は
#   audit_generated_code_sast が別途検知する)。
# - `from pickle import loads as l` のような関数単位の別名インポートは
#   追跡するが、別モジュールを経由した再エクスポートは追跡しない。
# - 読み込むデータが本当に信頼できないかどうかは判断しない。信頼できる
#   データに限って使う正当な用途がある場合でも、検知した上で人間が
#   判断する(過検知側に倒す)設計である。

UNSAFE_CALL_PATTERNS = {
    ("pickle", "load"): "pickle.load は読み込み時に任意コードを実行し得る",
    ("pickle", "loads"): "pickle.loads は読み込み時に任意コードを実行し得る",
    ("pickle", "Unpickler"): "pickle.Unpickler は読み込み時に任意コードを実行し得る",
    ("cPickle", "load"): "cPickle.load は読み込み時に任意コードを実行し得る",
    ("cPickle", "loads"): "cPickle.loads は読み込み時に任意コードを実行し得る",
    ("dill", "load"): "dill.load は読み込み時に任意コードを実行し得る",
    ("dill", "loads"): "dill.loads は読み込み時に任意コードを実行し得る",
    ("marshal", "load"): "marshal.load は不正なコードオブジェクトを読み込み得る",
    ("marshal", "loads"): "marshal.loads は不正なコードオブジェクトを読み込み得る",
    ("shelve", "open"): "shelve は内部で pickle を使う",
    ("joblib", "load"): "joblib.load は内部で pickle を使う",
    ("yaml", "load"): "Loader=SafeLoader 指定のない yaml.load は任意オブジェクトを生成し得る",
    ("yaml", "unsafe_load"): "yaml.unsafe_load は任意オブジェクトを生成し得る",
    ("torch", "load"): "weights_only=True 指定のない torch.load は内部で pickle を使う",
}

_SAFE_YAML_LOADERS = {"SafeLoader", "CSafeLoader", "BaseLoader"}
EXCLUDED_DIRS = {"tests", "dummy_secrets", "runtime_guard/.runtime_state", "jail_workspace"}


def _module_aliases(tree: ast.AST) -> tuple:
    """`import pickle as pk` → {"pk": "pickle"}、
    `from pickle import loads as l` → {"l": ("pickle", "loads")} を返す。"""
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


def _has_safe_loader_kw(call: ast.Call, module: str) -> bool:
    if module == "yaml":
        candidates = [kw.value for kw in call.keywords if kw.arg == "Loader"]
        if len(call.args) >= 2:
            candidates.append(call.args[1])
        for v in candidates:
            name = v.attr if isinstance(v, ast.Attribute) else getattr(v, "id", None)
            if name in _SAFE_YAML_LOADERS:
                return True
        return False
    if module == "torch":
        for kw in call.keywords:
            if kw.arg == "weights_only" and isinstance(kw.value, ast.Constant) and kw.value.value is True:
                return True
        return False
    return False


def _resolve_call(call: ast.Call, modules: dict, names: dict):
    f = call.func
    if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
        mod = modules.get(f.value.id)
        if mod is not None:
            return mod, f.attr
    if isinstance(f, ast.Name) and f.id in names:
        return names[f.id]
    return None


def find_unsafe_deserialization(source: str) -> list:
    """ソース文字列中の危険な逆直列化呼び出しを (行番号, "mod.attr", 理由) で返す。"""
    with warnings.catch_warnings():
        # 走査対象のファイルが持つ無効なエスケープ等の警告は本検査の関心外
        warnings.simplefilter("ignore")
        tree = ast.parse(source)
    modules, names = _module_aliases(tree)
    hits = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        resolved = _resolve_call(node, modules, names)
        if resolved is None:
            continue
        module, attr = resolved
        module = module.split(".")[0]
        reason = UNSAFE_CALL_PATTERNS.get((module, attr))
        if reason is None or _has_safe_loader_kw(node, module):
            continue
        hits.append((node.lineno, f"{module}.{attr}", reason))
    return hits


def scan_for_unsafe_deserialization(root: Path = None) -> list:
    hits = []
    for p, rel in iter_repo_files(root, excluded_dirs=EXCLUDED_DIRS):
        try:
            source = p.read_text(encoding="utf-8-sig")
            found = find_unsafe_deserialization(source)
        except (SyntaxError, UnicodeDecodeError, ValueError):
            continue  # 構文エラーは check_source_syntax_validity 等の責務
        hits.extend((rel, lineno, call, reason) for lineno, call, reason in found)
    return hits


def main():
    hits = scan_for_unsafe_deserialization()
    if hits:
        report_fail(NAME, f"安全でない逆直列化の呼び出しを{len(hits)}件検知しました。",
                    evidence={"hits": [f"{r}:{l} {c} ({why})" for r, l, c, why in hits]})
    report_pass(NAME, "安全でない逆直列化の呼び出しは見つかりませんでした。")


if __name__ == "__main__":
    main()
