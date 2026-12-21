import sys, os, json
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import report_pass, report_fail, report_not_applicable, ROOT

NAME = "audit_log_schema_completeness - 監査ログ完全性監査: 監査チェーン(audit_chain.jsonl)の各エントリが、SignedAuditChain.record()の書き込む必須フィールドを全て正しい型で持っているかを検証する。"

# [新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
# A区分「監査ログの欠損・不完全性によるフォレンジック失敗」の自動検知。
#
# 既存の audit_log_format_integrity は「各行がJSONとして読めるか」、
# audit_signed_chain_integrity は「ハッシュ連鎖が改ざんされていないか」を
# 検証する。本検査はその間を埋め、「読めて連鎖もしているが、事後調査に
# 必要な項目(いつ・何が・どんな詳細で)が欠けている」状態を検知する。
#
# 必須フィールドは runtime_guard/audit_chain.py の SignedAuditChain.record()
# が書き込むもの(2026-12-21 時点で index / timestamp / event / details /
# prev_hash / hash)。record() のスキーマを変えた場合は REQUIRED_FIELDS も
# 合わせて更新すること。
#
# 正直な注記: 本検査の限界
# - 項目の存在と型のみを見る。値の意味的な正しさ(timestamp が未来日時で
#   ないか、details に十分な情報があるか)は検査しない。
# - ログファイルが無い場合は NOT_APPLICABLE とする。ログがまだ生成されて
#   いないのか、生成されるべきなのに消えたのかは本検査では区別できない
#   (切り詰め・消失の検知は guard_audit_log_truncation の責務)。

REQUIRED_FIELDS = {
    "index": int,
    "timestamp": (int, float),
    "event": str,
    "details": dict,
    "prev_hash": str,
    "hash": str,
}
DEFAULT_LOG_PATH = ROOT / "runtime_guard" / "audit_chain.jsonl"


def check_entry_schema(entry) -> list:
    """1エントリの問題点を文字列のリストで返す(問題なしなら空リスト)。"""
    if not isinstance(entry, dict):
        return [f"エントリがオブジェクトではない({type(entry).__name__})"]
    problems = []
    for field, expected in REQUIRED_FIELDS.items():
        if field not in entry:
            problems.append(f"'{field}' が欠落")
            continue
        value = entry[field]
        # bool は int のサブクラスなので、index/timestamp に True が入る誤りを別途弾く
        if isinstance(value, bool) or not isinstance(value, expected):
            problems.append(f"'{field}' の型が不正({type(value).__name__})")
    return problems


def scan_log_for_schema_violations(log_path: Path = None):
    """ログが無ければ None、あれば (総エントリ数, [(行番号, 問題点リスト)]) を返す。"""
    log_path = Path(log_path) if log_path is not None else DEFAULT_LOG_PATH
    if not log_path.exists():
        return None
    total, violations = 0, []
    with open(log_path, "r", encoding="utf-8") as f:
        for lineno, line in enumerate(f, 1):
            if not line.strip():
                continue
            total += 1
            try:
                entry = json.loads(line)
            except json.JSONDecodeError:
                # JSONとして読めない行は audit_log_format_integrity の責務だが、
                # 必須項目を満たしていないことには変わりないので数える。
                violations.append((lineno, ["JSONとして解析できない"]))
                continue
            problems = check_entry_schema(entry)
            if problems:
                violations.append((lineno, problems))
    return total, violations


def main():
    result = scan_log_for_schema_violations()
    if result is None:
        report_not_applicable(NAME, "監査チェーン未生成のため検査対象なし(生成前なのか消失したのかは本検査では判別できない)。")
        return
    total, violations = result
    if violations:
        report_fail(NAME, f"{total}件中{len(violations)}件のエントリに必須項目の欠落・型不正があります。",
                    evidence={"violations": [f"{l}行目: {', '.join(p)}" for l, p in violations[:20]]})
    report_pass(NAME, f"{total}件の監査ログエントリが全て必須項目を満たしています。")


if __name__ == "__main__":
    main()
