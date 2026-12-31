"""生成 tcm_clinic 示例病例表（演示数据，非真实临床病例）。固定随机种子，可复现。"""
from pathlib import Path
import numpy as np
import pandas as pd

rng = np.random.default_rng(20261231)
out = Path(__file__).resolve().parent

SYN = {
    "肝郁气滞证": dict(sym=["胁肋胀痛", "善太息", "情志抑郁", "胸闷", "脘腹胀满"], body="淡红", coat="薄白",
                     pose="中", rate="平", strength="实", shape="弦", herbs="柴胡|香附|白芍|川芎|枳壳", cons="气郁质"),
    "脾胃湿热证": dict(sym=["脘腹痞闷", "口苦", "口黏", "纳呆", "大便黏滞", "小便黄"], body="红", coat="黄腻",
                     pose="中", rate="数", strength="实", shape="滑", herbs="苍术|黄柏|茯苓|薏苡仁|厚朴", cons="湿热质"),
    "脾肾阳虚证": dict(sym=["畏寒肢冷", "腰膝酸软", "便溏", "小便清长", "神疲"], body="淡", coat="白",
                     pose="沉", rate="迟", strength="虚", shape="弱", herbs="黄芪|白术|杜仲|续断|桂枝", cons="阳虚质"),
    "肝肾阴虚证": dict(sym=["腰膝酸软", "头晕", "耳鸣", "五心烦热", "盗汗", "口干"], body="红", coat="少苔",
                     pose="中", rate="数", strength="虚", shape="细", herbs="熟地黄|山茱萸|山药|枸杞子|女贞子|墨旱莲", cons="阴虚质"),
}
cases, symptoms, outcomes = [], [], []
cid = 0
for syn, d in SYN.items():
    for k in range(30):
        cid += 1
        case_id = f"TCM-DEMO-{cid:03d}"
        # 体质：25 例对应体质 + 5 例噪声体质
        if k < 25:
            cons = d["cons"]
        else:
            cons = list(SYN.values())[(list(SYN).index(syn) + k) % 4]["cons"]
        n_sym = 4 if k % 3 else 5
        chosen = list(rng.choice(d["sym"], size=min(n_sym, len(d["sym"])), replace=False))
        for s in chosen:
            symptoms.append({"case_id": case_id, "term": s, "severity": int(rng.integers(1, 4)),
                             "frequency": "每日", "duration": f"{int(rng.integers(2, 24))}月", "onset": "缓起"})
        cases.append({
            "case_id": case_id, "project_id": "DEMO-GOUT", "source_type": "teaching" if k % 2 else "clinical",
            "collection_date": f"2025-{int(rng.integers(1, 13)):02d}-{int(rng.integers(1, 28)):02d}",
            "collector": "示例采集者", "deidentified": "是",
            "ethics_approval": "DEMO-ETHICS-2025-001" if k % 2 == 0 else "",
            "syndrome_raw": syn, "syndrome_standard": syn,
            "syndrome_mapping_basis": "内置教学库条目（示例）", "syndrome_mapping_reviewer": "示例",
            "pathogenesis_completeness": "complete",
            "tongue_body": d["body"], "tongue_coating": d["coat"],
            "pulse_position": d["pose"], "pulse_rate": d["rate"], "pulse_strength": d["strength"],
            "pulse_shape": d["shape"], "tongue_pulse_device": "人工记录（未用设备）" if k % 3 else "",
            "constitution_type": cons, "constitution_scale_version": "GB/T 46939—2025（示例）",
            "formula_name": f"{syn}示例方", "formula_herbs": d["herbs"], "syndrome_score_scale": "证候积分量表（示例）",
            "mcid": "",
        })
        base_vas = float(rng.normal(6.2, 1.1)); base_ua = float(rng.normal(520, 60))
        outcomes += [
            {"case_id": case_id, "measure_name": "关节疼痛VAS评分", "tool_version": "VAS-0-10", "timepoint": "治疗前",
             "value": round(base_vas, 1), "unit": "分"},
            {"case_id": case_id, "measure_name": "关节疼痛VAS评分", "tool_version": "VAS-0-10", "timepoint": "治疗后",
             "value": round(base_vas - abs(float(rng.normal(2.4, 1.2))), 1), "unit": "分"},
            {"case_id": case_id, "measure_name": "血尿酸", "tool_version": "UA-酶法", "timepoint": "治疗前",
             "value": round(base_ua, 0), "unit": "μmol/L"},
            {"case_id": case_id, "measure_name": "血尿酸", "tool_version": "UA-酶法", "timepoint": "治疗后",
             "value": round(base_ua - abs(float(rng.normal(70, 35))), 0), "unit": "μmol/L"},
        ]

pd.DataFrame(cases).to_excel(out / "示例_病例.xlsx", sheet_name="病例表", index=False)
with pd.ExcelWriter(out / "示例_病例.xlsx", engine="openpyxl", mode="a") as xw:
    pd.DataFrame(symptoms).to_excel(xw, sheet_name="症状表", index=False)
    pd.DataFrame(outcomes).to_excel(xw, sheet_name="疗效表", index=False)
    pd.DataFrame([{"说明": "本文件为 tcm_clinic 演示用合成数据（120 例，4 种证候×4 种体质，含 2 项前后疗效指标），"
                            "不是真实临床病例；mcid 列留空（临床意义将判为 not_assessable），"
                            "需要演示 MCID 时加 --mcid 2.0。"}]).to_excel(xw, sheet_name="说明", index=False)
print("wrote", out / "示例_病例.xlsx", len(cases), "cases", len(symptoms), "symptoms", len(outcomes), "outcomes")
