"""v0.32.0 · 自检加固：UI 新增 ⑩ 论文反向核查 / ⑪ 开放获取 页签与 doctor 可选依赖检查。"""
from __future__ import annotations

import base64
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ui_has_papercheck_and_oa_tabs():
    src = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    for key in ("tabPAPERCHECK", "panelPAPERCHECK", "runPapercheck()", "/api/papercheck",
                "_handle_papercheck", "papercheck: 'panelPAPERCHECK'",
                "tabPAPERCHECK').classList.toggle", "⑩ 论文反向核查",
                "tabOA", "panelOA", "runOa()", "/api/oa", "_handle_oa",
                "oa: 'panelOA'", "tabOA').classList.toggle", "⑪ 开放获取"):
        assert key in src, key


def test_handle_papercheck_ok_and_errors(monkeypatch, tmp_path):
    from lingshu import ui as ui_mod

    monkeypatch.setattr(ui_mod, "OUT_ROOT", tmp_path / "ui_out")
    (tmp_path / "ui_out").mkdir()
    h = object.__new__(ui_mod.Handler)
    cap = {}
    h._json = lambda obj, code=200: cap.update(obj)  # type: ignore[method-assign]
    text = "PPI 网络包含 76 个节点、328 条边，平均节点度数为 8.75。\n"
    body = {"filename": "demo.md", "file_base64": "data:text/plain;base64," + base64.b64encode(text.encode()).decode()}
    h._handle_papercheck(body)
    assert cap["ok"] is True and cap["grade"] == "B" and cap["score"] < 100, cap
    assert cap["report_url"].endswith("反向核查报告.html") and cap["docx_url"] and cap["csv_url"]
    out = tmp_path / "ui_out" / cap["name"]
    assert (out / "反向核查报告.html").exists() and (out / "反向核查明细.csv").exists()

    cap.clear()
    h._handle_papercheck({})
    assert cap["ok"] is False and "请先选择论文文件" in cap["error"]
    cap.clear()
    h._handle_papercheck({"filename": "x.exe", "file_base64": "abc"})
    assert cap["ok"] is False and "不支持" in cap["error"]


def test_handle_oa_ok_and_errors(monkeypatch, tmp_path):
    from lingshu import ui as ui_mod
    from lingshu.oa import lookup as oa_lookup

    monkeypatch.setattr(ui_mod, "OUT_ROOT", tmp_path / "ui_out")
    (tmp_path / "ui_out").mkdir()
    orig = oa_lookup._get_json
    oa_lookup._get_json = lambda url, timeout=20: {
        "id": "https://openalex.org/W1", "display_name": "OA paper", "doi": "https://doi.org/10.1000/oa1",
        "publication_year": 2023, "open_access": {"is_oa": True, "oa_status": "gold"},
        "best_oa_location": {"pdf_url": "https://example.org/a.pdf", "landing_page_url": "https://example.org/a",
                             "license": "cc-by", "source": {"display_name": "J"}}, "locations": []}
    try:
        h = object.__new__(ui_mod.Handler)
        cap = {}
        h._json = lambda obj, code=200: cap.update(obj)  # type: ignore[method-assign]
        h._handle_oa({"dois": ["10.1000/oa1"]})
    finally:
        oa_lookup._get_json = orig
    assert cap["ok"] is True, cap
    assert cap["report_url"].endswith("开放获取报告.html") and cap["csv_url"]
    out = tmp_path / "ui_out" / cap["name"]
    assert (out / "开放获取报告.html").exists() and "https://example.org/a.pdf" in (out / "开放获取清单.csv").read_text(encoding="utf-8-sig")

    cap.clear()
    h._handle_oa({})
    assert cap["ok"] is False and "至少一个 DOI" in cap["error"]
    cap.clear()
    h._handle_oa({"filename": "x.exe", "file_base64": "abc"})
    assert cap["ok"] is False and "不支持" in cap["error"]


def test_doctor_reports_optional_deps():
    from lingshu.cli import build_parser, cmd_doctor

    args = build_parser().parse_args(["doctor"])
    rc = cmd_doctor(args)
    assert rc in (0, 2)  # 网络相关检查可能失败，但函数不应抛异常
