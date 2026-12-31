"""orig 模块验收测试：原创性自检（AI 风格自检 + 查重自查 + 改写守恒）。

原则：**用构造的已知答案验证**——AI 腔文本必须显著高于手写文本；逐字复制的段落必须被判重；
改写后数字/英文/引文必须一字不差。
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from lingshu.orig import analyze_style, check_similarity, internal_duplicates, rewrite_text, score_text
from lingshu.orig import suggestions_for
from lingshu.orig.ai_style import TEMPLATE_PHRASES, features_table
from lingshu.orig.cli import cmd_check
from lingshu.orig.text import char_count, read_doc_text, split_paragraphs, split_sentences

AI_TEXT = (
    "近年来，随着中医药事业的不断发展，三七作为重要的药用植物，其栽培技术受到了广泛关注。"
    "综上所述，研究三七的栽培技术具有重要的现实意义。\n\n"
    "首先，合理的施肥可以提高三七的产量。其次，科学的田间管理能够改善三七的品质。"
    "此外，病虫害防治也是不可忽视的重要环节。值得注意的是，三七的生长周期较长，对环境的适应能力较弱。"
    "与此同时，合理的遮阴措施能够有效提高三七皂苷的含量。\n\n"
    "由此可见，优化栽培措施对于提高三七品质具有重要的作用。总的来说，未来的研究应进一步深入探讨三七栽培的生理机制，"
    "为三七产业的可持续发展提供重要的参考依据。综上所述，三七栽培技术的研究具有深远的影响。"
)

HUMAN_TEXT = (
    "2025 年 10 月，我们在云南文山州选取 4 个地块，每地块 3 个重复，共 12 个小区（20 m²）。"
    "CK 施复合肥 30 g/m²，处理组在此基础上于 7 月中旬追施一次有机肥。10 月底采挖根部，"
    "HPLC 测得三七皂苷 Rg1 含量：CK 为 12.4 ± 1.8 mg/g，有机肥组为 14.9 ± 2.1 mg/g（p = 0.031, q = 0.043）。"
    "有机肥组单株根重比 CK 高 18%。不过，本季降雨偏多，土壤含水量可能影响了肥效，明年需要加设排水沟再重复一次。"
)


# ------------------------------------------------------------------ text
def test_split_paragraphs_and_sentences():
    md = "# 标题\n\n第一段一句。第一段二句！\n\n第二段只有一句？\n"
    paras = split_paragraphs(md)
    assert len(paras) == 3 and paras[0] == "# 标题"
    sents = split_sentences(paras[1])
    assert len(sents) == 2 and sents[0].endswith("。") and sents[1].endswith("！")
    assert char_count("三七 Rg1 10 mg") == 6  # 2 个汉字 + 4 个英文/数字词


def test_read_doc_text_md_and_txt(tmp_path):
    f = tmp_path / "a.md"
    f.write_text("# 标题\n\n正文一段。\n", encoding="utf-8")
    t, note = read_doc_text(f)
    assert "正文一段" in t and note == ""
    g = tmp_path / "b.txt"
    g.write_text("纯文本内容", encoding="utf-8")
    t2, _ = read_doc_text(g)
    assert t2 == "纯文本内容"
    t3, note3 = read_doc_text(tmp_path / "不存在.md")
    assert t3 == "" and note3


def test_read_doc_text_docx_roundtrip(tmp_path):
    docx = pytest.importorskip("docx")
    d = docx.Document()
    d.add_paragraph("这是 Word 文档里的第一段。")
    d.add_paragraph("第二段包含数字 42。")
    p = tmp_path / "t.docx"
    d.save(p)
    t, note = read_doc_text(p)
    assert "第一段" in t and "42" in t and note == ""


# ------------------------------------------------------------------ AI 风格
def test_ai_text_scores_much_higher_than_human_text():
    a = analyze_style(AI_TEXT)
    h = analyze_style(HUMAN_TEXT)
    assert a["score"] >= 55 and h["score"] < 30
    assert a["score"] - h["score"] >= 25
    assert a["band"] in ("中偏高", "高") and h["band"] == "低"
    # 模板词确实被抓到，且手写文本模板词为 0
    assert a["stats"]["template_hits"] >= 8
    assert h["stats"]["template_hits"] == 0
    # 具体信息密度：手写文本有数字/单位，远高于 AI 腔
    assert h["stats"]["concrete_density"] > a["stats"]["concrete_density"]


def test_short_text_confidence_low():
    s = score_text("综上所述，本研究具有重要意义。")
    assert s["confidence"] == "low" and "不稳定" in s["band_advice"]
    assert 0 <= s["score"] <= 100


def test_single_paragraph_or_single_sentence_no_false_penalty():
    # 只有一句/一段时，无法判定"均匀度"，该特征风险必须记 0 而不是 1
    s = score_text("2025 年 10 月，我们在文山选取 12 个小区，HPLC 测得 Rg1 为 12.4 mg/g。")
    feats = {f.key: f for f in s["features"]}
    assert feats["burstiness"].risk == 0.0
    assert feats["para_cv"].risk == 0.0
    assert s["score"] < 20


def test_features_have_explainable_fields_and_advice():
    s = analyze_style(AI_TEXT)
    rows = features_table(s["features"])
    assert len(rows) == 8
    for r in rows:
        assert {"key", "label", "value", "risk", "weight", "advice"} <= set(r)
        assert 0.0 <= r["risk"] <= 1.0 and r["weight"] > 0
    # 每个特征都有可执行建议
    assert all(r["advice"] for r in rows)
    # 权重和风险要能复算出总分
    wsum = sum(f.weight for f in s["features"])
    recomputed = sum(f.risk * f.weight for f in s["features"]) / wsum * 100
    assert abs(recomputed - s["score"]) < 0.2


def test_risky_paragraphs_located_for_ai_text():
    s = analyze_style(AI_TEXT)
    assert s["risky_paragraphs"], "AI 腔文本应定位出高风险段落"
    top = s["risky_paragraphs"][0]
    assert top["risk"] >= 55 and top["reasons"] and top["preview"]
    assert any("模板词" in r for r in top["reasons"])


def test_disclaimer_present():
    s = analyze_style(AI_TEXT)
    assert "不能替代" in s["disclaimer"] and "知网" in s["disclaimer"]


# ------------------------------------------------------------------ 查重
def test_similarity_detects_copied_passage():
    copied = "本研究采用田间试验的方法对三七的栽培措施进行分析。首先，选择合适的地块进行试验设计。其次，设置不同的处理组进行比较分析。"
    my = "研究目的\n" + copied + "\n另外还测定了皂苷含量。"
    sim = check_similarity(my, [{"name": "往届论文", "text": copied}], shingle=13)
    assert sim["has_corpus"]
    assert sim["match_ratio"] > 0.6
    assert sim["longest"]["length"] >= 40
    assert sim["spans"] and sim["by_source"].get("往届论文", 0) >= 30


def test_similarity_zero_for_unrelated_text():
    sim = check_similarity(HUMAN_TEXT, [{"name": "无关语料", "text": "光合作用是植物利用光能合成有机物的过程。" * 3}], shingle=13)
    assert sim["has_corpus"] and sim["match_ratio"] == 0.0 and not sim["spans"]


def test_similarity_no_corpus_says_so():
    sim = check_similarity(AI_TEXT, [], shingle=13)
    assert sim["has_corpus"] is False and sim["match_ratio"] == 0.0
    assert "未提供" in sim["note"] or "仅" in sim["note"]


def test_shingle_length_controls_strictness():
    # 只有 20 余字的局部重合：N 设得大判不出来，设得小就判出来
    src = "三七皂苷 Rg1 含量在有机肥组为 14.9 mg/g，明显高于 CK 组，差异有统计学意义。"
    text = "本试验测定了三七皂苷 Rg1 含量在有机肥组为 14.9 mg/g，随后计算了单株根重。"
    c = [{"name": "s", "text": src}]
    strict = check_similarity(text, c, shingle=30)
    loose = check_similarity(text, c, shingle=8)
    assert strict["match_ratio"] == 0.0
    assert loose["match_ratio"] > 0.3


def test_internal_duplicates_flags_repeated_sentence():
    t = "合理的施肥措施能够显著提高三七的产量。本试验于 2025 年 10 月完成。合理的施肥措施能够显著提高三七的产量。"
    d = internal_duplicates(t)
    assert d["n_duplicate_sentences"] == 1
    assert any("合理的施肥" in x["sentence"] for x in d["duplicate_list"])


# ------------------------------------------------------------------ 改写
def test_rewrite_preserves_numbers_latin_and_citations():
    t = ("综上所述，三七皂苷 Rg1 的含量为 14.9 ± 2.1 mg/g（p = 0.031）[12]。"
         "值得注意的是，HPLC 测定条件参照 GB/T 1234-2020。由此可见，该结果非常重要！")
    rw = rewrite_text(t)
    assert rw["protected"]["preserved"] is True
    for token in ("Rg1", "14.9", "2.1", "0.031", "[12]", "HPLC", "GB/T", "1234-2020"):
        assert token in rw["text"]
    assert rw["n_changes"] > 0 and rw["chars_after"] <= rw["chars_before"]
    assert "综上所述" not in rw["text"] and "值得注意的是" not in rw["text"]
    assert rw["reverted"] == []


def test_rewrite_lowers_template_density_and_score():
    rw = rewrite_text(AI_TEXT)
    after = score_text(rw["text"])
    before = score_text(AI_TEXT)
    assert rw["protected"]["preserved"] is True
    assert after["stats"]["template_hits"] < before["stats"]["template_hits"]
    assert after["score"] <= before["score"] - 5


def test_rewrite_reverts_when_protected_token_would_change(monkeypatch):
    import lingshu.orig.rewrite as R
    # 人为构造一个会吃掉数字的危险规则，验证守恒校验能回滚
    monkeypatch.setattr(R, "SUBSTITUTIONS", [("14.9", "15")] + list(R.SUBSTITUTIONS))
    rw = rewrite_text("有机肥组含量为 14.9 mg/g。")
    assert "14.9" in rw["text"] and "15" not in rw["text"]
    assert rw["reverted"], "破坏数字守恒的句子必须被回滚并记录"


def test_rewrite_keeps_headings_and_plain_text_untouched():
    t = "# 标题 第一章\n\n本段没有任何模板词或空泛修饰，只有一句平铺直叙的观察。\n"
    rw = rewrite_text(t)
    assert rw["n_changes"] == 0 and rw["text"] == t


def test_rewrite_splits_overlong_sentence():
    long_sent = ("本研究在 2025 年 7 月于文山州选取 12 个小区开展田间试验；试验设置常规施肥与有机肥两个处理，"
                 "每处理 3 次重复，并于 10 月底统一采挖；随后用 HPLC 测定三七皂苷 Rg1 含量并计算单株根重。")
    rw = rewrite_text(long_sent)
    assert rw["protected"]["preserved"] is True
    assert rw["text"].count("。") >= 2
    assert any(c["type"] == "长句拆分" for c in rw["changes"])


def test_suggestions_cover_style_similarity_and_duplicates():
    style = analyze_style(AI_TEXT + AI_TEXT)  # 重复两遍制造文内重复
    sim = check_similarity(AI_TEXT, [{"name": "语料A", "text": AI_TEXT}], shingle=13)
    dup = internal_duplicates(AI_TEXT + AI_TEXT)
    sug = suggestions_for(style, sim, dup)
    assert len(sug) >= 3
    joined = "\n".join(sug)
    assert "查重" in joined or "重复" in joined


# ------------------------------------------------------------------ 报告与 CLI
def test_cli_check_writes_reports(tmp_path):
    src = tmp_path / "初稿.md"
    src.write_text(AI_TEXT, encoding="utf-8")
    corpus_f = tmp_path / "往届.md"
    corpus_f.write_text("首先，合理的施肥可以提高三七的产量。其次，科学的田间管理能够改善三七的品质。", encoding="utf-8")
    out_dir = tmp_path / "out"
    out = out_dir

    class A:
        text = str(src)
        corpus = [str(corpus_f)]
        shingle = 13
        out = str(out_dir)
        rewrite = False
        json = False

    assert cmd_check(A()) == 0
    md = (out / "原创性自查报告.md").read_text(encoding="utf-8")
    html = (out / "原创性自查报告.html").read_text(encoding="utf-8")
    js = json.loads((out / "orig_report.json").read_text(encoding="utf-8"))
    assert "原创性自查报告" in md and "<html" in html
    assert js["style"]["score"] == analyze_style(AI_TEXT)["score"]
    assert js["similarity"]["match_ratio"] > 0
    assert js["disclaimer"]
    assert not (out / "修订稿.docx").exists()


def test_cli_rewrite_writes_revised_docx(tmp_path):
    src = tmp_path / "初稿.md"
    src.write_text(AI_TEXT, encoding="utf-8")
    out_dir = tmp_path / "out2"
    out = out_dir

    class A:
        text = str(src)
        corpus = []
        shingle = 13
        out = str(out_dir)
        rewrite = True
        json = True

    assert cmd_check(A()) == 0
    assert (out / "修订稿.md").exists()
    assert (out / "修订稿.docx").exists()
    rev = (out / "修订稿.md").read_text(encoding="utf-8")
    assert "综上所述" not in rev
    js = json.loads((out / "orig_report.json").read_text(encoding="utf-8"))
    assert js["rewrite"]["protected"]["preserved"] is True
    assert js["after_style"]["score"] < js["style"]["score"]


def test_cli_check_directory_mode(tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "a.md").write_text(AI_TEXT, encoding="utf-8")
    (d / "b.txt").write_text(HUMAN_TEXT, encoding="utf-8")
    out_dir = tmp_path / "out3"
    out = out_dir

    class A:
        text = str(d)
        corpus = []
        shingle = 13
        out = str(out_dir)
        rewrite = False
        json = False

    assert cmd_check(A()) == 0
    assert (out / "a" / "原创性自查报告.md").exists()
    assert (out / "b" / "原创性自查报告.md").exists()


def test_cli_registered_and_runs_through_main(tmp_path):
    """走真正的入口 lingshu.cli.main(["orig", "check", ...])，确保子命令注册无误。"""
    from lingshu.cli import main
    src = tmp_path / "draft.md"
    src.write_text(AI_TEXT, encoding="utf-8")
    out_dir = tmp_path / "out"
    rc = main(["orig", "check", "--text", str(src), "--out", str(out_dir)])
    assert rc == 0
    assert (out_dir / "原创性自查报告.html").exists()
    rc2 = main(["orig", "rewrite", "--text", str(src), "--out", str(out_dir / "rw")])
    assert rc2 == 0 and (out_dir / "rw" / "修订稿.docx").exists()


def test_template_phrase_list_sane():
    assert "综上所述" in TEMPLATE_PHRASES and "值得注意的是" in TEMPLATE_PHRASES
    assert all(isinstance(p, str) and p.strip() for p in TEMPLATE_PHRASES)
