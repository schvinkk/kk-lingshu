"""v0.49.0：疾病名规范层、papercheck 第 17 类规则「缩写首现未定义」、study 学位层次档位。"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

from lingshu.cli import build_parser
from lingshu.disease_names import abbrev_issues, full_display, lookup
from lingshu.manuscript import _Doc, _np_section
from lingshu.papercheck.checks import check_abbrev_first_use, run_checks
from lingshu.papercheck.reader import PaperDoc
from lingshu.report import methods_zh
from lingshu.study import LEVEL_PRESETS, _level_coverage_md, normalize_level

ROOT = Path(__file__).resolve().parents[1]


def _doc(t):
    return PaperDoc(path="x", text=t, paragraphs=[], tables=[])


def test_full_display_and_lookup():
    assert full_display("MAFLD") == "代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）"
    assert full_display("代谢相关脂肪性肝病").endswith("，MAFLD）")
    assert full_display("DPN") == "糖尿病周围神经病变（diabetic peripheral neuropathy，DPN）"
    assert lookup("mAfld")["abbr"] == "MAFLD"
    # 查不到的原样返回
    assert full_display("不存在的病名XYZ") == "不存在的病名XYZ"


def test_abbrev_issues_levels():
    good = "代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）是慢性肝病。MAFLD 常见。"
    assert abbrev_issues(good) == []
    bad = "以 Open Targets 检索 MAFLD 靶点。后文：代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）。"
    r = abbrev_issues(bad)
    assert len(r) == 1 and r[0]["abbr"] == "MAFLD" and r[0]["level"] == "中" and r[0]["kind"] == "bare"
    cn = "2型糖尿病（T2DM）患者常见。T2DM 需长期管理。"
    r2 = abbrev_issues(cn)
    assert r2 and r2[0]["level"] == "低" and r2[0]["kind"] == "cn_only"
    # 英文标准写法 disease (ABBR) 不报
    assert abbrev_issues("Patients with type 2 diabetes mellitus (T2DM) were enrolled; T2DM is common.") == []


def test_papercheck_rule_17_registered():
    fs = check_abbrev_first_use(_doc("以 Open Targets 检索 MAFLD 靶点。"))
    assert fs and fs[0]["rule"] == "缩写首现未定义" and fs[0]["level"] == "中"
    res = run_checks(_doc("代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）是慢性肝病。"))
    findings = res if isinstance(res, list) else res.get("findings", [])
    assert not [f for f in findings if f.get("rule") == "缩写首现未定义"]
    doc = (ROOT / "docs" / "论文反向核查.md").read_text(encoding="utf-8")
    assert "缩写首现未定义" in doc and "17 类" in doc


def test_methods_zh_uses_canonical_disease_name():
    ctx = {
        "herbs": ["三七"], "disease": "MAFLD", "pack_source": "SymMap",
        "counts": {"n_compounds": 3, "n_disease_targets": 100, "n_shared": 5},
        "params": {"ob": 30},
        "screen_text_zh": "按口服生物利用度 OB ≥ 30% 筛选活性成分，共获得活性成分 3 个。",
        "disease_source": "Open Targets Platform", "retrieved_date": "2026-01-01",
        "disease_resolution": {"method": "灵素疾病别名表", "query": "MAFLD", "matched_alias": "MAFLD",
                               "name_cn": "代谢相关脂肪性肝病", "resolved_id": "EFO_1001248",
                               "resolved_name": "non-alcoholic fatty liver", "note": "映射测试"},
    }
    txt = methods_zh(ctx)
    assert "代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）" in txt
    assert "疾病「MAFLD」" not in txt
    assert "匹配到别名「MAFLD」" in txt


def test_manuscript_np_methods_disease_and_dl(tmp_path):
    np_dir = tmp_path / "np"
    (np_dir / "tables").mkdir(parents=True)
    pd.DataFrame([{"compound_id": "C1", "name": "三七皂苷R1", "cid": "1", "ob": 50}]).to_csv(
        np_dir / "tables" / "compounds.csv", index=False)
    man = {
        "version": "0.49.0",
        "params": {"ob": 30, "dl": 0.18, "disease_max_targets": 1200},
        "counts": {"n_compounds": 1, "n_target_genes": 10, "n_disease_targets": 100, "n_shared": 5},
        "disease_resolution": {"name_cn": "代谢相关脂肪性肝病", "query": "MAFLD",
                               "resolved_id": "EFO_1001248", "resolved_name": "non-alcoholic fatty liver"},
        "data_sources": [{"source": "SymMap", "retrieved_at": "2026-01-01"}],
    }
    (np_dir / "run_manifest.json").write_text(json.dumps(man, ensure_ascii=False), encoding="utf-8")
    d = _Doc()
    _np_section(d, np_dir, {"figures": [], "tables": []})
    md = d.to_markdown()
    assert "代谢相关脂肪性肝病（metabolic dysfunction-associated fatty liver disease，MAFLD）" in md
    assert "未施加 DL 筛选" in md
    assert "类药性 DL ≥ 0.18 筛选" not in md


def test_study_levels_and_coverage():
    p = build_parser()
    a = p.parse_args(["study", "--level", "phd", "--out", "x"])
    assert a.level == "phd" and a.dock is None and a.top_genes is None
    assert normalize_level("硕士") == "master" and normalize_level(None) is None
    assert LEVEL_PRESETS["master"]["dock"] is True and LEVEL_PRESETS["bachelor"]["dock"] is False
    assert LEVEL_PRESETS["phd"]["top_genes"] == 8
    steps = [{"step": "网络药理学", "status": "完成", "detail": "", "output": ""},
             {"step": "参数敏感性", "status": "完成", "detail": "", "output": ""},
             {"step": "网络邻近度", "status": "完成", "detail": "", "output": ""},
             {"step": "分子对接", "status": "完成", "detail": "", "output": ""}]
    md = "\n".join(_level_coverage_md("master", steps, {"executed": False, "pairs": 3}, {"x": 1}))
    assert "未达到硕士层次" in md and "仅生成输入" in md
    md2 = "\n".join(_level_coverage_md("master", steps, {"executed": True, "pairs": 3}, {"x": 1}))
    assert "已达到硕士层次" in md2
