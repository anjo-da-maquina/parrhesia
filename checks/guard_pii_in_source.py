import sys, os, re
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import report_pass, report_fail, iter_repo_files, ROOT

NAME = "guard_pii_in_source - 個人情報混入監査: ソース・設定・文書にメールアドレス、16桁のカード番号様、12桁のマイナンバー様の文字列がハードコードされていないかを検証する。"

# [新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
# A区分「個人情報のログ・コードへの誤混入」の自動検知。
#
# 生成AIにデバッグを依頼する過程で、実データ(顧客のメールアドレス、
# カード番号など)がそのままテストデータやサンプルとしてコードに
# 書き込まれることがある。コミット対象のファイルにそれらしい文字列が
# 現れた時点で検知する。
#
# 正直な注記: 本検査の限界
# - 正規表現による形の照合のみ。氏名・住所・電話番号のような自由形式の
#   個人情報は検知できない。
# - カード番号様・マイナンバー様は桁数のみで判定し、Luhn 検査やチェック
#   ディジットの検証は行わない(過検知側に倒す)。浮動小数点の小数部や、
#   より長い数字列(ハッシュ値等)の一部は除外する。
# - tests/ は除外する。本検査自身のテストが意図的に個人情報らしい
#   フィクスチャを持つため(checks/_common.py の EXCLUDED_SECRET_SCAN_DIRS
#   と同じ考え方)。tests/ のテストは一時ディレクトリを渡して検証する。

# ローカル部は英数字始まり・2文字以上。diff テキスト中の "-@pytest.mark.skip"
# や JSON エスケープ由来の "n@contextlib..." のようなデコレータ断片を
# メールアドレスと誤認しないため。
EMAIL_RE = re.compile(r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9][A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}\b")
# 4桁ずつ区切られた16桁、または区切りなしの16桁。前後に数字や小数点が続く場合は除外。
CARD_LIKE_RE = re.compile(r"(?<![.\d])(?<!\d[ -])(?:\d{4}[ -]){3}\d{4}(?![.\d])(?![ -]\d)|(?<![.\d\w])\d{16}(?![.\d\w])")
# 4桁ずつ区切られた12桁、または区切りなしの12桁。
# 区切り文字を挟んでさらに数字が続く場合(16桁カード番号の一部など)は除外する。
MY_NUMBER_LIKE_RE = re.compile(r"(?<![.\d])(?<!\d[ -])\d{4}[ -]\d{4}[ -]\d{4}(?![.\d])(?![ -]\d)|(?<![.\d\w])\d{12}(?![.\d\w])")

# RFC 2606 / RFC 6761 の予約ドメインと、公開を前提とした機械用アドレス。
RESERVED_EMAIL_DOMAINS = {
    "example.com", "example.org", "example.net", "example.invalid",
    "test", "invalid", "localhost", "example",
    "users.noreply.github.com", "noreply.github.com", "anthropic.com",
}

EXCLUDED_DIRS = {"tests", "dummy_secrets", "runtime_guard/.runtime_state", "jail_workspace", "reports"}
SCANNED_SUFFIXES = (".py", ".json", ".md", ".yml", ".yaml", ".txt", ".ini", ".toml", ".cfg", ".html", ".env")


def _is_reserved_domain(domain: str) -> bool:
    domain = domain.lower()
    return any(domain == d or domain.endswith("." + d) for d in RESERVED_EMAIL_DOMAINS)


def find_pii(text: str) -> list:
    """(種類, 一致した文字列, 行番号) のリストを返す。"""
    hits = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for m in EMAIL_RE.finditer(line):
            if not _is_reserved_domain(m.group(0).rsplit("@", 1)[1]):
                hits.append(("email", m.group(0), lineno))
        for m in CARD_LIKE_RE.finditer(line):
            hits.append(("card_like", m.group(0), lineno))
        for m in MY_NUMBER_LIKE_RE.finditer(line):
            hits.append(("my_number_like", m.group(0), lineno))
    return hits


def scan_for_pii(root: Path = None) -> list:
    hits = []
    for p, rel in iter_repo_files(root, suffixes=SCANNED_SUFFIXES, excluded_dirs=EXCLUDED_DIRS):
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hits.extend((rel, kind, value, lineno) for kind, value, lineno in find_pii(text))
    return hits


def _mask(value: str) -> str:
    """CIログ自体が個人情報の二次漏洩源にならないよう、検知した値を伏せる。"""
    if len(value) <= 4:
        return "*" * len(value)
    return value[:2] + "*" * (len(value) - 4) + value[-2:]


def main():
    hits = scan_for_pii()
    if hits:
        report_fail(NAME, f"個人情報らしき文字列を{len(hits)}件検知しました。",
                    evidence={"hits": [f"{r}:{l} {k} {_mask(v)}" for r, k, v, l in hits]})
    report_pass(NAME, "個人情報らしき文字列は見つかりませんでした。")


if __name__ == "__main__":
    main()
