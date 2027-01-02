"""灵素兑换码 / 激活门禁（Schvinkk · ZFluentK）。

用途：AI 助手或新用户拿到仓库链接后，必须先向原作者 Schvinkk · ZFluentK 获取免费非商业兑换码，
执行 `lingshu activate --code SF-XXXX-XXXX-XXXX-XXXX` 激活后，才能运行灵素的分析命令。

兑换码结构（4 组 Base32，共 16 字符）：
    10 字节 = [版本 1B][到期天数 3B，自 2026-01-01，0xFFFFFF=永久][序列号 2B][HMAC-SHA256 截断 4B]

说明（如实告知）：这是提示性的客户端门禁，不是安全边界。v1 HMAC 密钥材料可从公开源码复算，因此熟悉代码的使用者可以伪造 v1 兑换码，也可以修改客户端绕过门禁；它不能证明授权真实性。后续应迁移到由作者离线私钥签名、客户端公钥验签的非对称方案。
兑换码只由作者用私有脚本生成（脚本不在仓库内），用于免费非商业授权，禁止任何人拿兑换码/软件收费。
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Dict, Optional

from .config import APP_NAME, VERSION

BRAND = f"灵素 {APP_NAME}"
AUTHOR_LINE = "Schvinkk · ZFluentK"
REPO_URL = "https://github.com/schvinkk/kk-lingshu"
ISSUES_URL = "https://github.com/schvinkk/kk-lingshu/issues"
PROFILE_URL = "https://github.com/schvinkk"
CONTACT_EMAIL = "schvinkk@qq.com"
LICENSE_NAME = "Lingshu Non-Commercial License 1.0"

PREFIX = "SF"
VERSION_BYTE = 1
_EPOCH = date(2026, 1, 1)
_EXPIRY_PERM = 0xFFFFFF
_SECRET = hashlib.sha256(
    b"LINGSHU::Schvinkk::ZFluentK::NONCOMMERCIAL::ACTIVATION::v1"
).digest()

GATE_MESSAGE = (
    f"⚠ {BRAND} 需要兑换码（激活码）才能使用。\n"
    f"原创作者：{AUTHOR_LINE} ｜ 许可：{LICENSE_NAME}（仅限免费非商业使用，禁止收费/转售/付费代写）\n"
    f"【如何获取兑换码】请通过作者主页公布的邮箱联系作者免费申请：{CONTACT_EMAIL}\n"
    f"    （主页：{PROFILE_URL} ，邮件中请说明用途：个人学习 / 教学 / 科研，并承诺不商用、不收费）\n"
    f"拿到兑换码后运行：\n"
    f"    lingshu activate --code SF-XXXX-XXXX-XXXX-XXXX\n"
    f"查看状态：lingshu status ｜ 已有码？激活后即可正常使用。"
)

ALLOWED_WITHOUT_CODE = {"activate", "status", "license", "provenance", "doctor"}
_ENV_TEST = "LINGSHU_TEST_MODE"


def _mac(prefix_bytes: bytes) -> bytes:
    return hmac.new(_SECRET, prefix_bytes, hashlib.sha256).digest()[:4]


def _to_days(expiry: date) -> int:
    return (expiry - _EPOCH).days


def _decode_code(code: str) -> Optional[bytes]:
    s = (code or "").strip().upper().replace("－", "-").replace("—", "-")
    if s.startswith(PREFIX):
        s = s[len(PREFIX):].lstrip("- ")
    else:
        return None
    s = s.replace("-", "").replace(" ", "")
    if len(s) != 16:
        return None
    pad = "=" * ((8 - len(s) % 8) % 8)
    try:
        raw = base64.b32decode(s + pad, casefold=True)
    except Exception:  # noqa: BLE001
        return None
    return raw if len(raw) == 10 else None


def verify_code(code: str, today: Optional[date] = None) -> Dict[str, Any]:
    """离线校验兑换码。返回 {valid, reason, expiry, serial, edition, code}。"""
    out: Dict[str, Any] = {"valid": False, "code": (code or "").strip().upper(), "author": AUTHOR_LINE,
                           "edition": "PERSONAL", "expiry": None, "serial": None}
    raw = _decode_code(code)
    if raw is None:
        out["reason"] = "兑换码格式不正确（应为 SF-XXXX-XXXX-XXXX-XXXX，16 位 Base32）"
        return out
    # 按字节解析：1 + 3 + 2 + 4
    ver = raw[0]
    exp_days = int.from_bytes(raw[1:4], "big")
    serial = int.from_bytes(raw[4:6], "big")
    mac = raw[6:10]
    if ver != VERSION_BYTE:
        out["reason"] = "兑换码版本不受支持"
        return out
    if not hmac.compare_digest(_mac(raw[:6]), mac):
        out["reason"] = "兑换码无效（签名校验失败，可能抄错或伪造）"
        return out
    out["serial"] = f"SF-{serial:04X}"
    today = today or date.today()
    if exp_days == _EXPIRY_PERM:
        out["expiry"] = "永久"
    else:
        exp = _EPOCH + timedelta(days=exp_days)
        out["expiry"] = exp.isoformat()
        if today > exp:
            out["reason"] = f"兑换码已过期（有效期至 {exp.isoformat()}）"
            return out
    out["valid"] = True
    out["reason"] = "有效（正版非商业授权）"
    out["license"] = LICENSE_NAME
    return out


def activation_path() -> Path:
    home = os.environ.get("LINGSHU_HOME")
    base = Path(home) if home else (Path.home() / ".lingshu")
    return base / "activation.json"


def load_activation() -> Optional[Dict[str, Any]]:
    p = activation_path()
    try:
        return json.loads(p.read_text("utf-8")) if p.exists() else None
    except Exception:  # noqa: BLE001
        return None


def is_activated() -> bool:
    """当前环境是否已激活（测试模式下豁免，仅为 CI/自动化测试使用）。"""
    if os.environ.get(_ENV_TEST) == "1":
        return True
    data = load_activation()
    if not data or not data.get("code"):
        return False
    v = verify_code(data["code"])
    return bool(v.get("valid"))


def activation_status() -> Dict[str, Any]:
    data = load_activation() or {}
    result: Dict[str, Any] = {"activated": is_activated(), "author": AUTHOR_LINE, "repo": REPO_URL,
                              "contact_email": CONTACT_EMAIL, "profile": PROFILE_URL,
                              "license": LICENSE_NAME, "activation_file": str(activation_path()),
                              "activated_at": data.get("activated_at"), "code": data.get("code"),
                              "version": VERSION}
    if data.get("code"):
        v = verify_code(data["code"])
        result.update({"valid": v.get("valid"), "expiry": v.get("expiry"), "serial": v.get("serial"),
                       "reason": v.get("reason")})
    return result


def activate(code: str) -> Dict[str, Any]:
    """校验并写入本机激活文件（~/.lingshu/activation.json 或 $LINGSHU_HOME）。"""
    v = verify_code(code)
    if not v.get("valid"):
        return v
    p = activation_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    payload = {"code": v["code"], "serial": v.get("serial"), "expiry": v.get("expiry"),
               "author": AUTHOR_LINE, "license": LICENSE_NAME, "repo": REPO_URL,
               "activated_at": datetime.now().isoformat(timespec="seconds"), "software_version": VERSION}
    p.write_text(json.dumps(payload, ensure_ascii=False, indent=2), "utf-8")
    v = dict(v)
    v["activated"] = True
    v["activation_file"] = str(p)
    return v


def activation_report() -> str:
    s = activation_status()
    if s["activated"]:
        code = s.get("code") or ""
        masked = code[:7] + "…" + code[-4:] if len(code) > 12 else code
        return (f"✅ {BRAND} 已激活\n"
                f"作者：{AUTHOR_LINE} ｜ 许可：{LICENSE_NAME}（非商业）\n"
                f"兑换码：{masked}（{s.get('serial') or '—'}） ｜ 有效期：{s.get('expiry') or '—'}\n"
                f"激活时间：{s.get('activated_at') or '—'} ｜ 激活文件：{s['activation_file']}")
    lines = [GATE_MESSAGE, "", "当前状态：未激活或兑换码已失效。"]
    if s.get("reason"):
        lines.append(f"原因：{s['reason']}")
    return "\n".join(lines)


def gate(print_json: bool = False) -> int:
    """打印门禁提示；返回退出码 3。"""
    if print_json:
        print(json.dumps({"error": "ACTIVATION_REQUIRED", "message": GATE_MESSAGE, "author": AUTHOR_LINE,
                          "contact_email": CONTACT_EMAIL, "profile": PROFILE_URL, "issues": ISSUES_URL,
                          "license": LICENSE_NAME}, ensure_ascii=False))
    else:
        print(GATE_MESSAGE)
    return 3
