"""v0.46.0：checkup 在提供 --paper 时默认自动联动 papercheck（可用 --no-papercheck 关闭）+ heritage lib 词表命令。"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from tests.test_v28_checkup import _fake_pack, _good_refs

ROOT = Path(__file__).resolve().parents[1]


def _ms(tmp_path, name):
    return _fake_pack(tmp_path, name=name, refs_summary=_good_refs(),
                      citation={"n_citation_marks": 1, "cited_not_listed": [], "listed_not_cited": []})


def test_checkup_auto_runs_papercheck_when_paper_given(tmp_path):
    from lingshu.checkup import run_checkup
    ms = _ms(tmp_path, "ms_auto")
    paper = tmp_path / "bad.md"
    paper.write_text("# 研究\n\n筛选成分时以概率 ≥0.5 为阈值；后文又以概率 ≥0.8 为阈值。\n", encoding="utf-8")
    res = run_checkup(ms, out_dir=ms / "终检", paper=paper)
    assert res["papercheck"] is not None
    assert res["meta"]["papercheck"] is True
    assert any(it["group"] == "papercheck" and it["status"] == "FAIL" for it in res["items"])


def test_checkup_no_papercheck_can_disable(tmp_path):
    from lingshu.checkup import run_checkup
    ms = _ms(tmp_path, "ms_off")
    paper = tmp_path / "p.md"
    paper.write_text("# 研究\n\n共纳入 120 例患者。\n", encoding="utf-8")
    res = run_checkup(ms, out_dir=ms / "终检", paper=paper, papercheck=False)
    assert res["papercheck"] is None
    assert res["meta"]["papercheck"] is False
    assert any(it["group"] == "papercheck" and it["status"] == "SKIP" for it in res["items"])


def test_cli_no_papercheck_flag(tmp_path, capsys):
    from lingshu.cli import main
    ms = _ms(tmp_path, "ms_cli_auto")
    paper = tmp_path / "p.md"
    paper.write_text("# 研究\n\n共纳入 120 例患者。\n", encoding="utf-8")
    code = main(["checkup", "--manuscript", str(ms), "--paper", str(paper), "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 0 and out["papercheck"] is not None, out
    import tempfile
    ms2 = _ms(tmp_path, "ms_cli_off")
    code2 = main(["checkup", "--manuscript", str(ms2), "--paper", str(paper), "--no-papercheck", "--json"])
    out2 = json.loads(capsys.readouterr().out)
    assert code2 == 0 and out2["papercheck"] is None


def test_heritage_lib_json_and_text():
    r = subprocess.run([sys.executable, "-m", "lingshu.cli", "heritage", "lib", "--json"],
                       cwd=str(ROOT), capture_output=True, text=True, env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin", "LINGSHU_TEST_MODE": "1"})
    d = json.loads(r.stdout)
    assert len(d["systems"]) == 15 and "国家级" in d["levels"] and any("名古屋" in x for x in d["legal_refs"])
    assert "category_hint" in d and "授权使用" in d["authorization"] and "濒危" in d["inheritance"]
    r2 = subprocess.run([sys.executable, "-m", "lingshu.cli", "heritage", "lib"],
                        cwd=str(ROOT), capture_output=True, text=True, env={"PYTHONPATH": str(ROOT), "PATH": "/usr/bin:/bin", "LINGSHU_TEST_MODE": "1"})
    assert "15 个" in r2.stdout and "不构成法律意见" in r2.stdout
