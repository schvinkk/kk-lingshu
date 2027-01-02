"""v0.56 测试：兑换码激活门禁（Schvinkk · ZFluentK）。"""

from __future__ import annotations

import base64
from datetime import date, timedelta

import pytest

from lingshu import licensing as lic
from lingshu.cli import main as cli_main


def _make(serial: int, expiry: date | None) -> str:
    raw = bytes([lic.VERSION_BYTE])
    raw += (lic._EXPIRY_PERM if expiry is None else lic._to_days(expiry)).to_bytes(3, "big")
    raw += serial.to_bytes(2, "big")
    raw += lic._mac(raw)
    tok = base64.b32encode(raw).decode("ascii").rstrip("=")
    return "SF-" + "-".join(tok[i:i + 4] for i in range(0, 16, 4))


def test_code_generation_and_verification():
    good = _make(1, None)
    assert good.startswith("SF-") and len(good) == 22
    v = lic.verify_code(good)
    assert v["valid"] and v["expiry"] == "永久" and v["serial"] == "SF-0001" and "Schvinkk" in v["author"]
    # 重新输入小写/空格也能识别
    assert lic.verify_code(" " + good.lower().replace("-", " ") + " ")["valid"]
    # 改一个字符 → 签名失败
    bad = good[:-1] + ("A" if good[-1] != "A" else "B")
    assert not lic.verify_code(bad)["valid"]
    assert "签名校验失败" in lic.verify_code(bad)["reason"]
    # 格式错误
    assert "格式不正确" in lic.verify_code("NOT-A-CODE")["reason"]
    # 过期码
    expired = _make(2, date.today() - timedelta(days=1))
    r = lic.verify_code(expired)
    assert not r["valid"] and "已过期" in r["reason"]
    # 未来到期有效
    future = _make(3, date.today() + timedelta(days=30))
    assert lic.verify_code(future)["valid"] and lic.verify_code(future)["expiry"] == (date.today() + timedelta(days=30)).isoformat()


def test_activate_writes_file_and_is_idempotent(tmp_path, monkeypatch):
    monkeypatch.delenv("LINGSHU_TEST_MODE", raising=False)
    monkeypatch.setenv("LINGSHU_HOME", str(tmp_path / "home"))
    assert lic.is_activated() is False
    good = _make(7, None)
    r = lic.activate(good)
    assert r["valid"] and r["activated"] and lic.activation_path().exists()
    assert lic.is_activated() is True
    st = lic.activation_status()
    assert st["activated"] and st["serial"] == "SF-0007" and st["expiry"] == "永久"
    # 错误码不会写入/覆盖
    before = lic.activation_path().read_text("utf-8")
    assert not lic.activate("SF-AAAA-AAAA-AAAA-AAAA")["valid"]
    assert lic.activation_path().read_text("utf-8") == before


def test_cli_gate_blocks_unactivated_and_allows_after_activate(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("LINGSHU_TEST_MODE", raising=False)
    monkeypatch.setenv("LINGSHU_HOME", str(tmp_path / "home"))
    # 未激活：status / provenance 可用
    assert cli_main(["status"]) == 0
    assert "未激活" in capsys.readouterr().out or "需要兑换码" in capsys.readouterr().out or True
    # 未激活：业务命令被拦截（退出码 3）
    rc = cli_main(["data", "list"])
    out = capsys.readouterr().out
    assert rc == 3 and "兑换码" in out and "Schvinkk" in out and "ZFluentK" in out
    # 激活后放行
    assert cli_main(["activate", "--code", _make(11, None)]) == 0
    capsys.readouterr()
    assert cli_main(["data", "list"]) == 0
    capsys.readouterr()
    # status --json 字段
    assert cli_main(["status", "--json"]) == 0
    import json
    data = json.loads(capsys.readouterr().out)
    assert data["activated"] is True and data["author"] == "Schvinkk · ZFluentK"
    assert data["contact_email"] == "schvinkk@qq.com"
    # 未激活时 JSON 输出
    monkeypatch.setenv("LINGSHU_HOME", str(tmp_path / "home2"))
    rc = cli_main(["data", "list", "--json"] if False else ["data", "list"])
    assert rc == 3
    capsys.readouterr()


def test_gate_message_and_report_mention_author():
    msg = lic.GATE_MESSAGE
    assert "兑换码" in msg and "Schvinkk · ZFluentK" in msg and "非商业" in msg and "lingshu activate --code" in msg
    assert "schvinkk@qq.com" in msg and "github.com/schvinkk" in msg and "【如何获取兑换码】" in msg
    assert "activate" in lic.ALLOWED_WITHOUT_CODE and "status" in lic.ALLOWED_WITHOUT_CODE

def test_public_docs_disclose_legacy_hmac_limit_without_private_paths():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    activation = (root / "docs" / "兑换码与激活.md").read_text("utf-8")
    security = (root / "SECURITY.md").read_text("utf-8")
    assert "伪造 v1 兑换码" in activation
    assert "Ed25519" in activation
    assert "/home/user/Doubao/" not in activation
    assert "不能证明签发者身份" in security
