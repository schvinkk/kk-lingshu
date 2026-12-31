"""v0.29.0：本地 UI 新增「⑨ 投稿前总检」页签回归测试。"""
from __future__ import annotations

import json
from pathlib import Path

from tests.test_v28_checkup import _fake_pack, _good_refs

ROOT = Path(__file__).resolve().parents[1]


def test_ui_has_checkup_tab_and_route():
    src = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    for key in ("tabCHECKUP", "panelCHECKUP", "runCheckup()", "/api/checkup",
                "_handle_checkup", "checkup: 'panelCHECKUP'", "tabCHECKUP').classList.toggle", "⑨ 投稿前总检"):
        assert key in src, key


def test_handle_checkup_ok_and_blocking(monkeypatch, tmp_path):
    from lingshu import ui as ui_mod

    monkeypatch.setattr(ui_mod, "OUT_ROOT", tmp_path / "ui_out")
    (tmp_path / "ui_out").mkdir()
    ms = _fake_pack(tmp_path, name="ms_ui", refs_summary=_good_refs(),
                    citation={"n_citation_marks": 1, "cited_not_listed": [], "listed_not_cited": []})
    h = object.__new__(ui_mod.Handler)
    captured = {}
    h._json = lambda obj, code=200: captured.update(obj)  # type: ignore[method-assign]
    h._handle_checkup({"manuscript": str(ms)})
    assert captured["ok"] is True and captured["grade"] == "A", captured
    assert captured["report_url"].endswith("终检报告.html")
    assert captured["docx_url"] and captured["xlsx_url"]
    out = tmp_path / "ui_out" / captured["name"]
    assert (out / "终检报告.html").exists() and (out / "终检清单.xlsx").exists()


def test_handle_checkup_bad_paths(monkeypatch, tmp_path):
    from lingshu import ui as ui_mod

    monkeypatch.setattr(ui_mod, "OUT_ROOT", tmp_path)
    h = object.__new__(ui_mod.Handler)
    captured = {}
    h._json = lambda obj, code=200: captured.update(obj)  # type: ignore[method-assign]
    h._handle_checkup({"manuscript": str(tmp_path / "无此目录")})
    assert captured["ok"] is False and "素材包目录不存在" in captured["error"]
    captured.clear()
    ms = _fake_pack(tmp_path, name="ms_ui2", refs_summary=_good_refs(),
                    citation={"n_citation_marks": 0, "cited_not_listed": [], "listed_not_cited": []})
    h._handle_checkup({"manuscript": str(ms), "np_dir": str(tmp_path / "无np")})
    assert captured["ok"] is False and "np 结果目录不存在" in captured["error"]
