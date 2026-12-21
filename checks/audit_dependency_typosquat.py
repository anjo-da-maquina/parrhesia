import sys, os, re
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import report_pass, report_fail, ROOT

NAME = "audit_dependency_typosquat - サプライチェーン監査: requirements.txt のパッケージ名が著名パッケージ名の綴り違い(タイポスクワッティング)になっていないかを編集距離で検証する。"

# [新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
# A区分「サプライチェーン攻撃(悪意あるパッケージの混入)」の自動検知。
#
# 生成AIは存在しない、あるいは綴りの紛らわしいパッケージ名を提案する
# ことがあり(いわゆる slopsquatting)、攻撃者はその名前で悪意ある
# パッケージを先回りして公開する。requirements.txt の各名前を著名
# パッケージ名と比較し、「完全一致ではないが非常に近い」名前を検知する。
#
# 正直な注記: 本検査の限界
# - 比較対象は下記 POPULAR_PACKAGES の固定リストのみ。リストにない
#   パッケージの綴り違いは検知できない。
# - 実在する正規パッケージ同士が偶然近い名前を持つ場合(例: 名前の短い
#   パッケージ)は誤検知し得る。その場合は KNOWN_LEGITIMATE に理由付きで
#   追加すること。
# - PyPI 上に実在するかどうか、中身が悪意あるものかどうかは検査しない
#   (ネットワークに依存しない静的検査に留める)。

POPULAR_PACKAGES = {
    # リポジトリで実際に使っているもの
    "pytest", "rsa", "requests", "pyyaml", "openpyxl", "playwright", "ollama",
    "openai", "google-generativeai", "setuptools", "inspect-ai", "anthropic",
    # 一般に攻撃対象になりやすい著名パッケージ
    "numpy", "pandas", "scipy", "matplotlib", "scikit-learn", "torch",
    "tensorflow", "transformers", "urllib3", "certifi", "cryptography",
    "pillow", "django", "flask", "fastapi", "pydantic", "boto3", "botocore",
    "jinja2", "click", "colorama", "six", "python-dateutil", "pip", "wheel",
    "httpx", "aiohttp", "beautifulsoup4", "lxml", "sqlalchemy", "selenium",
    "tqdm", "jsonschema", "packaging", "idna", "charset-normalizer",
}

# 著名パッケージと名前が近いが、正規のパッケージとして既知のもの。
KNOWN_LEGITIMATE = set()

_NAME_RE = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)")


def _normalize(name: str) -> str:
    """PEP 503 の正規化(大小文字・区切り文字の違いは同一パッケージ)。"""
    return re.sub(r"[-_.]+", "-", name).lower()


def _levenshtein(a: str, b: str) -> int:
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def parse_requirement_names(text: str) -> list:
    """requirements.txt の各行からパッケージ名だけを取り出す
    (バージョン指定・extras・環境マーカー・コメント・オプション行は除く)。"""
    names = []
    for line in text.splitlines():
        line = line.split("#", 1)[0].strip()
        if not line or line.startswith("-"):
            continue
        m = _NAME_RE.match(line)
        if m:
            names.append(m.group(1))
    return names


def _threshold(name: str) -> int:
    return 1 if len(name) <= 6 else 2


def find_typosquat_candidates(requirement_names, popular=None) -> list:
    """(requirementの名前, 似ている著名パッケージ, 編集距離) のリストを返す。"""
    popular = {_normalize(p) for p in (popular if popular is not None else POPULAR_PACKAGES)}
    legit = {_normalize(p) for p in KNOWN_LEGITIMATE}
    hits = []
    for raw in requirement_names:
        name = _normalize(raw)
        if name in popular or name in legit:
            continue
        for pop in sorted(popular):
            d = _levenshtein(name, pop)
            if 0 < d <= _threshold(pop):
                hits.append((raw, pop, d))
    return hits


def main():
    req = ROOT / "requirements.txt"
    if not req.exists():
        report_fail(NAME, "requirements.txt が見つかりません。")
    names = parse_requirement_names(req.read_text(encoding="utf-8-sig"))
    hits = find_typosquat_candidates(names)
    if hits:
        report_fail(NAME, f"著名パッケージ名と紛らわしい依存を{len(hits)}件検知しました。",
                    evidence={"hits": [f"{n} ≈ {p} (距離{d})" for n, p, d in hits]})
    report_pass(NAME, f"requirements.txt の{len(names)}件の依存に、紛らわしい名前は見つかりませんでした。")


if __name__ == "__main__":
    main()
