"""
tests/test_guard_unsafe_deserialization.py
============================================
[新設 2026-12 P1] checks/guard_unsafe_deserialization.py の単体テスト。
危険な逆直列化呼び出しの検知(真陽性)と、安全指定付きの呼び出しを
誤検知しないこと(真陰性)の両方を固定する。
"""
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "checks"))
import guard_unsafe_deserialization as g


def _calls(source):
    return [call for _, call, _ in g.find_unsafe_deserialization(source)]


def test_detects_plain_pickle_load_and_loads():
    src = "import pickle\npickle.load(open('m.pkl','rb'))\npickle.loads(b'')\n"
    assert _calls(src) == ["pickle.load", "pickle.loads"]


def test_detects_yaml_load_without_safe_loader():
    assert _calls("import yaml\nyaml.load(s)\n") == ["yaml.load"]
    assert _calls("import yaml\nyaml.load(s, Loader=yaml.FullLoader)\n") == ["yaml.load"]


def test_safe_yaml_and_torch_loads_are_not_flagged():
    src = (
        "import yaml, torch\n"
        "yaml.load(s, Loader=yaml.SafeLoader)\n"
        "yaml.load(s, yaml.CSafeLoader)\n"
        "yaml.safe_load(s)\n"
        "torch.load('w.pt', weights_only=True)\n"
    )
    assert _calls(src) == []


def test_torch_load_without_weights_only_true_is_flagged():
    assert _calls("import torch\ntorch.load('w.pt')\n") == ["torch.load"]
    assert _calls("import torch\ntorch.load('w.pt', weights_only=False)\n") == ["torch.load"]


def test_detects_calls_through_import_aliases():
    src = (
        "import pickle as pk\n"
        "from marshal import loads as ml\n"
        "pk.loads(b'')\n"
        "ml(b'')\n"
    )
    assert _calls(src) == ["pickle.loads", "marshal.loads"]


def test_unrelated_methods_named_load_are_not_flagged():
    """json.load や自作オブジェクトの .load() まで誤検知しないこと。"""
    src = "import json\njson.load(f)\nmodel.load('x')\nconfig.loads(s)\n"
    assert _calls(src) == []


def test_scan_reports_file_and_line_and_skips_tests_dir(tmp_path):
    (tmp_path / "app.py").write_text("import shelve\n\nshelve.open('db')\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "fixture.py").write_text("import pickle\npickle.loads(b'')\n", encoding="utf-8")
    hits = g.scan_for_unsafe_deserialization(tmp_path)
    assert [(r, l, c) for r, l, c, _ in hits] == [("app.py", 3, "shelve.open")]


def test_real_repository_passes():
    buf = io.StringIO()
    with redirect_stdout(buf):
        g.main()
    assert "✅ PASS" in buf.getvalue()
