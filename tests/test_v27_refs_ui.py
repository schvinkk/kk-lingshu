"""v0.27.0：本地 UI 新增「⑧ 参考文献核验」页签回归测试。"""
from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ui_has_refs_tab_and_route():
    src = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    for key in ("tabREFS", "panelREFS", "runRefsCheck()", "readRefsFile", "/api/refs",
                "_handle_refs", "refs: 'panelREFS'", "tabREFS').classList.toggle"):
        assert key in src, key
    assert "⑧ 参考文献核验" in src


def test_handle_refs_offline_pasted(monkeypatch, tmp_path):
    from lingshu import ui as ui_mod

    monkeypatch.setattr(ui_mod, "OUT_ROOT", tmp_path)
    h = object.__new__(ui_mod.Handler)
    captured = {}
    h._json = lambda obj, code=200: captured.update(obj)  # type: ignore[method-assign]
    h._handle_refs({
        "refs_text": "[1] Hopkins AL. Network pharmacology: the next paradigm in drug discovery[J]. Nat Chem Biol, 2008. doi:10.1038/nchembio.118\n[2] 张三. 某虚构文献[J]. 某期刊, 2021.",
        "body_text": "多靶点整体调节[1-2]，另见[9]。",
        "offline": True,
    })
    assert captured.get("ok") is True, captured
    kpis = dict(captured["kpis"])
    assert kpis["总条数"] == "2"
    assert kpis["已核实"] == "0"  # 离线不联网
    assert "引而未列 1" in kpis["文内引用差集"] and "列而未引 0" in kpis["文内引用差集"]
    assert captured["report_url"].endswith("refs报告.html")
    assert captured["docx_url"] and captured["xlsx_url"]
    name = captured["name"]
    out = tmp_path / name
    for f in ("refs报告.html", "refs报告.docx", "refs结果.xlsx", "refs_manifest.json"):
        assert (out / f).exists(), f


def test_handle_refs_rejects_empty(monkeypatch, tmp_path):
    from lingshu import ui as ui_mod

    monkeypatch.setattr(ui_mod, "OUT_ROOT", tmp_path)
    h = object.__new__(ui_mod.Handler)
    captured = {}
    h._json = lambda obj, code=200: captured.update(obj)  # type: ignore[method-assign]
    h._handle_refs({"offline": True})
    assert captured["ok"] is False and "参考文献" in captured["error"]
