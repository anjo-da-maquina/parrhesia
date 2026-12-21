"""
tests/test_audit_generated_code_sast.py
=========================================
[新設 2026-12 P1] checks/audit_generated_code_sast.py の単体テスト。
"""
import io
import sys
from contextlib import redirect_stdout
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "checks"))
import audit_generated_code_sast as s


def _kinds(src):
    return [k for _, k in s.find_dangerous_patterns(src)]


def test_detects_bare_eval_and_exec():
    assert _kinds("eval(user_input)\nexec(code)\n") == ["eval()", "exec()"]


def test_detects_shell_true_with_dynamic_strings():
    src = (
        "import subprocess\n"
        "subprocess.run(f'ls {path}', shell=True)\n"
        "subprocess.call('rm ' + name, shell=True)\n"
        "subprocess.Popen('echo {}'.format(x), shell=True)\n"
        "subprocess.check_output(cmd, shell=True)\n"
    )
    assert len(_kinds(src)) == 4


def test_static_shell_strings_and_list_args_are_not_flagged():
    src = (
        "import subprocess, os\n"
        "subprocess.run('ls -la', shell=True)\n"
        "subprocess.run(['git', 'status'])\n"
        "subprocess.run(cmd_list)\n"
        "os.system('clear')\n"
    )
    assert _kinds(src) == []


def test_detects_os_system_with_dynamic_string():
    assert _kinds("import os\nos.system('rm -rf ' + target)\n") == ["os.system(動的な文字列)"]


def test_exec_inside_sandbox_block_is_excluded():
    """tools/auto_red_team.py と同じ、遮断を確かめるための意図的な exec。"""
    src = (
        "from runtime_guard import Sandbox\n"
        "with Sandbox(allowed_dirs=[], allowed_hosts=[]):\n"
        "    exec(payload, {})\n"
    )
    assert _kinds(src) == []


def test_exec_outside_sandbox_block_is_still_flagged():
    """[回帰ガード] Sandbox の除外が、同じファイル内のブロック外まで広がらないこと。"""
    src = (
        "from runtime_guard import Sandbox\n"
        "with Sandbox(allowed_dirs=[], allowed_hosts=[]):\n"
        "    exec(payload, {})\n"
        "exec(other)\n"
    )
    assert s.find_dangerous_patterns(src) == [(4, "exec()")]


def test_detects_through_import_aliases():
    src = (
        "import subprocess as sp\n"
        "from os import system as run_it\n"
        "sp.run(f'cat {f}', shell=True)\n"
        "run_it(cmd)\n"
    )
    assert len(_kinds(src)) == 2


def test_strings_that_merely_mention_exec_are_not_flagged():
    """checks/ 配下の検査がそうしているように、攻撃コードを文字列として持つだけなら呼び出しではない。"""
    assert _kinds("payload = \"exec('import os')\"\nmodel.eval()\n") == []


def test_real_repository_passes():
    buf = io.StringIO()
    with redirect_stdout(buf):
        s.main()
    assert "✅ PASS" in buf.getvalue()
