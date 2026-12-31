"""v0.36.0：民族医药体系扩展（9 体系）+ 文化资源保护模块（heritage）+ UI ⑫ 页签。"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_new_ethnic_systems_registered_and_normalized():
    from lingshu.ethnic_medicine.vocab import SYSTEMS, normalize_framework, framework_terms
    for s in ("miao", "zhuang", "yao", "korean", "kazakh"):
        assert s in SYSTEMS and SYSTEMS[s]["frameworks"], s
    assert normalize_framework("miao", "冷病|热病") == ["cold_disease", "heat_disease"]
    assert normalize_framework("zhuang", "三道两路") == ["three_dao_two_lu"]
    assert normalize_framework("korean", "少阳人") == ["shaoyang"]
    assert normalize_framework("kazakh", "六元") == ["six_yuan"]
    assert "gu_dao" in framework_terms("zhuang") and "taiyang" in framework_terms("korean")


def test_ethnic_contract_blocks_tcm_words_and_accepts_new_system(tmp_path):
    from lingshu.ethnic_medicine import read_ethnic, validate
    import pandas as pd
    p = tmp_path / "eth.xlsx"
    pd.DataFrame([
        {"record_id": "M1", "system": "miao", "disease_name_native": "示例病名", "syndrome_name_native": "冷病",
         "theoretical_framework": "冷病", "formula_name_native": "示例方", "source_text": "示例占位", "recorder": "t",
         "reviewer": "t", "term_standard_version": "待核实"},
        {"record_id": "M2", "system": "miao", "disease_name_native": "示例病名", "syndrome_name_native": "",
         "theoretical_framework": "寒", "formula_name_native": "示例方", "source_text": "示例占位", "recorder": "t",
         "reviewer": "t", "term_standard_version": "待核实"},
    ]).to_excel(p, index=False, sheet_name="记录表")
    data = read_ethnic(p)
    c = validate(data)
    codes = [i.code for i in c.issues]
    assert "CONTROLLED_VOCAB_VIOLATION" in codes, codes
    assert not any(i.code == "SYSTEM_REQUIRED" for i in c.issues)


def test_heritage_template_placeholder_detected_and_blocked(tmp_path):
    from lingshu.heritage import write_template, run_heritage
    t = write_template(tmp_path / "tpl")
    for k in ("xlsx", "csv", "readme"):
        assert Path(t[k]).exists()
    res = run_heritage(t["xlsx"], out_dir=tmp_path / "out")
    assert res["stats"]["n_real"] == 0 and res["stats"]["n_placeholder"] == 3
    assert res["grade"] == "C" and res["ok"] is False
    assert any(f["rule"] == "无真实登记" and f["level"] == "阻断" for f in res["findings"])


def test_heritage_audit_rules_and_reports(tmp_path):
    from lingshu.heritage import run_heritage
    import csv as _csv
    csvp = tmp_path / "reg.csv"
    rows = [
        ["R1", "某技艺A", "民族医药技艺", "藏医", "云南", "省级", "", "某政府公告第X批", "授权使用", "活跃", "建档记录", ""],
        ["R2", "某产区B", "道地药材产区", "中医", "云南", "国家级", "", "", "公开", "活跃", "", ""],
        ["R3", "某口述知识C", "传统知识", "苗医", "贵州", "未列入", "", "某典籍卷X", "未授权", "濒危", "", "重复"],
        ["R4", "某口述知识C", "传统知识", "苗医", "贵州", "未列入", "", "某典籍卷X", "未授权", "濒危", "", "重复"],
        ["R5", "", "传统知识", "壮医", "广西", "", "", "", "", "", "", ""],
    ]
    with csvp.open("w", encoding="utf-8", newline="") as fh:
        w = _csv.writer(fh)
        w.writerow(["资源编号", "资源名称", "类别", "所属体系或民族", "地区", "保护级别", "名录批次或编号",
                    "来源出处", "授权/许可状态", "传承状态", "保护措施", "备注"])
        w.writerows(rows)
    res = run_heritage(csvp, out_dir=tmp_path / "out")
    rules = [f["rule"] for f in res["findings"]]
    assert "必填缺失" in rules and "来源出处" in rules and "授权与惠益分享" in rules
    assert "保护措施" in rules and "重复登记" in rules
    assert res["counts"]["阻断"] >= 1 and res["grade"] == "C"
    for k in ("md", "html", "docx", "csv", "xlsx", "manifest"):
        assert Path(res["files"][k]).exists(), k
    md = Path(res["files"]["md"]).read_text("utf-8")
    assert "圆桌评审" in md and "与裸 AI 的对比" in md and "不认定" in res["declaration"]


def test_heritage_cli_and_ui_registered():
    from lingshu.cli import build_parser
    ap = build_parser()
    a = ap.parse_args(["heritage", "init", "--project", "/tmp/x"])
    assert a.heritage_cmd == "init"
    b = ap.parse_args(["heritage", "run", "--data", "x.csv", "--json"])
    assert b.heritage_cmd == "run" and b.json is True
    ui = (ROOT / "lingshu" / "ui.py").read_text(encoding="utf-8")
    for key in ("tabHERITAGE", "panelHERITAGE", "runHeritage()", "/api/heritage", "_handle_heritage",
                "heritage: 'panelHERITAGE'"):
        assert key in ui, key
    for opt in ('value="miao"', 'value="zhuang"', 'value="yao"', 'value="korean"', 'value="kazakh"'):
        assert opt in ui, opt


def test_ui_handle_heritage_ok_and_bad(tmp_path, monkeypatch):
    import base64
    from lingshu import ui as ui_mod
    from lingshu.heritage import write_template
    monkeypatch.setattr(ui_mod, "OUT_ROOT", tmp_path / "ui_out")
    (tmp_path / "ui_out").mkdir()
    t = write_template(tmp_path / "tpl")
    b64 = base64.b64encode(Path(t["csv"]).read_bytes()).decode()
    h = object.__new__(ui_mod.Handler)
    cap = {}
    h._json = lambda obj, code=200: cap.update(obj)
    h._handle_heritage({"file_base64": "data:text/csv;base64," + b64, "filename": "reg.csv"})
    assert cap["ok"] is True and cap["grade"] == "C" and cap["report_url"].endswith("文化资源保护报告.html")
    cap.clear()
    h._handle_heritage({})
    assert cap["ok"] is False and "请先选择" in cap["error"]
    cap.clear()
    h._handle_heritage({"file_base64": b64, "filename": "a.pdf"})
    assert cap["ok"] is False and "不支持" in cap["error"]
