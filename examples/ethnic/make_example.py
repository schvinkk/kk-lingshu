"""生成民族医药演示数据（四个体系各 1–3 条，字段全部为虚构/占位，仅用于演示流程，不得当作真实文献）。"""

from pathlib import Path

import pandas as pd

from lingshu.ethnic_medicine.contract import RECORD_COLUMNS, HERB_COLUMNS, MAPPING_COLUMNS

OUT = Path(__file__).resolve().parent / "示例_民族医记录.xlsx"

RECORDS = [
    # 藏医：可用映射 → 可做跨体系对比
    ["TIB-001", "tibetan", "隆病（演示）", "rlung nad", "《四部医典》论说医典·三因学说（演示占位，待核实）",
     "隆证（演示）", "rlung", "《四部医典》示例章节（演示占位，待核实）", "隆", "隆病演示方A", "rlung nad sman pa A",
     "抑隆归位（演示）", "演示·治则示例（待核实）", "《四部医典》论说医典 第2章（演示占位，非真实页码）",
     "演示填表人", "演示复核人", "演示标准v0（待核实）"],
    ["TIB-002", "tibetan", "赤巴病（演示）", "mkhris pa nad", "《四部医典》论说医典（演示占位，待核实）",
     "赤巴证（演示）", "mkhris pa", "《四部医典》示例章节（演示占位）", "赤巴|培根", "赤巴演示方B", "mkhris pa sman pa B",
     "", "", "《四部医典》论说医典 第3章（演示占位，非真实页码）", "演示填表人", "演示复核人", "演示标准v0（待核实）"],
    # 无章节定位 → source_unverified
    ["TIB-003", "tibetan", "培根病（演示）", "bad kan nad", "《四部医典》（演示，缺定位）",
     "培根证（演示）", "bad_kan", "《四部医典》（演示）", "bad_kan", "培根演示方C", "bad kan sman pa C",
     "", "", "无页码", "演示填表人", "演示复核人", "演示标准v0（待核实）"],
    # 蒙医
    ["MON-001", "mongolian", "赫依病（演示）", "hey-in öber（演示）", "《蒙医基础理论》教材（演示占位，待核实）",
     "赫依证（演示）", "hey", "《蒙医基础理论》教材（演示占位）", "hey", "赫依演示方", "hey-yin em",
     "", "", "《蒙医基础理论》第4章（演示占位，非真实页码）", "演示填表人", "演示复核人", "演示标准v0（待核实）"],
    # 维医
    ["UYG-001", "uyghur", "合力特病（演示）", "hilit（演示）", "《维吾尔医学》教材（演示占位，待核实）",
     "合力特证（演示）", "hilit", "《维吾尔医学》教材（演示占位）", "hilit|mizaj", "合力特演示方", "hilit em",
     "", "", "《维吾尔医学》第5章（演示占位，非真实页码）", "演示填表人", "演示复核人", "演示标准v0（待核实）"],
    # 傣医
    ["DAI-001", "dai", "风病（演示）", "wind（演示）", "《傣医传统医学》教材（演示占位，待核实）",
     "风证（演示）", "wind", "《傣医传统医学》教材（演示占位）", "wind|fire", "风病演示方", "wind em",
     "", "", "《傣医传统医学》第6章（演示占位，非真实页码）", "演示填表人", "演示复核人", "演示标准v0（待核实）"],
]

HERBS = [
    ["TIB-001", "་ཙི་ཏྲ་ཀ（演示）", "tsi tra ka", "", "", "unmapped", "", ""],
    ["TIB-001", "石榴（演示）", "se 'bru", "石榴", "Punica granatum L.", "partial", "演示：同属近缘（演示占位，待核实）", ""],
    ["TIB-001", "荜茇（演示）", "pi pi ling", "荜茇", "Piper longum L.", "mapped", "演示：同名同物（演示占位，待核实）", ""],
    ["TIB-002", "藏木香（演示）", "ru rta（演示）", "木香", "Aucklandia costus", "partial", "演示：近缘（演示占位）", ""],
    ["TIB-003", "培根药甲（演示）", "bad kan A", "", "", "unmapped", "", ""],
    ["MON-001", "赫依药甲（演示）", "hey A", "", "", "unmapped", "", ""],
    ["MON-001", "诃子（演示）", "he zi", "诃子", "Terminalia chebula Retz.", "partial", "演示：同名（演示占位）", ""],
    ["UYG-001", "合力特药甲（演示）", "hilit A", "", "", "unmapped", "", ""],
    ["DAI-001", "风病药甲（演示）", "wind A", "", "", "unmapped", "", ""],
]

MAPPINGS = [
    # 证候：高置信度 + 有依据 → 可用于下游（仅演示）
    ["tibetan", "隆证（演示）", "tcm", "肝郁气滞证", "equivalent", "演示：对照表条目 XYZ（演示占位，须替换为真实标准/专家共识）", "high", "示例", "演示文献"],
    # 同类证候的另一种映射：analogous + low → 不得进入下游
    ["tibetan", "赤巴证（演示）", "tcm", "肝火证", "analogous", "演示：功能类比（非等价）", "low", "热象|命名体系不同", "演示文献"],
    ["tibetan", "培根证（演示）", "tcm", "痰湿证", "partial", "演示：部分重叠（演示占位）", "medium", "痰湿|培根还包含水液/味觉维度", "演示文献"],
    ["mongolian", "赫依证（演示）", "tcm", "气滞证", "analogous", "演示：功能类比", "low", "动力概念不同", "演示文献"],
    ["uyghur", "合力特（演示）", "tcm", "", "unmapped", "", "low", "", ""],
    ["dai", "风证（演示）", "tcm", "风证", "unmapped", "", "low", "", ""],
]


def main() -> Path:
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        pd.DataFrame(RECORDS, columns=RECORD_COLUMNS).to_excel(xw, sheet_name="记录表", index=False)
        pd.DataFrame(HERBS, columns=HERB_COLUMNS).to_excel(xw, sheet_name="药味表", index=False)
        pd.DataFrame(MAPPINGS, columns=MAPPING_COLUMNS).to_excel(xw, sheet_name="映射表", index=False)
        pd.DataFrame([["声明", "本文件所有病名、方名、药名、典籍章节、标准号均为虚构/占位，仅用于演示 lingshu ethnic 流程，不得引用为真实文献。"]],
                     columns=["项", "说明"]).to_excel(xw, sheet_name="说明", index=False)
    print(f"已生成演示数据：{OUT}")
    return OUT


if __name__ == "__main__":
    main()
