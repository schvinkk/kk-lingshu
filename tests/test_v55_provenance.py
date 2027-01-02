"""v0.55 测试：非商业许可与原创防伪水印（Schvinkk · ZFluentK / LS-SCHVINKK）。"""

from __future__ import annotations

import json

from lingshu.cli import main as cli_main
from lingshu.provenance import (AUTHOR_LINE, POLICY_LINE, decode_invisible,
                                detect_provenance, encode_invisible, payload,
                                provenance_report, stamp_html, stamp_text)


def test_invisible_roundtrip_and_payload_contains_both_names():
    p = payload()
    assert "Schvinkk+ZFluentK" in p and "kk-lingshu" in p and "NONCOMMERCIAL" in p
    enc = encode_invisible(p)
    assert "\u200b" in enc and "\u200c" in enc and "\u2063" in enc
    assert decode_invisible("前缀" + enc + "后缀") == p
    assert decode_invisible("没有水印") is None


def test_stamp_text_visible_invisible_and_idempotent():
    s = stamp_text("# 报告\n\n正文")
    assert POLICY_LINE in s and "Schvinkk · ZFluentK" in s and "LS-SCHVINKK" in s
    assert decode_invisible(s) == payload()
    assert stamp_text(s) == s  # 幂等
    assert stamp_text("# x", visible=False).count("LS-SCHVINKK") == 0
    assert decode_invisible(stamp_text("# x", visible=False)) == payload()


def test_stamp_html_and_detect(tmp_path):
    html = "<html><head><title>t</title></head><body><p>内容</p></body></html>"
    out = stamp_html(html)
    assert 'name="generator"' in out and "LINGSHU-PROVENANCE" in out and 'data-provenance="LS-SCHVINKK"' in out
    assert "Schvinkk" in out and "ZFluentK" in out and "禁止收费" in out
    assert stamp_html(out) == out
    f = tmp_path / "r.html"; f.write_text(out, encoding="utf-8")
    r = detect_provenance(f)
    assert r["found"] and "正版" in r["verdict"] and r["author"] == "Schvinkk+ZFluentK"


def test_tamper_detection_and_docx_stamp(tmp_path):
    f = tmp_path / "a.md"; f.write_text(stamp_text("# A"), encoding="utf-8")
    r = detect_provenance(f)
    assert r["found"] and r["visible"] and r["invisible"] == payload() and r["version"]
    # 只保留可见标识、去掉不可见水印 → 判定为可能被二次编辑
    stripped = f.read_text("utf-8").replace("\u2063", "")
    g = tmp_path / "b.md"; g.write_text(stripped, encoding="utf-8")
    r2 = detect_provenance(g)
    assert r2["found"] and r2["invisible"] is None and "缺少不可见水印" in r2["verdict"]
    # 彻底去掉标识 → 未检出
    h = tmp_path / "c.md"; h.write_text("# 被洗过的内容\n", encoding="utf-8")
    r3 = detect_provenance(h)
    assert not r3["found"] and "未检出" in r3["verdict"]
    # DOCX 属性 + 文末声明
    try:
        from docx import Document
        from lingshu.provenance import stamp_file
        dp = tmp_path / "d.docx"
        doc = Document(); doc.add_heading("报告", 1); doc.add_paragraph("正文")
        doc.core_properties.author = "研究者甲"
        doc.save(str(dp))
        stamp_file(dp)
        doc2 = Document(str(dp))
        assert doc2.core_properties.author == "研究者甲"  # 软件标识不得覆盖实际研究者署名
        assert "LS-SCHVINKK" in (doc2.core_properties.keywords or "")
        assert "Lingshu v" in (doc2.core_properties.comments or "")
        assert len(doc2.core_properties.comments or "") <= 255
        assert any("Schvinkk · ZFluentK" in x.text for x in doc2.paragraphs)
        r4 = detect_provenance(dp)
        assert r4["found"] and "正版" in r4["verdict"]
    except ImportError:
        pass


def test_cli_provenance(tmp_path, capsys):
    f = tmp_path / "r.md"; f.write_text(stamp_text("# 报告"), encoding="utf-8")
    assert cli_main(["provenance", "--file", str(f), "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["found"] and data["invisible"] == payload()
    g = tmp_path / "plain.md"; g.write_text("# 无标识\n", encoding="utf-8")
    assert cli_main(["provenance", "--file", str(g)]) == 2
    assert "未检出" in provenance_report(g)
    assert "Schvinkk" in AUTHOR_LINE
    assert cli_main(["provenance", "--file", str(tmp_path / "缺失.md")]) == 2
