"""v0.37.0：民族医药英文名 / heritage 与 ethnic 联动（--from-ethnic）/ OA 正规获取途径。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]


def test_ethnic_systems_have_english_names():
    from lingshu.ethnic_medicine.vocab import SYSTEMS
    for k in ("tibetan", "mongolian", "uyghur", "dai", "miao", "zhuang", "yao", "korean", "kazakh"):
        assert SYSTEMS[k].get("en"), k
    assert "Tibetan" in SYSTEMS["tibetan"]["en"] and "Sasang" in SYSTEMS["korean"]["en"]


def test_ethnic_lib_json_contains_en(capsys):
    from lingshu.ethnic_medicine.cli import cmd_lib

    class A:  # noqa: D106
        json = True
    cmd_lib(A())
    rows = json.loads(capsys.readouterr().out)
    by = {r["system"]: r for r in rows}
    assert by["miao"]["en"] == "Miao medicine" and by["yao"]["en"] == "Yao medicine"


def _eth_xlsx(tmp_path):
    p = tmp_path / "eth.xlsx"
    pd.DataFrame([
        {"record_id": "T1", "system": "tibetan", "disease_name_native": "示例病名甲", "syndrome_name_native": "隆病",
         "theoretical_framework": "rlung", "formula_name_native": "示例方甲", "source_text": "《四部医典》示例占位",
         "recorder": "t", "reviewer": "t", "term_standard_version": "待核实"},
        {"record_id": "Z1", "system": "zhuang", "disease_name_native": "示例病名乙", "syndrome_name_native": "",
         "theoretical_framework": "三道两路|毒虚致病", "formula_name_native": "", "source_text": "",
         "recorder": "t", "reviewer": "t", "term_standard_version": "待核实"},
    ]).to_excel(p, index=False, sheet_name="记录表")
    return p


def test_heritage_from_ethnic_converts_and_audits(tmp_path):
    from lingshu.heritage import from_ethnic, run_heritage
    p = _eth_xlsx(tmp_path)
    reg = from_ethnic(p)
    rows = reg["records"]
    assert len(rows) == 2
    assert rows[0]["system"] == "藏医" and rows[0]["category"] == "民族医药传统知识"
    assert rows[0]["source"].startswith("《四部医典》") and rows[0]["authorization"] == "待确认"
    assert "示例方甲" in rows[0]["name"] and rows[1]["system"] == "壮医"
    res = run_heritage(records=rows, out_dir=tmp_path / "out", source=reg["source"])
    rules = [f["rule"] for f in res["findings"]]
    assert "授权与惠益分享" in rules and "来源出处" in rules
    assert Path(res["files"]["html"]).exists() and res["meta"]["format"] == "records"


def test_cli_heritage_from_ethnic(tmp_path, capsys):
    from lingshu.cli import build_parser, cmd_heritage
    p = _eth_xlsx(tmp_path)
    args = build_parser().parse_args(["heritage", "run", "--from-ethnic", str(p), "--out", str(tmp_path / "o"), "--json"])
    rc = cmd_heritage(args)
    out = json.loads(capsys.readouterr().out)
    assert out["stats"]["n_total"] == 2 and "files" in out
    assert rc in (0, 2)


def test_oa_report_adds_retrieval_guides_when_closed(tmp_path, monkeypatch):
    from lingshu.oa import lookup as L
    from lingshu.oa import run_oa
    monkeypatch.setattr(L, "_cache_enabled", lambda: False)

    def fake(url, timeout=20):
        return {}

    monkeypatch.setattr(L, "_get_json", fake)
    refs = tmp_path / "r.txt"
    refs.write_text("1. 某中文论文. 中国中药杂志, 2024. doi:10.1000/cn1\n", encoding="utf-8")
    res = run_oa(refs, out_dir=tmp_path / "oa", pause=0)
    assert res.get("retrieval_guides") and any("NSTL" in g["channel"] for g in res["retrieval_guides"])
    md = Path(res["files"]["md"]).read_text("utf-8")
    html = Path(res["files"]["html"]).read_text("utf-8")
    assert "正规获取途径" in md and "国家科技图书文献中心" in md
    assert "正规获取途径" in html and "ncpssd.org" in html
    assert "retrieval_guides" in Path(res["files"]["json"]).read_text("utf-8")
