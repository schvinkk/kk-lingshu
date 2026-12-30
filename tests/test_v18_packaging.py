"""v0.18：面向用户的使用说明、输入契约模板与分发包装测试（不联网）。"""
from __future__ import annotations

import json
from pathlib import Path

from lingshu.cli import main as cli_main
from lingshu.rx.core import check_formulas, load_formulas

ROOT = Path(__file__).resolve().parents[1]


def test_contract_template_parses_cleanly():
    tpl = ROOT / "examples" / "处方模板.csv"
    assert tpl.exists()
    df = load_formulas(tpl)
    assert df["formula_id"].nunique() == 3
    assert len(df) == 17
    assert set(df["formula_name"]) == {"示例方一", "示例方二", "示例方三"}
    # 炮制与药名联合：甘草 + 炙 → 炙甘草
    assert "炙甘草" in set(df["herb"])
    assert "甘草" not in set(df["herb"])
    # 剂量单位：g 正常保留；片不强行换算为克
    row_huangqi = df[df["herb"] == "黄芪"].iloc[0]
    assert float(row_huangqi["dose"]) == 30.0
    row_jiang = df[df["herb"] == "生姜"].iloc[0]
    assert row_jiang["dose"] is None or str(row_jiang["dose"]) == "nan"
    res = check_formulas(tpl)
    assert res["n_formulas"] == 3 and res["n_herbs"] == 13 and res["n_records"] == 17
    assert res["has_dose"] is True and res["n_dose_records"] == 16
    # 契约列名不应被当成药名
    assert not res["suspicious_herbs"]
    assert "DEMO01" not in res["herbs"] and "佐" not in res["herbs"]


def test_name_grouping_and_unit_conversion(tmp_path: Path):
    p = tmp_path / "处方.csv"
    p.write_text(
        "prescription_name,herb_name,dose,unit,processing\n"
        "测试方,黄芪,500,mg,\n"
        "测试方,甘草,6,g,炙\n"
        "测试方,薄荷,3,片,\n",
        encoding="utf-8",
    )
    df = load_formulas(p)
    # 无编号列时按方名聚合，而不是把每行当一首方
    assert df["formula_id"].nunique() == 1
    assert str(df["formula_id"].iloc[0]) == "F001"
    doses = dict(zip(df["herb"], df["dose"]))
    assert abs(float(doses["黄芪"]) - 0.5) < 1e-9
    assert float(doses["炙甘草"]) == 6.0
    assert doses["薄荷"] is None or str(doses["薄荷"]) == "nan"


def test_rx_check_cli_json_on_template(capsys):
    tpl = ROOT / "examples" / "处方模板.csv"
    rc = cli_main(["rx", "check", "--input", str(tpl), "--json"])
    assert rc == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["n_formulas"] == 3
    assert payload["n_records"] == 17
    assert payload["suspicious_herbs"] == []


def test_user_guide_and_readme_entry():
    guide = ROOT / "使用说明.md"
    assert guide.exists()
    text = guide.read_text(encoding="utf-8")
    for heading in ["## 1. 安装", "## 2. 五分钟跑通示例", "## 3. 用自己的数据",
                    "## 4. 输出怎么读", "## 5. 把项目交给 AI 时怎么用",
                    "## 6. 常见问题（FAQ）", "## 7. 命令速查表", "## 8. 科研使用边界"]:
        assert heading in text, heading
    assert "示例模板" in text and "examples/处方模板.csv" in text
    assert "lingshu study" in text and "lingshu rx normalize" in text
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    assert "使用说明.md" in readme
    # 示例疾病靶点文件存在且含基因符号
    genes = ROOT / "examples" / "疾病靶点示例.txt"
    assert genes.exists() and "IL6" in genes.read_text(encoding="utf-8")
    # 一键安装脚本存在
    assert (ROOT / "scripts" / "install.sh").exists()
    assert (ROOT / "scripts" / "install.ps1").exists()