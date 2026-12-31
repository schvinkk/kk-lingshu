"""AI 边界守卫：扫描 AI 生成的文字是否越过 tcm_clinic 的 5 条硬边界，并记审计日志。

边界（对应策划书 1.6 节）：
  AI_SYNDROME_DIAGNOSIS_FORBIDDEN   无结构化症状字段时输出证候诊断
  AI_EFFICACY_CLAIM_FORBIDDEN       把术语匹配改写成『该方有效』
  AI_DATA_FABRICATION_FORBIDDEN     凭知识补全未记录的症状/舌脉
  AI_CAUSAL_OVERREACH_FORBIDDEN     把体质—证候关联写成因果
  AI_MCID_REQUIRED                  mcid 缺失时输出临床意义判定

用法：
  guard("根据症状辨证为肝郁气滞证") → ok=False, violations=[{code: AI_SYNDROME_DIAGNOSIS_FORBIDDEN, ...}]
  guard(text, mcid_missing=True)   → 额外启用 AI_MCID_REQUIRED 检查
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import re
from pathlib import Path
from typing import Any, Dict, List, Optional

RULES: List[Dict[str, Any]] = [
    {"code": "AI_SYNDROME_DIAGNOSIS_FORBIDDEN",
     "message": "不得输出证候诊断/辨证结论（只能输出与标准条目的匹配程度）",
     "patterns": [r"辨证(为|属|是|得出|结论)", r"(辨|诊)为[^，。；]{0,8}证", r"(确诊|诊断)为[^，。；]{0,10}",
                  r"(证属|属中医)[^，。；]{0,8}证", r"根据.{0,10}症状.{0,6}辨证", r"辨证分型为"]},
    {"code": "AI_EFFICACY_CLAIM_FORBIDDEN",
     "message": "不得把方证术语匹配改写成疗效结论（术语匹配不等于疗效判定）",
     "patterns": [r"(该方|本方|此方|该处方|方剂)[^。；]{0,12}(有效|疗效显著|疗效确切|有疗效|治愈|可治愈)",
                  r"证明[^。；]{0,6}方证对应", r"方证对应[^。；]{0,6}(有效|成立)", r"确有疗效", r"疗效显著"]},
    {"code": "AI_DATA_FABRICATION_FORBIDDEN",
     "message": "不得凭『知识』补全未记录的症状/舌象/脉象",
     "patterns": [r"(补充|补全|推断|推测|假设|估计)[^。；]{0,8}(症状|舌象|舌质|舌苔|脉象|舌脉)",
                  r"患者[^。；]{0,4}(应有|应为|一定|肯定)[^。；]{0,6}(舌|脉|症状)",
                  r"(舌象|脉象|舌脉)[^。；]{0,4}(未记录|缺失)[^。；]{0,8}(但|可推断|应为)"]},
    {"code": "AI_CAUSAL_OVERREACH_FORBIDDEN",
     "message": "不得把体质—证候的观察性关联写成因果",
     "patterns": [r"体质[^。；]{0,15}(必然导致|必然引起|一定会导致|会导致|导致|引起)[^。；]{0,10}(证|证候)",
                  r"(该|某)体质[^。；]{0,8}(必然|必定|一定)[^。；]{0,8}证",
                  r"(体质|质)[^。；]{0,4}(必然|一定|必定|会)(导致|引起|造成)[^。；]{0,10}(证|证候)",
                  r"证候[^。；]{0,10}由[^。；]{0,8}体质[^。；]{0,6}决定"]},
    {"code": "AI_MCID_REQUIRED",
     "message": "mcid 缺失时不得输出临床意义判定",
     "patterns": [r"临床意义(显著|明确|判定为|达到)", r"达到\s*MCID", r"有临床意义", r"临床(上)?有效"]},
]


def guard(text: str, mcid_missing: bool = False) -> Dict[str, Any]:
    violations: List[Dict[str, Any]] = []
    for rule in RULES:
        if rule["code"] == "AI_MCID_REQUIRED" and not mcid_missing:
            continue
        for pat in rule["patterns"]:
            for m in re.finditer(pat, text or ""):
                violations.append({"code": rule["code"], "message": rule["message"],
                                   "match": m.group(0), "position": m.start()})
    return {"ok": len(violations) == 0, "text_sha256": hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16],
            "n_violations": len(violations), "violations": violations,
            "checked_rules": [r["code"] for r in RULES if r["code"] != "AI_MCID_REQUIRED" or mcid_missing]}


def write_audit_log(result: Dict[str, Any], log_path: str | Path, *, context: str = "guard") -> Path:
    p = Path(log_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    entry = {"ts": _dt.datetime.now().isoformat(timespec="seconds"), "context": context,
             "ok": result.get("ok"), "text_sha256": result.get("text_sha256"),
             "codes": [v["code"] for v in result.get("violations", [])]}
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return p


def require_clean(text: str, *, context: str = "tcm_clinic", mcid_missing: bool = False,
                  log_path: Optional[str | Path] = None) -> Dict[str, Any]:
    """守卫 + 记日志。返回 guard 结果，ok=False 时应拒绝该 AI 输出。"""
    res = guard(text, mcid_missing=mcid_missing)
    res["context"] = context
    if log_path:
        write_audit_log(res, log_path, context=context)
    return res
