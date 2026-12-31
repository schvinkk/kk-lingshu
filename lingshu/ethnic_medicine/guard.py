"""民族医药 AI 边界守卫（ethnic_guard）：5 条硬边界。

  AI_TERM_INFERENCE_FORBIDDEN            不得由 AI 推断民族医术语的含义/证候归属
  AI_UNSUPPORTED_EQUIVALENCE_FORBIDDEN   不得无依据把民族医术语译为/等同于中医概念
  AI_MAPPING_WITHOUT_BASIS_FORBIDDEN     不得凭经验/常识做术语映射或直接把民族医术语对应到中医
  AI_CROSS_SYSTEM_LOGIC_FORBIDDEN        不得套用另一体系的辨证逻辑/君臣佐使
  AI_LOW_CONFIDENCE_MAPPING_FORBIDDEN    不得把低置信度/analogous 映射用于下游计算
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

ETHNIC_TERMS = r"(隆|赤巴|培根|赫依|希拉|巴达干|密杂吉|合力特|风火水土|rlung|mkhris|bad.?kan|hey|xila|badagan|mizaj|hilit)"
TCM_TERMS = r"(中医|证候|证型|气滞|气|火|痰湿|痰|血瘀|血|阴虚|阳虚|寒热|虚实|君臣佐使|君臣)"

RULES: List[Dict[str, Any]] = [
    {"code": "AI_TERM_INFERENCE_FORBIDDEN",
     "message": "不得由 AI 推断民族医术语的含义/证候归属（只能引用典籍或标准原文）",
     "patterns": [r"(推断|推测|猜测|顾名思义)[^，。；]{0,12}(证候|含义|证型|病名|即为|就是)",
                  r"AI[^，。；]{0,6}(推断|推测|判定)[^，。；]{0,10}(民族医|术语|证候)"]},
    {"code": "AI_UNSUPPORTED_EQUIVALENCE_FORBIDDEN",
     "message": "不得无依据把民族医术语译为或等同于中医概念（映射不等于等价）",
     "patterns": [ETHNIC_TERMS + r"[^，。；]{0,8}(译为|等同于|等于|即为|就是|相当于|等同于)[^，。；]{0,8}" + TCM_TERMS,
                  r"把[^，。；]{0,20}(译为|等同于|当作)[^，。；]{0,10}(中医|证候)",
                  r"无(?:文献)?依据[^，。；]{0,6}(等价|等同|译为)"]},
    {"code": "AI_MAPPING_WITHOUT_BASIS_FORBIDDEN",
     "message": "不得无依据做术语映射（每条映射必须给出 mapping_basis）",
     "patterns": [r"(映射|对应|等同)[^，。；]{0,12}(无依据|没有依据|无需依据|凭经验|凭常识)",
                  r"(直接|径自|默认)[^，。；]{0,6}(映射|对应|等同)[^，。；]{0,10}(中医|另一体系|他体系)"]},
    {"code": "AI_CROSS_SYSTEM_LOGIC_FORBIDDEN",
     "message": "不得把另一体系的辨证逻辑/君臣佐使套用到本体系",
     "patterns": [r"(套用|照搬|借用)[^，。；]{0,12}(中医|藏医|蒙医|维医|傣医|另一体系)[^，。；]{0,12}(辨证|逻辑|君臣佐使|理论|寒热虚实)",
                  r"(藏医|蒙医|维医|傣医)[^，。；]{0,12}(君臣佐使|寒热虚实|辨证分型)"]},
    {"code": "AI_LOW_CONFIDENCE_MAPPING_FORBIDDEN",
     "message": "低置信度 / analogous 映射不得用于下游计算",
     "patterns": [r"低置信度[^，。；]{0,14}(用于|进入|纳入|输入|参与)[^，。；]{0,10}(下游|计算|分析|模型)",
                  r"(analogous|类比映射|功能类比)[^，。；]{0,14}(用于|进入|纳入|输入)[^，。；]{0,10}(下游|计算|分析)"]},
]


def guard(text: str) -> Dict[str, Any]:
    violations: List[Dict[str, Any]] = []
    for rule in RULES:
        for pat in rule["patterns"]:
            for m in re.finditer(pat, text or "", flags=re.IGNORECASE):
                violations.append({"code": rule["code"], "message": rule["message"],
                                   "match": m.group(0), "position": m.start()})
    return {"ok": len(violations) == 0,
            "text_sha256": hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16],
            "n_violations": len(violations), "violations": violations,
            "checked_rules": [r["code"] for r in RULES]}


def write_audit_log(result: Dict[str, Any], log_path: str | Path, *, context: str = "ethnic_guard") -> Path:
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "context": context,
             "ok": result.get("ok"), "text_sha256": result.get("text_sha256"),
             "codes": [v["code"] for v in result.get("violations", [])]}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return p


def require_clean(text: str, *, context: str = "ethnic_medicine", log_path: Optional[str | Path] = None) -> Dict[str, Any]:
    res = guard(text)
    res["context"] = context
    if log_path:
        write_audit_log(res, log_path, context=context)
    return res
