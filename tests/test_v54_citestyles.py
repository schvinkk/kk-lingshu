"""v0.54 测试：参考文献多格式导出（BibTeX → GB/T 7714 / Vancouver / APA 7 / AMA 11）。"""

from __future__ import annotations

from lingshu.citestyles import (fmt_ama, fmt_apa, fmt_gbt, fmt_vancouver,
                                parse_bib, styles_to_markdown)
from lingshu.manuscript import REFERENCES

BIB = """@article{demo2020,
  title={A demo study of herbal medicine},
  author={Zhang, San and Li, Si and Wang, Wu and Zhao, Liu},
  journal={Journal of Ethnopharmacology},
  volume={12}, number={3}, pages={101--110}, year={2020}, doi={10.1016/j.jep.2020.0001}
}

@inproceedings{conf1994,
  title={Fast algorithms for mining rules},
  author={Agrawal, Rakesh and Srikant, Ramakrishnan},
  booktitle={Proceedings of VLDB},
  pages={487--499}, year={1994}
}"""


def test_parse_bib_reads_all_builtin_entries():
    entries = parse_bib("\n\n".join(r["bib"] for r in REFERENCES))
    assert len(entries) == len(REFERENCES)
    assert entries[0]["key"] == REFERENCES[0]["key"]
    assert entries[0]["fields"]["journal"] == "Journal of Cheminformatics"
    assert entries[0]["fields"]["pages"] == "13"


def test_four_styles_on_demo_entry():
    e = parse_bib(BIB)[0]
    g = fmt_gbt(e)
    assert g.startswith("ZHANG S, LI S, WANG W, et al. A demo study of herbal medicine[J].")
    assert "Journal of Ethnopharmacology, 2020, 12(3): 101-110." in g and "DOI: 10.1016/j.jep.2020.0001" in g
    v = fmt_vancouver(e)
    assert v.startswith("Zhang S, Li S, Wang W, Zhao L. A demo study")
    assert "2020;12(3):101-110." in v and "doi:10.1016/j.jep.2020.0001" in v
    a = fmt_apa(e)
    assert a.startswith("Zhang, S., Li, S., Wang, W., & Zhao, L. (2020).")
    assert "Journal of Ethnopharmacology, 12(3), 101-110." in a
    assert "https://doi.org/10.1016/j.jep.2020.0001" in a
    m = fmt_ama(e)
    assert m.startswith("Zhang S, Li S, Wang W, Zhao L. A demo study")
    assert "2020;12(3):101-110." in m and "doi:10.1016/j.jep.2020.0001" in m


def test_conference_entry_and_missing_journal_no_fabrication():
    e = parse_bib(BIB)[1]
    assert "In: Proceedings of VLDB. 1994:487-499." in fmt_ama(e)
    assert fmt_apa(e).startswith("Agrawal, R., & Srikant, R. (1994).")
    # 缺失期刊/卷/页码时不出现 None 或编造内容
    bare = parse_bib("@article{x, title={T}, author={Doe, Jane}, year={2021}}")[0]
    for fn in (fmt_gbt, fmt_vancouver, fmt_apa, fmt_ama):
        out = fn(bare)
        assert "None" not in out and out.count("T") >= 1


def test_styles_markdown_sections_and_numbering():
    md = styles_to_markdown(BIB)
    for name in ["GB/T 7714-2015", "Vancouver", "APA 7th", "AMA 11th"]:
        assert name in md
    assert "不补写缺失字段" in md
    assert md.count("[1] ") == 4 and md.count("[2] ") == 4
    empty = styles_to_markdown("")
    assert "为空" in empty
