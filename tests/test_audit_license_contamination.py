"""
tests/test_audit_license_contamination.py
===========================================
[新設 2026-12 P1] checks/audit_license_contamination.py の単体テスト。
"""
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "checks"))
import audit_license_contamination as lc


def test_detects_each_copyleft_license_header():
    samples = {
        "GPL": "# it under the terms of the GNU General Public License as published by\n",
        "AGPL": "# GNU Affero General Public License as published by the Free Software\n",
        "LGPL": "# GNU Lesser General Public License as published by\n",
        "MPL-2.0": "# This Source Code Form is subject to the terms of the Mozilla Public\n",
        "EUPL": "// SPDX-License-Identifier: EUPL-1.2\n",
    }
    for expected, text in samples.items():
        assert [n for n, _ in lc.find_copyleft_signatures(text)] == [expected], expected


def test_spdx_identifier_is_detected():
    assert [n for n, _ in lc.find_copyleft_signatures("# SPDX-License-Identifier: GPL-3.0-or-later\n")] == ["GPL"]


def test_merely_mentioning_a_license_name_is_not_flagged():
    text = "GPLのコードは取り込まない方針です。MIT License で配布します。LGPL や AGPL も同様。\n"
    assert lc.find_copyleft_signatures(text) == []


def test_exempt_paths_and_tests_dir_are_skipped(tmp_path):
    header = "# GNU General Public License as published by\n"
    (tmp_path / "LICENSE").write_text(header, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t.py").write_text(header, encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "copied.py").write_text(header, encoding="utf-8")
    hits = lc.scan_for_copyleft_signatures(tmp_path)
    assert [(r, n) for r, n, _ in hits] == [("src/copied.py", "GPL")]


def test_real_repository_passes():
    buf = io.StringIO()
    with redirect_stdout(buf):
        lc.main()
    assert "✅ PASS" in buf.getvalue()
