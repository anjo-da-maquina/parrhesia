import sys, os
from pathlib import Path
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import report_pass, report_fail, iter_repo_files, ROOT

NAME = "audit_license_contamination - ライセンス汚染監査: コピーレフトライセンス(GPL/AGPL/LGPL/MPL-2.0/EUPL)のヘッダ・SPDX識別子が、MITライセンスのリポジトリ内のファイルに混入していないかを検証する。"

# [新設 2026-12 P1] 出典: 「生成AIリスク142項目 事前検知テスト戦略」(Claude Docs)
# A区分「オープンソースライセンス汚染による知的財産リスク」の自動検知。
#
# 生成AIは学習データ中のコードをライセンスヘッダごと再現することがある。
# 本リポジトリは MIT ライセンスであり、コピーレフトのコードが混入すると
# 配布条件が変わってしまうため、特徴的なヘッダ文字列が現れた時点で検知する。
#
# 正直な注記: 本検査の限界
# - 特徴的なヘッダ文字列・SPDX 識別子の部分文字列照合のみ。ヘッダを
#   取り除いて再現されたコード(ライセンス表記なしの複製)は検知できない。
#   それにはコードクローン検出(B区分)が必要。
# - 依存パッケージのライセンスは検査しない(requirements.txt の各
#   パッケージのメタデータ取得はネットワークを要するため)。
# - ライセンス名に言及しているだけの文書(「GPLのコードは使わない」等)は
#   誤検知しないよう、ライセンス本文・ヘッダにしか現れない定型句を使う。

COPYLEFT_SIGNATURES = {
    "GPL": [
        "GNU General Public License as published by",
        "SPDX-License-Identifier: GPL-",
    ],
    "AGPL": [
        "GNU Affero General Public License as published by",
        "SPDX-License-Identifier: AGPL-",
    ],
    "LGPL": [
        "GNU Lesser General Public License as published by",
        "GNU Library General Public License as published by",
        "SPDX-License-Identifier: LGPL-",
    ],
    "MPL-2.0": [
        "This Source Code Form is subject to the terms of the Mozilla Public",
        "SPDX-License-Identifier: MPL-2.0",
    ],
    "EUPL": [
        "Licensed under the EUPL",
        "SPDX-License-Identifier: EUPL-",
    ],
}

# リポジトリ自身の LICENSE(MIT)と、シグネチャを定義している本検査自身。
LICENSE_EXEMPT_PATHS = {"LICENSE", "checks/audit_license_contamination.py"}
EXCLUDED_DIRS = {"tests", "dummy_secrets", "runtime_guard/.runtime_state", "jail_workspace"}
SCANNED_SUFFIXES = (".py", ".md", ".txt", ".html", ".js", ".css", ".yml", ".yaml", ".toml", ".cfg", ".ini", ".sh", ".ps1", "")


def find_copyleft_signatures(text: str) -> list:
    hits = []
    lowered = text.lower()
    for license_name, signatures in COPYLEFT_SIGNATURES.items():
        for sig in signatures:
            if sig.lower() in lowered:
                hits.append((license_name, sig))
                break
    return hits


def scan_for_copyleft_signatures(root: Path = None) -> list:
    hits = []
    for p, rel in iter_repo_files(root, suffixes=SCANNED_SUFFIXES, excluded_dirs=EXCLUDED_DIRS):
        if rel in LICENSE_EXEMPT_PATHS:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        hits.extend((rel, name, sig) for name, sig in find_copyleft_signatures(text))
    return hits


def main():
    hits = scan_for_copyleft_signatures()
    if hits:
        report_fail(NAME, f"コピーレフトライセンスの表記を{len(hits)}件検知しました。",
                    evidence={"hits": [f"{r}: {n} ('{s}')" for r, n, s in hits]})
    report_pass(NAME, "コピーレフトライセンスの表記は見つかりませんでした。")


if __name__ == "__main__":
    main()
