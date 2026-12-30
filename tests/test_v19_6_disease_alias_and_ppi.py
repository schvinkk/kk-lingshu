"""v0.19.6 新增：疾病名别名解析、STRING 名称核对、KEGG 通路分类、multipart 缓存键。

这些测试全部**不联网**：
* 疾病别名表是本地 CSV；
* STRING 名称核对只测"解析文本"的逻辑，请求层用假函数替代；
* KEGG 层级用注入的字典；
* 缓存键只做纯函数比较。
"""

from __future__ import annotations

import pandas as pd

from lingshu.sources import disease_alias, genesets
from lingshu.cache import _key


# --------------------------------------------------------------------------- #
# 1. 疾病别名
# --------------------------------------------------------------------------- #
def test_disease_alias_covers_mafld_and_chinese_names():
    for q in ("MAFLD", "mafld", "脂肪肝", "非酒精性脂肪性肝病", "代谢相关脂肪性肝病"):
        hit = disease_alias.lookup(q)
        assert hit is not None, q
        assert hit["id"] == "EFO_1001248", (q, hit)
    # 缩写与全称都要指向同一糖尿病条目
    assert disease_alias.lookup("T2DM")["id"] == disease_alias.lookup("2型糖尿病")["id"]


def test_disease_alias_normalizes_hyphen_and_parentheses():
    assert disease_alias.normalize("Metabolic Dysfunction–Associated Fatty Liver Disease") == \
        "metabolic dysfunction associated fatty liver disease"
    # 括号内的限定语会被剥掉（"非酒精性脂肪性肝病（NAFLD）" 这类写法很常见）
    assert disease_alias.normalize("脂肪肝（非酒精性）") == "脂肪肝"
    # 别名表只收"缩写/中文/旧称"；长英文正式名留给 Open Targets 全文检索（见 resolve_disease）
    assert disease_alias.lookup("metabolic dysfunction-associated fatty liver disease") is None
    assert disease_alias.lookup("代谢功能障碍相关脂肪性肝病")["id"] == "EFO_1001248"


def test_disease_alias_unknown_returns_suggestions_not_guess():
    assert disease_alias.lookup("围绝经期综合征") is None
    # 未收录病名不允许硬凑："干燥综合征"不算合理候选
    assert "围绝经期综合征" not in " ".join(disease_alias.suggestions("围绝经期综合征"))


# --------------------------------------------------------------------------- #
# 2. STRING 名称核对 + PPI 裁剪
# --------------------------------------------------------------------------- #
def test_string_mapping_flags_symbol_mismatch(monkeypatch):
    from lingshu.sources import string as string_mod

    payload = (
        "queryIndex\tstringId\tncbiTaxonId\ttaxonName\tpreferredName\tannotation\n"
        "0\t9606.ENSP00000228606\t9606\tHomo sapiens\tCYP27B1\tx\n"
        "1\t9606.ENSP00000295897\t9606\tHomo sapiens\tALB\tx\n"
    )
    monkeypatch.setattr(string_mod, "fetch", lambda *a, **k: payload)
    df = string_mod.mapping(["VDR", "ALB"])
    assert len(df) == 2
    bad = df[~df["exact"]]
    assert bad["query"].tolist() == ["VDR"]
    assert bad["preferredName"].tolist() == ["CYP27B1"]


def test_ppi_edges_filtered_to_shared_targets():
    """不在交集靶点里的 STRING 节点必须被裁掉（否则网络会混入无关蛋白）。"""
    edges = pd.DataFrame(
        {
            "preferredName_A": ["IL6", "IL6", "COL18A1"],
            "preferredName_B": ["TNF", "COL18A1", "MMP2"],
            "score": [0.9, 0.5, 0.8],
            "score_norm": [0.9, 0.5, 0.8],
        }
    )
    allowed = {"IL6", "TNF"}
    mask = edges["preferredName_A"].str.upper().isin(allowed) & edges["preferredName_B"].str.upper().isin(allowed)
    kept = edges[mask]
    assert len(kept) == 1
    assert set(kept["preferredName_B"]) == {"TNF"}


# --------------------------------------------------------------------------- #
# 3. KEGG 通路分类标注
# --------------------------------------------------------------------------- #
def test_kegg_class_annotation_marks_infectious_but_not_core_pathways(monkeypatch):
    fake = {
        "hsa05417": ("Human Diseases", "Cardiovascular disease"),
        "hsa04932": ("Human Diseases", "Endocrine and metabolic disease"),
        "hsa05144": ("Human Diseases", "Infectious disease: parasitic"),
        "hsa04151": ("Environmental Information Processing", "Signal transduction"),
    }
    monkeypatch.setattr(genesets, "kegg_class_map", lambda refresh=False: fake)
    df = pd.DataFrame(
        {
            "category": ["KEGG"] * 4,
            "id": ["hsa05417", "hsa04932", "hsa05144", "hsa04151"],
            "description": ["Lipid and atherosclerosis", "Non-alcoholic fatty liver disease", "Malaria", "PI3K-Akt signaling pathway"],
        }
    )
    out = genesets.annotate_kegg_class(df)
    assert list(out["interpret_caution"]) == [False, False, True, False]
    assert out.loc[out["id"] == "hsa04151", "pathway_class"].iloc[0] == "Environmental Information Processing"
    # 疾病相关但属于研究适应症的通路（脂肪肝、动脉粥样硬化）不能被误标
    assert out.loc[out["id"] == "hsa04932", "interpret_caution"].iloc[0] == False  # noqa: E712


# --------------------------------------------------------------------------- #
# 4. multipart 表单进入缓存键
# --------------------------------------------------------------------------- #
def test_cache_key_separates_multipart_payloads():
    a = _key("https://x/addList", None, None, files={"list": "A\nB"})
    b = _key("https://x/addList", None, None, files={"list": "A\nC"})
    assert a != b
    assert a == _key("https://x/addList", None, None, files={"list": "A\nB"})
